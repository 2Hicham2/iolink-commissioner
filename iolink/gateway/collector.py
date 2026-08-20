"""Poll each port on a timer and write its reading to InfluxDB.

This is the heartbeat: it turns "the app can read a sensor" into "the app is
reading every sensor, continuously". Two shapes of value fall out of the two
device kinds — an IO-Link master port yields a decoded number with a unit, a
remote-IO channel yields a digital 0/1 — and both land as points.

The analog value comes through the SAME decode the live Mesure strip uses
(ParamService.read_process_data), never a re-implementation of the IODD scaling:
a PN7070 must reach InfluxDB as 3.0 bar, not the raw 300.

The collector writes ONLY to InfluxDB. Forwarding to SIGMA is a separate concern
(the forwarder), so a SIGMA outage can never stall collection.
"""
import logging
import time

from iolink.gateway.influx_client import Point
from iolink.iodd.params import ParamError

logger = logging.getLogger(__name__)

_MEASUREMENT = "reading"
# Statuses that mean "this port cannot be telemetered yet" — an empty port, or
# one without the IODD/identity needed to decode it. Expected, not errors: they
# are skipped quietly rather than logged as failures on every sweep.
_SKIP_QUIETLY = {"no_device", "no_iodd", "no_identity", "pdin_unsupported",
                 "isdu_unsupported"}


def designation(kind: str, port: int) -> str:
    """The app's port label, and half of a SIGMA dedupe key once published:
    X01..X08 for an IO-Link M12 port, CH01..CH16 for a remote-IO channel."""
    return f"CH{port:02d}" if kind == "remote_io" else f"X{port:02d}"


class Collector:
    def __init__(self, inventory, registry, driver_lookup, influx,
                 param_service, clock=time.time, counters=None,
                 report_interval=1.0):
        self._inv = inventory
        self._registry = registry
        self._lookup = driver_lookup
        self._influx = influx
        self._params = param_service
        self._clock = clock
        # Optional: turns a published Comptage channel's bit into a running edge
        # count. None -> every digital port stays raw 0/1.
        self._counters = counters
        # (value, wrote_at) of the last digital point written per (mac, label).
        # A digital port re-written every fast sweep would flood the
        # one-value-per-request forwarder, so emit a point only when the value
        # changed AND at most once per report_interval. A counter keeps bumping
        # every sweep (exact), but its running total is reported at this bounded
        # cadence — SIGMA gets e.g. 100 then 108, never the flood in between.
        self._last_digital: dict = {}
        self._report_interval = report_interval

    @staticmethod
    def _sid(sig) -> str:
        # Empty, not absent: an unpublished port is still recorded, it just
        # cannot be forwarded until it has a signal (spec 5). The forwarder keys
        # on this tag being non-empty — and a draft (signal_id None) must read as
        # empty, never the string "None".
        return str(sig.signal_id) if sig and sig.signal_id is not None else ""

    def _signal_id(self, mac: str, label: str) -> str:
        return self._sid(self._registry.get(mac, label))

    def _analog_points(self, master, time_ns: int) -> list:
        points = []
        for port in self._inv.list_ports(master.mac):
            if port.mode != "IO-Link":
                continue
            try:
                result = self._params.read_process_data(master.mac, port.port)
            except ParamError as exc:
                if exc.status not in _SKIP_QUIETLY:
                    logger.warning("collect: %s %s unreadable: %s",
                                   master.mac, port.port, exc.status)
                continue
            except Exception as exc:                       # never fail a sweep
                logger.warning("collect: %s %s raised: %s",
                               master.mac, port.port, exc)
                continue

            row = _measurement_row(result.get("values", []))
            if row is None:
                continue
            label = designation(master.kind, port.port)
            points.append(Point(
                measurement=_MEASUREMENT,
                tags={"master_mac": master.mac, "port": label,
                      "signal_id": self._signal_id(master.mac, label),
                      "unit": row.get("unit_symbol", "") or "", "kind": "analog"},
                value=float(row["value"]), time_ns=time_ns))
        return points

    def _digital_points(self, master, time_ns: int) -> list:
        driver = self._lookup(master.driver, master.ip)
        try:
            channels = driver.read_ports(master.ip)
        except Exception as exc:
            logger.warning("collect: %s read_ports raised: %s", master.mac, exc)
            return []
        points = []
        for ch in channels:
            if ch.value not in ("High", "Low"):
                continue
            label = designation(master.kind, ch.port)
            sig = self._registry.get(master.mac, label)
            is_high = ch.value == "High"
            # A published Comptage signal reports a CUMULATIVE edge count
            # (pieces) — the collector sees pulses the slow forward-to-SIGMA
            # cadence would miss. Anything else stays a 0/1 state.
            if (self._counters is not None and sig is not None
                    and sig.signal_id is not None and sig.type == "Comptage"):
                # Always bump (edge detection must see every sweep); the count
                # only changes on a rising edge. Scale only the pulses since the
                # last retune, anchored at (base_raw, base_value), so a live
                # multiplier change stays continuous in SIGMA rather than
                # rescaling the whole history into a phantom jump.
                raw = float(self._counters.bump(master.mac, label, is_high))
                value = (sig.mult_base_value
                         + (raw - sig.mult_base_raw) * sig.multiplier)
            else:
                value = 1.0 if is_high else 0.0
            key = (master.mac, label)
            last = self._last_digital.get(key)
            if last is not None:
                lval, wrote_at = last
                if value == lval:
                    continue                      # unchanged -> nothing to report
                if self._clock() - wrote_at < self._report_interval:
                    continue                      # too soon; latest total goes next window
            self._last_digital[key] = (value, self._clock())
            points.append(Point(
                measurement=_MEASUREMENT,
                tags={"master_mac": master.mac, "port": label,
                      "signal_id": self._sid(sig),
                      "unit": "", "kind": "digital"},
                value=value, time_ns=time_ns))
        return points

    def collect_once(self, mac: str) -> int:
        """Read every readable port of one master, write their points in one
        InfluxDB write, and return how many were written."""
        master = self._inv.get(mac)
        if master is None or not master.ip:
            return 0
        # One moment for the whole sweep. The app sets the time because device
        # clocks drift and are often unset (spec 6).
        time_ns = int(self._clock() * 1_000_000_000)
        if master.kind == "remote_io":
            points = self._digital_points(master, time_ns)
        else:
            # A master carries both kinds: analog IO-Link ports AND its own DI
            # ports (Pin 4 DI). IO-Link ports read valueless in read_ports, so
            # the digital pass emits only the DI ports — no double-count.
            points = (self._analog_points(master, time_ns)
                      + self._digital_points(master, time_ns))
        self._influx.write(points)
        return len(points)


def _measurement_row(rows: list):
    """The port's primary numeric reading. Process data can carry switch bits
    alongside the measurement (the PN7070 has two); the measurement is the first
    non-boolean row that decoded cleanly."""
    for row in rows:
        if row.get("error"):
            continue
        if row.get("kind") == "BooleanT":
            continue
        if row.get("value") is None:
            continue
        return row
    return None
