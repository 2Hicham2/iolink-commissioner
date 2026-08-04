# InfluxDB Telemetry Implementation Plan

> **For agentic workers:** implement task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Spec:** `docs/superpowers/specs/2026-07-31-influxdb-telemetry-design.md`.

**Goal:** Poll each published port through the existing drivers, write every reading to a local InfluxDB, and forward signalled readings to SIGMA.

**Architecture:** Three modules in `iolink/gateway/`. `influx_client` writes line protocol over httpx (test seam, inert without config). `collector` reads through the existing vendor drivers and writes points. `forwarder` reads points back and posts them to SIGMA, resuming from a persisted per-signal watermark. The collector never touches SIGMA; a SIGMA outage cannot stall collection.

**Tech Stack:** Python 3.11 + FastAPI + httpx + SQLite + InfluxDB (v2 write API); no new dependency (raw httpx, matching `sigma_client`).

## Global Constraints

- **InfluxDB for values, SQLite for config** — never store config in InfluxDB.
- **The app writes to a LOCAL InfluxDB only.** No central/replication awareness in code (spec §3.1).
- **The app timestamps on read** — device clocks drift (spec §6).
- **`iot_503` = empty port → skip**, never write a fake zero (spec §6, §9).
- **Never invent a unit** for a digital channel — empty unit, `kind=digital`.
- **Inert without secrets:** absent `secrets/influx.json` → collection/forwarding off, commissioning unaffected. Same contract as `secrets/sigma.json`.
- **Secrets never committed, never logged, never in an API response.** `secrets/` is git-ignored.
- Every external edge (InfluxDB HTTP, SIGMA HTTP, the vendor driver) is a test seam — the unit layer needs no hardware and no real InfluxDB.
- Run `python -m pytest` before each commit. Currently green: **394 backend / 2 skipped**.

## Reference patterns (read before starting)

- `iolink/gateway/sigma_client.py` — the client shape to mirror: `@dataclass Config`, `load_config(path) -> Config | None`, `XError(status, detail)`, a client class taking `transport=None` for httpx `MockTransport`, credentials scrubbed from errors.
- `iolink/gateway/registry.py` — the SQLite pattern for the watermark table.
- `iolink/iodd/params.py` `ParamService.read_process_data` — how a decoded value + unit is produced for a master port.
- `iolink/vendors/ifm_io.py` — how a remote-IO channel state is read.

---

### Task 1: `influx_client` — write points to InfluxDB

**Files:**
- Create: `iolink/gateway/influx_client.py`
- Test: `tests/test_influx_client.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) InfluxConfig(url, token, org, bucket)`
  - `load_config(path="secrets/influx.json") -> InfluxConfig | None` — None when absent/malformed/missing-field; never raises.
  - `InfluxError(Exception)` with `.status` and `.detail`
  - `@dataclass Point(measurement, tags: dict[str,str], value: float, time_ns: int)`
  - `line_protocol(point: Point) -> str` — a pure function (the wire format)
  - `class InfluxClient(config, transport=None)` with `write(points: list[Point]) -> None`

Implementation notes:
- `write` POSTs to `/api/v2/write?org=<org>&bucket=<bucket>&precision=ns` with
  `Authorization: Token <token>` and a body of newline-joined line-protocol lines.
- Line protocol: `measurement,tag=val,tag=val value=<float> <ns>`. Tag keys/values
  and measurement must escape spaces, commas and `=` (a port is `X02` so usually
  clean, but escape anyway). Empty-string tags are **omitted**, not written as `tag=`.
- Status mapping mirrors `sigma_client`: transport failure -> `unreachable`,
  4xx -> `rejected`, 5xx -> `influx_error`. The **token must be scrubbed** from
  every `detail` and error string.
- `write([])` is a no-op that sends nothing.

- [ ] **Step 1: Write the failing tests**

```python
import httpx
import pytest

from iolink.gateway.influx_client import (InfluxClient, InfluxConfig, InfluxError,
                                          Point, line_protocol, load_config)

CFG = InfluxConfig(url="http://localhost:8086", token="secret-tok",
                   org="acme", bucket="telemetry")


def _client(handler):
    return InfluxClient(CFG, transport=httpx.MockTransport(handler))


def _pt(**kw):
    base = dict(measurement="reading",
                tags={"master_mac": "aa", "port": "X02", "unit": "bar",
                      "kind": "analog"},
                value=3.0, time_ns=1_700_000_000_000_000_000)
    base.update(kw)
    return Point(**base)


def test_line_protocol_orders_measurement_tags_value_time():
    line = line_protocol(_pt())
    assert line.startswith("reading,")
    assert " value=3.0 1700000000000000000" in line
    assert "port=X02" in line and "unit=bar" in line


def test_an_empty_tag_is_omitted_not_written_blank():
    """A digital channel has no unit; unit= would be malformed line protocol."""
    line = line_protocol(_pt(tags={"master_mac": "aa", "port": "CH03",
                                   "unit": "", "kind": "digital"}))
    assert "unit=" not in line
    assert "kind=digital" in line


def test_write_posts_line_protocol_to_the_bucket():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["query"] = dict(request.url.params)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content.decode()
        return httpx.Response(204)

    _client(handler).write([_pt()])
    assert seen["path"] == "/api/v2/write"
    assert seen["query"]["bucket"] == "telemetry"
    assert seen["auth"] == "Token secret-tok"
    assert seen["body"].startswith("reading,")


def test_writing_nothing_sends_nothing():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(204)

    _client(handler).write([])
    assert calls["n"] == 0


def test_an_unreachable_influx_is_reported_as_such():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(InfluxError) as exc:
        _client(handler).write([_pt()])
    assert exc.value.status == "unreachable"


def test_a_rejected_write_is_reported_as_rejected():
    with pytest.raises(InfluxError) as exc:
        _client(lambda r: httpx.Response(422, text="bad line")).write([_pt()])
    assert exc.value.status == "rejected"


def test_the_token_never_reaches_an_error_message():
    def handler(request):
        return httpx.Response(500, text=f"denied for {CFG.token}")

    with pytest.raises(InfluxError) as exc:
        _client(handler).write([_pt()])
    assert CFG.token not in exc.value.detail
    assert CFG.token not in str(exc.value)


def test_a_missing_config_is_not_an_error(tmp_path):
    assert load_config(tmp_path / "nope.json") is None


def test_a_config_missing_a_field_is_rejected(tmp_path):
    p = tmp_path / "influx.json"
    p.write_text('{"url": "http://x", "token": "t"}')
    assert load_config(p) is None


def test_a_complete_config_loads(tmp_path):
    p = tmp_path / "influx.json"
    p.write_text('{"url": "http://x:8086/", "token": "t", "org": "o",'
                 ' "bucket": "b"}')
    cfg = load_config(p)
    assert cfg.bucket == "b"
    assert cfg.url == "http://x:8086"      # trailing slash trimmed
```

- [ ] **Step 2: Run and watch them fail** — `python -m pytest tests/test_influx_client.py -v`
- [ ] **Step 3: Implement** `influx_client.py`
- [ ] **Step 4: Full suite green** — `python -m pytest`
- [ ] **Step 5: Commit** — `feat(gateway): InfluxDB write client`

---

### Task 2: `collector` — read ports, write points

**Files:**
- Create: `iolink/gateway/collector.py`
- Test: `tests/test_collector.py`

**Interfaces:**
- Consumes: `InfluxClient` (Task 1), `Inventory`, `SigmaRegistry`, `driver_lookup`,
  and the same decode path `ParamService.read_process_data` uses.
- Produces:
  - `class Collector(inventory, registry, driver_lookup, influx, param_service, clock=time.time)`
  - `collect_once(mac) -> int` — reads every publishable port/channel of one master,
    writes their points in one `influx.write(...)`, returns the count written.

Implementation notes:
- For each port of the master: analog (IO-Link master port) uses the existing
  decode to get a numeric value + unit; digital (remote-IO channel) reads the
  channel state as `1.0`/`0.0` with empty unit and `kind="digital"`.
- `signal_id` tag is taken from the registry when the port is published, omitted
  otherwise (an unpublished port is still recorded — spec §5).
- **`iot_503` → skip that port**, do not write a point (spec §6).
- **Timestamp = `int(clock() * 1e9)`** at read time (`clock` injected for tests).
- One port raising `DriverError` (other than 503) is logged and skipped; the
  sweep continues.
- The value must reuse the SAME decode as the Mesure strip — do not re-implement
  scaling. Depend on `param_service` (or a thin shared helper) so a PN7070 reads
  `3.0`, not `300`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from iolink.gateway.collector import Collector


def test_an_analog_port_is_written_with_its_decoded_value_and_unit(env):
    env.pdin["X02"] = 300            # raw; gradient 0.01 -> 3.0 bar
    n = env.collector.collect_once("aa")
    pt = env.influx.written_for("X02")
    assert pt.value == 3.0
    assert pt.tags["unit"] == "bar"
    assert pt.tags["kind"] == "analog"
    assert n == 1


def test_a_digital_channel_is_written_as_one_or_zero_without_a_unit(env_digital):
    env_digital.channels["CH03"] = True
    env_digital.collector.collect_once("bb")
    pt = env_digital.influx.written_for("CH03")
    assert pt.value == 1.0
    assert pt.tags["unit"] == ""
    assert pt.tags["kind"] == "digital"


def test_a_published_port_carries_its_signal_id(env):
    env.registry.upsert(_sig(port="X02", signal_id=42))
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").tags["signal_id"] == "42"


def test_an_empty_port_is_skipped_not_written_as_zero(env):
    env.raise_503("X02")
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02") is None


def test_the_app_sets_the_timestamp(env):
    env.clock_value = 1_700.0
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").time_ns == 1_700_000_000_000


def test_one_bad_port_does_not_stop_the_sweep(env):
    env.raise_error("X02")           # a non-503 driver error
    env.pdin["X05"] = 100
    env.collector.collect_once("aa")
    assert env.influx.written_for("X05") is not None
```

- [ ] **Step 2: Run and watch them fail** (build the `env` fixture: fake influx
      recording points, fake driver, real Inventory + SigmaRegistry on tmp dbs)
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(gateway): collect readings into InfluxDB`

---

### Task 3: `forwarder` — InfluxDB → SIGMA

**Files:**
- Create: `iolink/gateway/forwarder.py`
- Modify: `iolink/gateway/registry.py` (add the watermark table + accessors)
- Test: `tests/test_forwarder.py`, extend `tests/test_sigma_registry.py`

**Interfaces:**
- Consumes: an influx read source, `SigmaClient`, the registry watermark.
- Produces:
  - `SigmaRegistry.forwarded_upto(signal_id) -> int` and
    `set_forwarded_upto(signal_id, time_ns)` — persisted per-signal watermark
    (spec §7, per-signal granularity resolves open question §13.3).
  - `class Forwarder(influx_source, sigma_client, registry, max_batch=200)`
  - `forward_once() -> int` — reads signalled points newer than each signal's
    watermark, posts them to SIGMA, advances the watermark only on success;
    returns the count forwarded.

Implementation notes:
- Only points with a `signal_id` are forwarded; unpublished readings stay in
  InfluxDB until their port is published.
- **The watermark advances only for values SIGMA accepted.** A failed
  `send_value` stops that signal's progress and the point is retried next run —
  the value is safe in InfluxDB (spec §7).
- A SIGMA failure raises out of `forward_once` after recording partial progress;
  the caller applies backoff. One value per request (spec §5) — `max_batch`
  caps a single run so a post-outage catch-up does not flood SIGMA.
- `recordedAt` = the point's InfluxDB timestamp in ISO-8601, so a late value
  lands at its measured moment.

- [ ] **Step 1: Write the failing tests**

```python
def test_only_signalled_points_are_forwarded(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.influx.add(signal_id=None, value=9.0, time_ns=100)   # unpublished
    fwd.forward_once()
    assert [c["signalId"] for c in fwd.sigma.sent] == [42]


def test_a_value_carries_its_measured_time_as_recorded_at(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=1_700_000_000_000_000_000)
    fwd.forward_once()
    assert fwd.sigma.sent[0]["recordedAt"].startswith("2023-11-14")


def test_the_watermark_advances_only_on_success(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.forward_once()
    assert fwd.registry.forwarded_upto(42) == 100


def test_a_failed_send_does_not_advance_the_watermark(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.sigma.fail = True
    with pytest.raises(Exception):
        fwd.forward_once()
    assert fwd.registry.forwarded_upto(42) == 0


def test_a_second_run_does_not_resend_forwarded_values(fwd):
    fwd.influx.add(signal_id="42", value=3.0, time_ns=100)
    fwd.forward_once()
    fwd.sigma.sent.clear()
    fwd.forward_once()
    assert fwd.sigma.sent == []


def test_a_run_is_capped_to_max_batch(fwd_small_batch):
    for t in range(10):
        fwd_small_batch.influx.add(signal_id="42", value=1.0, time_ns=t + 1)
    assert fwd_small_batch.forward_once() == 3      # max_batch=3
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(gateway): forward readings to SIGMA from InfluxDB`

---

### Task 4: Wire into the app + status endpoint

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_influx.py`

**Interfaces:**
- Produces: `GET /api/telemetry/status` → `{influx_configured, sigma_configured, last_error}`.
- The collector and forwarder run as background tasks **only when both configs
  exist**; absent config leaves them off and the endpoint says so.

Implementation notes:
- Follow how `create_app` builds `param_svc`/`iodd_store` (api.py:88-102). Build
  the influx client and collector/forwarder from `load_config`, guarded by the
  config being present.
- **This is the only task touching process lifecycle.** Keep the loop trivial: a
  background task per master that calls `collect_once` on the interval, and one
  that calls `forward_once`; both swallow-and-log so a transient error does not
  kill the loop. Open question §13.2 (in-process vs separate workers) is resolved
  in favour of in-process for P1.
- Never place `token`/credentials in the status response.

- [ ] **Step 1: Write the failing tests**

```python
def test_status_without_config_reports_unconfigured(client):
    r = client.get("/api/telemetry/status")
    assert r.status_code == 200
    assert r.json()["influx_configured"] is False


def test_status_never_leaks_a_token(client):
    assert "token" not in client.get("/api/telemetry/status").text.lower()
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(api): telemetry status; run collector and forwarder`

---

### Task 5: Live validation — BLOCKED on secrets

**Requires `secrets/influx.json` and `secrets/sigma.json`, which Hicham creates.**
Do not ask for tokens in chat; do not invent them.

- [ ] **Step 1:** With a real local InfluxDB, run the collector against the real
      AL1590/AL4042; confirm points land in the bucket with correct value+unit.
- [ ] **Step 2:** Confirm the `iot_503` skip on a physically empty port.
- [ ] **Step 3:** Run the forwarder into the real SIGMA account; confirm values
      appear on the right signal and the watermark resumes across a restart.
- [ ] **Step 4:** Pull the SIGMA link mid-run; confirm values accumulate in
      InfluxDB and forward after it returns — nothing lost.
- [ ] **Step 5 (the SIGMA-cap test):** Run the collector LIVE at the client's
      real signal count and watch the forwarder's backlog metric. Flat/near-zero
      → SIGMA sustains the rate, no problem. Climbing and never draining →
      SIGMA is capped at this rate; record the sustainable rate and set the
      forwarder's pace to it. This is the measured answer to "is the cap a real
      problem?" — do not assume either way before this test.
- [ ] **Step 6:** Append a dated entry to `JOURNAL.md`, newest first, recording
      the InfluxDB write throughput, the measured SIGMA sustainable rate (Step 5),
      and the open-question resolutions (§13.1 library choice, §13.2 process
      model).
- [ ] **Step 6: Commit** — `docs: journal InfluxDB telemetry live validation`
