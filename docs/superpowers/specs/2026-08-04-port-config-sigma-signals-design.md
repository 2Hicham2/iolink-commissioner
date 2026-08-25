# Port-Config SIGMA Signals — Design

**Date:** 2026-08-04
**Status:** approved (design) — pending spec review
**Supersedes:** the per-port/publish parts of `docs/superpowers/plans/2026-07-31-sigma-gateway-p1.md`
(Tasks 3–5). Reuses, unchanged, its Task 1 (`sigma_client`) and Task 2 (`registry`),
both already built.

## Goal

Turn each **IO-Link port** on a master into a properly-typed **SIGMA signal**,
by collecting — right in the port-config panel — the exact fields the SIGMA
machine page shows for a signal (`TYPE · NOM · ID IOT · PORT · UNITÉ`) plus the
machine it belongs to, then publishing it to SIGMA in one deliberate, permanent
step.

## Why now / what changed

Live verification on 2026-08-04 (logged into `sigma.qrcodeready.com`) corrected
two earlier assumptions and unblocks this feature:

1. **SIGMA now stores `type`.** `GET /api/production/machine-signals` returns a
   `type` field; `POST` accepts and persists it. (It did not, 44 days ago — BETAP
   added the column.)
2. **The dashboard displays the stored `type` when it is a recognized category,
   and only falls back to guessing from name+unit when `type` is null or
   unrecognized.** Proven by probe signal id 86 `ZPROBE-TYPECHECK`: stored
   `type="Temperature"` with `unit="bar"` renders as **"Temperature"**, not the
   "Pression" the bar-guess would give. Our earlier stress-test signals used the
   junk value `type="telemetry"`, which is why they fell back to "Pression" and
   made it *look* like `type` was ignored.

**Consequence:** the P1 default of `type="telemetry"` is wrong — it defeats the
whole point. `type` must be a user-chosen **recognized category** so the
dashboard shows it correctly. Confirmed-working values so far: `Temperature`,
`Pression`, `Vitesse`. The full canonical list is deferred (see Open Questions).

## Design decisions (locked in brainstorming)

- **Fields per IO-Link port:** `type`, `name`, `iotNumber` (id IoT), `port`
  (auto), `unit` (from IODD), `machineId`.
- **Machine mapping:** **per-port** — each port picks its own machine
  (a master may feed sensors on several machines). Stored on the signal row.
- **id IoT:** **manual with auto-suggest** — default `IOT-<master>-<port>`,
  fully editable.
- **Type:** dropdown of recognized SIGMA categories (starter list, refine later).
- **Staged publish:** a **draft** is captured and edited locally (no SIGMA
  traffic); a separate, explicit **"Créer le signal SIGMA"** action publishes it.
- **Publishing is permanent.** SIGMA signals cannot be renamed or deleted
  (`PUT/PATCH/DELETE` → 405). The whole staged flow exists so the draft is
  correct *before* the one irreversible step. A published signal is locked in
  the UI.

## Architecture

Extend the existing local registry rather than add a parallel store (chosen
over storing drafts on the port and copying them on publish — fewer parts, and
`registry`/`forwarder` already key off `signal_id`).

```
PortConfigPanel (IO-Link section)
  └─ "Signal SIGMA" block  ── draft edits ──▶  POST …/signal          (local only)
  └─ "Créer le signal"     ── publish   ────▶  POST …/signal/publish  (→ SIGMA)
                                                     │
GET /api/sigma/machines  ◀── machine dropdown ──────┘
        │                                            │
   SigmaClient.machines()                      SigmaClient.create_signal()
                                                     │
                                          SigmaRegistry (sigma_signals)
                                          + type, iot_number columns
                                          signal_id empty = draft
```

### 1. Data model — `iolink/gateway/registry.py`

Add two columns to `sigma_signals`, following the project's create-if-absent +
`PRAGMA`-reconcile migration pattern (a new column migrates in place):

- `type TEXT` — the recognized SIGMA category sent on create.
- `iot_number TEXT` — the id IoT.

`signal_id` becomes **nullable** and is the draft/published discriminator:

- `signal_id IS NULL` (or 0) → **draft**: editable, never forwarded.
- `signal_id` set → **published**: locked; the forwarder delivers its values.

`SigmaSignal` dataclass gains `type: str` and `iot_number: str`, and
`signal_id: int | None`. New helpers:

- `save_draft(mac, port, *, type, name, iot_number, machine_id)` — upsert on
  (master_mac, port) leaving `signal_id` NULL; refuses to overwrite a row that
  already has a `signal_id` (a published signal is immutable).
- `mark_published(mac, port, signal_id, published_at)` — set `signal_id`,
  `published_at`.
- `list_for(mac)` already returns the rows; callers distinguish draft vs
  published by `signal_id`.

**Forwarder safety:** `min_forwarded_upto()` and any published-signal query MUST
filter `signal_id IS NOT NULL`, so draft rows never enter the forward path. This
is the one change to existing gateway code and needs a regression test.

### 2. Backend endpoints — `iolink/api.py`

- `GET /api/sigma/machines` → `[{ "id": int, "label": str }]`.
  `label` = machine `code` + `designation` (e.g. `"PET-01 — Pétrin industriel L1"`).
  Returns `[]` (200) when SIGMA is not configured or unreachable — the UI shows
  an empty/disabled dropdown, never an error page. Never leaks a token.

- `POST /api/masters/{mac}/ports/{port}/signal`
  Body: `{ type, name, iotNumber, machineId }`.
  Saves/updates the **draft** via `registry.save_draft`. Local only, no SIGMA
  call. 409 if the port is already published (drafts are pre-publish only).
  Returns the stored draft.

- `POST /api/masters/{mac}/ports/{port}/signal/publish`
  Reads the draft, resolves `unit` from the IODD/port and `port` designation,
  builds the payload, calls `SigmaClient.create_signal`, stores the returned
  `signalId` via `registry.mark_published`. **Irreversible.**
  - **Dedupe (kept from P1 §6.3):** before creating, fetch `SigmaClient.signals()`
    and match on `(machineId, iotNumber, port)`. On a match, adopt the existing
    `signalId` and create nothing — keeps publish idempotent and survives a lost
    local DB.
  - Errors surface the `SigmaError.status` (`rejected`, `unreachable`,
    `auth_failed`, …), scrubbed, as an HTTP 4xx/5xx with `detail`.

Pydantic request models: `SignalDraftRequest(type, name, iotNumber, machineId)`.

### 3. Frontend — `PortConfigPanel.jsx` (IO-Link section)

A **"Signal SIGMA"** block, shown only for IO-Link ports, below "Mesure":

| Field | Control | Source |
|---|---|---|
| Type | `<select>` | recognized categories (constant, refine later) |
| Nom | reuse existing `name` input | already in panel |
| id IoT | `<input>`, default `IOT-<master>-<port>` | auto-suggest, editable |
| Machine | `<select>` | `GET /api/sigma/machines` |
| Port | read-only text (`X01`) | connector designation |
| Unité | read-only (from IODD) | already in panel (`ioddUnit`) |

- **Draft save** is a dedicated **"Enregistrer le signal"** action inside the block
  → `POST …/signal`. It is kept separate from the panel's existing port save
  (which writes name/unit/mode to the master), because the signal metadata
  (type, iotNumber, machineId) is SIGMA-side and never written to the device.
- **"Créer le signal SIGMA"** button → confirmation dialog: *"Cette action est
  définitive : un signal SIGMA ne peut être ni renommé ni supprimé."* → on
  confirm, `POST …/signal/publish`.
- **Published state:** once a `signalId` comes back, the block shows
  `Signal #<id> publié`, and the type/iot/machine controls lock (read-only).
- **Offline:** when `/api/sigma/machines` returns `[]`, the machine dropdown is
  disabled and the publish button is disabled with a hint ("SIGMA non
  connecté") — drafts still save.

New constant `SIGNAL_TYPES` in `frontend/src/constants.js` (starter:
`["Température", "Pression", "Vitesse", "Courant", "Débit", "Niveau"]`; the exact
strings SIGMA recognizes are refined once the canonical list is known).

### 4. Error handling

- Draft save: validation only (non-empty name, type, iotNumber, a machine
  chosen). No external calls, so no network errors.
- Machine list: SIGMA errors degrade to `[]` — the feature stays usable offline
  for drafting.
- Publish: SIGMA errors (rejected/unreachable/auth) are shown inline on the
  block, scrubbed of credentials; the draft is untouched so it can be retried.
- Republish of an already-published port is refused (locked UI + 409 backstop).

### 5. Testing

- **registry:** draft round-trips; `save_draft` refuses to overwrite a published
  row; `mark_published` sets signal_id/published_at; `min_forwarded_upto` and the
  forward query ignore `signal_id IS NULL` (regression).
- **api:** `GET /api/sigma/machines` returns labels; returns `[]` and never a
  token when SIGMA is unconfigured (monkeypatch `load_config → None`, matching
  `test_api_influx.py`); draft POST stores fields; publish POST calls
  `create_signal` with the right payload (fake `SigmaClient`), stores signalId;
  dedupe adopts an existing signal without creating; publish on a published port
  is refused.
- **frontend:** the block renders for IO-Link ports only; id-IoT auto-suggest
  fills and is editable; publish button disabled when no machine / offline;
  published state locks the controls. (vitest, matching existing component tests.)

## Out of scope (this spec)

- The canonical recognized-`type` list (deferred — see Open Questions).
- A batch "publish all ports of a master" view (P1's publish view). This spec is
  per-port inline; a batch view can come later reusing the same endpoints.
- Drift display (P1 §6.4) — local rename vs published name. Deferred; a published
  signal is locked here, so drift cannot arise from this UI yet.
- Value forwarding — already built (`collector`/`forwarder`); this spec only adds
  the *signal definition*, after which existing forwarding delivers values.

## Open questions

1. **Canonical `type` values** — the exact strings the SIGMA dashboard treats as
   recognized categories (vs falling back to a guess). Confirmed: `Temperature`,
   `Pression`, `Vitesse`. Deferred by the user ("keep for later"); the starter
   `SIGNAL_TYPES` list stands in until then.
2. **id IoT uniqueness** — whether SIGMA rejects a duplicate `iotNumber`, or the
   dedupe key `(machineId, iotNumber, port)` is enough. The auto-suggested
   `IOT-<master>-<port>` is unique per port by construction; manual edits could
   collide. Publish surfaces any SIGMA rejection.
```
