"""Setup endpoints: verify-then-persist, no password leaks, runtime activation."""
import json

from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.gateway.sigma_client import SigmaConfig, SigmaError


class FakeDriver:
    def identify_all(self):
        return []

    def set_ip(self, *a, **k):
        pass

    def blink(self, mac):
        pass


def _app(tmp_path, monkeypatch, cfg=None):
    monkeypatch.setattr("iolink.api.influx_client.load_config", lambda: None)
    monkeypatch.setattr("iolink.api.sigma_client.load_config", lambda: cfg)
    monkeypatch.chdir(tmp_path)          # secrets/ is written under tmp
    return create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                      edge_subnet="192.168.1.0/24",
                      driver_lookup=lambda n, ip=None: FakeDriver())


CFG = SigmaConfig(base_url="https://sigma.example", username="edge-1",
                  password="hunter2", site="Usine A")


def test_status_reports_unconfigured_on_a_fresh_box(tmp_path, monkeypatch):
    c = TestClient(_app(tmp_path, monkeypatch))
    body = c.get("/api/setup/status").json()
    assert body["configured"] is False
    assert body["site"] == "" and body["baseUrl"] == ""


def test_status_reports_configured_and_never_the_password(tmp_path, monkeypatch):
    c = TestClient(_app(tmp_path, monkeypatch, cfg=CFG))
    res = c.get("/api/setup/status")
    assert res.json() == {"configured": True,
                          "baseUrl": "https://sigma.example",
                          "site": "Usine A", "username": "edge-1"}
    assert "hunter2" not in res.text


def test_manual_setup_verifies_then_persists(tmp_path, monkeypatch):
    logged_in = []

    class OkClient:
        def __init__(self, cfg):
            self.cfg = cfg

        def login(self):
            logged_in.append(self.cfg.username)
            return "jwt"

    monkeypatch.setattr("iolink.api.sigma_client.SigmaClient", OkClient)
    c = TestClient(_app(tmp_path, monkeypatch))
    res = c.post("/api/setup/manual", json={
        "baseUrl": "https://sigma.example/", "username": "edge-1",
        "password": "hunter2", "site": "Usine A"})
    assert res.status_code == 200
    assert res.json()["configured"] is True
    assert logged_in == ["edge-1"]                      # verified before saving
    saved = json.loads((tmp_path / "secrets" / "sigma.json")
                       .read_text(encoding="utf-8"))
    assert saved["username"] == "edge-1"
    assert saved["base_url"] == "https://sigma.example"  # slash stripped


def test_manual_setup_does_not_persist_when_login_fails(tmp_path, monkeypatch):
    class BadClient:
        def __init__(self, cfg):
            pass

        def login(self):
            raise SigmaError("auth_failed", "bad password")

    monkeypatch.setattr("iolink.api.sigma_client.SigmaClient", BadClient)
    c = TestClient(_app(tmp_path, monkeypatch))
    res = c.post("/api/setup/manual", json={
        "baseUrl": "https://sigma.example", "username": "edge-1",
        "password": "wrong"})
    assert res.status_code == 502
    assert res.json()["detail"] == "auth_failed"
    assert not (tmp_path / "secrets" / "sigma.json").exists()
    assert c.get("/api/setup/status").json()["configured"] is False


def test_pair_persists_the_credentials_sigma_returns(tmp_path, monkeypatch):
    monkeypatch.setattr("iolink.api.sigma_client.redeem_code",
                        lambda url, code, name="": CFG)
    monkeypatch.setattr("iolink.api.sigma_client.SigmaClient",
                        lambda cfg: object())
    c = TestClient(_app(tmp_path, monkeypatch))
    res = c.post("/api/setup/pair", json={"baseUrl": "https://sigma.example",
                                          "code": "K7M2-9QXP"})
    assert res.status_code == 200
    assert res.json()["site"] == "Usine A"
    assert "hunter2" not in res.text
    assert (tmp_path / "secrets" / "sigma.json").exists()


def test_pair_surfaces_the_reason_and_persists_nothing(tmp_path, monkeypatch):
    def boom(url, code, name=""):
        raise SigmaError("code_expired")

    monkeypatch.setattr("iolink.api.sigma_client.redeem_code", boom)
    c = TestClient(_app(tmp_path, monkeypatch))
    res = c.post("/api/setup/pair", json={"baseUrl": "https://sigma.example",
                                          "code": "OLD"})
    assert res.status_code == 502
    assert res.json()["detail"] == "code_expired"
    assert not (tmp_path / "secrets" / "sigma.json").exists()


def test_setup_activates_sigma_for_the_rest_of_the_app(tmp_path, monkeypatch):
    # The point of the mutable holder: /api/sigma/machines uses _sigma_client(),
    # which on a box that booted unpaired must see the new config immediately.
    class Client:
        def __init__(self, cfg):
            pass

        def login(self):
            return "jwt"

        def machines(self):
            return [{"id": 7, "code": "ROT-01", "designation": "Rotatif"}]

    monkeypatch.setattr("iolink.api.sigma_client.SigmaClient", Client)
    c = TestClient(_app(tmp_path, monkeypatch))
    assert c.get("/api/sigma/machines").json() == []      # unpaired: nothing
    c.post("/api/setup/manual", json={"baseUrl": "https://sigma.example",
                                      "username": "edge-1",
                                      "password": "hunter2"})
    assert c.get("/api/sigma/machines").json()[0]["code"] == "ROT-01"
