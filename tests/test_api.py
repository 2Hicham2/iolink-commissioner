from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.models import RawDevice


class FakeDriver:
    def __init__(self):
        self.devices = [RawDevice(mac="00:02:01:00:00:01", vendor_id=302,
                                  device_id=1026, ip="192.168.1.250")]
        self.blinked = []

    def identify_all(self):
        return list(self.devices)

    def set_ip(self, mac, ip, netmask, gateway, permanent=True):
        for d in self.devices:
            if d.mac == mac:
                d.ip = ip

    def blink(self, mac):
        self.blinked.append(mac)


def _client(tmp_path):
    driver = FakeDriver()
    app = create_app(driver=driver, db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     blink_seconds=0, blink_runner=lambda fn: fn())
    return TestClient(app), driver


def test_scan_then_list(tmp_path):
    client, _ = _client(tmp_path)
    assert client.post("/api/scan").json()["masters"] == 1
    masters = client.get("/api/masters").json()
    assert len(masters) == 1 and masters[0]["brand"] == "ifm"


def test_set_ip_endpoint(tmp_path):
    client, _ = _client(tmp_path)
    client.post("/api/scan")
    r = client.post("/api/masters/00:02:01:00:00:01/ip",
                    json={"ip": "192.168.1.11", "netmask": "255.255.255.0", "gateway": ""})
    assert r.status_code == 200
    assert client.get("/api/masters").json()[0]["ip"] == "192.168.1.11"


def test_set_ip_used_returns_409(tmp_path):
    client, driver = _client(tmp_path)
    driver.devices.append(RawDevice(mac="00:02:01:00:00:02", vendor_id=302,
                                    device_id=1026, ip="192.168.1.12"))
    client.post("/api/scan")
    r = client.post("/api/masters/00:02:01:00:00:01/ip",
                    json={"ip": "192.168.1.12", "netmask": "255.255.255.0", "gateway": ""})
    assert r.status_code == 409 and r.json()["detail"] == "used"


def test_blink_endpoint(tmp_path):
    client, driver = _client(tmp_path)
    client.post("/api/scan")
    assert client.post("/api/masters/00:02:01:00:00:01/blink").status_code == 200
    assert driver.blinked == ["00:02:01:00:00:01"]


def test_config_endpoint(tmp_path):
    client, _ = _client(tmp_path)
    assert client.get("/api/config").json() == {"edge_subnet": "192.168.1.0/24"}


class _FakeUnreachableIfmIo:
    def identify(self, ip):
        raise Exception("timeout")


def test_add_by_ip_endpoint_422_on_unreachable(tmp_path, monkeypatch):
    monkeypatch.setattr("iolink.api.IfmIoDriver", _FakeUnreachableIfmIo)
    client, _ = _client(tmp_path)
    r = client.post("/api/masters/add", json={"ip": "10.255.255.1"})
    assert r.status_code == 422


def test_refresh_marks_unreachable_device_offline(tmp_path):
    driver = FakeDriver()
    app = create_app(driver=driver, db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     liveness_probe=lambda ip: False)
    client = TestClient(app)
    client.post("/api/scan")
    assert client.get("/api/masters").json()[0]["online"] is True
    refreshed = client.post("/api/masters/refresh").json()
    assert refreshed[0]["online"] is False
    assert client.get("/api/masters").json()[0]["online"] is False


def test_set_ip_driver_error_returns_502(tmp_path):
    # A device that refuses/times out on the IP write must give a clean 502
    # with the driver status, not a raw 500.
    from iolink.vendors.base import DriverError

    client, driver = _client(tmp_path)
    client.post("/api/scan")

    def boom(mac, ip, netmask, gateway, permanent=True):
        raise DriverError("iot_400")
    driver.set_ip = boom
    r = client.post("/api/masters/00:02:01:00:00:01/ip",
                    json={"ip": "192.168.1.11", "netmask": "255.255.255.0", "gateway": ""})
    assert r.status_code == 502 and r.json()["detail"] == "iot_400"
