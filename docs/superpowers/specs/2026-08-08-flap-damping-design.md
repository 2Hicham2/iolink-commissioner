# Flap damping (clear-debounce) for SIGMA alarms — design

**Date:** 2026-08-08
**Status:** BUILT & live-verified 2026-08-08 (toggling DI: 3 alerts → 1)
**Author:** scoped with Hicham
**Branch:** `feat/remote-io-ifm-support`
**Builds on:** `2026-08-07-di-alarms-to-sigma-alerts-design.md` (TOR/DI alarms) and
`2026-08-07-iolink-event-alarms-design.md` (IO-Link event alarms).

---

## 1. Problem (observed live)

Both alarm paths re-arm the instant the signal drops, so a **chattering** input
(loose wire, vibration, a value sitting on the threshold) raises a *new* SIGMA
alert on every rising edge. Verified live: the demo's toggling event created
**3 alerts for one fault** (#6/#7/#8); the demo's toggling DI would do the same.
A chattering sensor must not spam the SIGMA board.

## 2. Fix — clear-debounce at the re-arm step

Keep the **first raise instant** (a real fault must alert fast). Only the
**re-arm** is debounced: after the signal goes clear, do **not** re-arm
immediately. Require it to stay continuously clear for `rearm_after` seconds.

```
High/active  -> raise once (armed -> open)                         RAISE (instant)
still High/active -> nothing; cancel any pending clear             DEDUPE
drops clear, alert open -> start clear timer, DO NOT re-arm        PENDING
clear held >= rearm_after -> re-arm (forget open locally)          RE-ARM
flicks back before window -> cancel timer, alert stays open        NO NEW ALERT
```

A signal that keeps flapping within the window yields **exactly one** alert.
Only a genuinely sustained clear re-arms; a later rising edge is then a new
fault episode → a new alert (correct). The SIGMA alert always stays open for a
human to resolve — debounce never resolves or hides anything.

## 3. Applies to BOTH watchers (one rule, two keys)

| | `AlarmWatcher` (TOR/DI) | `EventWatcher` (IO-Link) |
|---|---|---|
| clear = | port value `Low` | event code absent from `read_events` |
| debounce key | `(mac, port)` | `(mac, port, event_code)` |

Per-key debounce is preserved: on an IO-Link sensor, a flapping over-temp code
debounces independently of a distinct short-circuit code — one chattering code
never masks another real fault.

## 4. State & config

- **Pending-clear timers live in the watcher, in memory** (`dict[key] -> cleared_at`).
  No schema change. Restart safety is unaffected: `open_alert_id` is still
  persisted (so a restart never re-raises an already-open alert); only the
  transient debounce timer resets on restart, at worst lengthening one re-arm.
- **`rearm_after`** is a watcher constructor arg (default **30.0 s**), wired from
  `TelemetryService`. Deployment-level for now; per-port override is a later option.

## 5. Testing

- `AlarmWatcher`: flapping Low/High within the window raises once; sustained
  clear ≥ `rearm_after` re-arms; a rising edge after re-arm is a new alert;
  a mid-window flick-back cancels the timer (no new alert). Existing
  "clearing re-arms" test updated to advance the clock past the window.
- `EventWatcher`: same, per event code; two codes debounce independently.
- Both driven by an injected mutable clock — no real time, no network.
