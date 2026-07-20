from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.models import RawDevice, PortInfo


class FakeDriver:
    def __init__(self):
        self.devices = [RawDevice(mac="00:02:01:00:00:01", vendor_id=302,
                                  device_id=1026, ip="192.168.1.11")]
    def identify_all(self): return list(self.devices)
    def set_ip(self, mac, ip, netmask, gateway, permanent=True):
        for d in self.devices:
            if d.mac == mac: d.ip = ip
    def blink(self, mac): pass


class FakeVendor:
    def __init__(self):
        self._names = {}
        self.modes = []
    def capabilities(self):
        return {"can_write_name": True, "can_write_unit": False, "can_write_mode": True}
    def read_ports(self, ip):
        return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link",
                         name=self._names.get(1, ""))]
    def write_port_name(self, ip, port, name): self._names[port] = name
    def write_port_unit(self, ip, port, unit): raise NotImplementedError
    def write_port_mode(self, ip, port, mode): self.modes.append((port, mode))


def _client(tmp_path):
    vendor = FakeVendor()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24", driver_lookup=lambda n, ip=None: vendor)
    return TestClient(app)


def test_get_ports(tmp_path):
    c = _client(tmp_path)
    c.post("/api/scan")
    r = c.get("/api/masters/00:02:01:00:00:01/ports")
    assert r.status_code == 200
    body = r.json()
    assert body["driver"] in ("ifm", "generic")
    assert body["capabilities"]["can_write_unit"] is False
    assert body["ports"][0]["connected_device"] == "TA2105"


def test_set_port(tmp_path):
    c = _client(tmp_path)
    c.post("/api/scan")
    c.get("/api/masters/00:02:01:00:00:01/ports")
    r = c.post("/api/masters/00:02:01:00:00:01/ports/1",
               json={"name": "Conveyor temp", "unit": "°C"})
    assert r.status_code == 200 and r.json()["unit_written"] is False


def test_set_port_mode(tmp_path):
    c = _client(tmp_path)
    c.post("/api/scan")
    c.get("/api/masters/00:02:01:00:00:01/ports")
    r = c.post("/api/masters/00:02:01:00:00:01/ports/1",
               json={"name": "Conveyor temp", "mode": "DI"})
    assert r.status_code == 200 and r.json()["mode_written"] is True


def test_get_ports_driver_error_returns_configurable_false(tmp_path):
    from iolink.vendors.base import DriverError

    class NoSelfDescribeDriver:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unrecognized")

    vendor = NoSelfDescribeDriver()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t3.db"),
                     edge_subnet="192.168.1.0/24", driver_lookup=lambda n, ip=None: vendor)
    c = TestClient(app)
    c.post("/api/scan")
    r = c.get("/api/masters/00:02:01:00:00:01/ports")
    assert r.status_code == 200
    body = r.json()
    assert body["configurable"] is False
    assert body["reason"] == "no_selfdescribing_interface"


def test_get_ports_no_ip_returns_409(tmp_path):
    vendor = FakeVendor()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t2.db"),
                     edge_subnet="192.168.1.0/24", driver_lookup=lambda n, ip=None: vendor)
    c = TestClient(app)
    from iolink.inventory import Inventory
    from iolink.models import Master
    Inventory(str(tmp_path / "t2.db")).upsert(
        Master(mac="ZZ", classification="x", driver="ifm", ip=""))
    r = c.get("/api/masters/ZZ/ports")
    assert r.status_code == 409 and r.json()["detail"] == "no_ip"
