from iolink.inventory import Inventory
from iolink.models import Master


def test_upsert_and_list(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:00:00:00:00:01", classification="confirmed_master",
                      brand="ifm", ip="192.168.1.11", port_count=8))
    rows = inv.list_masters()
    assert len(rows) == 1 and rows[0].brand == "ifm"


def test_upsert_updates_existing(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    m = Master(mac="AA:00:00:00:00:01", classification="confirmed_master", ip="1.1.1.1")
    inv.upsert(m)
    m.ip = "192.168.1.11"
    inv.upsert(m)
    rows = inv.list_masters()
    assert len(rows) == 1 and rows[0].ip == "192.168.1.11"


def test_used_ips_excludes_self(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:00:00:00:00:01", classification="x", ip="192.168.1.11"))
    inv.upsert(Master(mac="AA:00:00:00:00:02", classification="x", ip="192.168.1.12"))
    assert inv.used_ips(exclude_mac="AA:00:00:00:00:01") == ["192.168.1.12"]


def test_interface_role_round_trips(tmp_path):
    from iolink.inventory import Inventory
    from iolink.models import Master
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="confirmed_master",
                      driver="auto", interface_role="iot", ip="1.2.3.4"))
    assert inv.get("AA:01").interface_role == "iot"

def test_interface_role_defaults_single_for_legacy_rows(tmp_path):
    import sqlite3
    from iolink.inventory import Inventory
    db = str(tmp_path / "legacy.db")
    inv = Inventory(db)          # creates schema incl. the new column
    # simulate a pre-migration row: NULL interface_role
    inv._conn.execute('INSERT INTO masters ("mac","classification") VALUES (?,?)',
                      ("BB:02", "likely_master"))
    inv._conn.commit()
    assert inv.get("BB:02").interface_role == "single"
