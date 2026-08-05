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


# --- draft + publish ---------------------------------------------------------

def _draft_body():
    return {"type": "Pression", "name": "Pression pâte",
            "iotNumber": "IOT-aa-X02", "machineId": 40, "unit": "bar"}


def test_draft_saves_and_reads_back(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), FakeSigma())))
    r = client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    assert r.status_code == 200
    got = client.get("/api/masters/aa/ports/2/signal").json()
    assert got["type"] == "Pression"
    assert got["iotNumber"] == "IOT-aa-X02"
    assert got["port"] == "X02"
    assert got["signalId"] is None


def test_publish_creates_the_signal_and_locks_it(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    r = client.post("/api/masters/aa/ports/2/signal/publish")
    assert r.status_code == 200
    assert r.json()["signalId"] == 500
    assert fake.created == [{"machineId": 40, "iotNumber": "IOT-aa-X02",
                             "port": "X02", "name": "Pression pâte",
                             "unit": "bar", "type": "Pression"}]
    # re-publish is refused
    assert client.post("/api/masters/aa/ports/2/signal/publish").status_code == 409


def test_publish_adopts_an_existing_matching_signal(tmp_path, monkeypatch):
    fake = FakeSigma()
    fake._signals = [{"id": 7, "machineId": 40, "iotNumber": "IOT-aa-X02",
                      "port": "X02"}]
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    r = client.post("/api/masters/aa/ports/2/signal/publish")
    assert r.json()["signalId"] == 7
    assert fake.created == []          # adopted, nothing created


def test_publish_without_sigma_is_refused(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))   # unconfigured
    # a draft can still be saved offline
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    assert client.post("/api/masters/aa/ports/2/signal/publish").status_code == 409


def test_saving_a_draft_on_a_published_port_is_refused(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    client.post("/api/masters/aa/ports/2/signal/publish")
    assert client.post("/api/masters/aa/ports/2/signal",
                       json=_draft_body()).status_code == 409
