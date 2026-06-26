from datetime import datetime

from iolink.catalog import Catalog
from iolink.inventory import Inventory
from iolink.models import RawDevice
from iolink.services import DiscoveryService, IpService, IpWriteError


class FakeDriver:
    def __init__(self, devices):
        self._devices = devices
        self.set_calls = []
        self.blink_calls = []

    def identify_all(self):
        return list(self._devices)

    def set_ip(self, mac, ip, netmask, gateway, permanent=True):
        self.set_calls.append((mac, ip))
        for d in self._devices:
            if d.mac == mac:
                d.ip = ip

    def blink(self, mac):
        self.blink_calls.append(mac)


def test_scan_persists_only_masters(tmp_path):
    driver = FakeDriver([
        RawDevice(mac="00:02:01:00:00:01", vendor_id=302, device_id=1026, ip="192.168.1.250"),
        RawDevice(mac="ff:ff:ff:00:00:09", type_string="some-plc"),
    ])
    inv = Inventory(str(tmp_path / "t.db"))
    svc = DiscoveryService(driver, Catalog.load_default(), inv)
    result = svc.scan()
    assert result["masters"] == 1 and result["others"] == 1
    rows = inv.list_masters()
    assert len(rows) == 1 and rows[0].brand == "ifm"


def test_set_ip_validates_and_writes(tmp_path):
    driver = FakeDriver([RawDevice(mac="00:02:01:00:00:01", vendor_id=302,
                                   device_id=1026, ip="192.168.1.250")])
    inv = Inventory(str(tmp_path / "t.db"))
    DiscoveryService(driver, Catalog.load_default(), inv).scan()
    ip_svc = IpService(driver, inv, edge_subnet="192.168.1.0/24")
    ip_svc.set_ip("00:02:01:00:00:01", "192.168.1.11", "255.255.255.0", "192.168.1.1")
    assert driver.set_calls == [("00:02:01:00:00:01", "192.168.1.11")]
    assert inv.get("00:02:01:00:00:01").ip == "192.168.1.11"


def test_set_ip_rejects_used_address(tmp_path):
    driver = FakeDriver([
        RawDevice(mac="00:02:01:00:00:01", vendor_id=302, device_id=1026, ip="192.168.1.250"),
        RawDevice(mac="00:02:01:00:00:02", vendor_id=302, device_id=1026, ip="192.168.1.12"),
    ])
    inv = Inventory(str(tmp_path / "t.db"))
    DiscoveryService(driver, Catalog.load_default(), inv).scan()
    ip_svc = IpService(driver, inv, edge_subnet="192.168.1.0/24")
    try:
        ip_svc.set_ip("00:02:01:00:00:01", "192.168.1.12", "255.255.255.0", "")
        assert False, "expected IpWriteError"
    except IpWriteError as e:
        assert e.status == "used"
