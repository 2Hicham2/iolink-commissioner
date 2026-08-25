from iolink.inventory import Inventory
from iolink.models import Port


def test_identity_round_trips_through_sqlite(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="aa", port=1, vendor_id=310, device_id=1234,
                         vendor_name="ifm", product_name="PN7070",
                         serial="000224320402", hw_rev="AA", fw_rev="1.2",
                         identity_read_at="2026-07-29T10:00:00Z"))
    got = inv.list_ports("aa")[0]
    assert got.vendor_id == 310            # int, not "310"
    assert got.device_id == 1234
    assert got.vendor_name == "ifm"
    assert got.serial == "000224320402"
    assert got.identity_read_at == "2026-07-29T10:00:00Z"
    assert got.identity_confirmed_at == ""


def test_identity_defaults_are_blank_not_none(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="aa", port=1))
    got = inv.list_ports("aa")[0]
    assert got.vendor_id is None
    assert got.serial == ""
    assert got.identity_confirmed_at == ""


def test_identity_columns_are_added_to_an_existing_db(tmp_path):
    """The schema auto-migrates, so reopening a db must not crash."""
    path = str(tmp_path / "old.db")
    Inventory(path)
    inv = Inventory(path)
    inv.upsert_port(Port(master_mac="bb", port=2, serial="X1"))
    assert inv.list_ports("bb")[0].serial == "X1"
