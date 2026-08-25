"""IO-Link event alarm tests: mapping, registry, watcher.

Fake SIGMA, fake driver events, fake IODD describe — no network, no hardware.
"""
from iolink.gateway.event_alarms import (EventAlarmRegistry, EventAlarmConfig,
                                         EventWatcher, event_to_alert)
from iolink.iodd.types import DeviceDescription, IoddEvent
from iolink.inventory import Inventory
from iolink.models import Master, Port, IoLinkEvent


# --- mapping -----------------------------------------------------------------

def test_error_event_maps_to_a_critical_alert_with_iodd_text():
    iodd = IoddEvent(code=0x4000, type="Error", name="Surchauffe capteur")
    payload = event_to_alert(IoLinkEvent(code=0x4000, type="Error"), iodd,
                             machine_id=40, alarm_type="maintenance",
                             time_ns=1_700 * 10**9)
    assert payload["machineId"] == 40
    assert payload["severity"] == "critical"        # Error -> critical
    assert payload["type"] == "maintenance"
    assert payload["message"] == "Surchauffe capteur (0x4000)"
    assert "occurredAt" in payload


def test_warning_and_notification_map_to_warning_and_info():
    w = event_to_alert(IoLinkEvent(0x10, "Warning"),
                       IoddEvent(0x10, "Warning", "Dérive"), 1, "maintenance", 0)
    n = event_to_alert(IoLinkEvent(0x11, "Notification"),
                       IoddEvent(0x11, "Notification", "Info"), 1, "maintenance", 0)
    assert w["severity"] == "warning"
    assert n["severity"] == "info"


def test_an_event_absent_from_the_iodd_still_maps_with_a_generic_message():
    payload = event_to_alert(IoLinkEvent(0x5110, "Error"), None, 7, "safety", 0)
    assert payload["severity"] == "critical"        # from the wire qualifier
    assert "0x5110" in payload["message"]
    assert payload["machineId"] == 7 and payload["type"] == "safety"


# --- registry ----------------------------------------------------------------

def test_config_roundtrip_and_delete(tmp_path):
    r = EventAlarmRegistry(str(tmp_path / "e.db"))
    r.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    c = r.get_config("aa", "X02")
    assert c.machine_id == 40 and c.type == "maintenance" and c.enabled is True
    r.delete_config("aa", "X02")
    assert r.get_config("aa", "X02") is None


def test_open_codes_are_tracked_per_code(tmp_path):
    r = EventAlarmRegistry(str(tmp_path / "e.db"))
    r.set_open("aa", "X02", 0x4000, 101)
    r.set_open("aa", "X02", 0x1800, 102)
    assert r.open_codes("aa", "X02") == {0x4000: 101, 0x1800: 102}
    r.clear_open("aa", "X02", 0x4000)
    assert r.open_codes("aa", "X02") == {0x1800: 102}


def test_list_enabled_returns_only_enabled_configs(tmp_path):
    r = EventAlarmRegistry(str(tmp_path / "e.db"))
    r.save_config("aa", "X02", machine_id=1, type="maintenance", enabled=True)
    r.save_config("aa", "X03", machine_id=2, type="maintenance", enabled=False)
    got = {(c.master_mac, c.port) for c in r.list_enabled()}
    assert got == {("aa", "X02")}


# --- watcher -----------------------------------------------------------------

class FakeSigma:
    def __init__(self):
        self.created = []
        self.fail = False
        self._next = 100

    def create_alert(self, payload):
        if self.fail:
            from iolink.gateway.sigma_client import SigmaError
            raise SigmaError("rejected", "no")
        self.created.append(payload)
        self._next += 1
        return {"id": self._next}


class FakeDriver:
    def __init__(self, events):        # port(int) -> list[IoLinkEvent]
        self.events = events

    def read_events(self, ip, port):
        return list(self.events.get(port, []))


class Clock:
    """A mutable clock so a test can advance time across sweeps."""
    def __init__(self, t=1_700.0):
        self.t = t

    def __call__(self):
        return self.t


def _watcher(tmp_path, port_events, sigma, iodd_events=None, clock=None,
             rearm_after=30.0):
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master", driver="ifm",
                      ip="10.0.0.1", port_count=8, kind="iolink_master"))
    inv.upsert_port(Port(master_mac="aa", port=2, mode="IO-Link",
                         vendor_id=310, device_id=399))
    reg = EventAlarmRegistry(str(tmp_path / "e.db"))
    driver = FakeDriver(port_events)
    desc = DeviceDescription(vendor_id=310, device_id=399,
                             events=iodd_events or {})
    describe = lambda v, d: desc if (v, d) == (310, 399) else None
    w = EventWatcher(inv, reg, lambda n, ip=None: driver, sigma, describe,
                     clock=clock or (lambda: 1_700.0), rearm_after=rearm_after)
    return w, reg, driver


def test_a_new_event_raises_one_alert(tmp_path):
    sigma = FakeSigma()
    iodd = {0x4000: IoddEvent(0x4000, "Error", "Surchauffe")}
    w, reg, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma, iodd)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    assert w.sweep("aa") == 1
    assert sigma.created[0]["message"] == "Surchauffe (0x4000)"
    assert sigma.created[0]["severity"] == "critical"
    assert reg.open_codes("aa", "X02") == {0x4000: 101}


def test_a_sustained_event_does_not_re_raise(tmp_path):
    sigma = FakeSigma()
    w, reg, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    w.sweep("aa"); w.sweep("aa")
    assert len(sigma.created) == 1


def test_a_disappeared_event_re_arms_without_resolving(tmp_path):
    sigma = FakeSigma()
    clk = Clock()
    driver_events = {2: [IoLinkEvent(0x4000, "Error")]}
    w, reg, driver = _watcher(tmp_path, driver_events, sigma, clock=clk,
                              rearm_after=30.0)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    w.sweep("aa")
    driver.events[2] = []                       # event cleared
    w.sweep("aa")                               # pending, not yet re-armed
    assert reg.open_codes("aa", "X02") == {0x4000: 101}
    clk.t += 31                                 # sustained absence past the window
    w.sweep("aa")
    assert reg.open_codes("aa", "X02") == {}    # re-armed
    driver.events[2] = [IoLinkEvent(0x4000, "Error")]
    w.sweep("aa")                               # a new, distinct occurrence
    assert len(sigma.created) == 2


def test_a_flapping_event_within_the_window_raises_only_one_alert(tmp_path):
    """An event code that appears/disappears faster than rearm_after: one alert."""
    sigma = FakeSigma()
    clk = Clock()
    w, reg, driver = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma,
                              clock=clk, rearm_after=30.0)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    for _ in range(6):
        w.sweep("aa"); clk.t += 5
        driver.events[2] = [] if driver.events[2] else [IoLinkEvent(0x4000, "Error")]
        w.sweep("aa"); clk.t += 5
    assert len(sigma.created) == 1
    assert reg.open_codes("aa", "X02") == {0x4000: 101}


def test_flap_damping_is_per_code_one_flapping_code_never_masks_another(tmp_path):
    """Over-temp flapping must not delay a distinct short-circuit fault, nor
    share its debounce timer."""
    sigma = FakeSigma()
    clk = Clock()
    w, reg, driver = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma,
                              clock=clk, rearm_after=30.0)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    w.sweep("aa")                               # over-temp raised (101)
    driver.events[2] = []                       # over-temp gone -> its timer starts
    w.sweep("aa"); clk.t += 5
    # A *different* code appears while over-temp is mid-debounce: raises at once.
    driver.events[2] = [IoLinkEvent(0x1800, "Error")]
    assert w.sweep("aa") == 1                   # short-circuit raised immediately
    assert set(reg.open_codes("aa", "X02")) == {0x4000, 0x1800}


def test_two_events_on_one_port_raise_two_alerts(tmp_path):
    sigma = FakeSigma()
    w, reg, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error"),
                                        IoLinkEvent(0x1800, "Warning")]}, sigma)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    assert w.sweep("aa") == 2
    assert set(reg.open_codes("aa", "X02")) == {0x4000, 0x1800}


def test_a_port_without_a_config_is_ignored(tmp_path):
    sigma = FakeSigma()
    w, _, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma)
    assert w.sweep("aa") == 0
    assert sigma.created == []


def test_a_failed_raise_is_not_recorded_so_it_retries(tmp_path):
    sigma = FakeSigma(); sigma.fail = True
    w, reg, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, sigma)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    w.sweep("aa")
    assert reg.open_codes("aa", "X02") == {}
    sigma.fail = False
    w.sweep("aa")
    assert len(sigma.created) == 1


def test_sweep_no_ops_when_sigma_is_not_configured(tmp_path):
    w, reg, _ = _watcher(tmp_path, {2: [IoLinkEvent(0x4000, "Error")]}, None)
    reg.save_config("aa", "X02", machine_id=40, type="maintenance", enabled=True)
    assert w.sweep("aa") == 0
