"""Write readings to a local InfluxDB. Knows nothing about IO-Link.

The app writes to a LOCAL InfluxDB only — always reachable, so the write is
durable before any network is involved and InfluxDB doubles as the buffer for
the SIGMA forwarder. Whether that instance replicates up to a central one is a
deployment concern handled by InfluxDB, never by this code.

Mirrors sigma_client: a config loaded from a git-ignored secrets file (None when
absent, so the feature is inert rather than broken), an injectable transport for
tests, and a token scrubbed from every message this module produces.
"""
import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0
_WRITE = "/api/v2/write"
_QUERY = "/api/v2/query"
_MEASUREMENT = "reading"


@dataclass(frozen=True)
class InfluxConfig:
    url: str
    token: str
    org: str
    bucket: str


@dataclass
class Point:
    measurement: str
    tags: dict          # str -> str; empty-string values are omitted
    value: float        # the single field
    time_ns: int        # app-set, nanosecond precision


class InfluxError(Exception):
    def __init__(self, status: str, detail: str = ""):
        super().__init__(f"{status}: {detail}" if detail else status)
        self.status = status
        self.detail = detail


def load_config(path="secrets/influx.json") -> InfluxConfig | None:
    """The stored InfluxDB config, or None for absent/malformed/incomplete.

    None means the telemetry feature is inert — a box that only commissions
    hardware has no InfluxDB, and that is a normal state, not a failure.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        return InfluxConfig(url=str(data["url"]).rstrip("/"),
                            token=str(data["token"]), org=str(data["org"]),
                            bucket=str(data["bucket"]))
    except (KeyError, TypeError):
        logger.warning("influx config at %s is missing required fields", path)
        return None


def _rfc3339(time_ns: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(time_ns / 1e9, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_flux_csv(text: str) -> list:
    """Parse InfluxDB's annotated-CSV query response into forwardable rows.

    Flux returns a header row naming the columns, then data rows; `_time` is
    RFC3339, `_value` the reading, and `signal_id` a tag column. Only the
    columns we need are read, by name, so column order does not matter.
    """
    import csv
    from datetime import datetime

    out = []
    reader = csv.reader(line for line in text.splitlines() if line.strip())
    header = None
    for row in reader:
        if row and row[0].startswith("#"):        # annotation lines
            continue
        if header is None:
            header = {name: i for i, name in enumerate(row)}
            continue
        try:
            value = float(row[header["_value"]])
            signal_id = int(row[header["signal_id"]])
            t = row[header["_time"]].replace("Z", "+00:00")
            time_ns = int(datetime.fromisoformat(t).timestamp() * 1e9)
        except (KeyError, ValueError, IndexError):
            continue
        out.append({"signal_id": signal_id, "value": value, "time_ns": time_ns})
    return out


def _escape(text: str) -> str:
    """Escape a measurement name or tag key/value for line protocol: spaces,
    commas and equals signs are structural and must be backslashed."""
    return text.replace("\\", "\\\\").replace(" ", "\\ ") \
               .replace(",", "\\,").replace("=", "\\=")


def line_protocol(point: Point) -> str:
    """`measurement,tag=val,... value=<float> <ns>`.

    An empty-string tag is OMITTED, never written as `tag=`: a digital channel
    has no unit, and a bare `unit=` is malformed line protocol that InfluxDB
    rejects.
    """
    prefix = _escape(point.measurement)
    tags = "".join(f",{_escape(k)}={_escape(v)}"
                   for k, v in point.tags.items() if v != "")
    return f"{prefix}{tags} value={float(point.value)} {int(point.time_ns)}"


class InfluxClient:
    def __init__(self, config: InfluxConfig, transport=None):
        import httpx
        self._cfg = config
        self._httpx = httpx
        self._client = httpx.Client(base_url=config.url, timeout=_TIMEOUT,
                                    transport=transport)

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _scrub(self, text: str) -> str:
        if self._cfg.token and self._cfg.token in text:
            return text.replace(self._cfg.token, "***")
        return text

    def write(self, points: list) -> None:
        if not points:
            return
        body = "\n".join(line_protocol(p) for p in points)
        try:
            res = self._client.post(
                _WRITE,
                params={"org": self._cfg.org, "bucket": self._cfg.bucket,
                        "precision": "ns"},
                headers={"Authorization": f"Token {self._cfg.token}"},
                content=body.encode("utf-8"))
        except self._httpx.HTTPError as exc:
            raise InfluxError("unreachable", self._scrub(str(exc))) from exc
        if res.status_code >= 500:
            raise InfluxError("influx_error", self._scrub((res.text or "")[:300]))
        if res.status_code >= 400:
            raise InfluxError("rejected", self._scrub((res.text or "")[:300]))

    def read_signalled_since(self, after_ns: int, limit: int) -> list:
        """Signalled readings written after `after_ns`, oldest first.

        The forwarder's source: only points that carry a signal_id (an
        unpublished reading has nowhere to go in SIGMA) and are newer than the
        watermark. Returns dicts {signal_id:int, value:float, time_ns:int}.
        """
        start = _rfc3339(after_ns + 1)          # exclusive lower bound
        flux = (f'from(bucket:"{self._cfg.bucket}")\n'
                f'  |> range(start: {start})\n'
                f'  |> filter(fn: (r) => r._measurement == "{_MEASUREMENT}")\n'
                f'  |> filter(fn: (r) => r._field == "value")\n'
                f'  |> filter(fn: (r) => r.signal_id != "")\n'
                f'  |> sort(columns: ["_time"])\n'
                f'  |> limit(n: {int(limit)})')
        try:
            res = self._client.post(
                _QUERY, params={"org": self._cfg.org},
                headers={"Authorization": f"Token {self._cfg.token}",
                         "Content-Type": "application/vnd.flux",
                         "Accept": "application/csv"},
                content=flux.encode("utf-8"))
        except self._httpx.HTTPError as exc:
            raise InfluxError("unreachable", self._scrub(str(exc))) from exc
        if res.status_code >= 500:
            raise InfluxError("influx_error", self._scrub((res.text or "")[:300]))
        if res.status_code >= 400:
            raise InfluxError("rejected", self._scrub((res.text or "")[:300]))
        return _parse_flux_csv(res.text or "")
