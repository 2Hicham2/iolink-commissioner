# AutoDriver (self-describing IoT-Core) — design

**Date:** 2026-07-13
**Status:** approved (brainstorm) → ready for implementation plan

## Goal

Add a **self-describing driver** that configures IoT-Core (REST/HTTP-JSON) IO-Link
devices by **introspecting the device's own API tree** at runtime — no per-model
code. One `AutoDriver` should handle every ifm / netX IoT-Core device (IO-Link
masters *and* remote-IO modules) with zero new files per model.

**Real-world success criterion:** the app, using the AutoDriver, introspects the
live **ifm AL4042 at 192.168.1.250**, reports its channels, and reads/writes a
channel setting — with no AL4042-specific code paths.

## Scope

**In (this slice):**
- IoT-Core HTTP (REST/JSON) transport only — protocol #1.
- Two tree shapes: **IO-Link master** (`/iolinkmaster/port[N]/...`) and
  **remote-IO** (`/io/port[N]/pin{2,4}/...`).
- Read ports/channels + write mode/name (+ the remote-IO channel settings),
  matching the existing `VendorDriver` interface.

**Out (deferred, designed to bolt on later):**
- **OPC UA** (protocol #2) — a sibling strategy behind the same probe cascade.
- **Security** — SSL + JWT/OAuth as a FastAPI middleware/dependency layer.
- **Streaming / messaging / Observer** — the live-monitoring (telemetry) feature.
- Modbus / EtherNet-IP / PROFINET-records (the "needs a map" bucket).

## Architecture

New files under `iolink/vendors/`:

- **`profile.py` → `DeviceProfile`** (dataclass, immutable): what a detector emits.
  Fields: `kind` ("iolink_master" | "remote_io"), `port_count`, `capabilities: dict`,
  and **resolved endpoint templates** (e.g. `mode_path = "/iolinkmaster/port[{i}]/mode"`).
  Knows *how* to address this specific device but holds no I/O.

- **`detectors.py`** — pure functions `detect(tree: dict) -> DeviceProfile | None`.
  Two to start: `detect_iolink_master`, `detect_remote_io`. Ordered; first match wins.
  Pure = trivially unit-testable against recorded tree fixtures.

- **`auto.py` → `AutoDriver`** — implements the existing `VendorDriver` protocol
  (`capabilities / probe / read_ports / write_port_name / write_port_unit /
  write_port_mode`). Owns the lifecycle: fetch tree → run detectors → cache the
  `DeviceProfile` per-IP → serve reads/writes from it.

**Reused, not rebuilt:** the existing `iot_request()` transport in
`iolink/vendors/base.py` (httpx POST + JSON, retries). No new HTTP code.

## Data flow

```
probe(ip):
    tree = iot_request(ip, "gettree")          # ask the device to describe itself
    profile = first non-None of [detect_iolink_master(tree), detect_remote_io(tree)]
    if profile is None: return None            # not us → registry falls back to Generic
    cache[ip] = profile
    return profile.port_count

read_ports(ip):
    p = cache[ip] (or re-probe)
    for i in 1..p.port_count: read via p's discovered endpoints (mode, productname, ...)

write_port_mode(ip, port, mode):
    p = cache[ip]; call setdata on p.mode_path.format(i=port) with the mapped value

capabilities():
    DERIVED from the profile — e.g. profile has a mode setdata endpoint
    -> {"can_write_mode": true}; absent -> false (UI greys it out).
```

## Design principles applied (only where they earn it)

- **SOLID** — `VendorDriver` = interface segregation + dependency inversion;
  new detectors/drivers = open/closed; each detector = single responsibility.
- **Factory** — `get_driver("auto")` returns `AutoDriver`; the detector list is the
  strategy factory.
- **Decorator** — cross-cutting concerns as wrapping drivers: `CachingDriver`,
  `RetryDriver` (compose around any `VendorDriver`, incl. AutoDriver). Optional,
  additive.
- **Caching** — `DeviceProfile` (and the raw `gettree`) cached per-IP; invalidated
  on error / explicit refresh.
- **Idempotency** — port-config writes are safe to repeat (set mode=IO-Link twice
  = same state); `setdata` retries are already idempotent.
- **Targeted multithreading** — `ThreadPoolExecutor` only for concurrent
  hardware I/O (probing many masters during a scan), as liveness/blink already do.
- **DI over Singleton** — single Inventory/catalog via FastAPI app-state/DI, not a
  global singleton.

## Selection (registry)

- `get_driver("auto")` → `AutoDriver()`.
- Catalog entries for netX/IoT-Core devices set `driver: "auto"`. The AL4042 entry
  can point at `"auto"` to exercise it live.
- Existing `"ifm"` / `"ifm_io"` entries are untouched → **zero regression** to
  current tested behavior.
- `AutoDriver.probe()` returning `None` (no detector match) lets the registry fall
  back to `GenericDriver` — graceful.

## Error handling

- `gettree` unreachable → `DriverError("unreachable_<cause>")` (existing pattern).
- No detector matches → `probe` returns `None` (not an error; fallback).
- `setdata`/`getdata` non-200 → `DriverError("iot_<code>")` (existing pattern).
- Cache miss on read/write → re-probe once, then serve or error.

## Testing (TDD)

- **Detectors** (bulk of tests) — pure functions over recorded tree fixtures:
  - `tests/fixtures/tree_al4042.json` — captured live from the real AL4042.
  - `tests/fixtures/tree_al1350.json` — synthesized IO-Link-master tree (no device
    on hand), following the documented `/iolinkmaster/port[N]/...` convention.
  - Assert: correct `kind`, `port_count`, `capabilities`, endpoint templates.
- **AutoDriver** — against a fake `iot_request` returning those fixtures
  (deterministic, no hardware): read_ports shape, write path selection, capability
  derivation, fallback-to-None on an unknown tree.
- **Live opt-in test** — `@pytest.mark.hardware` hitting the real AL4042 at
  `192.168.1.250` (skipped in CI / when unreachable). This is the real-world proof.

## Deferred seams (so later work is a bolt-on, not a rewrite)

- **OPC UA**: add `detect_*` over an OPC UA browse result + an `OpcUaClient`; the
  probe cascade tries REST first, OPC UA second (REST preferred: simpler, no
  session, already implemented; capability-aware — OPC UA wins if REST is
  unrecognized).
- **Security**: FastAPI dependency/middleware wrapping endpoints (JWT), SSL at the
  server/proxy — no driver changes.
- **Monitoring**: Observer over device state + SSE/WebSocket stream + MQTT ingest.

## Open questions

None blocking. (Protocol-preference default = REST-first, capability-aware; can be
made configurable later.)
