# PLC supervision section — design

> ⚠️ **SUPERSEDED 2026-07-28** by `2026-07-28-sigma-edge-gateway-design.md`.
> Reading the real SIGMA API showed a PLC cannot post values directly (it would
> need a `signalId`, a JWT and a TLS stack), so values are routed through the app
> instead — which makes the heartbeat protocol, the MQTT transport and the
> Mosquitto broker unnecessary. The health-state reasoning and UI shape below
> survive and return as Phase 4 of the new design. Kept for that reasoning and
> for the record; do not implement from this document.

**Date:** 2026-07-27
**Status:** SUPERSEDED (was: design approved, not implemented)
**Author:** brainstormed with Hicham (superpowers:brainstorming)

---

## 1. Purpose

Hicham is connecting a **monitoring platform** to the plant. Each PLC gets a small
hand-written script (ladder/SCL) whose only job is to publish live sensor values to
that platform. Those scripts are the weak link: when one dies, or keeps running but
can no longer reach the platform, nothing tells anyone — the data just quietly stops.

This feature adds a **Supervision PLC** section to the IO-Link Commissioner whose
single job is to answer: *is each PLC's script alive and doing its work?*

**The app is not on the data path.** Sensor values travel PLC → platform and never
touch this app. The app receives only a periodic **heartbeat** from each script.

---

## 2. Scope

### In scope

- Heartbeat ingestion over **HTTP POST** and **MQTT** (both from day one)
- A small persisted **PLC registry** (which automates are supposed to exist)
- **Health state** computation: healthy / failing / offline / unknown
- New **"Supervision PLC"** tab: attention tiles + full table + per-PLC detail
- Display of the **sensor names** each script publishes

### Explicitly out of scope

| Not doing | Why |
|---|---|
| Storing or displaying sensor **values** | Values go to the platform. This app is not a historian — putting time-series in `iolink_local.db` would create a performance problem in weeks and a migration problem in months. |
| **Polling** PLCs (snap7 / S7comm / Modbus / OPC UA client) | The push model eliminates per-brand PLC drivers entirely. Any PLC that can POST JSON or publish MQTT works. |
| **Writing** to PLCs | This section observes. Nothing here can change a running machine. |
| **Forwarding** values to the platform | The PLC talks to the platform directly. No forwarder module. |
| **Alerting** (email/SMS/push on failure) | Deferred. The view is pull-based for now; alerting is a natural follow-up but not needed to make the feature useful. |
| Auto-generating the **PLC script** | Hicham writes it per brand. The spec defines the contract it must satisfy, not the code. |

---

## 3. Architecture

New self-contained package `iolink/plc/`. **It does not modify any existing
discovery, driver, classifier, or port code.** It hangs off `create_app()` the same
way the current services do. This isolation is deliberate: the commissioning half is
live-validated on real hardware and stable; this half is unvalidated until a PLC exists.

```
PLC script ──── live sensor values ─────────────────────► monitoring platform
     │                                                      (app never sees these)
     │
     └──── heartbeat every N s ────┬── HTTP POST ──┐
                                   └── MQTT pub ───┤
                                                   ▼
                                          MonitorService.record()
                                                   │
                                    ┌──────────────┼──────────────┐
                                    ▼              ▼              ▼
                               Registry        HealthState     (in-memory
                            (SQLite: plcs)   (pure functions)   live state)
```

### Modules

| Module | Responsibility |
|---|---|
| `plc/models.py` | `Plc`, `Heartbeat`, `PlcHealth` dataclasses — mirrors existing `iolink/models.py` style |
| `plc/health.py` | **Pure** state computation. No clock, no network, no DB — `now` is injected. |
| `plc/registry.py` | SQLite `plcs` table; auto-registers an unknown PLC on first heartbeat |
| `plc/monitor.py` | `MonitorService.record(hb)` — the single validated entry point; knows nothing about HTTP or MQTT |
| `plc/transports/http.py` | FastAPI router: `POST /api/plc/heartbeat` |
| `plc/transports/mqtt.py` | MQTT subscriber on a daemon thread → calls the same `MonitorService` |

**The key structural rule:** both transports are thin adapters that parse their wire
format and call `MonitorService.record()`. All validation, registry upsert, and state
computation happen once, behind that method. A third transport later is one new file
and zero changes elsewhere — and the HTTP and MQTT paths can never drift in behaviour.

**Why `health.py` is pure:** health depends on elapsed time and on counter deltas
between successive heartbeats. Injecting `now` (as `IpService` already injects
`blink_runner`) makes every state transition — including "missed 3 beats" and
"script restarted" — testable in milliseconds with no sleeping and no fake clock library.

### Why a separate `plcs` table

The masters inventory is keyed by MAC and already carries an overloaded `kind`
discriminator (`iolink_master` | `remote_io`). A PLC pushing over HTTP/MQTT may have no
MAC we ever learn, and `port_count` / `interface_role` / `driver` are meaningless for it.
Forcing it in would muddy both concepts.

### On persistence

Values: never stored. Health state: in-memory, rebuilt within one heartbeat interval
after a restart.

**Bounded in-memory beat history.** The heartbeat bars (§8) and the "failures in the
last minute" rate both need a short history, so each PLC keeps a **ring buffer of its
last 20 heartbeats** (arrival time + counter snapshot) in memory. This is fixed-size,
per-PLC, and **never persisted** — it is not a back door to storing time-series, and no
implementation should introduce a table for it.

**One exception, and it's necessary:** the registry itself is persisted (id, friendly
name, line, machine, expected interval). Without it, a restarted app cannot distinguish
*"this PLC is dead"* from *"this PLC never existed"* — **silence is only alarming if you
knew something was supposed to be there.** That is a handful of rows that change at
commissioning time, not a data store.

---

## 4. The heartbeat contract

This is the part Hicham hand-writes into every PLC, so it is designed to be trivial to
produce in SCL and stable enough to never revisit. Identical JSON body on both transports.

```json
{
  "plc": "four-02",
  "uptime_s": 15120,
  "sent_ok": 9102,
  "sent_fail": 247,
  "last_error": "TIMEOUT_PLATEFORME code 6",
  "sensors": ["temp_four_zone1", "temp_four_zone2", "pression_gaz"],
  "interval_s": 10
}
```

| Field | Required | Meaning |
|---|---|---|
| `plc` | **yes** | Stable identifier chosen by Hicham (e.g. `four-02`). The registry key. |
| `uptime_s` | no | Seconds since the script started. A drop means the script or PLC restarted. |
| `sent_ok` | no | Cumulative successful publishes to the platform since script start |
| `sent_fail` | no | Cumulative failed publishes. **The delta is what matters**, not the total. |
| `last_error` | no | Free string from the script. The app displays it verbatim and never interprets it. |
| `sensors` | no | Names of the sensors currently published. **Names only — never values.** |
| `interval_s` | no | How often the script intends to beat. Falls back to the registry setting (default 10 s). |

**Graceful degradation is a hard requirement.** A script that can only manage
`{"plc":"four-02"}` still gets alive/dead detection. Every other field adds precision.
This matters because PLC brands differ wildly in what their HTTP blocks can build.

**Why `sensors` carries names, not just a count** (decided by Hicham): the failure this
catches is "the platform is only receiving 23 of my 24 sensors." A count tells you a
number is wrong; names tell you *which one* is missing or mistyped, while standing next
to the machine, without opening TIA Portal. Cost is paid once when writing the script.

**Timestamps:** the app stamps arrival time itself and uses that for all health
decisions. A PLC-supplied timestamp is not required and not trusted — PLC clocks drift
and are frequently unset. This also means a slow network is distinguishable from a
slow sensor.

---

## 5. Health state machine

Computed in `health.py` from the registry entry, the last heartbeat, the previous
heartbeat, and injected `now`.

| State | Condition | UI |
|---|---|---|
| `healthy` | Heartbeat within `interval × grace` **and** `sent_fail` did not increase | Green — "Sain" |
| `failing` | Heartbeat is fresh, but `sent_fail` increased since the previous beat | Amber — "Échec d'envoi" |
| `offline` | No heartbeat within `interval × grace` | Red — "Hors ligne" |
| `unknown` | Registered but never seen (or not seen since app restart) | Grey — "Jamais vu" |

- `grace` default **3** (configurable per PLC). One missed beat on a busy plant network
  is noise; three is a signal.
- **`failing` outranks `offline` in urgency but not in precedence** — if no beat has
  arrived within the window, the state is `offline` regardless of counters, because
  stale counters say nothing about now.

### Counter-regression = restart

If `sent_ok`, `sent_fail`, or `uptime_s` **decreases** between heartbeats, the script
restarted. The app must treat that as a new run: reset its baseline and **never compute
a negative delta**. Without this rule, every PLC restart would produce a spurious
"recovered" reading, and a restart loop — the most likely real failure mode — would look
perfectly healthy.

---

## 6. API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/plc/heartbeat` | Ingestion. Returns `{"ok":true}`. Auto-registers unknown `plc`. |
| `GET` | `/api/plcs` | List all registered PLCs with computed health |
| `GET` | `/api/plcs/{id}` | One PLC: health, counters, recent beat history, sensor names |
| `POST` | `/api/plcs/{id}/settings` | App-side settings: friendly name, line, machine, `interval_s`, `grace` |
| `DELETE` | `/api/plcs/{id}` | Remove from supervision |

Follows existing conventions: `create_app()` wiring, `HTTPException` with a short
`detail` status string, French rendering done frontend-side.

### Security

The app has no auth today (roadmap item #8, "Auth + audit log"). The ingestion endpoint
accepts writes from the network, so it gets an **optional shared token**
(`X-Plc-Token` header / MQTT credentials), configurable and **off by default** —
appropriate on an isolated plant segment, available when it isn't. When the roadmap's
auth work lands, this endpoint folds into it rather than inventing a parallel scheme.

Ingestion never returns useful information about other PLCs, so an unauthenticated
writer can at worst inject a fake automate — visible and deletable in the UI.

---

## 7. MQTT transport

- The app is an MQTT **subscriber**, not the broker. **Mosquitto (or equivalent) becomes
  a service to install and operate on the edge box** — see §10.
- Topic: `iolink/plc/+/heartbeat` (wildcard = PLC id), body identical to the HTTP payload.
  The topic id and the `plc` field must match; if they conflict, the **payload wins** and
  the mismatch is logged (the payload is what the script author controls directly).
- Config: broker host, port, topic prefix, optional credentials.
- Runs on a daemon thread — same pattern as `IpService._blink_runner` — and the client is
  **injectable** so tests need no broker.
- **A broker that is down or unreachable must never degrade the app.** The subscriber
  logs, retries with backoff, and the HTTP path keeps working. MQTT is an additional
  door, not a dependency.

---

## 8. Frontend

Third tab alongside "Découverte & configuration" and "Configuration des ports":
**"Supervision PLC"**. French labels, existing brand colours (#3743F6 accent,
#F0F5F8 background, #FFFFFF cards).

### Layout (validated against mockups with Hicham)

**Attention tiles + full table.** The top band shows a tile **only** for automates that
are `failing` or `offline`; when everything is healthy the band disappears entirely.
The table below always lists every PLC.

Rejected alternatives: a tile per PLC (duplicates the table right below it and stops
scaling past ~12 automates) and a plain count summary (less actionable). The chosen form
answers "is anything broken?" with *nothing to read* when the answer is no.

### Components

| Component | Role |
|---|---|
| `PlcAttentionTiles` | The conditional problem band |
| `PlcTable` | All PLCs — follows the existing `InventoryTable` pattern |
| `PlcDetail` | One automate: counters, heartbeat bars, last error, sensor names, settings |
| `HeartbeatBars` | Last ~15 beats as bars; grey = missed. Makes a flaky link visible as a comb pattern rather than a binary verdict. |

### Detail view content

Counters (`sent_ok`, `sent_fail`, **plus the failure rate over the last minute** — 247
failures that stopped an hour ago is a non-event, 12 in the last minute is a live
problem), uptime, sensor-name chips, last error verbatim, and app-side settings.

**All settings live in the app, never in the PLC.** Renaming an automate or reassigning
its line/machine must never require editing PLC code — the same factory-agnostic
principle the masters inventory already follows.

### Polling

`GET /api/plcs` every **5 s** while the tab is open. This is the app's first polling
view (the connector view is load-only, noted as a future improvement in the journal).
Polling stops when the tab is not active.

---

## 9. Error handling

| Situation | Behaviour |
|---|---|
| Heartbeat from unknown `plc` | Auto-register as a new entry. **Never reject** — a rejected heartbeat during commissioning looks exactly like a dead script. |
| Malformed payload | `422` with a short detail, increment a malformed counter. Never a 500. |
| Missing optional fields | Accept; that PLC simply shows less detail. |
| Counter regression | Treat as script restart (§5). Never a negative delta. |
| MQTT broker down | Log + backoff retry. App and HTTP ingestion unaffected. |
| Topic/payload id mismatch | Payload wins; log the discrepancy. |
| App restart | Health returns to `unknown`, rebuilds within one interval. Registry survives. |

---

## 10. Infrastructure impact

Add to the roadmap's infrastructure list (currently I1–I4):

- **Install and operate an MQTT broker on the edge box** (Mosquitto): service, config,
  firewall rule on the plant-side NIC, credentials if the token option is enabled.

### Open networking question (does not block implementation)

Roadmap item I2 specifies a dual-NIC edge box with **the plant side kept isolated**. If
the plant segment is isolated, the PLCs may not be able to reach the monitoring platform
directly. Either the platform lives on the plant network / edge box, or something must
route those PLCs outward. **This is a networking decision, not an architectural one** —
the design above is unaffected either way, but it must be resolved before the feature is
useful in production.

---

## 11. Testing

| Layer | Approach |
|---|---|
| `health.py` | Pure unit tests for every transition: healthy → failing → offline → recovered, missed-beat grace, counter regression / restart, never-seen. Injected `now`, no sleeping. |
| `registry.py` | SQLite round-trip + auto-migration, following the project's existing migration pattern |
| `monitor.py` | Auto-register, malformed input, optional-field degradation |
| HTTP transport | FastAPI `TestClient`, as the existing API tests do |
| MQTT transport | Injected fake client — **no broker required in CI** |
| Frontend | Vitest on exported pure helpers (state → colour/label mapping), matching the project's existing convention of not using @testing-library |

### Hardware validation caveat — read this before merging

This project's standard is that **every feature is live-validated on real hardware**
(AL1590, AL4042). **That standard cannot be met here: there is no PLC available.**

Validation will instead use a **simulator script** (`scripts/fake_plc.py`) that emits
heartbeats over both HTTP and MQTT and can be told to simulate failure, restart, missed
beats, and counter regression.

**A simulator proves the app's logic, not the contract.** The unknowns that only real
hardware resolves: whether the target PLC's HTTP block can build this JSON, whether its
MQTT library works as documented, and whether the payload survives whatever the brand's
string handling does to it. Until a real PLC has sent a real heartbeat, this feature must
be recorded in `JOURNAL.md` as **built and simulator-tested, NOT live-validated.**

---

## 12. Decisions taken (and what was rejected)

| Decision | Rejected alternative | Reason |
|---|---|---|
| PLC pushes; app never polls | App polls PLCs via snap7 / S7comm | Kills per-brand drivers, DB numbers, offsets, register maps. Any PLC that can POST works. |
| Heartbeat only; values bypass the app | App ingests values and forwards | App can't become an accidental historian or a single point of failure between PLCs and platform |
| HTTP **and** MQTT from day one | HTTP first, MQTT later | Hicham's call. Forces the transport seam to be genuinely pluggable rather than pluggable-in-theory. |
| Payload carries `sensors` names | Count only | Identifies *which* sensor is missing, not just that one is |
| Attention tiles + full table | Tile per PLC; count summary | No duplication, scales past 12 automates, actionable when it matters |
| Separate `plcs` table | Reuse the masters inventory | No MAC, no ports, no driver — nothing in common but "a device" |
| Registry persisted, health in memory | Persist nothing | Dead-PLC detection requires knowing the PLC should exist |
