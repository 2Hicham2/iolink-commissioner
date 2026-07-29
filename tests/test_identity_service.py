import pytest

from iolink.identity import IdentityError, IdentityService
from iolink.inventory import Inventory
from iolink.models import Master, PortInfo


class FakeDriver:
    """A master with two IO-Link ports and one DI port."""

    def __init__(self, leaves=None, isdu=None, caps=None):
        self.leaves = leaves
        self.isdu = isdu or {}
        self.isdu_reads = []
        self.writes = []
        self._caps = caps if caps is not None else {"can_read_isdu": True,
                                                    "can_write_isdu": True}
        if leaves is not None:
            self.read_leaf = self._read_leaf

    def capabilities(self):
        return self._caps

    def read_ports(self, ip):
        return [PortInfo(port=1, mode="IO-Link"),
                PortInfo(port=2, mode="DI"),
                PortInfo(port=3, mode="IO-Link")]

    def _read_leaf(self, ip, port, leaf):
        return self.leaves.get((port, leaf))

    def read_isdu(self, ip, port, index, subindex=0):
        self.isdu_reads.append((port, index))
        return self.isdu.get((port, index), b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self.writes.append((port, index, raw))
        self.isdu[(port, index)] = raw


def _svc(tmp_path, drv):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master",
                      driver="ifm", ip="10.0.0.1", port_count=3))
    svc = IdentityService(inv, lambda name, ip: drv,
                          now=lambda: "2026-07-29T10:00:00Z")
    return svc, inv


def _port(rows, port):
    return [r for r in rows if r["port"] == port][0]


def test_refresh_skips_ports_that_are_not_iolink(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"S1", (3, 0x15): b"S3"})
    svc, _ = _svc(tmp_path, drv)
    out = svc.refresh("aa")
    assert {r["port"] for r in out} == {1, 3}
    assert all(port in (1, 3) for port, _ in drv.isdu_reads)


def test_refresh_prefers_master_leaves_over_isdu(tmp_path):
    drv = FakeDriver(
        leaves={(1, "vendorid"): 310, (1, "deviceid"): 1234,
                (1, "productname"): "PN7070", (1, "serialnumber"): "000224"},
        isdu={(1, 0x12): b"WRONG", (1, 0x15): b"WRONG"})
    svc, _ = _svc(tmp_path, drv)
    got = _port(svc.refresh("aa"), 1)
    assert got["vendor_id"] == 310
    assert got["device_id"] == 1234
    assert got["product_name"] == "PN7070"
    assert got["serial"] == "000224"
    assert (1, 0x12) not in drv.isdu_reads     # leaf answered; no ISDU needed


def test_refresh_falls_back_to_isdu_when_leaves_are_absent(tmp_path):
    drv = FakeDriver(isdu={(1, 0x10): b"ifm", (1, 0x12): b"PN7070",
                           (1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    got = _port(svc.refresh("aa"), 1)
    assert got["vendor_name"] == "ifm"
    assert got["product_name"] == "PN7070"
    assert got["serial"] == "000224"
    assert got["vendor_id"] is None            # not ISDU-addressable; honest gap


def test_first_read_sets_the_baseline_without_flagging(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == ""
    assert got["identity_confirmed_at"] == "2026-07-29T10:00:00Z"
    assert inv.list_ports("aa")[0].serial == "000224"


def test_changed_serial_is_flagged_as_replaced(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    drv.isdu[(1, 0x15)] = b"000891"
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == "replaced"
    assert got["previous_serial"] == "000224"
    assert got["serial"] == "000891"


def test_emptied_serial_is_removed_not_replaced(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    drv.isdu[(1, 0x15)] = b""
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == "removed"


def test_unchanged_serial_is_not_flagged(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == ""


def test_a_failed_read_never_flags_a_swap(tmp_path):
    """A transport failure is not evidence that the sensor changed."""
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")

    def boom(ip, port, index, subindex=0):
        raise RuntimeError("unreachable_timeout")

    drv.read_isdu = boom
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == ""
    assert got["error"] == "read_failed"
    assert got["serial"] == "000224"                     # last known, reported
    assert inv.list_ports("aa")[0].serial == "000224"    # baseline untouched


def test_empty_port_is_reported_as_removed_not_failed(tmp_path):
    """An ifm master answers iot_503 on every leaf of a port with nothing
    plugged in. That is information (the sensor is gone), not a failure."""
    from iolink.vendors.base import DriverError

    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")

    def unplugged(ip, port, index, subindex=0):
        raise DriverError("iot_503")

    drv.read_isdu = unplugged
    got = _port(svc.refresh("aa"), 1)
    assert got["swap"] == "removed"
    assert got["error"] == ""              # not a read failure
    assert got["serial"] == ""
    assert inv.list_ports("aa")[0].serial == ""


def test_a_real_device_error_is_still_a_failure(tmp_path):
    """Only 503 means "empty". Any other device refusal stays a failure and
    must not be mistaken for an unplugged sensor."""
    from iolink.vendors.base import DriverError

    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")

    def refused(ip, port, index, subindex=0):
        raise DriverError("iot_500")

    drv.read_isdu = refused
    got = _port(svc.refresh("aa"), 1)
    assert got["error"] == "read_failed"
    assert got["swap"] == ""
    assert inv.list_ports("aa")[0].serial == "000224"     # baseline untouched


def test_confirm_updates_the_baseline_and_nothing_else(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")
    stored = inv.list_ports("aa")[0]
    stored.name, stored.unit = "Cuve 3", "bar"
    inv.upsert_port(stored)
    drv.isdu[(1, 0x15)] = b"000891"
    svc.refresh("aa")

    out = svc.confirm("aa", 1)
    after = inv.list_ports("aa")[0]
    assert out["serial"] == "000891"
    assert after.serial == "000891"
    assert after.identity_confirmed_at == "2026-07-29T10:00:00Z"
    assert after.name == "Cuve 3"          # untouched
    assert after.unit == "bar"             # untouched


def test_cached_does_not_touch_the_device(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    before = len(drv.isdu_reads)
    rows = svc.cached("aa")
    assert len(drv.isdu_reads) == before
    assert _port(rows, 1)["serial"] == "000224"


def test_refresh_refuses_a_driver_without_isdu(tmp_path):
    drv = FakeDriver(caps={"can_read_isdu": False})
    svc, _ = _svc(tmp_path, drv)
    with pytest.raises(IdentityError) as exc:
        svc.refresh("aa")
    assert exc.value.status == "isdu_unsupported"


def test_unknown_master_raises_not_found(tmp_path):
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, drv)
    with pytest.raises(IdentityError) as exc:
        svc.refresh("zz")
    assert exc.value.status == "not_found"
