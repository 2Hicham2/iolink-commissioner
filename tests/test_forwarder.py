"""Forwarder tests.

The forwarder logic runs against a fake InfluxDB source and a fake SIGMA client;
the real Flux-CSV read path is covered in test_influx_client.py. What matters
here is the data-integrity contract: nothing sent twice, nothing lost on
failure, the watermark advancing only on success.
"""
import pytest

from iolink.gateway.forwarder import Forwarder
from iolink.gateway.registry import SigmaRegistry, SigmaSignal
from iolink.gateway.sigma_client import SigmaError


class FakeSource:
    def __init__(self):
        self._pts = []

    def add(self, signal_id, value, time_ns):
        # signal_id None models an unpublished reading (no signal tag); the real
        # query filters those out, so the fake does too.
        if signal_id is not None:
            self._pts.append({"signal_id": int(signal_id), "value": float(value),
                              "time_ns": int(time_ns)})

    def read_signalled_since(self, after_ns, limit):
        newer = [p for p in self._pts if p["time_ns"] > after_ns]
        newer.sort(key=lambda p: p["time_ns"])
        return newer[:limit]


class FakeSigma:
    def __init__(self):
        self.sent = []
        self.fail = False

    def send_value(self, payload):
        if self.fail:
            raise SigmaError("unreachable")
        self.sent.append(payload)
        return {"ok": True}


class Fwd:
    def __init__(self, tmp_path, max_batch=200):
        self.influx = FakeSource()
        self.sigma = FakeSigma()
        self.registry = SigmaRegistry(str(tmp_path / "sig.db"))
        self.forwarder = Forwarder(self.influx, self.sigma, self.registry,
                                   max_batch=max_batch)

    def publish(self, signal_id, port):
        self.registry.upsert(SigmaSignal(
            master_mac="aa", port=port, signal_id=signal_id,
            published_name="n", published_unit="bar", machine_id=7,
            published_at="2026-07-31T00:00:00Z"))

    def forward_once(self):
        return self.forwarder.forward_once()


@pytest.fixture
def fwd(tmp_path):
    f = Fwd(tmp_path)
    f.publish(42, "X02")
    return f


def test_only_signalled_points_are_forwarded(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.influx.add(signal_id=None, value=9.0, time_ns=100)   # unpublished
    fwd.forward_once()
    assert [c["signalId"] for c in fwd.sigma.sent] == [42]


def test_a_value_carries_its_measured_time_as_recorded_at(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=1_700_000_000_000_000_000)
    fwd.forward_once()
    assert fwd.sigma.sent[0]["recordedAt"].startswith("2023-11-14")


def test_the_watermark_advances_only_on_success(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.forward_once()
    assert fwd.registry.forwarded_upto(42) == 100


def test_a_failed_send_does_not_advance_the_watermark(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.sigma.fail = True
    with pytest.raises(SigmaError):
        fwd.forward_once()
    assert fwd.registry.forwarded_upto(42) == 0


def test_a_second_run_does_not_resend_forwarded_values(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.forward_once()
    fwd.sigma.sent.clear()
    fwd.forward_once()
    assert fwd.sigma.sent == []


def test_new_values_forward_after_older_ones_are_caught_up(fwd):
    """The stall guard: once a batch is forwarded, the next point must still be
    reached rather than the query re-returning only the old, done points."""
    fwd.influx.add(signal_id="42", value=1.0, time_ns=100)
    fwd.forward_once()
    fwd.influx.add(signal_id="42", value=2.0, time_ns=200)
    fwd.sigma.sent.clear()
    fwd.forward_once()
    assert [c["value"] for c in fwd.sigma.sent] == [2.0]


def test_progress_survives_a_failure_partway_through(tmp_path):
    f = Fwd(tmp_path)
    f.publish(42, "X02")
    f.influx.add(signal_id="42", value=1.0, time_ns=100)
    f.influx.add(signal_id="42", value=2.0, time_ns=200)
    f.forward_once()                     # both delivered, watermark 200
    f.influx.add(signal_id="42", value=3.0, time_ns=300)
    f.sigma.fail = True
    with pytest.raises(SigmaError):
        f.forward_once()
    assert f.registry.forwarded_upto(42) == 200   # the first two are not resent
    f.sigma.fail = False
    f.sigma.sent.clear()
    f.forward_once()
    assert [c["value"] for c in f.sigma.sent] == [3.0]


def test_two_signals_keep_independent_watermarks(tmp_path):
    f = Fwd(tmp_path)
    f.publish(42, "X02")
    f.publish(43, "X05")
    f.influx.add(signal_id="42", value=1.0, time_ns=100)
    f.influx.add(signal_id="43", value=9.0, time_ns=50)     # 43 is behind
    f.forward_once()
    assert f.registry.forwarded_upto(42) == 100
    assert f.registry.forwarded_upto(43) == 50


def test_a_run_is_capped_to_max_batch(tmp_path):
    f = Fwd(tmp_path, max_batch=3)
    f.publish(42, "X02")
    for t in range(10):
        f.influx.add(signal_id="42", value=1.0, time_ns=t + 1)
    assert f.forward_once() == 3


def test_backlog_reports_unforwarded_count(fwd):
    fwd.influx.add(signal_id="42", value=1.0, time_ns=100)
    fwd.influx.add(signal_id="42", value=2.0, time_ns=200)
    assert fwd.forwarder.backlog() == 2
    fwd.forward_once()
    assert fwd.forwarder.backlog() == 0


# --- concurrency (across signals, still watermark-safe) ----------------------

class CountingSigma:
    """Thread-safe recorder that can be told to fail specific signals."""
    def __init__(self):
        import threading
        self.sent = []
        self.fail_signals = set()
        self._lock = threading.Lock()

    def send_value(self, payload):
        if payload["signalId"] in self.fail_signals:
            raise SigmaError("unreachable")
        with self._lock:
            self.sent.append(payload)
        return {"ok": True}


def _cfwd(tmp_path, concurrency, n_signals):
    from iolink.gateway.forwarder import Forwarder
    f = Fwd.__new__(Fwd)
    f.influx = FakeSource()
    f.sigma = CountingSigma()
    f.registry = SigmaRegistry(str(tmp_path / "c.db"))
    for sid in range(1, n_signals + 1):
        f.registry.upsert(SigmaSignal(master_mac="aa", port=f"X{sid:02d}",
            signal_id=sid, published_name="n", published_unit="bar",
            machine_id=7, published_at="t"))
    f.forwarder = Forwarder(f.influx, f.sigma, f.registry, max_batch=10000,
                            concurrency=concurrency)
    return f


def test_concurrency_delivers_every_value_exactly_once(tmp_path):
    f = _cfwd(tmp_path, concurrency=4, n_signals=20)
    for sid in range(1, 21):
        for t in range(1, 11):
            f.influx.add(signal_id=sid, value=float(t), time_ns=t*1_000_000_000)
    sent = f.forwarder.forward_once()
    assert sent == 200
    assert len(f.sigma.sent) == 200
    # every (signal, time) pair exactly once — no dup, no loss
    pairs = {(c["signalId"], c["recordedAt"]) for c in f.sigma.sent}
    assert len(pairs) == 200
    assert f.forwarder.backlog() == 0


def test_each_signal_advances_in_time_order_under_concurrency(tmp_path):
    f = _cfwd(tmp_path, concurrency=4, n_signals=5)
    for sid in range(1, 6):
        for t in range(1, 11):
            f.influx.add(signal_id=sid, value=float(t), time_ns=t*1_000_000_000)
    f.forwarder.forward_once()
    for sid in range(1, 6):
        assert f.registry.forwarded_upto(sid) == 10_000_000_000  # last, in order


def test_one_signals_failure_does_not_touch_another(tmp_path):
    f = _cfwd(tmp_path, concurrency=4, n_signals=3)
    for sid in (1, 2, 3):
        f.influx.add(signal_id=sid, value=1.0, time_ns=100)
    f.sigma.fail_signals = {2}          # signal 2 is unreachable
    with pytest.raises(SigmaError):
        f.forwarder.forward_once()
    assert f.registry.forwarded_upto(1) == 100    # 1 and 3 still delivered
    assert f.registry.forwarded_upto(3) == 100
    assert f.registry.forwarded_upto(2) == 0      # 2 not advanced


def test_a_concurrent_run_does_not_resend(tmp_path):
    f = _cfwd(tmp_path, concurrency=4, n_signals=5)
    for sid in range(1, 6):
        f.influx.add(signal_id=sid, value=1.0, time_ns=5)
    f.forwarder.forward_once()
    f.sigma.sent.clear()
    f.forwarder.forward_once()
    assert f.sigma.sent == []
