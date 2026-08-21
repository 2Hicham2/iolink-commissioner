"""Attaching SIGMA at runtime — a box paired after boot must start forwarding
without a restart."""
from iolink.gateway.telemetry import TelemetryService


class FakeInflux:
    def write(self, points):
        pass

    def read_signalled_since(self, since, limit):
        return []


class FakeSigma:
    def send_value(self, payload):
        return {}


class FakeRegistry:
    def list_for(self, mac):
        return []

    def min_forwarded_upto(self):
        return 0

    def forwarded_upto(self, sid):
        return 0


class FakeInventory:
    def list_masters(self):
        return []


def _svc(**kw):
    return TelemetryService(FakeInventory(), FakeRegistry(),
                            lambda n, ip=None: None, object(),
                            influx=FakeInflux(), **kw)


def test_unconfigured_service_has_no_forwarder():
    svc = _svc()
    assert svc.sigma_configured is False


def test_configure_sigma_builds_the_forwarder():
    svc = _svc()
    svc.configure_sigma(FakeSigma())
    assert svc.sigma_configured is True
    assert svc.forward_once() == 0        # runs, finds nothing pending


def test_configure_sigma_with_none_detaches():
    svc = _svc()
    svc.configure_sigma(FakeSigma())
    svc.configure_sigma(None)
    assert svc.sigma_configured is False
    assert svc.forward_once() == 0        # inert, not an error


def test_forward_loop_starts_when_sigma_arrives_after_run_live():
    # The whole point: run_live() ran with no SIGMA, so no forward thread was
    # ever spawned. Pairing must start one.
    svc = _svc()
    svc.run_live()
    assert "forward" not in svc.running_loops()
    svc.configure_sigma(FakeSigma())
    assert "forward" in svc.running_loops()
    svc.stop()


def test_loops_are_not_started_twice():
    svc = _svc()
    svc.run_live()
    svc.configure_sigma(FakeSigma())
    svc.configure_sigma(FakeSigma())
    assert sorted(svc.running_loops()) == ["collect", "forward"]
    svc.stop()
