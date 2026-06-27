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

    def write_port_unit(self, ip, port, unit):
        self.units.append((port, unit))

    def write_port_mode(self, ip, port, mode):
        self.modes.append((port, mode))


def _svc(tmp_path, vendor):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="confirmed_master",
                      driver="ifm", ip="192.168.1.11", port_count=1))
    return inv, PortService(inv, lambda name: vendor)


def test_read_ports_requires_ip(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="BB:02", classification="x", driver="ifm", ip=""))
    svc = PortService(inv, lambda name: FakeVendor())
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
    svc.set_port("AA:01", 1, "Conveyor temp", "°C")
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


def test_set_port_verify_failed(tmp_path):
    class BadVendor(FakeVendor):
        def write_port_name(self, ip, port, name):
            self.named.append((port, name))  # does NOT update _names -> read-back mismatch
    v = BadVendor()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    try:
        svc.set_port("AA:01", 1, "Conveyor temp", "")
        assert False, "expected PortError"
    except PortError as e:
        assert e.status == "verify_failed"
