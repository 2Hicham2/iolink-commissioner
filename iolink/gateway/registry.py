"""What SIGMA holds, remembered locally.

A SIGMA signal is addressed only by its numeric `signalId`; once a value leaves
the collector it carries no port, no name, nothing else. So the one link that
lets a reading find its way back to the right signal — *this port on this master
is signalId N* — has to live somewhere, and this is it.

The same rows also carry the name and unit SIGMA holds, which is the only basis
for detecting drift: a signal cannot be renamed in SIGMA, so a local rename can
only ever be *shown*, never synced, and showing it needs the published value to
compare against.
"""
import sqlite3
import threading
from dataclasses import dataclass


def _as_multiplier(value) -> float:
    """A stored multiplier coerced to a safe positive float. Absent (old row or
    draft) or non-positive falls back to 1.0 — never zero out a signal."""
    try:
        m = float(value)
    except (TypeError, ValueError):
        return 1.0
    return m if m > 0 else 1.0


@dataclass
class SigmaSignal:
    master_mac: str
    port: str                 # "X02" for an M12 port, "CH03" for a channel
    signal_id: int | None     # None while a draft, set once published
    published_name: str
    published_unit: str
    machine_id: int
    published_at: str
    type: str = ""
    iot_number: str = ""
    # Pieces per pulse for a Comptage signal: the raw edge count is multiplied
    # by this on the way to SIGMA (e.g. a rotatif that pulses once per box of
    # 16). 1.0 = one piece per pulse.
    multiplier: float = 1.0
    # Anchor so a live multiplier change stays CONTINUOUS in SIGMA. The emitted
    # value is  base_value + (raw_count - base_raw) * multiplier  — i.e. only
    # NEW pulses since the last retune are scaled by the new factor. Without
    # this, changing the factor rescales the whole history at once and SIGMA
    # (which reads Comptage as a cumulative counter) sees a phantom jump. A
    # fresh/never-retuned signal keeps base (0, 0) → value == raw * multiplier.
    mult_base_raw: float = 0.0
    mult_base_value: float = 0.0


class SigmaRegistry:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # Shared across the collect + forward telemetry threads (and the API):
        # one SQLite connection cannot take concurrent cursors, so every method
        # serialises on this lock. See iolink/inventory.py for the same pattern.
        self._lock = threading.RLock()
        # Same create-if-absent + PRAGMA reconcile the rest of the project uses,
        # so a new column added later migrates in place rather than needing a
        # drop. See iolink/inventory.py.
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_signals ('
            '"master_mac" TEXT, "port" TEXT, "signal_id" INTEGER,'
            '"published_name" TEXT, "published_unit" TEXT,'
            '"machine_id" INTEGER, "published_at" TEXT,'
            'PRIMARY KEY ("master_mac", "port"))')
        # New columns migrate in place (older DBs predate type/iot_number).
        # Same PRAGMA-reconcile the rest of the project uses; see inventory.py.
        have = {row[1] for row in
                self._conn.execute('PRAGMA table_info(sigma_signals)')}
        for col in ("type", "iot_number"):
            if col not in have:
                self._conn.execute(
                    f'ALTER TABLE sigma_signals ADD COLUMN "{col}" TEXT')
        # Comptage scale factor; REAL, defaults to 1 for rows that predate it.
        if "multiplier" not in have:
            self._conn.execute(
                'ALTER TABLE sigma_signals ADD COLUMN "multiplier" REAL DEFAULT 1')
        # Rebaseline anchor for continuous retuning; 0/0 = value is raw*multiplier.
        for col in ("mult_base_raw", "mult_base_value"):
            if col not in have:
                self._conn.execute(
                    f'ALTER TABLE sigma_signals ADD COLUMN "{col}" REAL DEFAULT 0')
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_machines ('
            '"master_mac" TEXT PRIMARY KEY, "machine_id" INTEGER)')
        # How far each signal has been forwarded to SIGMA — a per-signal
        # watermark so a signal published later than its neighbours resumes from
        # its own last delivery, not a shared one that would skip its backlog.
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_forward ('
            '"signal_id" INTEGER PRIMARY KEY, "forwarded_upto" INTEGER)')
        self._conn.commit()

    # --- the machine chosen for a master -----------------------------------

    def set_machine(self, master_mac: str, machine_id: int) -> None:
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_machines ("master_mac", "machine_id") VALUES (?, ?)'
                ' ON CONFLICT("master_mac") DO UPDATE SET "machine_id"=excluded."machine_id"',
                (master_mac, int(machine_id)))
            self._conn.commit()

    def machine_for(self, master_mac: str) -> int | None:
        with self._lock:
            row = self._conn.execute(
                'SELECT "machine_id" FROM sigma_machines WHERE "master_mac"=?',
                (master_mac,)).fetchone()
        # None, never 0: 0 is a plausible machineId, so it cannot double as
        # "no machine chosen" without hiding a real one.
        return None if row is None else int(row["machine_id"])

    # --- forwarding watermark ----------------------------------------------

    def forwarded_upto(self, signal_id: int) -> int:
        """The timestamp (ns) of the last value delivered to SIGMA for this
        signal. 0 when nothing has been forwarded yet."""
        with self._lock:
            row = self._conn.execute(
                'SELECT "forwarded_upto" FROM sigma_forward WHERE "signal_id"=?',
                (int(signal_id),)).fetchone()
        return 0 if row is None else int(row["forwarded_upto"])

    def min_forwarded_upto(self) -> int:
        """The earliest watermark across every PUBLISHED signal, so the
        forwarder's query starts no later than the point any signal still needs.

        A published signal with no forward row yet counts as 0 — its whole
        backlog is unsent — so a newly published signal is never skipped by a
        query bounded on signals that are already caught up.
        """
        with self._lock:
            rows = self._conn.execute(
                'SELECT s."signal_id", COALESCE(f."forwarded_upto", 0) AS upto'
                ' FROM sigma_signals s'
                ' LEFT JOIN sigma_forward f ON f."signal_id" = s."signal_id"'
                ' WHERE s."signal_id" IS NOT NULL'
            ).fetchall()
        return min((int(r["upto"]) for r in rows), default=0)

    def set_forwarded_upto(self, signal_id: int, time_ns: int) -> None:
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_forward ("signal_id", "forwarded_upto")'
                ' VALUES (?, ?) ON CONFLICT("signal_id") DO UPDATE SET'
                ' "forwarded_upto"=excluded."forwarded_upto"',
                (int(signal_id), int(time_ns)))
            self._conn.commit()

    # --- published signals --------------------------------------------------

    def upsert(self, sig: SigmaSignal) -> None:
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_signals ("master_mac", "port", "signal_id",'
                ' "published_name", "published_unit", "machine_id", "published_at")'
                ' VALUES (?, ?, ?, ?, ?, ?, ?)'
                ' ON CONFLICT("master_mac", "port") DO UPDATE SET'
                ' "signal_id"=excluded."signal_id",'
                ' "published_name"=excluded."published_name",'
                ' "published_unit"=excluded."published_unit",'
                ' "machine_id"=excluded."machine_id",'
                ' "published_at"=excluded."published_at"',
                (sig.master_mac, sig.port, int(sig.signal_id), sig.published_name,
                 sig.published_unit, int(sig.machine_id), sig.published_at))
            self._conn.commit()

    def save_draft(self, master_mac: str, port: str, *, type: str, name: str,
                   unit: str, iot_number: str, machine_id: int,
                   multiplier: float = 1.0) -> None:
        """Store/replace an unpublished signal for a port. Refuses to touch a
        row that already carries a signal_id — a published signal is immutable."""
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_signals ("master_mac", "port", "signal_id",'
                ' "published_name", "published_unit", "machine_id", "published_at",'
                ' "type", "iot_number", "multiplier")'
                ' VALUES (?, ?, NULL, ?, ?, ?, NULL, ?, ?, ?)'
                ' ON CONFLICT("master_mac", "port") DO UPDATE SET'
                ' "published_name"=excluded."published_name",'
                ' "published_unit"=excluded."published_unit",'
                ' "machine_id"=excluded."machine_id",'
                ' "type"=excluded."type",'
                ' "iot_number"=excluded."iot_number",'
                ' "multiplier"=excluded."multiplier"'
                ' WHERE "sigma_signals"."signal_id" IS NULL',
                (master_mac, port, name, unit, int(machine_id), type, iot_number,
                 _as_multiplier(multiplier)))
            self._conn.commit()

    def set_multiplier(self, master_mac: str, port: str, multiplier: float,
                       base_raw: float, base_value: float) -> None:
        """Update the Comptage scale factor AND its rebaseline anchor together.
        Allowed on a PUBLISHED signal — the multiplier scales the emitted value,
        not the immutable SIGMA signal identity. The caller passes the current
        raw count as base_raw and the value emitted so far as base_value, so the
        emitted series stays continuous across the change (no phantom jump)."""
        with self._lock:
            self._conn.execute(
                'UPDATE sigma_signals SET "multiplier"=?, "mult_base_raw"=?,'
                ' "mult_base_value"=? WHERE "master_mac"=? AND "port"=?',
                (_as_multiplier(multiplier), float(base_raw), float(base_value),
                 master_mac, port))
            self._conn.commit()

    def mark_published(self, master_mac: str, port: str, signal_id: int,
                       published_at: str) -> None:
        with self._lock:
            self._conn.execute(
                'UPDATE sigma_signals SET "signal_id"=?, "published_at"=?'
                ' WHERE "master_mac"=? AND "port"=?',
                (int(signal_id), published_at, master_mac, port))
            self._conn.commit()

    def get(self, master_mac: str, port: str) -> SigmaSignal | None:
        with self._lock:
            row = self._conn.execute(
                'SELECT * FROM sigma_signals WHERE "master_mac"=? AND "port"=?',
                (master_mac, port)).fetchone()
        return self._row(row) if row else None

    def list_for(self, master_mac: str) -> list[SigmaSignal]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT * FROM sigma_signals WHERE "master_mac"=? ORDER BY "port"',
                (master_mac,)).fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r) -> SigmaSignal:
        sid = r["signal_id"]
        return SigmaSignal(
            master_mac=r["master_mac"], port=r["port"],
            signal_id=None if sid is None else int(sid),
            published_name=r["published_name"],
            published_unit=r["published_unit"], machine_id=int(r["machine_id"]),
            published_at=r["published_at"] or "",
            type=r["type"] or "", iot_number=r["iot_number"] or "",
            multiplier=_as_multiplier(r["multiplier"]),
            mult_base_raw=float(r["mult_base_raw"] or 0),
            mult_base_value=float(r["mult_base_value"] or 0))
