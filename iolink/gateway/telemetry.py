"""Runs collection and forwarding, and reports their state.

The moving parts (collector, forwarder) are pure and separately tested; this
ties them to the app's inventory and configs, and drives them. The loop itself
is deliberately thin — one-shot `collect_all_once` / `forward_once` carry all the
logic and are testable, `run_live` just calls them forever in threads.

Collection needs InfluxDB; forwarding needs InfluxDB AND SIGMA. Either config
absent leaves that half off and the feature inert, never broken.

`last_error` only ever holds a short status code (`unreachable`, `rejected`, …),
never an exception detail, so a token or password can never reach the status
endpoint through it.
"""
import logging
import threading
import time

from iolink.gateway.alarms import AlarmWatcher
from iolink.gateway.collector import Collector
from iolink.gateway.event_alarms import EventWatcher
from iolink.gateway.forwarder import Forwarder

logger = logging.getLogger(__name__)


def _code(exc: Exception) -> str:
    """A leak-proof label for an error. Client errors expose a scrubbed
    `.status`; anything else collapses to its type name — never a message that
    could carry a credential."""
    status = getattr(exc, "status", None)
    return status if isinstance(status, str) else type(exc).__name__


class TelemetryService:
    def __init__(self, inventory, registry, driver_lookup, param_service,
                 influx=None, sigma=None, alarm_registry=None,
                 event_registry=None, collect_floor=0.0, forward_pace=0.0,
                 alarm_pace=0.0, event_pace=0.0, rearm_after=30.0,
                 counter_store=None, report_interval=1.0,
                 forward_concurrency=1):
        self._inv = inventory
        self._registry = registry
        # Kept so the SIGMA-dependent halves can be rebuilt at runtime when a
        # box is paired after boot (see configure_sigma).
        self._lookup = driver_lookup
        self._params = param_service
        self._alarm_registry = alarm_registry
        self._event_registry = event_registry
        self._rearm_after = rearm_after
        self._forward_concurrency = forward_concurrency
        self._influx = influx
        self._sigma = sigma
        self._collect_floor = collect_floor    # min seconds between sweeps (0 = live)
        self._forward_pace = forward_pace       # seconds between forward runs
        self._alarm_pace = alarm_pace           # seconds between alarm sweeps
        self._event_pace = event_pace           # seconds between event sweeps
        self._last_error = ""
        self._collector = (
            Collector(inventory, registry, driver_lookup, influx, param_service,
                      counters=counter_store, report_interval=report_interval)
            if influx is not None else None)
        self._forwarder = (
            Forwarder(influx, sigma, registry, concurrency=forward_concurrency)
            if influx is not None and sigma is not None else None)
        # Alarms need SIGMA (to raise) and their own registry, but NOT InfluxDB —
        # they read the DI live, they do not buffer. So this half runs even on a
        # box with no InfluxDB, independently of collection/forwarding.
        self._alarms = (
            AlarmWatcher(inventory, alarm_registry, driver_lookup, sigma,
                         rearm_after=rearm_after)
            if sigma is not None and alarm_registry is not None else None)
        # IO-Link event alarms: SIGMA + their own registry + the IODD describe
        # (from the param service) to turn event codes into text. No InfluxDB.
        self._events = (
            EventWatcher(inventory, event_registry, driver_lookup, sigma,
                         param_service.describe, rearm_after=rearm_after)
            if sigma is not None and event_registry is not None
            and getattr(param_service, "describe", None) is not None else None)
        self._stop = threading.Event()
        self._threads: list = []
        # Which loops are already running, so a runtime reconfigure starts the
        # newly-possible ones without double-spawning the existing ones.
        self._loops: set = set()
        self._live = False

    @property
    def influx_configured(self) -> bool:
        return self._influx is not None

    @property
    def sigma_configured(self) -> bool:
        return self._sigma is not None

    def status(self) -> dict:
        out = {"influx_configured": self.influx_configured,
               "sigma_configured": self.sigma_configured,
               "last_error": self._last_error}
        if self._forwarder is not None:
            try:
                out["backlog"] = self._forwarder.backlog()
            except Exception as exc:
                out["backlog"] = None
                self._last_error = _code(exc)
        return out

    # --- one-shot (the testable core) --------------------------------------

    def collect_all_once(self) -> int:
        """One sweep across every master. A failure on one master is recorded
        and the others still run — collection must not be all-or-nothing."""
        if self._collector is None:
            return 0
        total = 0
        for master in self._inv.list_masters():
            if not self._has_published(master.mac):
                continue        # nothing published here -> don't read it (a dead
                                # or idle master would only stall the sweep)
            try:
                total += self._collector.collect_once(master.mac)
            except Exception as exc:
                self._last_error = _code(exc)
                logger.warning("collect sweep failed on %s: %s",
                               master.mac, _code(exc))
        return total

    def _has_published(self, mac: str) -> bool:
        # No registry to consult (a bare test/edge wiring) -> don't filter.
        if self._registry is None:
            return True
        return any(s.signal_id is not None
                   for s in self._registry.list_for(mac))

    def forward_once(self) -> int:
        if self._forwarder is None:
            return 0
        try:
            n = self._forwarder.forward_once()
            self._last_error = ""
            return n
        except Exception as exc:
            self._last_error = _code(exc)
            return 0

    def sweep_alarms_once(self) -> int:
        """One alarm sweep across every master. Like collection, a failure on one
        master is recorded and the others still run."""
        if self._alarms is None:
            return 0
        total = 0
        for master in self._inv.list_masters():
            try:
                total += self._alarms.sweep(master.mac)
            except Exception as exc:
                self._last_error = _code(exc)
                logger.warning("alarm sweep failed on %s: %s",
                               master.mac, _code(exc))
        return total

    def sweep_events_once(self) -> int:
        """One IO-Link event sweep across every master. A failure on one master
        is recorded and the others still run."""
        if self._events is None:
            return 0
        total = 0
        for master in self._inv.list_masters():
            try:
                total += self._events.sweep(master.mac)
            except Exception as exc:
                self._last_error = _code(exc)
                logger.warning("event sweep failed on %s: %s",
                               master.mac, _code(exc))
        return total

    # --- the live loop (thin) ----------------------------------------------

    def run_live(self) -> None:
        """Start the background threads. No-op for a half that is not configured
        — and re-entrant: configure_sigma() calls the same helper to start a loop
        that only became possible later."""
        self._live = True
        self._start_missing_loops()

    def _start_missing_loops(self) -> None:
        if not self._live:
            return                    # run_live() will start them when it runs
        for name, half, loop in (("collect", self._collector, self._collect_loop),
                                 ("forward", self._forwarder, self._forward_loop),
                                 ("alarm", self._alarms, self._alarm_loop),
                                 ("event", self._events, self._event_loop)):
            if half is not None and name not in self._loops:
                self._loops.add(name)
                self._threads.append(self._spawn(loop))

    def running_loops(self) -> set:
        """Names of the loops currently running — the observable seam for
        'did pairing actually start forwarding?'."""
        return set(self._loops)

    def configure_sigma(self, client) -> None:
        """Attach, replace, or (with None) detach SIGMA while the app runs.

        A box that boots unpaired has no forwarder, no alarm watcher and no
        event watcher; pairing must bring all three to life without a restart.
        Forwarding additionally needs InfluxDB — alarms and events do not, so a
        box with no InfluxDB still raises alerts.
        """
        self._sigma = client
        self._forwarder = (
            Forwarder(self._influx, client, self._registry,
                      concurrency=self._forward_concurrency)
            if self._influx is not None and client is not None else None)
        self._alarms = (
            AlarmWatcher(self._inv, self._alarm_registry, self._lookup, client,
                         rearm_after=self._rearm_after)
            if client is not None and self._alarm_registry is not None else None)
        self._events = (
            EventWatcher(self._inv, self._event_registry, self._lookup, client,
                         self._params.describe, rearm_after=self._rearm_after)
            if client is not None and self._event_registry is not None
            and getattr(self._params, "describe", None) is not None else None)
        self._start_missing_loops()

    def stop(self) -> None:
        self._stop.set()

    def _spawn(self, target) -> threading.Thread:
        t = threading.Thread(target=target, daemon=True)
        t.start()
        return t

    def _collect_loop(self) -> None:
        while not self._stop.is_set():
            self.collect_all_once()
            # A failure backs off; success respects the configured floor
            # (0 = as fast as the master answers).
            self._stop.wait(self._collect_floor if not self._last_error else 5.0)

    def _forward_loop(self) -> None:
        while not self._stop.is_set():
            self.forward_once()
            self._stop.wait(self._forward_pace if not self._last_error else 5.0)

    def _alarm_loop(self) -> None:
        while not self._stop.is_set():
            self.sweep_alarms_once()
            self._stop.wait(self._alarm_pace if not self._last_error else 5.0)

    def _event_loop(self) -> None:
        while not self._stop.is_set():
            self.sweep_events_once()
            self._stop.wait(self._event_pace if not self._last_error else 5.0)
