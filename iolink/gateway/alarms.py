"""DI alarms → SIGMA alerts.

A sensor's alarm output (its OUT2, usually a connector's Pin 2) is a digital
input that means "something is wrong", not a value on a timeline. When it goes
High the edge RAISES a SIGMA alert; SIGMA owns the rest of the lifecycle
(acknowledge, resolve) because an alarm that self-clears is often an intermittent
fault and must leave a trail, never be auto-hidden.

Two parts:
* `AlarmRegistry` — the persisted alarm definitions (which port on which master is
  an alarm, and its machine/message/severity/type) plus the id of the alert that
  is currently open for it. Persisting the open id means a restart never re-raises
  an alarm already open in SIGMA.
* `AlarmWatcher` — reads DI values each sweep and applies the raise/dedupe/re-arm
  rules against the registry and a SIGMA client.
"""
import logging
import sqlite3
import threading
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class AlarmDef:
    master_mac: str
    port: str                    # "X05" designation, as signals use
    machine_id: int
    message: str
    severity: str
    type: str
    open_alert_id: int | None    # None = armed (no alert currently open)


class AlarmRegistry:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # Shared across threads: the AlarmWatcher loop writes open_alert_id while
        # API request threads read/write defs. One sqlite connection cannot take
        # concurrent cursor use, so every method serialises on this lock.
        self._lock = threading.Lock()
        # Same create-if-absent + PRAGMA reconcile the rest of the project uses.
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_alarms ('
            '"master_mac" TEXT, "port" TEXT, "machine_id" INTEGER,'
            '"message" TEXT, "severity" TEXT, "type" TEXT,'
            '"open_alert_id" INTEGER,'
            'PRIMARY KEY ("master_mac", "port"))')
        self._conn.commit()

    def save_def(self, master_mac: str, port: str, *, machine_id: int,
                 message: str, severity: str, type: str) -> None:
        """Create or update an alarm definition. Editing the label leaves
        `open_alert_id` untouched — a live alert must survive a rename."""
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_alarms ("master_mac", "port", "machine_id",'
                ' "message", "severity", "type", "open_alert_id")'
                ' VALUES (?, ?, ?, ?, ?, ?, NULL)'
                ' ON CONFLICT("master_mac", "port") DO UPDATE SET'
                ' "machine_id"=excluded."machine_id",'
                ' "message"=excluded."message",'
                ' "severity"=excluded."severity",'
                ' "type"=excluded."type"',
                (master_mac, port, int(machine_id), message, severity, type))
            self._conn.commit()

    def set_open_alert(self, master_mac: str, port: str, alert_id: int) -> None:
        with self._lock:
            self._conn.execute(
                'UPDATE sigma_alarms SET "open_alert_id"=?'
                ' WHERE "master_mac"=? AND "port"=?',
                (int(alert_id), master_mac, port))
            self._conn.commit()

    def clear_open_alert(self, master_mac: str, port: str) -> None:
        """Re-arm: forget the open alert locally so a later High raises a new,
        distinct one. The SIGMA alert itself stays open for a human to resolve."""
        with self._lock:
            self._conn.execute(
                'UPDATE sigma_alarms SET "open_alert_id"=NULL'
                ' WHERE "master_mac"=? AND "port"=?',
                (master_mac, port))
            self._conn.commit()

    def delete(self, master_mac: str, port: str) -> None:
        with self._lock:
            self._conn.execute(
                'DELETE FROM sigma_alarms WHERE "master_mac"=? AND "port"=?',
                (master_mac, port))
            self._conn.commit()

    def get(self, master_mac: str, port: str) -> AlarmDef | None:
        with self._lock:
            row = self._conn.execute(
                'SELECT * FROM sigma_alarms WHERE "master_mac"=? AND "port"=?',
                (master_mac, port)).fetchone()
        return self._row(row) if row else None

    def list_for(self, master_mac: str) -> list[AlarmDef]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT * FROM sigma_alarms WHERE "master_mac"=? ORDER BY "port"',
                (master_mac,)).fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r) -> AlarmDef:
        oid = r["open_alert_id"]
        return AlarmDef(
            master_mac=r["master_mac"], port=r["port"],
            machine_id=int(r["machine_id"]), message=r["message"],
            severity=r["severity"], type=r["type"],
            open_alert_id=None if oid is None else int(oid))


class AlarmWatcher:
    """Reads a master's DI ports each sweep and applies the alarm rules:
    raise on Low->High when armed, dedupe while High, re-arm on the return to
    Low (the SIGMA alert stays open for a human)."""

    def __init__(self, inventory, registry: AlarmRegistry, driver_lookup,
                 sigma, clock=time.time, rearm_after: float = 30.0):
        self._inv = inventory
        self._registry = registry
        self._lookup = driver_lookup
        self._sigma = sigma
        self._clock = clock
        # Flap damping: re-arm only after the wire has stayed Low continuously
        # for rearm_after seconds. Transient in-memory timer, keyed (mac, port).
        self._rearm_after = rearm_after
        self._pending_clear: dict[tuple, float] = {}

    def sweep(self, mac: str) -> int:
        """Apply the rules for one master. Returns how many alerts were raised.
        A no-op when SIGMA is not configured, so the loop is safe to run always."""
        if self._sigma is None:
            return 0
        master = self._inv.get(mac)
        if master is None or not master.ip:
            return 0
        try:
            ports = self._lookup(master.driver, master.ip).read_ports(master.ip)
        except Exception as exc:                    # never let a sweep crash
            logger.warning("alarm sweep: %s read_ports raised: %s", mac, exc)
            return 0
        # Imported lazily to avoid a module-load cycle with the collector.
        from iolink.gateway.collector import designation
        raised = 0
        for p in ports:
            if p.value not in ("High", "Low"):
                continue
            label = designation(master.kind, p.port)
            d = self._registry.get(mac, label)
            if d is None:
                continue
            key = (mac, label)
            if p.value == "High":
                self._pending_clear.pop(key, None)              # not a real clear
                if d.open_alert_id is None:
                    raised += self._raise(master, label, d)
            elif p.value == "Low" and d.open_alert_id is not None:
                self._maybe_rearm(key, mac, label)
        return raised

    def _maybe_rearm(self, key, mac: str, label: str) -> None:
        """Re-arm only after the wire has been Low continuously for rearm_after
        seconds; a shorter blip just keeps the timer running (flap damping)."""
        now = self._clock()
        started = self._pending_clear.get(key)
        if started is None:
            self._pending_clear[key] = now                      # start the timer
        elif now - started >= self._rearm_after:
            self._registry.clear_open_alert(mac, label)         # sustained -> re-arm
            self._pending_clear.pop(key, None)

    def _raise(self, master, label: str, d: AlarmDef) -> int:
        from iolink.gateway.influx_client import _rfc3339
        payload = {"machineId": d.machine_id, "message": d.message,
                   "severity": d.severity, "type": d.type,
                   "occurredAt": _rfc3339(int(self._clock() * 1_000_000_000))}
        try:
            result = self._sigma.create_alert(payload)
        except Exception as exc:
            # Leave it armed so the next sweep retries while still High. Status
            # only — never a detail that could carry a credential.
            logger.warning("alarm raise on %s %s failed: %s", master.mac, label,
                           getattr(exc, "status", type(exc).__name__))
            return 0
        alert_id = result.get("id") if isinstance(result, dict) else None
        if alert_id is not None:
            self._registry.set_open_alert(master.mac, label, int(alert_id))
        return 1
