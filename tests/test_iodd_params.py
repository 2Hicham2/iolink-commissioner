import pytest

from iolink.inventory import Inventory
from iolink.iodd import codec
from iolink.iodd.params import ParamError, ParamService
from iolink.iodd.types import Datatype, DeviceDescription, Menu, Param
from iolink.models import Master, Port
from iolink.vendors.base import DriverError


def _params():
    """Two parameters packed into index 61, plus a read-only one at 62."""
    lo = Param(index=61, subindex=1, name="SP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=8, bit_offset=0),
               unit="1137", minimum=0, maximum=100)
    hi = Param(index=61, subindex=2, name="rP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=8, bit_offset=8),
               unit="1137")
    ro = Param(index=62, subindex=0, name="Serial", description="", access="ro",
               datatype=Datatype(kind="StringT", bit_length=64))
    return lo, hi, ro


def _desc():
    lo, hi, ro = _params()
    return DeviceDescription(
        vendor_id=310, device_id=399, product_name="PN7070",
        menus={"maintenance": [Menu(name="Paramètres", params=[lo, hi, ro])],
               "specialist": [Menu(name="Tout", params=[lo, hi, ro])]})


class FakeProvider:
    name = "local"

    def __init__(self, desc):
        self._desc = desc
        self.asked = []

    def describe(self, vendor_id, device_id):
        self.asked.append((vendor_id, device_id))
        return self._desc

    def decode(self, param, raw):
        return codec.decode(param, raw)

    def encode(self, param, value):
        return codec.encode(param, value)

    def patch(self, param, whole, value):
        return codec.patch(param, whole, value)


class FakeDriver:
    def __init__(self):
        self.isdu = {61: b"\x12\x34", 62: b"ABC"}
        self.reads = []
        self.writes = []
        self.caps = {"can_read_isdu": True, "can_write_isdu": True}

    def capabilities(self):
        return self.caps

    def read_isdu(self, ip, port, index, subindex=0):
        self.reads.append(index)
        return self.isdu.get(index, b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self.writes.append((index, raw))
        self.isdu[index] = raw


def _svc(tmp_path, provider=None, drv=None, vendor_id=310, device_id=399):
    provider = provider or FakeProvider(_desc())
    drv = drv or FakeDriver()
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master", driver="ifm",
                      ip="10.0.0.1", port_count=8))
    inv.upsert_port(Port(master_mac="aa", port=1, mode="IO-Link",
                         vendor_id=vendor_id, device_id=device_id))
    return ParamService(inv, lambda n, ip=None: drv, [provider]), inv, drv, provider


def _flat(out):
    rows = []

    def walk(menu):
        rows.extend(menu["params"])
        for sub in menu["submenus"]:
            walk(sub)

    for menu in out["menus"]:
        walk(menu)
    return {r["name"]: r for r in rows}


# --- read --------------------------------------------------------------------

def test_read_returns_decoded_values(tmp_path):
    svc, *_ = _svc(tmp_path)
    rows = _flat(svc.read("aa", 1, "maintenance"))
    assert rows["SP1"]["value"] == 0x34
    assert rows["rP1"]["value"] == 0x12


def test_read_serialises_the_agreed_param_shape(tmp_path):
    svc, *_ = _svc(tmp_path)
    out = svc.read("aa", 1, "maintenance")
    row = _flat(out)["SP1"]
    assert row["key"] == "61:1"
    assert set(row) >= {"key", "name", "access", "value", "unit",
                        "minimum", "maximum", "values", "kind"}
    assert out["provider"] == "local"
    assert out["roles"] == ["maintenance", "specialist"]
    assert out["product_name"] == "PN7070"


def test_read_uses_one_isdu_read_per_index_not_per_parameter(tmp_path):
    """SP1 and rP1 share index 61. Two reads could return two different
    payloads, so the fields would not agree with each other."""
    svc, _, drv, _ = _svc(tmp_path)
    svc.read("aa", 1, "maintenance")
    assert drv.reads.count(61) == 1


def test_an_unreadable_index_does_not_lose_the_whole_form(tmp_path):
    drv = FakeDriver()

    def flaky(ip, port, index, subindex=0):
        if index == 62:
            raise DriverError("iot_503")
        return drv.isdu.get(index, b"")

    svc, _, _, _ = _svc(tmp_path, drv=drv)
    drv.read_isdu = flaky
    rows = _flat(svc.read("aa", 1, "maintenance"))
    assert rows["SP1"]["value"] == 0x34
    assert rows["Serial"]["value"] is None
    assert rows["Serial"]["error"] == "iot_503"


def test_only_the_matching_conditional_menu_is_shown(tmp_path):
    """A device ships one menu variant per unit, gated on its unit setting.
    Showing all of them renders every parameter several times and leaves the
    user unable to tell which one their sensor is actually in."""
    unit = Param(index=551, subindex=0, name="Uni", description="", access="rw",
                 datatype=Datatype(kind="UIntegerT", bit_length=8))
    sp = Param(index=583, subindex=0, name="SP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=16))
    desc = DeviceDescription(vendor_id=310, device_id=399, menus={"maintenance": [
        Menu(name="Param", params=[unit], submenus=[
            Menu(name="bar", params=[sp], condition=(551, 0)),
            Menu(name="psi", params=[sp], condition=(551, 1)),
            Menu(name="MPa", params=[sp], condition=(551, 2)),
        ])]})
    drv = FakeDriver()
    drv.isdu = {551: b"\x01", 583: b"\x00\x10"}
    svc, *_ = _svc(tmp_path, provider=FakeProvider(desc), drv=drv)
    out = svc.read("aa", 1, "maintenance")
    names = [m["name"] for m in out["menus"][0]["submenus"]]
    assert names == ["psi"]


def test_an_unreadable_condition_keeps_the_menu(tmp_path):
    """Hiding a parameter because a read failed would be a silent omission."""
    sp = Param(index=583, subindex=0, name="SP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=16))
    desc = DeviceDescription(vendor_id=310, device_id=399, menus={"maintenance": [
        Menu(name="Param", submenus=[Menu(name="bar", params=[sp],
                                          condition=(551, 0))])]})
    drv = FakeDriver()

    def flaky(ip, port, index, subindex=0):
        if index == 551:
            raise DriverError("iot_503")
        return b"\x00\x10"

    svc, *_ = _svc(tmp_path, provider=FakeProvider(desc), drv=drv)
    drv.read_isdu = flaky
    out = svc.read("aa", 1, "maintenance")
    assert [m["name"] for m in out["menus"][0]["submenus"]] == ["bar"]


def test_an_unknown_role_falls_back_rather_than_failing(tmp_path):
    svc, *_ = _svc(tmp_path)
    assert svc.read("aa", 1, "nonsense")["role"] == "maintenance"


# --- resolution --------------------------------------------------------------

def test_read_without_an_iodd_is_a_clean_miss(tmp_path):
    svc, *_ = _svc(tmp_path, provider=FakeProvider(None))
    with pytest.raises(ParamError) as exc:
        svc.read("aa", 1)
    assert exc.value.status == "no_iodd"


def test_read_without_identity_cannot_resolve(tmp_path):
    """Identity is the lookup key; saying so beats reporting 'no IODD'."""
    svc, *_ = _svc(tmp_path, vendor_id=None, device_id=None)
    with pytest.raises(ParamError) as exc:
        svc.read("aa", 1)
    assert exc.value.status == "no_identity"


def test_a_driver_without_isdu_is_reported_as_such(tmp_path):
    drv = FakeDriver()
    drv.caps = {"can_read_isdu": False}
    svc, *_ = _svc(tmp_path, drv=drv)
    with pytest.raises(ParamError) as exc:
        svc.read("aa", 1)
    assert exc.value.status == "isdu_unsupported"


def test_unknown_master_and_port(tmp_path):
    svc, *_ = _svc(tmp_path)
    with pytest.raises(ParamError):
        svc.read("zz", 1)
    with pytest.raises(ParamError):
        svc.read("aa", 7)


# --- write -------------------------------------------------------------------

def test_write_patches_only_the_target_bits(tmp_path):
    svc, _, drv, _ = _svc(tmp_path)
    svc.write("aa", 1, {"61:2": 0xAB})
    assert drv.isdu[61] == b"\xab\x34"        # neighbour SP1 untouched


def test_write_rereads_immediately_before_patching(tmp_path):
    """The payload loaded when the form opened may be stale; patching onto it
    would carry stale neighbours back to the device."""
    svc, _, drv, _ = _svc(tmp_path)
    drv.reads.clear()
    svc.write("aa", 1, {"61:2": 0xAB})
    assert drv.reads[0] == 61                 # read before write
    assert drv.writes


def test_two_changes_in_one_index_become_a_single_write(tmp_path):
    svc, _, drv, _ = _svc(tmp_path)
    svc.write("aa", 1, {"61:1": 0x0F, "61:2": 0xF0})
    assert len(drv.writes) == 1
    assert drv.isdu[61] == b"\xf0\x0f"


def test_write_reports_per_parameter_verdicts(tmp_path):
    svc, *_ = _svc(tmp_path)
    res = svc.write("aa", 1, {"61:1": 5})
    assert res[0]["verdict"] == "written"
    assert res[0]["key"] == "61:1"


def test_a_device_that_stores_something_else_reports_differs(tmp_path):
    drv = FakeDriver()
    svc, *_ = _svc(tmp_path, drv=drv)

    def stubborn(ip, port, index, subindex, raw):
        drv.isdu[index] = b"\x00\x01"          # device coerced the value
    drv.write_isdu = stubborn

    res = svc.write("aa", 1, {"61:1": 5})
    assert res[0]["verdict"] == "differs"


def test_a_refused_write_is_reported_verbatim(tmp_path):
    drv = FakeDriver()
    svc, *_ = _svc(tmp_path, drv=drv)

    def refuse(ip, port, index, subindex, raw):
        raise DriverError("iot_8023")
    drv.write_isdu = refuse

    res = svc.write("aa", 1, {"61:1": 5})
    assert res[0]["verdict"] == "refused"
    assert res[0]["detail"] == "iot_8023"


def test_validation_blocks_the_write_entirely(tmp_path):
    """One invalid field means no hardware is touched at all."""
    svc, _, drv, _ = _svc(tmp_path)
    with pytest.raises(ParamError) as exc:
        svc.write("aa", 1, {"61:1": 999, "61:2": 3})
    assert exc.value.status == "param_out_of_range"
    assert drv.writes == []


def test_read_only_parameters_cannot_be_written(tmp_path):
    svc, _, drv, _ = _svc(tmp_path)
    with pytest.raises(ParamError) as exc:
        svc.write("aa", 1, {"62:0": "X"})
    assert exc.value.status == "param_read_only"
    assert drv.writes == []


def test_an_unknown_key_is_rejected_before_any_write(tmp_path):
    svc, _, drv, _ = _svc(tmp_path)
    with pytest.raises(ParamError) as exc:
        svc.write("aa", 1, {"999:0": 1})
    assert exc.value.status == "unknown_param"
    assert drv.writes == []


def test_one_failing_index_does_not_stop_the_others(tmp_path):
    drv = FakeDriver()
    lo, hi, ro = _params()
    other = Param(index=70, subindex=0, name="Filter", description="",
                  access="rw", datatype=Datatype(kind="UIntegerT", bit_length=8))
    desc = DeviceDescription(vendor_id=310, device_id=399,
                             menus={"maintenance": [Menu(name="P",
                                                         params=[lo, hi, other])]})
    svc, *_ = _svc(tmp_path, provider=FakeProvider(desc), drv=drv)

    def picky(ip, port, index, subindex, raw):
        if index == 61:
            raise DriverError("iot_8023")
        drv.isdu[index] = raw
    drv.write_isdu = picky

    res = {r["key"]: r for r in svc.write("aa", 1, {"61:1": 5, "70:0": 9})}
    assert res["61:1"]["verdict"] == "refused"
    assert res["70:0"]["verdict"] == "written"


def test_scaled_values_round_trip_without_reporting_a_false_difference(tmp_path):
    """A gradient makes the device store a rounded raw value; comparing the
    typed input directly would report `differs` on a correct write."""
    scaled = Param(index=80, subindex=0, name="SP", description="", access="rw",
                   datatype=Datatype(kind="UIntegerT", bit_length=16,
                                     gradient=0.01),
                   unit="1137", minimum=0.0, maximum=100.0)
    desc = DeviceDescription(vendor_id=310, device_id=399,
                             menus={"maintenance": [Menu(name="P", params=[scaled])]})
    svc, *_ = _svc(tmp_path, provider=FakeProvider(desc))
    res = svc.write("aa", 1, {"80:0": 30.0})
    assert res[0]["verdict"] == "written"
    assert res[0]["value"] == pytest.approx(30.0)
