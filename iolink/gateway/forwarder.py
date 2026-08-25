"""Deliver stored readings to SIGMA, resuming exactly where it left off.

InfluxDB is the buffer: the collector has already made every reading durable
there, so the forwarder is free to be slow, to fail, and to retry — nothing is
lost while it catches up. It reads signalled points newer than each signal's
watermark and posts them one at a time (SIGMA has no batch form), advancing a
signal's watermark ONLY for a value SIGMA accepted, so a crash or an outage
re-sends nothing and drops nothing.

SIGMA cannot be driven live — one value per request is its ceiling — so this is
deliberately paced. `backlog()` exposes how far behind SIGMA is, which is the
number the live test watches: flat means SIGMA sustains the rate, climbing means
it is capped and the pace must drop.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from iolink.gateway.influx_client import _rfc3339
from iolink.gateway.sigma_client import SigmaError

logger = logging.getLogger(__name__)


class Forwarder:
    def __init__(self, influx_source, sigma_client, registry, max_batch=200,
                 concurrency=1):
        self._influx = influx_source
        self._sigma = sigma_client
        self._registry = registry
        self._max_batch = max_batch
        # >1 sends several signals' values at once. Concurrency is ACROSS
        # signals only — each signal stays strictly in time order — so the
        # per-signal watermark keeps its "advance only on success, in order"
        # guarantee. A shared lock serialises the SQLite watermark, which one
        # connection cannot take from many threads safely.
        self._concurrency = max(1, int(concurrency))
        self._lock = threading.Lock()

    def _pending(self) -> list:
        # Start at the earliest point any signal still needs. Reading from 0
        # every time would stall once max_batch older points are all forwarded —
        # the query would keep returning them and never reach the new ones.
        since = self._registry.min_forwarded_upto()
        return self._influx.read_signalled_since(since, self._max_batch)

    def forward_once(self) -> int:
        """Forward one bounded batch. Returns the count delivered. Raises a
        SigmaError on failure — the caller applies backoff — with the watermark
        already advanced for everything SIGMA accepted before it."""
        points = self._pending()
        if self._concurrency == 1:
            return self._drain_sequential(points)
        return self._drain_concurrent(points)

    def _send_point(self, pt) -> bool:
        """Deliver one point and advance its signal's watermark, unless a
        further-ahead delivery already covered it. Returns whether it was sent.
        The lock guards the shared SQLite watermark under concurrency; it is
        uncontended (and effectively free) in the sequential path."""
        signal_id = pt["signal_id"]
        with self._lock:
            if pt["time_ns"] <= self._registry.forwarded_upto(signal_id):
                return False                      # already delivered
        self._sigma.send_value({
            "signalId": signal_id, "value": pt["value"],
            "recordedAt": _rfc3339(pt["time_ns"])})
        with self._lock:
            self._registry.set_forwarded_upto(signal_id, pt["time_ns"])
        return True

    def _drain_sequential(self, points) -> int:
        sent = 0
        for pt in points:
            # A SigmaError propagates: safe in InfluxDB, retried next run, the
            # watermark untouched for the value that failed.
            if self._send_point(pt):
                sent += 1
        return sent

    def _drain_concurrent(self, points) -> int:
        """Drain several signals at once. Each signal is handled by ONE task in
        strict time order, so its watermark never advances out of sequence; a
        failure on one signal stops only that signal and is re-raised after the
        rest finish, their accepted values already persisted."""
        by_signal: dict = {}
        for pt in points:
            by_signal.setdefault(pt["signal_id"], []).append(pt)

        counts: list = []
        errors: list = []

        def drain(items) -> None:
            for pt in sorted(items, key=lambda p: p["time_ns"]):
                try:
                    if self._send_point(pt):
                        counts.append(1)
                except SigmaError as exc:
                    errors.append(exc)
                    return                        # stop THIS signal only

        with ThreadPoolExecutor(max_workers=self._concurrency) as pool:
            list(pool.map(drain, by_signal.values()))

        if errors:
            raise errors[0]
        return len(counts)

    def backlog(self) -> int:
        """How many stored readings are still ahead of the watermarks — the
        SIGMA-lag gauge the live test watches. Zero means SIGMA is keeping up."""
        return sum(1 for pt in self._pending()
                   if pt["time_ns"] > self._registry.forwarded_upto(pt["signal_id"]))
