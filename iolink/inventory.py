import sqlite3
import threading
from dataclasses import asdict, fields
from typing import List

from iolink.models import Master, Port

_COLS = [f.name for f in fields(Master)]
_PORT_COLS = [f.name for f in fields(Port)]
_PORT_INT_COLS = ("port", "name_written", "unit_written",
                  "invert", "debounce_ms", "hold_time_ms", "phys_port",
                  "vendor_id", "device_id")


class Inventory:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # One sqlite connection shared across threads (the API request threads and
        # the telemetry collect + alarm loops). A single connection cannot take
        # concurrent cursor use — interleaved execute/fetch corrupts a cursor and
        # raises deep in sqlite — so every DB method serialises on this reentrant
        # lock (reentrant because set_* call get + upsert).
        self._lock = threading.RLock()
        cols = ", ".join(
            f'"{c}" TEXT' if c not in ("port_count", "online") else f'"{c}" INTEGER'
            for c in _COLS
        )
        self._conn.execute(
            f'CREATE TABLE IF NOT EXISTS masters ({cols}, PRIMARY KEY ("mac"))'
        )
        self._conn.commit()
        existing_cols = {row[1] for row in
                         self._conn.execute('PRAGMA table_info(masters)')}
        for c in _COLS:
            if c not in existing_cols:
                coltype = "INTEGER" if c in ("port_count", "online") else "TEXT"
                self._conn.execute(
                    f'ALTER TABLE masters ADD COLUMN "{c}" {coltype}')
        self._conn.commit()
        pcols = ", ".join(
            f'"{c}" INTEGER' if c in _PORT_INT_COLS else f'"{c}" TEXT'
            for c in _PORT_COLS
        )
        self._conn.execute(
            f'CREATE TABLE IF NOT EXISTS ports ({pcols}, '
            f'PRIMARY KEY ("master_mac", "port"))'
        )
        self._conn.commit()
        existing_pcols = {row[1] for row in
                          self._conn.execute('PRAGMA table_info(ports)')}
        for c in _PORT_COLS:
            if c not in existing_pcols:
                coltype = "INTEGER" if c in _PORT_INT_COLS else "TEXT"
                self._conn.execute(
                    f'ALTER TABLE ports ADD COLUMN "{c}" {coltype}')
        self._conn.commit()

    def upsert(self, m: Master) -> None:
        d = asdict(m)
        d["online"] = 1 if m.online else 0
        col_list = ", ".join(f'"{c}"' for c in _COLS)
        placeholders = ", ".join("?" for _ in _COLS)
        updates = ", ".join(f'"{c}"=excluded."{c}"' for c in _COLS if c != "mac")
        with self._lock:
            self._conn.execute(
                f"INSERT INTO masters ({col_list}) VALUES ({placeholders}) "
                f'ON CONFLICT("mac") DO UPDATE SET {updates}',
                [d[c] for c in _COLS],
            )
            self._conn.commit()

    def list_masters(self) -> List[Master]:
        with self._lock:
            rows = self._conn.execute('SELECT * FROM masters ORDER BY "mac"').fetchall()
        return [self._row_to_master(r) for r in rows]

    def get(self, mac: str) -> Master | None:
        with self._lock:
            r = self._conn.execute('SELECT * FROM masters WHERE "mac"=?', (mac,)).fetchone()
        return self._row_to_master(r) if r else None

    def used_ips(self, exclude_mac: str = "") -> List[str]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT "ip" FROM masters WHERE "mac" != ? AND "ip" != ""', (exclude_mac,)
            ).fetchall()
        return [r["ip"] for r in rows]

    def upsert_port(self, p: Port) -> None:
        d = asdict(p)
        d["name_written"] = 1 if p.name_written else 0
        d["unit_written"] = 1 if p.unit_written else 0
        d["invert"] = None if p.invert is None else (1 if p.invert else 0)
        placeholders = ", ".join("?" for _ in _PORT_COLS)
        cols = ", ".join(f'"{c}"' for c in _PORT_COLS)
        updates = ", ".join(f'"{c}"=excluded."{c}"' for c in _PORT_COLS
                            if c not in ("master_mac", "port"))
        with self._lock:
            self._conn.execute(
                f'INSERT INTO ports ({cols}) VALUES ({placeholders}) '
                f'ON CONFLICT("master_mac", "port") DO UPDATE SET {updates}',
                [d[c] for c in _PORT_COLS],
            )
            self._conn.commit()

    def list_ports(self, master_mac: str) -> list[Port]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT * FROM ports WHERE "master_mac"=? ORDER BY "port"',
                (master_mac,),
            ).fetchall()
        out = []
        for r in rows:
            d = {c: r[c] for c in _PORT_COLS}
            d["port"] = int(d["port"])
            d["name_written"] = bool(d["name_written"])
            d["unit_written"] = bool(d["unit_written"])
            d["invert"] = None if d["invert"] is None else bool(d["invert"])
            for c in ("debounce_ms", "hold_time_ms", "phys_port",
                      "vendor_id", "device_id"):
                d[c] = None if d[c] is None else int(d[c])
            for c in ("value", "pin", "vendor_name", "product_name", "serial",
                      "hw_rev", "fw_rev", "identity_read_at",
                      "identity_confirmed_at"):
                if d.get(c) is None:
                    d[c] = ""
            out.append(Port(**d))
        return out

    def set_location(self, mac: str, line: str, machine: str):
        with self._lock:
            m = self.get(mac)
            if m is None:
                return None
            m.line = line
            m.machine = machine
            self.upsert(m)
            return m

    def set_name(self, mac: str, name: str):
        with self._lock:
            m = self.get(mac)
            if m is None:
                return None
            m.name = name
            self.upsert(m)
            return m

    def set_port_count(self, mac: str, port_count: int):
        with self._lock:
            m = self.get(mac)
            if m is None:
                return None
            m.port_count = port_count
            self.upsert(m)
            return m

    def count_ports_by_device(self) -> dict:
        """(vendor_id, device_id) -> (port count, master count).

        One IODD serves every sensor of a model, so deleting it affects all of
        them at once. This is what lets the UI say how much before it asks.
        """
        with self._lock:
            rows = self._conn.execute(
                'SELECT "vendor_id", "device_id", COUNT(*) AS ports,'
                ' COUNT(DISTINCT "master_mac") AS masters FROM ports'
                ' WHERE "vendor_id" IS NOT NULL AND "device_id" IS NOT NULL'
                ' GROUP BY "vendor_id", "device_id"').fetchall()
        return {(int(r["vendor_id"]), int(r["device_id"])):
                (int(r["ports"]), int(r["masters"])) for r in rows}

    def distinct_locations(self) -> dict:
        with self._lock:
            lines = [r[0] for r in self._conn.execute(
                'SELECT DISTINCT "line" FROM masters WHERE "line" != \'\' ORDER BY "line"')]
            machines = [r[0] for r in self._conn.execute(
                'SELECT DISTINCT "machine" FROM masters WHERE "machine" != \'\' ORDER BY "machine"')]
        return {"lines": lines, "machines": machines}

    @staticmethod
    def _row_to_master(r: sqlite3.Row) -> Master:
        d = {c: r[c] for c in _COLS}
        d["online"] = bool(d["online"])
        d["port_count"] = int(d["port_count"] or 0)
        for c in ("line", "machine", "name", "ip", "netmask", "gateway"):
            if d.get(c) is None:
                d[c] = ""
        if d.get("kind") in (None, ""):
            d["kind"] = "iolink_master"
        if d.get("interface_role") in (None, ""):
            d["interface_role"] = "single"
        return Master(**d)
