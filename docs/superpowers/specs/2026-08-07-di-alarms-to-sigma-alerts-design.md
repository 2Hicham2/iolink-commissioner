# DI alarms → SIGMA alerts — design

**Date:** 2026-08-07
**Status:** design approved (Hicham), building
**Author:** brainstormed with Hicham (superpowers:brainstorming)
**Branch:** `feat/remote-io-ifm-support` (NOT pushed)

---

## 1. Purpose

A sensor's **alarm output** (typically its OUT2, wired to a connector's Pin 2 — e.g.
"pressure too high", "sensor fault", "level max") should raise a **SIGMA alert** so
maintenance is notified, instead of being lost. This is distinct from telemetry:

- **Telemetry signal** (Pin 4): a value on a timeline → `POST /api/monitoring/signal-values`
- **Alarm** (Pin 2 / any DI marked as alarm): an event needing attention → the SIGMA
  **alert API** (`/api/monitoring/alerts`)

One-line model: *Pin 4 says "here's the value, continuously"; the alarm DI says
"something's wrong — someone come look."*

## 2. The SIGMA alert API (read live from the platform, 2026-08-07)

Endpoints (`api-sigma.qrcodeready.com`):

| Method | Path | Use |
|---|---|---|
| POST | `/api/monitoring/alerts` | raise an alert |
| GET | `/api/monitoring/alerts` | list (reconciliation, optional) |
| GET | `/api/monitoring/alerts/{id}` | one alert |
| POST | `/api/monitoring/alerts/{id}/acknowledge` | human step (in SIGMA UI) |
| POST | `/api/monitoring/alerts/{id}/resolve` | close it |
| PUT / DELETE | `/api/monitoring/alerts/{id}` | edit / remove |

An alert object (real sample):
```json
{ "id": 1, "machineId": null, "signalId": 1, "lineId": null,
  "message": "Temperature machine elevee", "severity": "high",
  "type": "maintenance", "status": "open",
  "occurredAt": "2026-02-24T15:11:10+00:00",
  "acknowledgedAt": null, "resolvedAt": null, "interventionId": null,
  "context": null }
```

Unlike signals (create + GET only, immutable), an alert is a **full lifecycle** object:
`open → acknowledge → resolve`, and can spawn a maintenance intervention. It ties to a
**machine** (and optionally a **signal**), and carries **message / severity / type**.

**Create payload (what we send):** `{ machineId, message, severity, type, occurredAt }`.
`signalId` optional (alarm-only in v1 → omitted/null). Exact required-field set and the
accepted `severity` / `type` enums are confirmed at build/test time against SIGMA (see
§9 open items); the create call is exercised once, live, during the joint test.

## 3. Scope

### In scope (v1)
- SIGMA client: `create_alert`, `resolve_alert` (+ scrubbing, envelope handling reused).
- **Alarm registry**: persisted alarm definitions per port, plus the open-alert id.
- **AlarmWatcher**: edge-detect a DI marked as alarm, raise on Low→High with **dedupe**,
  re-arm on clear. Runs in the telemetry loop (needs SIGMA, not InfluxDB).
- **UI**: on a DI port, a mode to configure it as an **alarm** (machine · message ·
  severity · type) feeding the alert API, as an alternative to a telemetry signal.
- Demo: a DI value already toggles (from the Pin-4 DI work), so the watcher has a live
  edge to fire on.

### Out of scope (v1)
| Not doing | Why |
|---|---|
| **Auto-resolve** on clear | An alarm that self-clears is often an intermittent fault; auto-hiding it loses the trail. Human resolves in SIGMA. Optional per-alarm toggle is a future refinement. |
| **Acknowledge** from the edge | Human maintenance action, done in SIGMA's own UI. |
| Master **Pin 2 as its own readable channel** | The master driver reads one value per connector (per-brand work to expose I/Q). The watcher is pin-agnostic — it fires on any DI value the driver exposes; the demo proves it via the toggling master DI. Real master Pin 2 read = separate per-brand task. |
| Debounce / flap suppression across distinct events | v1 dedupes only *within* a sustained High. Cross-event debounce is a refinement (§9). |
| Linking the alarm to a telemetry `signalId` | Alarm-only in v1; `signalId` stays null. |

## 4. The alarm lifecycle & dedupe rules (decided)

Chosen: **auto-raise, human resolves, with dedupe.** Per port marked as alarm, the
watcher holds one nullable `open_alert_id`:

```
read DI value each sweep:
  High and open_alert_id is None  → POST /alerts → store returned id   (RAISE)
  High and open_alert_id set      → do nothing                         (DEDUPE)
  Low  and open_alert_id set      → set open_alert_id = None            (RE-ARM; alert
                                     stays OPEN in SIGMA for a human)
  Low  and open_alert_id is None  → do nothing
```

- **Dedupe:** one open alert per port at a time; never re-raise while continuously High.
- **Re-arm on clear:** a later High is a new, distinct alarm event (new alert) — every
  event leaves a trail.
- **Persisted `open_alert_id`:** survives an app restart so the watcher never re-raises an
  alert it already opened.

## 5. Architecture

```
driver.read_ports ── DI High/Low ──► AlarmWatcher.sweep(master)
                                         │  (per alarm-configured port)
                                         ▼
                              edge-detect vs stored open_alert_id
                                         │
                            ┌────────────┼─────────────┐
                            ▼            ▼             ▼
                     SigmaClient   AlarmRegistry   (nothing on
                    .create_alert  (SQLite:         steady state)
                    /.resolve_...   sigma_alarms)
```

| Module | Responsibility |
|---|---|
| `iolink/gateway/sigma_client.py` (extend) | `create_alert(payload)` → POST `/alerts`; `resolve_alert(id)` → POST `/alerts/{id}/resolve`. Same login/retry/scrub/envelope path as the existing 4 calls. |
| `iolink/gateway/alarms.py` (new) | `AlarmRegistry` — SQLite `sigma_alarms` table + `AlarmWatcher`. Registry: `save_def`, `get`, `list_for`, `set_open_alert`, `clear_open_alert`. Watcher: `sweep(master)` applies §4. |
| `iolink/gateway/telemetry.py` (extend) | Build + run the watcher in the loop when SIGMA is configured (independent of InfluxDB). |
| `iolink/api.py` (extend) | `GET/POST /api/masters/{mac}/ports/{port}/alarm` (define an alarm draft, mirror the signal endpoints). Alarm state is edge-managed; no separate publish step — an alarm is "active" as soon as it is defined and its port reads High. |
| `frontend/.../PortConfigPanel.jsx` (extend) | On a DI port, a choice: **telemetry signal** (existing) or **alarme** → collect machine · message · severity · type. |

### `sigma_alarms` table
```
master_mac TEXT, port TEXT, machine_id INTEGER, message TEXT,
severity TEXT, type TEXT, open_alert_id INTEGER NULL,
PRIMARY KEY (master_mac, port)
```
Same create-if-absent + PRAGMA-reconcile migration pattern the project already uses.

## 6. API (edge app)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/masters/{mac}/ports/{port}/alarm` | the stored alarm def for a port, or null |
| POST | `/api/masters/{mac}/ports/{port}/alarm` | create/replace the alarm def `{machineId, message, severity, type}` |
| DELETE | `/api/masters/{mac}/ports/{port}/alarm` | remove the alarm def (stops watching) |

Follows existing conventions: `create_app()` wiring, short `HTTPException` details,
French rendered frontend-side, SIGMA offline is a normal (`sigma not configured`) state.

## 7. Frontend

On a **DI** port the Signal block gains a small mode switch:
- **Signal (télémétrie)** — the existing Comptage / value block.
- **Alarme (SIGMA)** — a form: **Machine** (the existing searchable picker) · **Message**
  (free text, e.g. "Niveau cuve trop haut") · **Sévérité** (dropdown) · **Type**
  (dropdown, default `maintenance`). Saving calls `POST …/alarm`.

No "publish" button — an alarm is live once defined (the watcher raises it when the input
goes High). A small status line shows whether SIGMA is reachable. Brand colours as usual
(#3743F6 / #F0F5F8 / #FFFFFF).

## 8. Error handling

| Situation | Behaviour |
|---|---|
| SIGMA not configured / unreachable | Watcher no-ops that sweep; alarm def still saved locally; status shows offline. Never crashes the loop. |
| `create_alert` rejected by SIGMA | Log a scrubbed status, leave `open_alert_id` NULL so the next sweep retries (still High → re-raise attempt). Never advance state on a failed raise. |
| App restart | `open_alert_id` persisted → no duplicate raise for an already-open alarm. |
| Port no longer High on first sweep after define | Nothing raised; waits for the next Low→High edge. |
| Alarm def deleted while an alert is open | The SIGMA alert stays (humans own resolution); the edge simply stops watching. |

## 9. Open items — RESOLVED live 2026-08-07

- **`severity` / `type` enums (CONFIRMED via `/api/admin/settings/reference-options`):**
  severity ∈ {`critical`, `warning`, `info`}; type ∈ {`maintenance`, `quality`,
  `process`, `safety`}. (My initial guesses low/medium/high were rejected —
  `"Unknown alert severity."`) Frontend + default (`warning`) updated to match.
- **Create fields (CONFIRMED):** `{machineId, message, severity, type, occurredAt}` is
  accepted — a live test raised alert id 4 on machine 40, `status:"open"`.
- **Lifecycle transition (CONFIRMED):** an alert cannot go straight `open → resolved`
  (`"Invalid status transition"`) — it must be **acknowledged first**
  (`open → acknowledged → resolved`). Irrelevant to v1's raise-only watcher, but note it
  before wiring any auto-resolve. `resolve_alert` is a thin endpoint wrapper; the caller
  owns the acknowledge→resolve sequence.
- **Cross-event debounce:** optional min-Low duration before re-arm, to tame a flapping
  sensor across distinct events. Future.
- **Master Pin 2 as a separate readable channel:** per-brand driver work; the watcher is
  ready for it but v1 proves the engine on the demo's toggling DI.

## 10. Testing

| Layer | Approach |
|---|---|
| `sigma_client` | Fake transport: `create_alert` POSTs the payload and returns the id; `resolve_alert` hits the resolve path; envelope `success:false` → `SigmaError`. |
| `AlarmRegistry` | SQLite round-trip + PRAGMA migration; `set_open_alert`/`clear_open_alert`. |
| `AlarmWatcher` | Pure-ish with a fake SIGMA + fake driver: Low→High raises once; sustained High dedupes; Low re-arms; second High raises a **new** id; a failed create leaves state armed (retries). Injected values, no network. |
| `telemetry` | Watcher runs when SIGMA configured, no-ops when not. |
| API | FastAPI `TestClient` — define/get/delete an alarm; SIGMA-offline path. |
| Frontend | Vitest + Testing Library — DI port shows the Signal/Alarme switch; Alarme form collects the fields and calls `POST …/alarm`. |
| Live (joint) | With Hicham: set a demo DI as an alarm, watch it go High → **one real alert** appears in SIGMA; verify dedupe on sustained High; then resolve/delete the test alert. |
```
