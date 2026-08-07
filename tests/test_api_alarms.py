"""Alarm-definition endpoints, wired with fakes — no network, no secrets.

The alarm def is plain registry CRUD (the watcher raises alerts separately), so
these need no SIGMA client.
"""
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


def test_alarm_is_null_when_unset(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.get("/api/masters/aa/ports/3/alarm")
    assert r.status_code == 200 and r.json() is None


def test_save_then_get_an_alarm_def(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.post("/api/masters/aa/ports/3/alarm",
                    json={"machineId": 12, "message": "Niveau haut",
                          "severity": "high", "type": "maintenance"})
    assert r.status_code == 200
    g = client.get("/api/masters/aa/ports/3/alarm").json()
    assert g["machineId"] == 12 and g["message"] == "Niveau haut"
    assert g["severity"] == "high" and g["type"] == "maintenance"
    assert g["port"] == "X03"
    assert g["openAlertId"] is None


def test_delete_an_alarm_def(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    client.post("/api/masters/aa/ports/3/alarm",
                json={"machineId": 1, "message": "m", "severity": "high",
                      "type": "maintenance"})
    d = client.delete("/api/masters/aa/ports/3/alarm")
    assert d.status_code == 200
    assert client.get("/api/masters/aa/ports/3/alarm").json() is None
