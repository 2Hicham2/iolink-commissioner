import sqlite3

from iolink.inventory import Inventory
from iolink.models import Master


def test_set_location_persists(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="x"))
    m = inv.set_location("AA:01", "LIG-01", "M40")
    assert m is not None and m.line == "LIG-01" and m.machine == "M40"
    assert inv.get("AA:01").line == "LIG-01"
    assert inv.get("AA:01").machine == "M40"


def test_set_location_unknown_returns_none(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    assert inv.set_location("NOPE", "L", "M") is None


def test_distinct_locations_sorted_no_blanks(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="x", line="LIG-02", machine="M9"))
    inv.upsert(Master(mac="AA:02", classification="x", line="LIG-01", machine="M9"))
    inv.upsert(Master(mac="AA:03", classification="x", line="", machine=""))
    loc = inv.distinct_locations()
    assert loc == {"lines": ["LIG-01", "LIG-02"], "machines": ["M9"]}


def test_migration_adds_missing_columns(tmp_path):
    db = str(tmp_path / "old.db")
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE masters ("mac" TEXT PRIMARY KEY, "classification" TEXT, "group" TEXT)')
    conn.execute('INSERT INTO masters ("mac","classification","group") VALUES ("AA:01","x","old")')
    conn.commit()
    conn.close()
    inv = Inventory(db)  # must ALTER-add line/machine (and the rest) without error
    inv.set_location("AA:01", "LIG-07", "M3")
    assert inv.get("AA:01").line == "LIG-07"
