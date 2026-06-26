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
