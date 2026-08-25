"""Alarm registry + watcher tests.

The registry is a plain SQLite round-trip. The watcher is exercised with a fake
SIGMA client and injected DI readings — no network, no hardware.
"""
from iolink.gateway.alarms import AlarmRegistry, AlarmDef, AlarmWatcher
from iolink.gateway.sigma_client import SigmaError
from iolink.inventory import Inventory
from iolink.models import Master, PortInfo


# --- registry ----------------------------------------------------------------

def test_save_and_get_roundtrip(tmp_path):
    r = AlarmRegistry(str(tmp_path / "a.db"))
    r.save_def("aa", "X05", machine_id=12, message="Niveau haut",
               severity="high", type="maintenance")
    d = r.get("aa", "X05")
    assert d.machine_id == 12 and d.message == "Niveau haut"
    assert d.severity == "high" and d.type == "maintenance"
    assert d.open_alert_id is None


def test_get_missing_is_none(tmp_path):
    assert AlarmRegistry(str(tmp_path / "a.db")).get("aa", "X05") is None


def test_set_and_clear_open_alert(tmp_path):
    r = AlarmRegistry(str(tmp_path / "a.db"))
    r.save_def("aa", "X05", machine_id=1, message="m", severity="high",
               type="maintenance")
    r.set_open_alert("aa", "X05", 77)
    assert r.get("aa", "X05").open_alert_id == 77
    r.clear_open_alert("aa", "X05")
    assert r.get("aa", "X05").open_alert_id is None


def test_redefining_preserves_the_open_alert(tmp_path):
    """Editing the label must not drop the live alert the edge already opened."""
    r = AlarmRegistry(str(tmp_path / "a.db"))
    r.save_def("aa", "X05", machine_id=1, message="m", severity="high",
               type="maintenance")
    r.set_open_alert("aa", "X05", 77)
    r.save_def("aa", "X05", machine_id=1, message="new", severity="low",
               type="maintenance")
    d = r.get("aa", "X05")
    assert d.message == "new" and d.severity == "low" and d.open_alert_id == 77


def test_list_for_a_master(tmp_path):
    r = AlarmRegistry(str(tmp_path / "a.db"))
    r.save_def("aa", "X05", machine_id=1, message="m1", severity="high",
               type="maintenance")
    r.save_def("aa", "X06", machine_id=2, message="m2", severity="low",
               type="maintenance")
    r.save_def("bb", "X01", machine_id=3, message="m3", severity="low",
               type="maintenance")
    assert {d.port for d in r.list_for("aa")} == {"X05", "X06"}


def test_delete_removes_the_def(tmp_path):
    r = AlarmRegistry(str(tmp_path / "a.db"))
    r.save_def("aa", "X05", machine_id=1, message="m", severity="high",
               type="maintenance")
    r.delete("aa", "X05")
    assert r.get("aa", "X05") is None


# --- watcher -----------------------------------------------------------------

class FakeSigma:
    def __init__(self):
        self.created = []
        self.resolved = []
        self.fail = False
        self._next_id = 100

    def create_alert(self, payload):
        if self.fail:
            raise SigmaError("rejected", "nope")
        self.created.append(payload)
        self._next_id += 1
        return {"id": self._next_id}

    def resolve_alert(self, alert_id):
        self.resolved.append(alert_id)
        return {}


class FakeDriver:
    def __init__(self, states):     # port(int) -> "High"/"Low"
        self.states = states

    def read_ports(self, ip):
        return [PortInfo(port=p, mode="DI", value=v)
                for p, v in self.states.items()]


class Clock:
    """A mutable clock so a test can advance time across sweeps."""
    def __init__(self, t=1_700.0):
        self.t = t

    def __call__(self):
        return self.t


def _watcher(tmp_path, states, sigma, clock=None, rearm_after=30.0):
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master", driver="ifm",
                      ip="10.0.0.1", port_count=8, kind="iolink_master"))
    reg = AlarmRegistry(str(tmp_path / "a.db"))
    driver = FakeDriver(states)
    w = AlarmWatcher(inv, reg, lambda n, ip=None: driver, sigma,
                     clock=clock or (lambda: 1_700.0), rearm_after=rearm_after)
    return w, reg, driver


def test_a_high_alarm_raises_one_alert_with_the_def_fields(tmp_path):
    sigma = FakeSigma()
    w, reg, _ = _watcher(tmp_path, {3: "High"}, sigma)
    reg.save_def("aa", "X03", machine_id=12, message="Niveau haut",
                 severity="high", type="maintenance")
    assert w.sweep("aa") == 1
    p = sigma.created[0]
    assert p["machineId"] == 12 and p["message"] == "Niveau haut"
    assert p["severity"] == "high" and p["type"] == "maintenance"
    assert "occurredAt" in p
    assert reg.get("aa", "X03").open_alert_id == 101


def test_a_sustained_high_does_not_re_raise(tmp_path):
    sigma = FakeSigma()
    w, reg, _ = _watcher(tmp_path, {3: "High"}, sigma)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    w.sweep("aa"); w.sweep("aa"); w.sweep("aa")
    assert len(sigma.created) == 1               # deduped


def test_clearing_re_arms_without_resolving_and_a_new_high_is_a_new_alert(tmp_path):
    sigma = FakeSigma()
    clk = Clock()
    w, reg, driver = _watcher(tmp_path, {3: "High"}, sigma, clock=clk,
                              rearm_after=30.0)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    w.sweep("aa")                                # raise -> open 101
    driver.states[3] = "Low"
    w.sweep("aa")                                # clear seen -> pending, not yet re-armed
    assert reg.get("aa", "X03").open_alert_id == 101
    clk.t += 31                                  # sustained clear past the window
    w.sweep("aa")                                # re-arm
    assert reg.get("aa", "X03").open_alert_id is None
    assert sigma.resolved == []                  # human resolves, not the edge
    driver.states[3] = "High"
    w.sweep("aa")                                # a new, distinct alarm
    assert len(sigma.created) == 2
    assert reg.get("aa", "X03").open_alert_id == 102


def test_flapping_within_the_window_raises_only_one_alert(tmp_path):
    """A chattering wire (Low/High faster than rearm_after) must not spam SIGMA."""
    sigma = FakeSigma()
    clk = Clock()
    w, reg, driver = _watcher(tmp_path, {3: "High"}, sigma, clock=clk,
                              rearm_after=30.0)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    for _ in range(6):                           # flap every ~5s, never a full clear
        w.sweep("aa"); clk.t += 5
        driver.states[3] = "Low" if driver.states[3] == "High" else "High"
        w.sweep("aa"); clk.t += 5
    assert len(sigma.created) == 1               # one fault -> one alert
    assert reg.get("aa", "X03").open_alert_id == 101


def test_a_mid_window_flick_back_cancels_the_re_arm(tmp_path):
    """Clear must be *sustained*: a flick back to High before the window resets it."""
    sigma = FakeSigma()
    clk = Clock()
    w, reg, driver = _watcher(tmp_path, {3: "High"}, sigma, clock=clk,
                              rearm_after=30.0)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    w.sweep("aa")                                # raise -> open 101
    driver.states[3] = "Low"; clk.t += 10
    w.sweep("aa")                                # pending clear at +10
    driver.states[3] = "High"; clk.t += 5
    w.sweep("aa")                                # flick back -> cancel; still deduped
    driver.states[3] = "Low"; clk.t += 20        # only 20s clear since the cancel
    w.sweep("aa")                                # pending restarts, not re-armed
    assert reg.get("aa", "X03").open_alert_id == 101
    assert len(sigma.created) == 1


def test_a_port_without_an_alarm_def_is_ignored(tmp_path):
    sigma = FakeSigma()
    w, _, _ = _watcher(tmp_path, {3: "High"}, sigma)
    w.sweep("aa")
    assert sigma.created == []


def test_a_failed_raise_leaves_it_armed_to_retry(tmp_path):
    sigma = FakeSigma(); sigma.fail = True
    w, reg, _ = _watcher(tmp_path, {3: "High"}, sigma)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    w.sweep("aa")                                # create fails
    assert reg.get("aa", "X03").open_alert_id is None
    sigma.fail = False
    w.sweep("aa")                                # retries, succeeds
    assert len(sigma.created) == 1
    assert reg.get("aa", "X03").open_alert_id == 101


def test_sweep_no_ops_when_sigma_is_not_configured(tmp_path):
    w, reg, _ = _watcher(tmp_path, {3: "High"}, None)
    reg.save_def("aa", "X03", machine_id=1, message="m", severity="high",
                 type="maintenance")
    assert w.sweep("aa") == 0
    assert reg.get("aa", "X03").open_alert_id is None
