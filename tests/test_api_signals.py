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


# --- channel (remote-IO) signals key as CHxx, matching the collector ---------

def _add_master(tmp_path, mac, kind):
    from iolink.inventory import Inventory
    from iolink.models import Master
    Inventory(str(tmp_path / "t.db")).upsert(
        Master(mac=mac, classification="confirmed_master", driver="auto",
               ip="10.0.0.9", port_count=8, kind=kind))


def test_a_remote_io_channel_signal_keys_as_CHxx(tmp_path, monkeypatch):
    """A module channel must key the SAME way the collector reads it (CH03), not
    the master form (X03) — otherwise a published channel signal never matches a
    collected point and nothing forwards."""
    app = _app(tmp_path, monkeypatch)
    _add_master(tmp_path, "mod", "remote_io")
    client = TestClient(app)
    r = client.post("/api/masters/mod/ports/3/signal", json=_draft_body())
    assert r.status_code == 200
    from iolink.gateway.registry import SigmaRegistry
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    assert reg.get("mod", "CH03") is not None      # keyed like the collector
    assert reg.get("mod", "X03") is None           # not the master form
    # and it reads back through the same endpoint
    assert client.get("/api/masters/mod/ports/3/signal").json()["machineId"] == 40


def test_a_master_port_signal_still_keys_as_Xxx(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _add_master(tmp_path, "mst", "iolink_master")
    client = TestClient(app)
    client.post("/api/masters/mst/ports/2/signal", json=_draft_body())
    from iolink.gateway.registry import SigmaRegistry
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    assert reg.get("mst", "X02") is not None
    assert reg.get("mst", "CH02") is None
