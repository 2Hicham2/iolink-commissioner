"""Telemetry status endpoint + wiring.

No secrets files exist in the test environment, so telemetry is inert — which is
exactly the state to pin: the endpoint answers, reports unconfigured, and never
carries a credential.
"""
import types

import pytest
from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.gateway.telemetry import TelemetryService
from iolink.models import RawDevice


class FakeDriver:
    def identify_all(self):
        return []

    def set_ip(self, *a, **k):
        pass

    def blink(self, mac):
        pass


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Force the unconfigured state regardless of any real secrets/*.json on the
    # dev machine, so these tests describe behaviour, not the filesystem.
    monkeypatch.setattr("iolink.api.influx_client.load_config", lambda: None)
    monkeypatch.setattr("iolink.api.sigma_client.load_config", lambda: None)
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda n, ip=None: FakeDriver())
    return TestClient(app)


def test_status_without_config_reports_unconfigured(client):
    r = client.get("/api/telemetry/status")
    assert r.status_code == 200
    body = r.json()
    assert body["influx_configured"] is False
    assert body["sigma_configured"] is False


def test_status_omits_backlog_when_forwarding_is_off(client):
    # No forwarder without both configs, so no backlog gauge to report.
    assert "backlog" not in client.get("/api/telemetry/status").json()


def test_status_never_leaks_a_token(client):
    assert "token" not in client.get("/api/telemetry/status").text.lower()


# --- the service, wired with fakes ------------------------------------------

class FakeCollectorInflux:
    def write(self, points):
        pass


class OneMasterInv:
    def __init__(self, macs):
        self._macs = macs

    def list_masters(self):
        return [type("M", (), {"mac": m})() for m in self._macs]


def test_collect_all_is_off_without_influx():
    svc = TelemetryService(OneMasterInv(["aa"]), None, None, None)
    assert svc.collect_all_once() == 0
    assert svc.influx_configured is False


def test_a_failing_master_does_not_stop_the_sweep(monkeypatch):
    inv = OneMasterInv(["aa", "bb"])
    svc = TelemetryService(inv, None, None, None, influx=FakeCollectorInflux())

    calls = []

    class C:
        def collect_once(self, mac):
            calls.append(mac)
            if mac == "aa":
                raise RuntimeError("boom")
            return 3

    svc._collector = C()
    assert svc.collect_all_once() == 3      # bb still collected
    assert calls == ["aa", "bb"]
    assert svc.status()["last_error"] == "RuntimeError"


def test_collect_skips_a_master_with_no_published_signal(tmp_path):
    """A device with nothing published is not read at all — its data would go
    nowhere, and reading it (a dead/idle master especially) only stalls the
    sweep and delays every other master's telemetry."""
    from iolink.gateway.registry import SigmaRegistry
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    reg.save_draft("bb", "CH03", type="Comptage", name="n", unit="pcs",
                   iot_number="IOT", machine_id=1)
    reg.mark_published("bb", "CH03", 5, "2026-01-01T00:00:00Z")
    svc = TelemetryService(OneMasterInv(["aa", "bb"]), reg, None, None,
                           influx=FakeCollectorInflux())
    seen = []

    class C:
        def collect_once(self, mac):
            seen.append(mac)
            return 1

    svc._collector = C()
    svc.collect_all_once()
    assert seen == ["bb"]      # aa has no published signal -> skipped


def test_forward_once_reports_a_scrubbed_status_on_failure():
    svc = TelemetryService(OneMasterInv([]), None, None, None,
                           influx=object(), sigma=object())

    class F:
        def forward_once(self):
            from iolink.gateway.sigma_client import SigmaError
            raise SigmaError("unreachable", "secret token abc")

    svc._forwarder = F()
    assert svc.forward_once() == 0
    # the detail carried a credential; only the short status is kept
    assert svc._last_error == "unreachable"
    assert "abc" not in svc._last_error


# --- alarm sweep -------------------------------------------------------------

def test_alarm_sweep_is_off_without_sigma():
    svc = TelemetryService(OneMasterInv(["aa"]), None, None, None,
                           influx=FakeCollectorInflux())
    assert svc.sweep_alarms_once() == 0     # no sigma -> no watcher


def test_alarm_sweep_visits_each_master_and_one_failure_does_not_stop_it():
    inv = OneMasterInv(["aa", "bb"])
    svc = TelemetryService(inv, None, None, None, sigma=object(),
                           alarm_registry=object())
    seen = []

    class W:
        def sweep(self, mac):
            seen.append(mac)
            if mac == "aa":
                raise RuntimeError("boom")
            return 1

    svc._alarms = W()
    assert svc.sweep_alarms_once() == 1     # bb raised one; aa failed but continued
    assert seen == ["aa", "bb"]
    assert svc.status()["last_error"] == "RuntimeError"


# --- IO-Link event sweep -----------------------------------------------------

def test_event_sweep_is_off_without_sigma():
    svc = TelemetryService(OneMasterInv(["aa"]), None, None, None,
                           influx=FakeCollectorInflux())
    assert svc.sweep_events_once() == 0


def test_event_sweep_visits_each_master_and_one_failure_does_not_stop_it():
    inv = OneMasterInv(["aa", "bb"])
    param = types.SimpleNamespace(describe=lambda v, d: None)
    svc = TelemetryService(inv, None, None, param, sigma=object(),
                           event_registry=object())
    seen = []

    class W:
        def sweep(self, mac):
            seen.append(mac)
            if mac == "aa":
                raise RuntimeError("boom")
            return 2

    svc._events = W()
    assert svc.sweep_events_once() == 2
    assert seen == ["aa", "bb"]
    assert svc.status()["last_error"] == "RuntimeError"
