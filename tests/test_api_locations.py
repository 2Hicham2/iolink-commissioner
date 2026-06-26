from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.models import RawDevice


class FakeDriver:
    def __init__(self):
        self.devices = [RawDevice(mac="00:02:01:00:00:01", vendor_id=302,
                                  device_id=1026, ip="192.168.1.11")]
    def identify_all(self): return list(self.devices)
    def set_ip(self, mac, ip, netmask, gateway, permanent=True): pass
    def blink(self, mac): pass


def _client(tmp_path):
    return TestClient(create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                                 edge_subnet="192.168.1.0/24"))


def test_set_location_and_list(tmp_path):
    c = _client(tmp_path)
    c.post("/api/scan")
    r = c.post("/api/masters/00:02:01:00:00:01/location",
               json={"line": "LIG-01", "machine": "M40"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert c.get("/api/masters").json()[0]["line"] == "LIG-01"
    assert c.get("/api/locations").json() == {"lines": ["LIG-01"], "machines": ["M40"]}


def test_set_location_unknown_404(tmp_path):
    c = _client(tmp_path)
    r = c.post("/api/masters/ZZ/location", json={"line": "L", "machine": "M"})
    assert r.status_code == 404
