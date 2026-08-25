import logging

from iolink.inventory import Inventory
from iolink.models import Master, PortInfo
from iolink.ports import PortService, PortError


class FakeVendor:
    def __init__(self, can_unit=False, can_mode=True):
        self._can_unit = can_unit
        self._can_mode = can_mode
        self.named = []
        self.units = []
        self.modes = []
        self._names = {}

    def capabilities(self):
        return {"can_write_name": True, "can_write_unit": self._can_unit,
                "can_write_mode": self._can_mode}

    def read_ports(self, ip):
        return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link",
                         name=self._names.get(1, ""))]

    def write_port_name(self, ip, port, name):
        self.named.append((port, name))
        self._names[port] = name
        return True

    def write_port_unit(self, ip, port, unit):
        self.units.append((port, unit))

    def write_port_mode(self, ip, port, mode):
        self.modes.append((port, mode))


def _svc(tmp_path, vendor):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="confirmed_master",
                      driver="ifm", ip="192.168.1.11", port_count=1))
    return inv, PortService(inv, lambda name, ip=None: vendor)


def test_read_ports_requires_ip(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="BB:02", classification="x", driver="ifm", ip=""))
    svc = PortService(inv, lambda name, ip=None: FakeVendor())
    try:
        svc.read_ports("BB:02")
        assert False
    except PortError as e:
        assert e.status == "no_ip"


def test_read_ports_returns_caps_and_ports(tmp_path):
    inv, svc = _svc(tmp_path, FakeVendor())
    res = svc.read_ports("AA:01")
    assert res["driver"] == "ifm"
    assert res["capabilities"]["can_write_name"] is True
    assert res["ports"][0]["connected_device"] == "TA2105"


def test_set_port_name_stores_unit_as_label_when_unsupported(tmp_path):
    v = FakeVendor(can_unit=False)
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "°C")
    assert res["name_written"] is True
    assert v.named == [(1, "Conveyor temp")]
    assert v.units == []
    port = inv.list_ports("AA:01")[0]
    assert port.name == "Conveyor temp" and port.unit == "°C"
    assert port.name_written is True and port.unit_written is False


def test_set_port_writes_unit_when_supported(tmp_path):
    v = FakeVendor(can_unit=True)
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    svc.set_port("AA:01", 1, "Conveyor temp", "°C")
    assert v.units == [(1, "°C")]
    assert inv.list_ports("AA:01")[0].unit_written is True


def test_set_port_writes_mode(tmp_path):
    v = FakeVendor()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "", mode="DI")
    assert v.modes == [(1, "DI")]
    assert res["mode_written"] is True
    assert inv.list_ports("AA:01")[0].mode == "DI"


def test_set_port_mode_stored_when_driver_cannot_write(tmp_path):
    v = FakeVendor(can_mode=False)
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "", mode="DO")
    assert v.modes == []
    assert res["mode_written"] is False
    assert inv.list_ports("AA:01")[0].mode == "DO"


def test_set_port_name_not_written_when_driver_soft_fails(tmp_path):
    class SoftFail(FakeVendor):
        def write_port_name(self, ip, port, name):
            self.named.append((port, name))
            return False                      # e.g. empty port / 503
    v = SoftFail()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "")   # no raise
    assert res["name_written"] is False
    assert inv.list_ports("AA:01")[0].name_written is False
    assert inv.list_ports("AA:01")[0].name == "Conveyor temp"   # app-side name kept

def test_set_port_verify_failed_when_port_missing(tmp_path):
    class Gone(FakeVendor):
        def read_ports(self, ip):
            return []                         # requested port not present
    v = Gone()
    inv, svc = _svc(tmp_path, v)
    try:
        svc.set_port("AA:01", 1, "Conveyor temp", "")
        assert False, "expected PortError"
    except PortError as e:
        assert e.status == "verify_failed"


def test_set_port_remote_io_writes_channel(tmp_path):
    from iolink.inventory import Inventory
    from iolink.ports import PortService
    from iolink.models import Master, PortInfo
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="likely_master",
                      driver="ifm_io", kind="remote_io", ip="1.2.3.4", port_count=8))
    calls = {}
    class FakeIo:
        def capabilities(self):
            return {"kind": "remote_io", "can_write_name": True,
                    "can_write_invert": True, "can_write_debounce": True,
                    "can_write_hold": True}
        def read_ports(self, ip):
            return [PortInfo(port=3, pin="pin4", phys_port=2, value="Low", invert=True,
                             debounce_ms=10)]
        def write_channel(self, ip, ch, settings):
            calls["ch"] = ch; calls["settings"] = settings
        def write_port_name(self, ip, port, name):
            calls["name"] = name
    svc = PortService(inv, lambda name, ip=None: FakeIo())
    svc.set_port("aa", 3, name="Guard", unit="", mode="",
                 settings={"invert": True, "debounce_ms": 10})
    assert calls["ch"] == 3 and calls["settings"]["debounce_ms"] == 10
    assert calls["name"] == "Guard"


def test_read_ports_not_configurable_when_driver_unrecognized(tmp_path):
    from iolink.vendors.base import DriverError
    class NoSelfDescribe:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unrecognized")
    inv, svc = _svc(tmp_path, NoSelfDescribe())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is False
    assert res["reason"] == "no_selfdescribing_interface"
    assert res["ports"] == []

def test_read_ports_not_configurable_when_unreachable(tmp_path):
    from iolink.vendors.base import DriverError
    class Down:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unreachable_connecterror")
    inv, svc = _svc(tmp_path, Down())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is False
    assert res["reason"] == "unreachable"

def test_read_ports_configurable_true_for_normal_master(tmp_path):
    inv, svc = _svc(tmp_path, FakeVendor())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is True


def test_set_port_verify_failed_when_readback_name_mismatches(tmp_path):
    class Mismatch(FakeVendor):
        def capabilities(self):
            caps = super().capabilities()
            caps["name_readback"] = True
            return caps

        def read_ports(self, ip):
            return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link",
                             name="Some Other Name")]
    v = Mismatch()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    try:
        svc.set_port("AA:01", 1, "Conveyor temp", "")
        assert False, "expected PortError"
    except PortError as e:
        assert e.status == "verify_failed"


def test_set_port_no_verify_failure_when_readback_name_matches(tmp_path):
    class Matching(FakeVendor):
        def capabilities(self):
            caps = super().capabilities()
            caps["name_readback"] = True
            return caps

        def read_ports(self, ip):
            return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link",
                             name=self._names.get(1, ""))]
    v = Matching()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "")
    assert res["name_written"] is True
    assert inv.list_ports("AA:01")[0].name_written is True


def test_set_port_no_verify_when_name_readback_unsupported(tmp_path):
    class NoReadback(FakeVendor):
        def capabilities(self):
            caps = super().capabilities()
            caps["name_readback"] = False
            return caps

        def read_ports(self, ip):
            return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link", name="")]
    v = NoReadback()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "")
    assert res["name_written"] is True
    assert inv.list_ports("AA:01")[0].name_written is True


def test_set_port_no_verify_when_write_soft_failed_even_with_readback(tmp_path):
    class SoftFailReadback(FakeVendor):
        def capabilities(self):
            caps = super().capabilities()
            caps["name_readback"] = True
            return caps

        def write_port_name(self, ip, port, name):
            self.named.append((port, name))
            return False

        def read_ports(self, ip):
            return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link",
                             name="Some Other Name")]
    v = SoftFailReadback()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "")   # no raise
    assert res["name_written"] is False
    assert inv.list_ports("AA:01")[0].name_written is False
    assert inv.list_ports("AA:01")[0].name == "Conveyor temp"


def test_read_ports_logs_driver_error_status(tmp_path, caplog):
    from iolink.vendors.base import DriverError
    class Down:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unreachable_connecterror")
    inv, svc = _svc(tmp_path, Down())
    with caplog.at_level(logging.WARNING):
        res = svc.read_ports("AA:01")
    assert res["configurable"] is False
    assert "unreachable_connecterror" in caplog.text


def test_read_ports_remote_io_returns_live_fields(tmp_path):
    from iolink.inventory import Inventory
    from iolink.ports import PortService
    from iolink.models import Master, PortInfo
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="bb", classification="likely_master",
                      driver="ifm_io", kind="remote_io", ip="1.2.3.4", port_count=8))
    class FakeIo:
        def capabilities(self):
            return {"kind": "remote_io", "can_write_name": True}
        def read_ports(self, ip):
            return [PortInfo(port=1, pin="pin4", phys_port=1, value="High", invert=False,
                             debounce_ms=5, hold_time_ms=0, hold_level="low")]
    svc = PortService(inv, lambda name, ip=None: FakeIo())
    res = svc.read_ports("bb")
    p0 = res["ports"][0]
    assert p0["value"] == "High" and p0["invert"] is False and p0["pin"] == "pin4"
    assert p0["debounce_ms"] == 5
