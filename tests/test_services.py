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


def test_set_ip_remote_io_uses_driver_ip(tmp_path):
    from iolink.inventory import Inventory
    from iolink.services import IpService
    from iolink.models import Master
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="likely_master",
                      driver="ifm_io", kind="remote_io", ip="192.168.1.250"))
    calls = {}
    class FakeIo:
        def set_ip(self, ip, new_ip, netmask, gateway, permanent=True):
            calls["args"] = (ip, new_ip, netmask)
        def identify(self, ip):
            return {"mac": "aa", "product_code": "AL4042", "vendor": "ifm",
                    "type_string": "AL4042", "port_count": 8}
    svc = IpService(driver=None, inventory=inv, edge_subnet="192.168.1.0/24",
                    io_driver_lookup=lambda name: FakeIo())
    svc.set_ip("aa", "192.168.1.61", "255.255.255.0", "", True)
    assert calls["args"] == ("192.168.1.250", "192.168.1.61", "255.255.255.0")
    assert inv.get("aa").ip == "192.168.1.61"


def test_set_ip_iot_master_uses_driver_not_dcp(tmp_path):
    # A multiprotocol master's IoT interface (kind=iolink_master, role=iot)
    # must set its IP over IoT-Core via the vendor driver — NOT via DCP, which
    # times out on the IoT port. Regression for the DcpTimeoutError bug.
    from iolink.models import Master
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="00:02:01:10:c1:aa", classification="likely_master",
                      driver="auto", kind="iolink_master", interface_role="iot",
                      ip="169.254.9.9"))
    calls = {}

    class FakeIo:
        def set_ip(self, ip, new_ip, netmask, gateway, permanent=True):
            calls["args"] = (ip, new_ip, netmask)
        def identify(self, ip):
            return {"mac": "00:02:01:10:c1:aa", "product_code": "AL1590"}

    class ExplodingDcp:  # must NOT be called for an IoT master
        def set_ip(self, *a, **k):
            raise AssertionError("DCP used for an IoT-interface master")
        def identify_all(self):
            return []

    svc = IpService(driver=ExplodingDcp(), inventory=inv, edge_subnet="192.168.1.0/24",
                    io_driver_lookup=lambda name: FakeIo())
    svc.set_ip("00:02:01:10:c1:aa", "192.168.1.10", "255.255.255.0", "", True)
    assert calls["args"] == ("169.254.9.9", "192.168.1.10", "255.255.255.0")
    assert inv.get("00:02:01:10:c1:aa").ip == "192.168.1.10"


def test_blink_remote_io_uses_driver(tmp_path):
    from iolink.inventory import Inventory
    from iolink.services import IpService
    from iolink.models import Master
    inv = Inventory(str(tmp_path / "tb.db"))
    inv.upsert(Master(mac="aa", classification="likely_master",
                      driver="ifm_io", kind="remote_io", ip="192.168.1.250"))
    calls = {}
    class FakeIo:
        def blink(self, ip):
            calls["ip"] = ip
    svc = IpService(driver=None, inventory=inv, edge_subnet="192.168.1.0/24",
                    io_driver_lookup=lambda name: FakeIo(),
                    blink_seconds=0, blink_runner=lambda fn: fn())
    svc.blink("aa")
    assert calls["ip"] == "192.168.1.250"
