from iolink.inventory import Inventory
from iolink.models import Port


def test_upsert_and_list_ports(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="AA:01", port=2, name="Temp", unit="°C",
                         name_written=True))
    rows = inv.list_ports("AA:01")
    assert len(rows) == 1 and rows[0].name == "Temp" and rows[0].name_written is True


def test_upsert_port_updates_existing(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="AA:01", port=2, name="old"))
    inv.upsert_port(Port(master_mac="AA:01", port=2, name="new"))
    rows = inv.list_ports("AA:01")
    assert len(rows) == 1 and rows[0].name == "new"


def test_list_ports_scoped_to_master(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="AA:01", port=1))
    inv.upsert_port(Port(master_mac="BB:02", port=1))
    assert len(inv.list_ports("AA:01")) == 1


def test_ports_table_stores_di_fields(tmp_path):
    from iolink.inventory import Inventory
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="aa", port=3, pin="pin4", phys_port=2,
                         value="High", invert=True, debounce_ms=10))
    got = {p.port: p for p in inv.list_ports("aa")}[3]
    assert got.invert is True and got.debounce_ms == 10 and got.pin == "pin4"


def test_invert_false_round_trips_as_false(tmp_path):
    from iolink.inventory import Inventory
    from iolink.models import Port
    inv = Inventory(str(tmp_path / "t2.db"))
    inv.upsert_port(Port(master_mac="bb", port=1, invert=False))
    got = {p.port: p for p in inv.list_ports("bb")}[1]
    assert got.invert is False
