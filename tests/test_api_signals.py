"""Port-config SIGMA signal endpoints, wired with fakes — no network, no secrets."""
import pytest
from fastapi.testclient import TestClient

from iolink.api import create_app


class FakeDriver:
    def identify_all(self):
        return []

    def set_ip(self, *a, **k):
        pass

    def blink(self, mac):
        pass


def _app(tmp_path, monkeypatch, sigma=None):
    # Default: SIGMA unconfigured, regardless of any real secrets on disk.
    monkeypatch.setattr("iolink.api.influx_client.load_config", lambda: None)
    monkeypatch.setattr("iolink.api.sigma_client.load_config",
                        lambda: (sigma or (None, None))[0])
    if sigma is not None:
        cfg, client = sigma
        monkeypatch.setattr("iolink.api.sigma_client.SigmaClient",
                            lambda c: client)
    return create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                      edge_subnet="192.168.1.0/24",
                      driver_lookup=lambda n, ip=None: FakeDriver())


class FakeSigma:
    def __init__(self):
        self.created = []
        self._signals = []

    def machines(self):
        return [{"id": 40, "code": "PET-01", "designation": "Pétrin L1"},
                {"id": 41, "code": "ROT-01", "designation": ""}]

    def signals(self):
        return self._signals

    def create_signal(self, payload):
        self.created.append(payload)
        return {"id": 500}


# --- GET /api/sigma/machines -------------------------------------------------

def test_machines_is_empty_when_sigma_unconfigured(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.get("/api/sigma/machines")
    assert r.status_code == 200
    assert r.json() == []


def test_machines_returns_labelled_list(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    r = client.get("/api/sigma/machines")
    assert r.status_code == 200
    assert r.json() == [{"id": 40, "code": "PET-01", "label": "PET-01 — Pétrin L1"},
                        {"id": 41, "code": "ROT-01", "label": "ROT-01"}]


def test_machines_never_leaks_a_token(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    assert "token" not in client.get("/api/sigma/machines").text.lower()
