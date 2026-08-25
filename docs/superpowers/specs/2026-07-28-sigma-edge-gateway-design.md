# SIGMA edge gateway — design

**Date:** 2026-07-28
**Status:** design approved (brainstormed with Hicham), not implemented
**Supersedes:** `2026-07-27-plc-supervision-design.md` — see §11

---

## 1. What this changes

Today the IO-Link Commissioner configures hardware and stops there. The
configuration it produces — *this sensor, on this port, of this master, in this
unit, on this machine* — exists nowhere else, and SIGMA is filled in by hand.

This design turns the app into an **industrial edge gateway**: the same
configuration is published to SIGMA, and the live values that follow it are
delivered there continuously.

The commissioning half is unchanged. Nothing in this document modifies discovery,
the vendor drivers, the classifier, or port configuration.

---

## 2. The three facts the design is built on

These are constraints, not preferences. Each was verified, and each kills an
otherwise reasonable alternative.

**2.1 The edge always initiates.** SIGMA is on the public internet; the edge box
is on a private plant segment behind NAT with no public address. SIGMA can never
open a connection to the app. Every exchange is outbound from the edge.

**2.2 Discovery cannot be moved off-site.** PROFINET DCP is a layer-2 broadcast:
it does not route. No cloud service can discover a master. Something must run
inside the plant — that is physics, not architecture.

**2.3 A SIGMA signal is immutable.** `POST /api/production/machine-signals`
creates; `/api/production/machine-signals/{id}` is **GET only** — there is no
PUT, PATCH or DELETE. Once a signal exists in SIGMA, this app can never rename,
re-unit or remove it. §6 is shaped entirely around this.

---

## 3. Scope

This document specifies the **architecture** for the whole gateway and **Phase 1**
in implementable detail. Phases 2–4 are scoped here and get their own spec when
they are next.

| Phase | Deliverable | Provable on hardware we own? |
|---|---|---|
| **P1** | SIGMA connector: authenticate, publish port config as machine-signals, store the returned `signalId` | ✅ AL1590 + AL4042 + real SIGMA |
| P2 | IO-Link telemetry: poll masters, post `signal-values`, store-and-forward | ✅ same hardware |
| P3 | PLC ingress: `POST /api/plc/values`, name → `signalId`, same pipeline | simulator; real PLC when one exists |
| P4 | Supervision view: last-seen per signal, health, attention list | ✅ falls out of P2/P3 |

**Ordering rationale.** There is no PLC on site. There *are* a master, a hub and a
real SIGMA account. P1+P2 therefore produce a complete, live-validated path —
real sensor → real SIGMA — before anything unverifiable is built. P3 then adds
one ingress adapter to a pipeline already proven in production.

### Out of scope

| Not doing | Why |
|---|---|
| Storing time-series in `iolink_local.db` | Values are queued and forwarded, never retained. The queue is a buffer, not a historian. |
| Polling PLCs (snap7 / S7comm) | Push-only. Any PLC that can POST JSON works; no per-brand PLC drivers, ever. |
| Writing to PLCs | This app observes. Nothing here can change a running machine. |
| Renaming/deleting signals in SIGMA | The API does not permit it (§2.3). |
| SIGMA calling the app | Impossible (§2.1). Revisit only if a VPN appears. |
| Alerting (email/SMS) | Deferred. P4 is a view; notification is a later decision. |

---

## 4. Architecture

New package `iolink/gateway/`. It does not modify existing discovery, driver,
classifier or port code — the commissioning half is live-validated and stable.

```
INGRESS                     CORE                        EGRESS
┌──────────────────┐
│ IO-Link masters  │  P2
│ (app polls them) │────┐
├──────────────────┤    │   ┌──────────────┐   ┌────────────┐
│ PLC scripts      │  P3│   │   registry   │   │            │
│ (they POST here) │────┼──►│ name⇄signalId├──►│   queue    ├──► SIGMA
└──────────────────┘    │   └──────┬───────┘   │ (SQLite)   │   (HTTPS+JWT,
                        │          │           └────────────┘    outbound only)
                        └──────────┘
```

### Modules

| Module | Responsibility |
|---|---|
| `gateway/sigma_client.py` | HTTP to SIGMA: login, token refresh on 401, the four calls we use. Knows nothing about IO-Link. |
| `gateway/registry.py` | SQLite: `sigma_signals` — local port/tag ⇄ `signalId`, plus published state |
| `gateway/publisher.py` | P1. Turns port configuration into machine-signals; owns the dedupe rules of §6 |
| `gateway/queue.py` | P2. Durable value queue: enqueue, drain, backoff, retention cap |
| `gateway/collector.py` | P2. Polls masters via the existing vendor drivers, enqueues values |
| `gateway/plc_ingress.py` | P3. FastAPI router `POST /api/plc/values`; resolves names to signalIds and enqueues |

**Structural rule:** ingress adapters only enqueue. Everything else — resolution,
ordering, retry, backoff — happens once, behind the queue. A future ingress is one
new file and zero changes elsewhere, and no two ingress paths can drift.

---

## 5. SIGMA contract (verified 2026-07-28)

Base `https://sigma.qrcodeready.com`. Auth: `POST /api/login` `{username, password}`
→ `{token}`, sent as `Authorization: Bearer <jwt>`. Expiry is undocumented, so the
client refreshes on any 401 and retries once.

| Call | Use |
|---|---|
| `GET /api/production/machines` | Populate the machine picker (§6.1) |
| `GET /api/production/machine-signals` | Read existing signals — the dedupe source of truth |
| `POST /api/production/machine-signals` | Create a signal → returns `signalId` |
| `POST /api/monitoring/signal-values` | Deliver one value |

**machine-signals payload** — required: `machineId`, `iotNumber`, `port`, `name`,
`unit`; optional: `type`.

**signal-values payload** — required: `signalId`, `value`; optional: `recordedAt`
(ISO-8601), `status`, `payload`. **One value per request — there is no batch
form.** This sets the drain rate and is why §7.3 exists.

**`type` must always be sent explicitly.** It is optional in the API, and signals
created without it are believed to be the cause of the long-standing
"Autre"/"signal" mislabelling in the SIGMA UI. Default `"telemetry"`. *(Believed,
not proven — verify against a real signal before relying on it.)*

---

## 6. Phase 1 — the SIGMA connector

### 6.1 The identity problem

The app is deliberately factory-agnostic: `line` and `machine` are free text the
user types. SIGMA needs a numeric `machineId`. These must be reconciled without
hardcoding any customer's plant.

**Resolution:** the app fetches `GET /api/production/machines` at publish time and
the user **picks** the SIGMA machine for each master. The chosen `machineId` is
stored locally against the master. The list comes from SIGMA at runtime, so
nothing about any specific factory enters the codebase — the constraint holds.

Field mapping:

| SIGMA field | Source | Example |
|---|---|---|
| `machineId` | user picks from SIGMA's machine list, stored per master | `7` |
| `iotNumber` | master's app name, else its MAC | `AL1590-01` |
| `port` | the app's port designation | `X02`, or `CH03` for a remote-IO channel |
| `name` | the port name the user typed | `temp_four_z1` |
| `unit` | port unit, mapped to SIGMA's spelling | `°C` → `C` |
| `type` | constant `"telemetry"` | |

Unit mapping is an explicit table in `publisher.py`, not string-munging; an unmapped
unit blocks publication with a clear message rather than inventing a value.

### 6.2 Publishing is explicit, never automatic

Because a SIGMA signal cannot be edited or deleted (§2.3), an accidental publish is
permanent. Publication is therefore a deliberate user action — a **"Publier vers
SIGMA"** step — never a side effect of saving a port name.

### 6.3 Dedupe

Before creating anything, `GET /api/production/machine-signals` and match on
`(machineId, iotNumber, port)`:

- **match found** → adopt its `signalId`, create nothing
- **no match** → create, store the returned `signalId`

This makes publish idempotent and survives a lost local database: re-publishing
adopts what SIGMA already has instead of duplicating it.

### 6.4 Drift

After publishing, a port renamed locally no longer matches SIGMA and **cannot be
corrected there**. The app must therefore:

- show the port as **published**, with the name SIGMA holds
- when the local name differs, show a **drift** marker naming both values
- never silently create a second signal for the same port

Drift is displayed, not resolved. Resolving it requires a SIGMA-side change.

### 6.5 Local state — `sigma_signals`

| Column | Meaning |
|---|---|
| `master_mac`, `port` | local identity (primary key) |
| `signal_id` | SIGMA's id |
| `published_name`, `published_unit` | what SIGMA holds — the drift comparison basis |
| `machine_id` | SIGMA machine chosen for this master |
| `published_at` | timestamp |

Schema arrives through the project's existing SQLite auto-migration pattern.

### 6.5b Which ports are publishable

A signal in SIGMA needs a name and a unit, so a port is **publishable** only when
it has **both a non-empty name and a mapped unit**, and the master has a chosen
`machineId`. Everything else is listed in the publish view with the reason it is
excluded — an empty port, a missing name, an unmapped unit — so the user can see
what is missing rather than wondering why a port never appeared in SIGMA.

For a remote-IO module the unit of publication is a **channel**, and its `port`
value is the channel designation the app already shows (`CH01`…`CH16`). For an
IO-Link master it is the M12 port (`X01`…`X08`). *Decision to confirm against a
real SIGMA signal before P1 ships: SIGMA's example value is `"A1"`, so the exact
string is a convention we are choosing, not one SIGMA imposes — it only has to be
stable, because it is half of the dedupe key (§6.3) and can never be changed
afterwards (§2.3).*

### 6.6 Configuration & secrets

`secrets/sigma.json` (git-ignored, mounted at runtime, never baked into an image):
base URL, username, password, optional site label. Absent file → the SIGMA section
of the UI is inert and says so; the commissioner keeps working exactly as today.

### 6.7 API surface (P1)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/sigma/status` | configured? authenticated? last error |
| `GET` | `/api/sigma/machines` | proxied machine list for the picker |
| `POST` | `/api/masters/{mac}/sigma/machine` | store the chosen `machineId` |
| `POST` | `/api/masters/{mac}/sigma/publish` | publish this master's **publishable** ports (§6.5b) |
| `GET` | `/api/masters/{mac}/sigma/signals` | published state + drift per port |

---

## 7. Phases 2–4 (scoped, specced later)

### 7.1 P2 — telemetry
A collector polls each published signal's port through the existing vendor driver
and enqueues `(signal_id, value, recorded_at)`. Interval configurable per master,
default 10 s. **The app timestamps on read** — device clocks drift and are often
unset — and `recordedAt` is sent so a value delivered late still lands at the
moment it was measured.

### 7.2 P3 — PLC ingress
```
POST /api/plc/values     (plain HTTP, local IP, no TLS, no token)
{ "plc": "four-02",
  "values":   { "temp_zone1": 251.4 },
  "counters": { "good": 1204, "reject": 17 },
  "state":    "running" }
```
Names, not ids: the app resolves each name to a `signalId` via the registry, so a
PLC script never contains a SIGMA id, a credential, or a TLS stack. An optional
shared token guards the endpoint, off by default (appropriate on an isolated
segment, available when it is not). Unknown names are recorded and surfaced as
"seen but not published", never silently dropped.

### 7.3 Queue and delivery
Durable SQLite queue. One request per value (§5), so:
- a **rate cap** keeps a drained backlog from flooding SIGMA
- exponential backoff on failure; a broken link must never spin
- a **retention cap** (oldest discarded first, count logged) — a queue that grows
  without bound turns an outage into a full disk

### 7.4 P4 — supervision
Because every value passes through the app, health is a computed property of
`last_seen` per signal — no heartbeat protocol, no MQTT broker, nothing extra to
install. States: healthy / stale / never-seen, plus queue depth and last delivery
error.

---

## 8. Deployment & security

- **Docker image**, pinned tags, `docker compose up -d`. One edge box **per network
  segment** — DCP does not cross subnets.
- **First-run provisioning** in the UI: SIGMA URL → login → pick the site. Never a
  hand-edited file over a remote session.
- **Per-site SIGMA account**, scoped to write its own signals and nothing else,
  exchanging a stored credential for short-lived tokens. The client's box can be
  read by the client — the blast radius of that must be one site's data, which is
  enforced server-side, not on the edge.
- **Updates:** version endpoint, version reported to SIGMA, DB backup before
  forward-only migration.
- The app has no authentication today. Anyone on the plant LAN can change a
  master's IP and stop a line. **Login + roles + audit log is required before any
  client installation** — it is roadmap item #8 and is now a shipping blocker, not
  a nice-to-have.

---

## 9. Error handling

| Situation | Behaviour |
|---|---|
| SIGMA unreachable | Queue grows, backoff, UI shows disconnected. Commissioning unaffected. |
| 401 | Refresh token once, retry once, then surface an auth error. |
| Unit not in the mapping table | Block publication for that port with a clear message. Never guess. |
| Signal already exists in SIGMA | Adopt its id (§6.3). Never create a duplicate. |
| Local name differs from published | Show drift (§6.4). Never auto-create a second signal. |
| PLC posts an unknown name | Record it, show as unpublished. Never drop silently. |
| Queue at retention cap | Discard oldest, log the count, show it in the UI. |

---

## 10. Testing

| Layer | Approach |
|---|---|
| `sigma_client` | `httpx.MockTransport`, as the existing vendor-driver tests do: login, 401-refresh-retry, error mapping |
| `publisher` | Pure mapping + dedupe tests: match/no-match, unit mapping, drift detection |
| `registry`, `queue` | SQLite round-trip, auto-migration, retention cap, drain ordering |
| `collector` | Fake vendor driver; no hardware |
| `plc_ingress` | FastAPI `TestClient`; a `scripts/fake_plc.py` for manual runs |
| Live | P1 and P2 against the real AL1590/AL4042 **and the real SIGMA account** |

**Live-validation standard.** This project's bar is that features are proven on real
hardware. P1 and P2 meet it. P3 cannot until a PLC exists and must be recorded in
`JOURNAL.md` as **built and simulator-tested, NOT live-validated**.

---

## 11. Relationship to the 2026-07-27 PLC supervision design

That design had the PLC send a **heartbeat** to the app over HTTP *and* MQTT, with
values going PLC → SIGMA directly. Reading the real SIGMA API made it unworkable:
posting a value requires a `signalId` the PLC cannot know, plus a JWT and a TLS
stack the PLC must maintain.

Routing values through the app instead makes the heartbeat redundant — **the values
are the heartbeat** — which removes the entire heartbeat protocol, the Mosquitto
broker, and the MQTT transport from the roadmap. The parts that survive are its
health-state reasoning and its UI shape, which return in P4.

---

## 12. Decisions taken

| Decision | Rejected alternative | Reason |
|---|---|---|
| PLC posts to the app, app forwards | PLC posts to SIGMA directly | Keeps TLS, JWT and signalIds out of PLC code; survives internet outages; makes supervision free |
| Commissioning stays local, monitoring goes to SIGMA | Full remote control from SIGMA | Commissioning is a physical, on-site act; remote control of plant addressing is a security surface that needs auth and audit first |
| Publishing is an explicit action | Auto-publish on save | SIGMA signals cannot be edited or deleted — an accidental publish is permanent |
| Dedupe by `(machineId, iotNumber, port)` against SIGMA | Trust the local DB | Idempotent, and survives loss of the local database |
| Machine chosen from SIGMA's list at runtime | Map the app's free-text machine name | Keeps the factory-agnostic constraint while producing a real `machineId` |
| One signal pipeline, two ingress adapters | Separate PLC and IO-Link features | An IO-Link port and a PLC tag are the same shape; one queue, one retry policy, one supervision model |

---

## 13. Open questions (do not block P1)

1. **Does SIGMA reject a duplicate `(machineId, iotNumber, port)`, or create a second row?** §6.3 avoids relying on either, but the answer determines how defensive publication must be. *Test against the real account.*
2. **JWT lifetime.** Refresh-on-401 works regardless, but knowing it allows proactive refresh.
3. **Is `type` really the cause of the "Autre" mislabelling?** Verify by creating one signal with `type:"telemetry"` and inspecting the SIGMA UI.
4. **Are the plant PLCs able to reach the edge box** on the segment the masters live on? P3 assumes so; it is a networking question, not an architectural one.
