"""IO-Link events -> SIGMA alerts.

An IO-Link sensor reports faults as structured events (a code + a qualifier)
over the protocol. The IODD turns a bare code into human text and a class, and
the class maps cleanly onto SIGMA's alert severities. So this raises a SIGMA
alert automatically — message and severity come from the event + IODD, and the
only per-port choice is which machine it belongs to.

Three parts, mirroring the DI-alarm feature:
* `event_to_alert` — a pure mapping: an event + its IODD text + the port's
  machine -> a SIGMA alert payload.
* `EventAlarmRegistry` — which IO-Link ports forward events (+ machine/type),
  and the id of the alert currently open for each event code (dedupe per code,
  since one port can have several distinct events open at once).
* `EventWatcher` — reads each configured port's live events every sweep and
  applies raise / dedupe / re-arm.
"""
import logging
import sqlite3
import threading
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# IO-Link qualifier type -> SIGMA severity. The two vocabularies line up 1:1.
_SEVERITY = {"Error": "critical", "Warning": "warning", "Notification": "info"}


def event_to_alert(event, iodd_event, machine_id: int, alarm_type: str,
                   time_ns: int) -> dict:
    """A SIGMA `POST /alerts` payload for one live event. Message + severity come
    from the IODD when it knows the code, else a generic message and the wire
    qualifier — an unknown event must still reach SIGMA, never be dropped."""
    from iolink.gateway.influx_client import _rfc3339
    etype = (iodd_event.type if iodd_event and iodd_event.type else event.type) or "Warning"
    severity = _SEVERITY.get(etype, "warning")
    if iodd_event and iodd_event.name:
        message = f"{iodd_event.name} (0x{event.code:04X})"
    else:
        message = f"Événement IO-Link 0x{event.code:04X}"
    return {"machineId": machine_id, "message": message, "severity": severity,
            "type": alarm_type, "occurredAt": _rfc3339(time_ns)}


@dataclass
class EventAlarmConfig:
    master_mac: str
    port: str                    # "X02" designation
    machine_id: int
    type: str
    enabled: bool


class EventAlarmRegistry:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # Shared across the watcher loop + API threads; serialise every method.
        self._lock = threading.Lock()
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_event_alarms ('
            '"master_mac" TEXT, "port" TEXT, "machine_id" INTEGER,'
            '"type" TEXT, "enabled" INTEGER,'
            'PRIMARY KEY ("master_mac", "port"))')
        # Live dedupe state: one row per (port, event code) currently open.
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS sigma_event_open ('
            '"master_mac" TEXT, "port" TEXT, "event_code" INTEGER,'
            '"alert_id" INTEGER,'
            'PRIMARY KEY ("master_mac", "port", "event_code"))')
        self._conn.commit()

    def save_config(self, master_mac: str, port: str, *, machine_id: int,
                    type: str, enabled: bool = True) -> None:
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_event_alarms ("master_mac", "port",'
                ' "machine_id", "type", "enabled") VALUES (?, ?, ?, ?, ?)'
                ' ON CONFLICT("master_mac", "port") DO UPDATE SET'
                ' "machine_id"=excluded."machine_id",'
                ' "type"=excluded."type", "enabled"=excluded."enabled"',
                (master_mac, port, int(machine_id), type, 1 if enabled else 0))
            self._conn.commit()

    def get_config(self, master_mac: str, port: str) -> EventAlarmConfig | None:
        with self._lock:
            r = self._conn.execute(
                'SELECT * FROM sigma_event_alarms WHERE "master_mac"=? AND "port"=?',
                (master_mac, port)).fetchone()
        return self._cfg(r) if r else None

    def delete_config(self, master_mac: str, port: str) -> None:
        with self._lock:
            self._conn.execute(
                'DELETE FROM sigma_event_alarms WHERE "master_mac"=? AND "port"=?',
                (master_mac, port))
            self._conn.commit()

    def list_enabled(self) -> list[EventAlarmConfig]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT * FROM sigma_event_alarms WHERE "enabled"=1').fetchall()
        return [self._cfg(r) for r in rows]

    def open_codes(self, master_mac: str, port: str) -> dict:
        with self._lock:
            rows = self._conn.execute(
                'SELECT "event_code", "alert_id" FROM sigma_event_open'
                ' WHERE "master_mac"=? AND "port"=?',
                (master_mac, port)).fetchall()
        return {int(r["event_code"]): int(r["alert_id"]) for r in rows}

    def set_open(self, master_mac: str, port: str, code: int, alert_id: int) -> None:
        with self._lock:
            self._conn.execute(
                'INSERT INTO sigma_event_open ("master_mac", "port",'
                ' "event_code", "alert_id") VALUES (?, ?, ?, ?)'
                ' ON CONFLICT("master_mac", "port", "event_code") DO UPDATE SET'
                ' "alert_id"=excluded."alert_id"',
                (master_mac, port, int(code), int(alert_id)))
            self._conn.commit()

    def clear_open(self, master_mac: str, port: str, code: int) -> None:
        with self._lock:
            self._conn.execute(
                'DELETE FROM sigma_event_open WHERE "master_mac"=? AND "port"=?'
                ' AND "event_code"=?', (master_mac, port, int(code)))
            self._conn.commit()

    @staticmethod
    def _cfg(r) -> EventAlarmConfig:
        return EventAlarmConfig(
            master_mac=r["master_mac"], port=r["port"],
            machine_id=int(r["machine_id"]), type=r["type"],
            enabled=bool(r["enabled"]))


class EventWatcher:
    """Reads each configured IO-Link port's live events and raises/dedupes/re-arms
    SIGMA alerts. `describe(vendor_id, device_id) -> DeviceDescription | None`
    supplies the IODD event texts."""

    def __init__(self, inventory, registry: EventAlarmRegistry, driver_lookup,
                 sigma, describe, clock=time.time, rearm_after: float = 30.0):
        self._inv = inventory
        self._registry = registry
        self._lookup = driver_lookup
        self._sigma = sigma
        self._describe = describe
        self._clock = clock
        # Flap damping: re-arm a code only after it has been absent continuously
        # for rearm_after seconds. In-memory timer, keyed (mac, port, event_code)
        # so each code debounces independently.
        self._rearm_after = rearm_after
        self._pending_clear: dict[tuple, float] = {}

    def sweep(self, mac: str) -> int:
        if self._sigma is None:
            return 0
        master = self._inv.get(mac)
        if master is None or not master.ip:
            return 0
        if not any(c.master_mac == mac for c in self._registry.list_enabled()):
            return 0
        from iolink.gateway.collector import designation
        driver = self._lookup(master.driver, master.ip)
        raised = 0
        for port in self._inv.list_ports(mac):
            if port.mode != "IO-Link":
                continue
            label = designation(master.kind, port.port)
            cfg = self._registry.get_config(mac, label)
            if cfg is None or not cfg.enabled:
                continue
            raised += self._sweep_port(master, driver, port, label, cfg)
        return raised

    def _sweep_port(self, master, driver, port, label, cfg) -> int:
        try:
            active = driver.read_events(master.ip, port.port)
        except Exception as exc:                    # never crash the sweep
            logger.warning("event sweep: %s %s read_events raised: %s",
                           master.mac, label, exc)
            return 0
        desc = self._describe(port.vendor_id, port.device_id) if port.vendor_id else None
        iodd_events = desc.events if desc else {}
        open_map = self._registry.open_codes(master.mac, label)
        active_codes = {e.code for e in active}
        time_ns = int(self._clock() * 1_000_000_000)
        raised = 0
        for e in active:
            self._pending_clear.pop((master.mac, label, e.code), None)  # reappeared
            if e.code in open_map:
                continue                            # dedupe: already open
            payload = event_to_alert(e, iodd_events.get(e.code), cfg.machine_id,
                                     cfg.type, time_ns)
            try:
                result = self._sigma.create_alert(payload)
            except Exception as exc:
                logger.warning("event raise on %s %s 0x%04X failed: %s",
                               master.mac, label, e.code,
                               getattr(exc, "status", type(exc).__name__))
                continue                            # not recorded -> retried
            alert_id = result.get("id") if isinstance(result, dict) else None
            if alert_id is not None:
                self._registry.set_open(master.mac, label, e.code, int(alert_id))
                raised += 1
        for code in open_map:                       # re-arm the disappeared
            if code not in active_codes:
                self._maybe_rearm(master.mac, label, code)
        return raised

    def _maybe_rearm(self, mac: str, label: str, code: int) -> None:
        """Re-arm a code only after it has been absent continuously for
        rearm_after seconds; a shorter gap keeps the timer running (flap
        damping). Each code's timer is independent."""
        key = (mac, label, code)
        now = self._clock()
        started = self._pending_clear.get(key)
        if started is None:
            self._pending_clear[key] = now              # start the timer
        elif now - started >= self._rearm_after:
            self._registry.clear_open(mac, label, code)  # sustained -> re-arm
            self._pending_clear.pop(key, None)
