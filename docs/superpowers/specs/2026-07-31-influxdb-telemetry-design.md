# InfluxDB telemetry — design

**Date:** 2026-07-31
**Status:** approved (brainstormed with Hicham), not implemented
**Amends:** `2026-07-28-sigma-edge-gateway-design.md` §7.1 (P2) and §7.3. The
store-and-forward SQLite queue described there is **replaced** by a local
InfluxDB; the rest of that spec (P1 SIGMA connector, P3 PLC ingress, P4
supervision) stands.

---

## 1. What this changes

The gateway spec buffered telemetry in a SQLite queue and drained it to SIGMA
one value at a time. The client uses **InfluxDB**, which is built for exactly
this. So the design changes shape:

- **Sensor values go to a local InfluxDB.** It is the historian and, because it
  is local and always reachable, it is also the buffer.
- **SIGMA is fed from InfluxDB**, not from a separate queue.

The SQLite queue, its rate cap and its retention cap are all deleted — InfluxDB
provides durability, batched writes and retention policies natively.

## 2. The two stores, and why both

| Store | Holds | Shape | Location |
|---|---|---|---|
| **InfluxDB** | sensor values over time | time-series | local on the edge box |
| **SQLite** (existing) | inventory, ports, port→signalId registry, IODDs, machineId | relational lookup | local on the edge box |

They hold different shapes of data. A reading is a timestamped measurement; the
registry is a key lookup (`"which signalId is X02?"`). Forcing config into
InfluxDB makes those lookups awkward; forcing values into SQLite rebuilds a worse
InfluxDB. Each store keeps what it is good at.

**SIGMA has its own database in the cloud.** The edge never provisions storage
there — it only pushes signals through the SIGMA API. Neither InfluxDB nor SQLite
exists on SIGMA's side.

## 3. The three facts this design is built on

**3.1 The app writes to a LOCAL InfluxDB only.** Whether that instance stands
alone or replicates up to a central InfluxDB is a **deployment decision**,
handled by InfluxDB's own replication and invisible to app code. This keeps the
"local vs central" question — undecided — out of the codebase entirely. The app
targets an InfluxDB URL from config; that it is local is the only assumption.

**3.2 Local InfluxDB is the buffer.** A reading is durable the moment it is
written locally, before any network is involved. If SIGMA or the internet is
down, values accumulate in InfluxDB and the forwarder catches up later. There is
no separate outbound queue to build, cap or expire.

**3.3 A value's shape depends on the device.** An IO-Link master port yields a
decoded number with a unit (`3.00 bar`); a remote-IO channel yields a digital
state (`0`/`1`, no engineering unit — the driver raises on a unit request). Both
are written; the measurement schema (§5) carries the difference.

## 4. Architecture

Extends `iolink/gateway/`. Nothing in discovery, the vendor drivers, the
classifier, port config, or the P1 SIGMA connector is modified.

```
   masters / modules          THE EDGE BOX (the app)
   (app polls them)   ┌───────────────────────────────────────┐
        │             │  collector ── writes ──►  InfluxDB      │
        └─────────────┼──►(reads via existing     (local:       │
                      │    vendor drivers,        historian +    │
                      │    decodes via IODD)      buffer)        │
                      │                              │           │
                      │                     forwarder│reads      │
                      │                              ▼           │
                      │   registry (SQLite): port → signalId ────┼──► SIGMA
                      └───────────────────────────────────────┘   (cloud, own DB)
```

### Modules (new)

| Module | Responsibility |
|---|---|
| `gateway/influx_client.py` | Write points to InfluxDB. Knows the line protocol and nothing about IO-Link. Test seam like `sigma_client`. |
| `gateway/collector.py` | Polls each published port/channel via the existing vendor driver, builds a measurement, writes it to InfluxDB. |
| `gateway/forwarder.py` | Reads recent points from InfluxDB and pushes them to SIGMA as `signal-values`, tracking how far it has forwarded. |

`influx_client` mirrors `sigma_client`'s shape: config loaded from a git-ignored
secrets file, a client class with an injectable transport, an `InfluxError` with
a `.status`, and a `load_config` that returns `None` when the file is absent so
the feature is inert rather than broken.

**Structural rule:** the collector only writes to InfluxDB. It never talks to
SIGMA. Forwarding is a separate concern reading from InfluxDB, so a SIGMA outage
cannot stall collection, and a second egress (a client's own Grafana reads
InfluxDB directly) needs no collector change.

## 5. InfluxDB schema

One measurement, `reading`:

| Element | Kind | Example | Notes |
|---|---|---|---|
| `master_mac` | tag | `00:02:01:00:00:AA` | indexed; identifies the master |
| `port` | tag | `X02` / `CH03` | the app's designation |
| `signal_id` | tag | `42` | present once published; the forwarder's key |
| `unit` | tag | `bar` | empty for a digital channel |
| `kind` | tag | `analog` / `digital` | drives how the value is read |
| `value` | field (float) | `3.00` | a digital channel writes `0.0`/`1.0` |
| _time_ | timestamp | `2026-07-31T09:12:04Z` | **set by the app on read** (§6) |

Tags are low-cardinality (mac, port, unit, kind, signalId) so InfluxDB indexes
them well; `value` is the only field. A port with no `signal_id` yet is still
recorded — it is a real measurement, just not forwardable until published.

Retention is an InfluxDB **retention policy** on the bucket, set at deployment,
not enforced in app code.

## 6. The collector

- **Live by default.** The loop reads every port, writes the points, and reads
  again, paced only by how fast the master answers — the interval is a
  configurable *floor* per master (default **0**, i.e. as fast as practical), so
  a slow process value can be throttled but the normal case is continuous.
- **Live is real only to InfluxDB.** Influx absorbs the write rate and Grafana
  renders it near-real-time. SIGMA cannot: its API is one value per request
  (gateway spec §5), so the forwarder (§7) delivers to SIGMA at a sustainable
  pace, draining from InfluxDB. Nothing is lost — SIGMA simply lags the live
  InfluxDB view. This ceiling is SIGMA's API shape, not a limit of this design.
- Where the driver supports it, one sweep reads all ports in a single request
  (`getdatamulti`) rather than one HTTP call per port, so live polling does not
  multiply load on the master.
- Reads through the **existing vendor driver**: `read_process_data` decoded via
  the IODD for a master port, the channel state for a remote-IO module. This is
  the same read path the live Mesure strip already uses — proven code.
- **The app timestamps on read.** Device clocks drift and are often unset, so the
  measurement time is the edge's clock at the moment of the read, carried into
  InfluxDB and later into SIGMA's `recordedAt` so a late-forwarded value still
  lands at the moment it was measured.
- A port that reads `iot_503` (nothing connected) is **skipped**, not written as
  zero — an empty port has no measurement, and a zero would be a lie the KPI
  layer cannot tell from a real zero.
- One unreadable port never stops the sweep; it is logged and the next port is
  polled.

## 7. The forwarder

- Reads points from InfluxDB that (a) have a `signal_id` and (b) are newer than
  the last-forwarded timestamp, and posts each to SIGMA `POST signal-values`
  with `{signalId, value, recordedAt}`.
- **Idempotent by timestamp.** The last successfully forwarded time is persisted
  (per signal) in SQLite; on restart the forwarder resumes from there rather than
  re-sending. Duplicates are avoided by never advancing the marker past a value
  SIGMA did not accept.
- On a SIGMA failure it stops advancing and retries with backoff. Because the
  values are safe in InfluxDB, "retry later" loses nothing.
- One value per request is SIGMA's limit (gateway spec §5); the forwarder paces
  itself so a large catch-up after an outage does not flood SIGMA.

## 8. Configuration & secrets

`secrets/influx.json` (git-ignored, mounted at runtime): `url`, `token`, `org`,
`bucket`. Absent file → collection and forwarding are inert and the UI says so;
commissioning and the local Mesure strip keep working exactly as today. The same
inert-when-absent contract as `secrets/sigma.json`.

## 9. Error handling

| Situation | Behaviour |
|---|---|
| InfluxDB unreachable | Collector logs and retries; commissioning unaffected. (If the local Influx is down the edge has a bigger problem, surfaced in the UI.) |
| SIGMA unreachable | Values stay in InfluxDB; forwarder backs off. Nothing lost. |
| Port reads `iot_503` | Skip — no measurement for an empty port. |
| One port errors mid-sweep | Log, continue the sweep. |
| No `influx.json` | Collection/forwarding inert; UI says not configured. |
| Digital channel, unit requested | Written with empty unit and `kind=digital`; never invents an engineering unit. |

## 10. Testing

| Layer | Approach |
|---|---|
| `influx_client` | Injected transport (httpx MockTransport), as `sigma_client` does: write success, error mapping, absent-config → None. |
| `collector` | Fake vendor driver + fake influx client; asserts the point built for an analog port and a digital channel, the `iot_503` skip, the app-set timestamp, one-bad-port-continues. |
| `forwarder` | Fake influx source + fake `SigmaClient`; asserts only signalled points forward, the resume marker advances only on success, backoff on failure. |
| Live | Collector against the real AL1590/AL4042 into a real local InfluxDB; forwarder into the real SIGMA account. Recorded in `JOURNAL.md`. |

No hardware and no real InfluxDB are needed for the unit layer — every external
edge is a test seam.

## 11. Out of scope

- **Central/remote InfluxDB replication** — a deployment concern (§3.1), not app
  code.
- **Grafana dashboards** — the client reads InfluxDB directly; not this app's job.
- **Downsampling / continuous queries** — InfluxDB retention-policy configuration
  at deployment, not app code.
- **PLC ingress (P3)** — unchanged from the gateway spec; a PLC value enters the
  same collector-less write path (it POSTs, the handler writes to InfluxDB).
- **TRS / downtimes** — a different SIGMA pipeline (production declarations),
  explicitly not telemetry. Noted so it is not conflated with this work.

## 12. Decisions taken

| Decision | Rejected alternative | Reason |
|---|---|---|
| InfluxDB for values, SQLite for config | Everything in InfluxDB | Config is a key lookup, not time-series; InfluxDB is the wrong shape for it |
| Local InfluxDB is the buffer | Keep the SQLite outbound queue | InfluxDB is durable and local; a second buffer is redundant |
| App writes local only; replication is ops | App aware of central InfluxDB | Keeps the undecided local-vs-central question out of the codebase |
| Collector writes only to InfluxDB; forwarder is separate | Collector pushes to SIGMA directly | A SIGMA outage must not stall collection; a second reader (Grafana) needs no change |
| App timestamps on read | Trust the device clock | Device clocks drift and are often unset |

## 13. Open questions (do not block build)

1. **InfluxDB client library vs raw HTTP.** `influxdb-client` (official) pulls a
   dependency; the v2 write API is a simple `POST /api/v2/write` with line
   protocol that httpx already covers. *Lean toward raw httpx to match
   `sigma_client` and add no dependency — confirm at build time.*
2. **One process or three.** Collector and forwarder as background tasks in the
   FastAPI app, or separate workers. Start in-process (simplest, one deployment);
   revisit if polling load warrants it.
3. **Forwarder resume marker granularity** — per signal vs one global watermark.
   Per signal is safer if signals are published at different times; confirm when
   the forwarder is built.
