import pytest
from iolink.services import AddByIpService, AddByIpError
from iolink.catalog import Catalog
from iolink.inventory import Inventory


class FakeIfmIo:
    def identify(self, ip):
        return {"mac": "00:02:01:70:15:5B", "product_code": "AL4042",
                "vendor": "ifm electronic", "type_string": "AL4042", "port_count": 8}


class FakeUnreachable:
    def identify(self, ip):
        raise Exception("timeout")


def test_add_by_ip_stores_remote_io_master(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    svc = AddByIpService(Catalog.load_default(), inv, drivers=[FakeIfmIo()])
    m = svc.add("192.168.1.250")
    assert m.kind == "remote_io" and m.driver == "auto"
    assert m.ip == "192.168.1.250" and m.mac == "00:02:01:70:15:5B"
    assert m.port_count == 8
    assert inv.get("00:02:01:70:15:5B") is not None


def test_add_by_ip_unreachable_raises(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    svc = AddByIpService(Catalog.load_default(), inv, drivers=[FakeUnreachable()])
    with pytest.raises(AddByIpError):
        svc.add("10.0.0.9")


def test_add_by_ip_sets_single_interface_role(tmp_path):
    class FakeDrv:
        def identify(self, ip):
            return {"mac": "00:02:01:70:15:5b", "type_string": "AL4042"}
    inv = Inventory(str(tmp_path / "t.db"))
    svc = AddByIpService(Catalog.load_default(), inv, drivers=[FakeDrv()])
    m = svc.add("192.168.1.250")
    assert m.interface_role == "single"
