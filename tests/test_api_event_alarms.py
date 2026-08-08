"""IO-Link event-alarm endpoints, wired with fakes — no network, no secrets."""
from fastapi.testclient import TestClient

from iolink.api import create_app


class FakeDriver:
    def identify_all(self):
        return []

    def set_ip(self, *a, **k):
        pass

    def blink(self, mac):
        pass


def _app(tmp_path, monkeypatch):
    monkeypatch.setattr("iolink.api.influx_client.load_config", lambda: None)
    monkeypatch.setattr("iolink.api.sigma_client.load_config", lambda: None)
    return create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                      edge_subnet="192.168.1.0/24",
                      driver_lookup=lambda n, ip=None: FakeDriver())


def test_event_alarm_null_when_unset(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.get("/api/masters/aa/ports/2/event-alarm")
    assert r.status_code == 200 and r.json() is None


def test_save_then_get_event_alarm(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.post("/api/masters/aa/ports/2/event-alarm",
                    json={"machineId": 40, "type": "maintenance", "enabled": True})
    assert r.status_code == 200
    g = client.get("/api/masters/aa/ports/2/event-alarm").json()
    assert g["machineId"] == 40 and g["type"] == "maintenance"
    assert g["enabled"] is True and g["port"] == "X02"


def test_delete_event_alarm(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    client.post("/api/masters/aa/ports/2/event-alarm",
                json={"machineId": 1, "type": "maintenance"})
    assert client.delete("/api/masters/aa/ports/2/event-alarm").status_code == 200
    assert client.get("/api/masters/aa/ports/2/event-alarm").json() is None


def test_event_catalogue_is_empty_without_an_iodd(tmp_path, monkeypatch):
    """The decoded event list needs a connected device + its IODD; absent one it
    degrades to an empty list, not an error."""
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.get("/api/masters/aa/ports/2/events")
    assert r.status_code == 200 and r.json() == []
