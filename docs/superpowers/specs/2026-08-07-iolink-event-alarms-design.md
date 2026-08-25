# IO-Link event alarms → SIGMA alerts — design (scope)

**Date:** 2026-08-07
**Status:** Phase 1 BUILT & live-verified 2026-08-07 (Phase 2 = real per-brand event read, needs hardware)
**Author:** scoped with Hicham (superpowers:brainstorming)
**Branch (when built):** `feat/remote-io-ifm-support`
**Builds on:** `2026-08-07-di-alarms-to-sigma-alerts-design.md` (Pin 2 DI alarms) — reuses its
SIGMA alert client, watcher pattern, and lifecycle.

---

## 1. Purpose

An **IO-Link sensor** reports faults as structured **IO-Link Events** (over the protocol's
dedicated event channel), not as a dumb wire. Each event is self-describing: a **code**, a
**qualifier** (type = Error / Warning / Notification, mode = appeared / disappeared), and
**human text in the IODD**. So an IO-Link event alarm can be **fully automatic** — no typed
message, no chosen severity — unlike the Pin 2 DI alarm where the wire carries no meaning.

Goal: when an IO-Link sensor raises an event, the edge **auto-raises a SIGMA alert** whose
message + severity come straight from the event + IODD; the only thing the user configures
per port is *which SIGMA machine* it belongs to (and whether forwarding is on).

## 2. How an IO-Link event works (background)

```
sensor fault ──IO-Link Event──► master ──► edge reads event channel
   Event = { code: 0x4000, qualifier: {type: Error, mode: appeared} }
                          │
             IODD <EventCollection> maps code → text
                          ▼
        "Surchauffe capteur"  +  Error
```

- **Code** — 16-bit. Standard codes (IO-Link spec: e.g. `0x1800` short circuit, `0x4000`
  over-temperature, `0x8C..` maintenance) plus vendor-specific.
- **Qualifier.type** — Error / Warning / Notification.
- **Qualifier.mode** — appeared / disappeared / single-shot (single events have no "clear").
- **IODD `<EventCollection>`** — per-code `Name`/`Description` text, localised (FR/EN).

## 3. Adaptation to the SIGMA alert API

Reuse `POST /api/monitoring/alerts` (+ the open→acknowledge→resolve lifecycle, confirmed live
in the Pin 2 feature). Mapping event → alert payload:

| SIGMA field | Source |
|---|---|
| `machineId` | the machine configured for this IO-Link port (the one manual choice) |
| `message` | IODD event text for the code (localised); include the code, e.g. `"Surchauffe capteur (0x4000)"` |
| `severity` | **from the qualifier type** — Error→`critical`, Warning→`warning`, Notification→`info` (SIGMA's confirmed enum) |
| `type` | default `maintenance` (SIGMA enum {maintenance,quality,process,safety}); per-port override |
| `occurredAt` | edge timestamp when the event was first seen |
| `context` | optional: raw code + qualifier for traceability |

**Severity mapping is the natural fit** — IO-Link's Error/Warning/Notification lines up 1:1
with SIGMA's critical/warning/info.

## 4. What is new vs reused

**Reused (from the Pin 2 alarm feature):**
- `SigmaClient.create_alert` / `resolve_alert`.
- The watcher-in-the-telemetry-loop pattern, the dedupe/re-arm idea, the "human resolves"
  decision, the persisted open-alert id.
- IODD store + parser infrastructure; the port→machine picker UI.

**New:**
1. **IODD event parsing** — extend `iolink/iodd/parser.py` to extract `<EventCollection>`
   into `{code: EventText(name, description, severity_hint)}` per device. (Today it only
   *lists* EventCollection as a known child and skips it.)
2. **Driver event read** — a new `read_events(ip, port) -> list[IoLinkEvent]` on the vendor
   driver protocol. **Per-brand, feasibility TBD** (see §7). Returns active events
   `{code, type, mode}`.
3. **Event → alert mapping** — pure function combining a driver event + the IODD text + the
   port's machineId → the SIGMA payload above.
4. **`EventAlarmRegistry`** — per (master, port): forwarding on/off + machineId + type
   override; plus a map `code → open_alert_id` (dedupe key is the event **code**, since one
   port can have several distinct events open at once).
5. **`EventWatcher`** — polls each IO-Link port's events each sweep; on a newly-appeared code
   with no open alert → raise; on `disappeared` (or absence) → re-arm (SIGMA alert stays open
   for a human). Sibling of `AlarmWatcher`, same telemetry-loop wiring.
6. **UI** — on an **IO-Link** port: a "Transférer les événements IO-Link vers SIGMA" toggle +
   the machine picker (+ optional type). Optionally show the **event catalogue** decoded from
   the IODD so the user sees what alarms this sensor can raise.

## 5. Data model

`sigma_event_alarms` (config, one row per forwarded port):
```
master_mac TEXT, port TEXT, machine_id INTEGER, type TEXT, enabled INTEGER,
PRIMARY KEY (master_mac, port)
```
`sigma_event_open` (live dedupe state, one row per open event):
```
master_mac TEXT, port TEXT, event_code INTEGER, alert_id INTEGER,
PRIMARY KEY (master_mac, port, event_code)
```
Same create-if-absent + PRAGMA-reconcile migration pattern. Both thread-safe (a lock, like
`AlarmRegistry` — the watcher loop and API threads share them).

## 6. Lifecycle & dedupe (per event code)

```
event appeared, code has no open alert  → POST /alerts → store (code → alert_id)   RAISE
event still present, code already open  → nothing                                  DEDUPE
event disappeared (or gone), code open  → drop the local (code → alert_id)          RE-ARM
single-shot event (no disappear)        → raise once; re-arm on the next sweep
```
Dedupe key = **(port, event code)** — one port may have over-temp AND short-circuit open at
once; they are distinct alerts. Human resolves in SIGMA (same rationale as Pin 2).

## 7. Feasibility risk — the crux (must confirm on real hardware)

- **Does the master expose the IO-Link event channel over its management API?** This is
  per-brand, exactly like the ISDU/identity reads. ifm IoT-Core *does* surface device events
  (via an events datapoint / diagnosis), but the **exact datapoint and payload must be
  confirmed against a real ifm master** before the `read_events` driver is real. Some masters
  may not expose events at all.
- Until confirmed, the engine is proven with a **demo-simulated event source** (like the
  toggling DI proved the Pin 2 path) — everything above the driver is testable now.
- The event text depends on a **correct IODD** being installed for the device (we already
  require this for process-data decoding).

## 8. Proposed phasing

- **Phase 1 (build now):** IODD event parsing; `EventAlarmRegistry`; event→alert mapping;
  `EventWatcher` + telemetry wiring; the UI toggle + machine picker + decoded event catalogue;
  a **demo event source** so it is provable end-to-end (raise a real SIGMA alert from a
  simulated over-temperature). TDD, like the Pin 2 feature.
- **Phase 2 (needs hardware):** the real per-brand `read_events` (ifm first) once the master's
  event datapoint is confirmed; live-validate on a real sensor that actually raises an event.

## 9. Open decisions (need Hicham's call before the full spec)

1. **Severity mapping** — confirm Error→critical, Warning→warning, Notification→info.
2. **Message format** — `"<IODD text> (0x<code>)"`, FR text preferred, EN fallback? Include
   the code or not?
3. **`type`** — default `maintenance` with a per-port override, or a fixed value?
4. **Scope of "auto"** — is the machine the ONLY per-port input (forwarding + machine), with
   everything else from the event/IODD? (Recommended.)
5. **Phase 1 demo source** — OK to prove it with a simulated event now, real ifm event read in
   Phase 2? (Recommended — same approach that worked for Pin 2.)

## 10. Testing (when built)

Parser (EventCollection → text, multi-locale), mapping (event+IODD+machine → payload, severity
mapping, missing-IODD fallback), `EventAlarmRegistry` (round-trip + per-code dedupe state),
`EventWatcher` (appear→raise, dedupe, disappear→re-arm, several codes at once, failed raise
retries), telemetry wiring, API (config CRUD), frontend (toggle + catalogue + machine),
and a joint **live** test raising then cleaning up one real SIGMA alert from a simulated event.
