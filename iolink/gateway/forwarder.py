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

from iolink.gateway.influx_client import _rfc3339
from iolink.gateway.sigma_client import SigmaError

logger = logging.getLogger(__name__)


class Forwarder:
    def __init__(self, influx_source, sigma_client, registry, max_batch=200):
        self._influx = influx_source
        self._sigma = sigma_client
        self._registry = registry
        self._max_batch = max_batch

    def _pending(self) -> list:
        # Start at the earliest point any signal still needs. Reading from 0
        # every time would stall once max_batch older points are all forwarded —
        # the query would keep returning them and never reach the new ones.
        since = self._registry.min_forwarded_upto()
        return self._influx.read_signalled_since(since, self._max_batch)

    def forward_once(self) -> int:
        """Forward one bounded batch. Returns the count delivered. Raises the
        SigmaError on the first failure — the caller applies backoff — with the
        watermark already advanced for everything sent before it."""
        # Per-signal filtering below drops anything a further-ahead signal has
        # already delivered.
        points = self._pending()
        sent = 0
        for pt in points:
            signal_id = pt["signal_id"]
            if pt["time_ns"] <= self._registry.forwarded_upto(signal_id):
                continue                          # already delivered
            try:
                self._sigma.send_value({
                    "signalId": signal_id, "value": pt["value"],
                    "recordedAt": _rfc3339(pt["time_ns"])})
            except SigmaError:
                # Safe in InfluxDB; stop here and let the caller back off. The
                # watermark is untouched for this value, so it retries next run.
                raise
            self._registry.set_forwarded_upto(signal_id, pt["time_ns"])
            sent += 1
        return sent

    def backlog(self) -> int:
        """How many stored readings are still ahead of the watermarks — the
        SIGMA-lag gauge the live test watches. Zero means SIGMA is keeping up."""
        return sum(1 for pt in self._pending()
                   if pt["time_ns"] > self._registry.forwarded_upto(pt["signal_id"]))
