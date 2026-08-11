"""Edge-side pulse counter for Comptage (counting) signals.

A TOR/DI wire carries only a bit — High or Low. To turn that into a production
count (pieces, cycles), you count the **rising edges** (Low->High). This must
happen at the EDGE: the collector reads the wire every sweep and sees each
pulse, whereas SIGMA only receives a value on the forward cadence and would
miss any pulse between samples. The cumulative tally is persisted so a restart
never loses it or makes the count jump backwards in SIGMA.
"""
import sqlite3
import threading


class CounterStore:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        # The collect thread is the only writer, but the API thread may read a
        # counter too, so serialise (one SQLite connection, shared).
        self._lock = threading.Lock()
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_counters ('
            '"master_mac" TEXT, "port" TEXT, "count" INTEGER, "last_high" INTEGER,'
            'PRIMARY KEY ("master_mac", "port"))')
        self._conn.commit()

    def bump(self, master_mac: str, port: str, is_high: bool) -> int:
        """Record the wire's current level; increment on a Low->High transition.
        Returns the cumulative count."""
        with self._lock:
            row = self._conn.execute(
                'SELECT "count", "last_high" FROM sigma_counters'
                ' WHERE "master_mac"=? AND "port"=?', (master_mac, port)).fetchone()
            if row is None:
                # First sighting: record the baseline level only. A wire already
                # High at publish time is a held state, not a fresh pulse, so
                # seeding here avoids a phantom +1.
                count, last_high = 0, is_high
            else:
                count, last_high = int(row[0]), bool(row[1])
                if is_high and not last_high:        # rising edge = one pulse
                    count += 1
            self._conn.execute(
                'INSERT INTO sigma_counters ("master_mac", "port", "count", "last_high")'
                ' VALUES (?, ?, ?, ?) ON CONFLICT("master_mac", "port") DO UPDATE SET'
                ' "count"=excluded."count", "last_high"=excluded."last_high"',
                (master_mac, port, count, 1 if is_high else 0))
            self._conn.commit()
            return count

    def get(self, master_mac: str, port: str) -> int:
        with self._lock:
            row = self._conn.execute(
                'SELECT "count" FROM sigma_counters WHERE "master_mac"=? AND "port"=?',
                (master_mac, port)).fetchone()
        return int(row[0]) if row else 0

    def reset(self, master_mac: str, port: str) -> None:
        with self._lock:
            self._conn.execute(
                'DELETE FROM sigma_counters WHERE "master_mac"=? AND "port"=?',
                (master_mac, port))
            self._conn.commit()
