# IO-Link Commissioner — project journal

Shared state file across Hicham's two Claude Code accounts. Every Claude session: read this at start, append a dated entry after meaningful work (newest first). Never delete history.

## Current state (as of 2026-07-17)

- **Git remote** (added later than this section's date): one remote only —
  `origin` = `github.com/2Hicham2/iolink-commissioner`. A second remote `me`
  (`ME4u-art/remote-io-ifm-support`) existed briefly and was **removed on
  2026-08-25 at Hicham's request** — everything goes to 2Hicham2. `master`
  tracks `origin/master` (1 commit ahead). **`feat/remote-io-ifm-support` is
  NOT pushed** and has no upstream, so push it by name:
  `git push -u origin feat/remote-io-ifm-support`.

- **M1 + M2 COMPLETE** on branch `master`: DCP/MAC discovery, classifier + device catalog, SQLite inventory, IP set/blink, FastAPI; vendor-driver framework with **generic** + **ifm** drivers (port name read/write with write-verify; unit stored as app label), port REST API, React+Vite connector-view frontend.
- Line/Machine assignment: user-defined `line`+`machine` per master (factory-agnostic, autocomplete from entered values only), Assigner modal, `POST /api/masters/{mac}/location`, SQLite auto-migration.
- Frontend polish done: lucide-react (bundled offline), realistic M12Connector SVG, a11y, modal UX, responsive CSS.
- Port count + mode: catalog has 4/6/8/16-port models (ifm AL1320/AL1350, Balluff BNI0006, Turck TBEN-L16); classifier matches type-string before OUI. Port mode config (IO-Link/DI/DO/Disabled) via `write_port_mode` + `can_write_mode`.
- **Branch `feat/remote-io-ifm-support` (16 commits, NOT merged):** `kind` discriminator (`iolink_master`|`remote_io`), Add-by-IP (`POST /api/masters/add`, IoT-Core identify), `IfmIoDriver` (iolink/vendors/ifm_io.py) for ifm DI modules over IoT-Core, 16 DI channels flat-indexed, remote_io port writes (invert/debounce/hold), IoT-Core IP change, DI-channel connector view + DiChannelPanel + Add-by-IP modal. classify() returns `OTHER_DEVICE` for recognized non-masters.
- **Live hardware validated 2026-07-04:** `scripts/smoke_al4042.py` against real AL4042 at 192.168.1.250 — identify, read_ports (16 channels), write_channel debounce round-trip all passed. Confirmed ifm IoT-Core setdata payload key is **`newvalue`** (not `value`).
- Tests: 81 backend pytest + 7 frontend Vitest passing (on the feature branch).

### Pending

- Final whole-branch review + merge decision for `feat/remote-io-ifm-support`.
- M2-balluff + M2-turck concrete drivers; exact per-model faceplates; mDNS discovery; auth + audit log.
- M1 hardware smoke test on a real Linux edge box on the plant segment (deferred).
- Wellauto AUCP 12DIOP port-config blocked pending its Modbus register map.

## Session log

### 2026-08-21 — Setup hardening: re-point guard, client leaks, concurrent-setup races

Follow-on to the in-app SIGMA setup entry below (whose commits landed this day
too). That work made the box pairable once; this makes it safe to pair **twice**.

- **Re-pointing at a *different* SIGMA is now refused (409).** `signal_id` and
  `open_alert_id` are issued by **one specific SIGMA server** — carrying them to
  another one makes them stale at best and dangerous at worst (values pushed
  onto a stranger's signal). `POST /api/setup/manual` and `/api/setup/pair` now
  reject a **different `base_url`** while any published signal exists. Same
  `base_url` (credential rotation) is unaffected — that case stays easy.
- **httpx client leaks closed.** The verification `SigmaClient` from
  `setup/manual` was never closed, and installing new telemetry credentials
  dropped the outgoing client without closing it — so every re-pair leaked one.
  Both are closed now.
- **Credential-save race removed.** `save_config` wrote through a **fixed** temp
  filename, so two concurrent saves could clobber each other mid-write. Now
  `tempfile.mkstemp()` per write (still owner-only from creation), cleaned up if
  the write fails.
- **Setup serialised.** One `threading.Lock` covers the whole
  verify -> save -> apply sequence in both setup endpoints, so two concurrent
  setup requests cannot interleave.
- **Way back to the Setup screen documented** (`docs/DEPLOYMENT.md`): delete
  `secrets/sigma.json` and restart. The re-point refusal is documented there too.
- **Tests:** 3 backend cases for the re-point guard (`tests/test_api_setup.py`)
  plus a new `frontend/src/App.test.jsx` — fail-open when the setup-status call
  errors, Setup shown when unconfigured, and skipping it (it is **never** a hard
  gate).

Also this day: the BUG-1/BUG-2 release-blocker notes were dropped from the docs,
both being fixed (`7d7884e`).

**Suites re-verified green at this HEAD on 2026-08-24: 562 backend pytest
(3 hardware-skipped) + 84 frontend Vitest.** Commits `a57f163`, `7d7884e`.
Branch `feat/remote-io-ifm-support` still **NOT pushed** — 246 commits local,
179 ahead of `me/main`, nothing on `origin`.

### 2026-08-20 — In-app SIGMA setup: pairing code + manual, no restart

The box no longer needs a hand-placed `secrets/sigma.json`. New Setup screen
(first run, skippable) takes either a **one-time pairing code** or typed
credentials; both verify with SIGMA **before** persisting, write owner-only
(`0600` / restricted ACL), and activate SIGMA **at runtime**.

Key change: `_sigma_cfg` was read once at startup and captured by **two**
consumers (telemetry's constructor arg and the `_sigma_client()` closure), so a
box that booted unpaired stayed inert until a restart. Config is now held in a
mutable holder both read *through*, plus `TelemetryService.configure_sigma()`
which rebuilds the forwarder/alarm/event halves and starts loops that did not
exist at boot.

`redeem_code()` targets SIGMA's `POST /api/edge/pair`, which the SIGMA team has
**not shipped yet** — a 404 surfaces as `pairing_unsupported` and the UI tells
the operator to use manual mode. Manual mode needs **zero** SIGMA changes and
works today. Request document for their team:
`docs/superpowers/specs/2026-08-20-sigma-team-request.md`.

### 2026-08-20 — Brainstorm PARKED: SIGMA-served edge agent (download + pairing)

Started designing how the app becomes **software a client downloads from inside SIGMA** and self-connects. **Parked at the design-approval gate at Hicham's request — no code written, nothing in the app changed.**

📄 **Spec (draft): `C:\Users\Administrateur\docs\superpowers\specs\2026-08-20-sigma-served-edge-agent-design.md`** — read this to resume.

Decisions reached: client gets a short **single-use pairing code** from SIGMA, pastes it into a first-run **Setup page**; the agent redeems it via a new `POST /api/edge/pair` for the credentials of a **dedicated SIGMA user per edge box**.

Two constraints drove it: (a) **SIGMA is another team's** — changes need negotiation, so minimise their work; (b) **SIGMA has only user login→session token, no machine/service tokens** — so asking for a "long-lived agent token" would mean inventing new auth *and* would be **more fragile** (our agent recovers from 401 by re-logging-in, which needs username+password). A dedicated **user account** reuses what SIGMA already has and needs **zero change to our login logic**.

Known architectural work if we build it: `create_app()` reads `secrets/sigma.json` **once at startup**, so an unpaired box stays inert until restart — needs `TelemetryService.configure_sigma(config)` to activate forwarding at runtime.

❓ Open for the SIGMA team: multiple user accounts per client? code per site or per agent? re-pairing semantics?

### 2026-08-12 (P0) — Release-blocker fixes: deps + production entrypoint (toward client-edge deploy)

Kicked off the finish plan (docs/DEPLOYMENT.md holds the full edge install + cleanup guide, Windows **and** Linux). P0 = things that block installing at a client at all:

1. **BUG-1 deps consolidated.** `asyncua` was imported (OPC-UA driver + runners) but missing from `pyproject.toml` — only in a legacy `requirements.txt`, so `pip install .` under-installed. Added `asyncua>=2.0.1` to `pyproject.toml` dependencies and **deleted `requirements.txt`**. Single source of truth now.
2. **BUG-2 production entrypoint.** `serve_local.py` is dev-only — hardcodes NIC `192.168.1.249`, subnet `192.168.1.0/24`, binds `127.0.0.1:8080` (localhost only → unreachable from other PCs). Added **`serve.py`**: env-driven (`IOLINK_NIC_IP` required; `IOLINK_SUBNET` defaults to the NIC's /24; `IOLINK_HOST` default `0.0.0.0`; `IOLINK_PORT` 8080; `IOLINK_DB`), binds all interfaces, keeps the no-cache-HTML middleware + `served/` mount + driver cache. Same runner works on Windows (NSSM) and Linux (systemd). Compiles clean; env/derivation logic verified. **Still needs a live smoke run — folded into the P1 fresh-install dry-run** (can't bind :8080 while the dev app is up).
3. **QA gate:** full suites green — **528 backend pytest (2 hardware-skipped) + 76 frontend Vitest.**

Cross-platform status: **Windows proven (running all session); Linux supported-by-design but not yet run once — needs the dry-run before promising a client.**

**`/code-review` pass — 4 findings, all fixed + tested:**
1. **(data integrity) Multiplier retune caused a phantom jump in SIGMA.** `value = raw * multiplier` rescaled the WHOLE history on every change — when ROT-01 went ×16 while published (raw ~407), SIGMA jumped ~407→~6752 in one interval (a ~+6000 false spike; already happened live today). Fixed with a **rebaseline anchor**: `SigmaSignal.mult_base_raw/mult_base_value` (new REAL cols, default 0/0 → old behaviour for never-retuned signals); emitted value is now `base_value + (raw - base_raw) * multiplier`, and `set_multiplier` snapshots `(current raw, value-so-far)` so only pulses AFTER a retune use the new factor — series stays continuous. Endpoint reads the live raw count from the shared `CounterStore`. New test `test_retuning_a_multiplier_keeps_the_emitted_series_continuous` (x1→x10 mid-stream gives 1,2,12,22 not a jump).
2. **serve.py crashed on empty/malformed env.** `_env()` treats set-but-empty as unset; NIC validated as IPv4; bad `IOLINK_PORT` exits with a clean message, not a traceback. Verified.
3. **serve.py duplicated serve_local.py.** Extracted `iolink/edge.py::build_edge_app(nic, subnet, db_path, static_dir, …)`; both entrypoints now call it — no drift.
4. **Latency constants hardcoded in create_app.** `report_interval` / `forward_concurrency` are now `create_app` args (defaults 0.5 / 4), threaded from the factory; demo/tests no longer forced.

**Suites green: 529 backend (2 hw-skipped) + 76 frontend.** Live app still on old code (harmless — rebaseline is behaviour-neutral for existing signals on restart). Next: P1 cleanup (strip demo/tests/scratch, fresh-DB, service install, dry-run). Branch still NOT pushed.

### 2026-08-12 — Per-signal Comptage multiplier (pieces per pulse) + SIGMA re-push after platform-side deletion (factory, live)

Two things this session, both live on the real AL4042 (`00:02:01:70:15:5b`, .102):

1. **SIGMA had dropped all 4 module signals** (dashboard SIGNAUX: 0) — they were deleted on the **SIGMA platform side**, but locally still marked published (ids 87–90), so the app wouldn't re-push. There is **no unpublish/re-push endpoint** yet. Recovered by hand: re-created the 4 signals on SIGMA (new ids **1=SCOTCHEUSE, 2=ROTATIF, 3=emb01, 4=emb02**), remapped `sigma_signals.signal_id`, set watermarks to now, and pushed current counts. Live flow resumed on the new ids (ROTATIF/emb01 forwarding again, backlog 0). **Idea parked (Hicham said "later"): a "Republier vers SIGMA" button so he can do this in one click if SIGMA drops signals again.**

2. **Per-signal Comptage multiplier (pieces per pulse).** ROTATIF (ROT-01, CH07) pulses **once per box of 16**, so the count must be ×16. Added a per-signal scale factor applied at emit time — **the raw edge count stays raw in `CounterStore`; only the value sent to SIGMA is scaled**, so the factor can be retuned live without corrupting the counter or republishing.
   - **Backend:** `SigmaSignal.multiplier: float` + `_as_multiplier()` guard (absent/≤0 → 1.0); migration adds `multiplier REAL DEFAULT 1`; `save_draft(multiplier=…)` + new `set_multiplier()` (works on a **published** signal too — scales the value, not the immutable SIGMA identity). Collector Comptage branch: `value = bump(...) * sig.multiplier`. New endpoint `POST /api/masters/{mac}/ports/{port}/signal/multiplier`; `multiplier` added to `SignalDraftRequest` + `get_signal`.
   - **Frontend (`DiChannelPanel`):** "Pièces par impulsion (×)" input, shown only for Comptage. Editable pre-publish (saved with the draft); on a published signal it's a live retune with an **Appliquer** button hitting the multiplier endpoint. `api.setMultiplier`. Frontend rebuilt to `served/`.
   - **Live-verified:** set ROT-01 ×16 via the endpoint; raw edge count 422 → emitted to SIGMA (id 2) 6640,6656,…,6752 (+16/pulse, = 422×16). backlog 0. New test `test_a_comptage_multiplier_scales_the_emitted_count`; collector (18) + api-signals + counters + DiChannelPanel (6) suites green.

**Delay tuning (same day, live):** lowered SIGMA lag by two knobs threaded through `TelemetryService` → `Collector`/`Forwarder` and set in `api.py`: **`report_interval` 1.0s → 0.5s** (coalesce window per port — halves the worst-case wait before a changed count is written) and **`forward_concurrency` 1 → 4** (forward up to 4 signals' values to SIGMA in parallel, killing head-of-line waiting when several pulse at once). Steady-state end-to-end now ~0.5–1s (was ~1–2s). Safe at the current signal count; **SIGMA's one-value-per-request is the hard ceiling** — only a SIGMA-side batch endpoint beats it. Live after restart: all 4 signals emitting, backlog 0, no errors. `collect_floor` stays 0 (module read ~0.6s is the floor).

**Ops gotcha this session:** after restarting the app the module's **HTTP/IoT-Core server hung** (ping OK, port 80 refused connects) — stayed dead even with **zero** processes touching it, so it was a **device-side hang, not the app** (initial "duplicate instance" guess was wrong: the two `serve_local.py` PIDs are a launcher-shim parent + real python child = one app). It **recovered on its own** after ~1 min; counting resumed. If it hangs again and doesn't clear, power-cycle the AL4042. **All commits still NOT pushed.**

### 2026-08-11 (pm) — SIGMA telemetry delay: root-caused and fixed (factory, live)

**Live-verified on the real AL4042.** Edge-side pulse counting worked (ROTATIF caught every pulse), but the counts reached SIGMA with a big, growing delay. Root cause was **not InfluxDB and not SIGMA** — it was the **forward step** (edge→SIGMA): the forwarder posts **one value per HTTP request** (~2–3/s), and fast collection was flooding it. Three fixes + a one-time recovery:

1. **Skip devices with no published signal** (commit `88bf4cd`). The collect sweep read **every** master sequentially; the dead **AL1590** (`00:02:01:10:c1:aa`, .12, unplugged) took ~30 s to time out **every sweep**, stalling the loop → the module was only sampled every ~30 s. Now `collect_all_once` skips a master with no published signal (its data goes nowhere anyway). `TelemetryService` stores `self._registry`; guard no-ops when registry is None. **Live: value spacing 31 s → ~1 s.**
2. **Write a digital point only when the value changes** (commit `d2c300a`). Fast sweeps (~0.6 s) re-wrote the same value every sweep → duplicate flood. Now emit only on change (`self._last_digital`). Also fixes a latent bug: a draft (`signal_id` None) tagged points with the string `"None"` instead of `""`.
3. **Coalesce to a bounded cadence** (commit `b62f2df`). Dedupe wasn't enough — a fast counter still wrote on **every increment**, exceeding the forwarder's rate. Now a digital port is written **at most once per `report_interval` (default 1 s)**: the counter `bump()`s every sweep (exact edge count preserved), but only the **latest total** is reported per window (SIGMA gets 100→108, not the flood between). **Bounds forward load regardless of pulse rate / master count** — this is the answer to "will many masters cause delay": no, coalescing caps it.
4. **One-time backlog recovery (operational, not code).** The pre-fix flood left ~750+ duplicate points queued in InfluxDB that would drain slowly. Advanced the forward watermark (`sigma_forward`) past it for signals 87–90 — safe because the counts persist in `CounterStore`, so nothing was lost. **Live result: backlog 0, SIGMA ROTATIF jumped straight to the real 41, stays in sync.**

**527 backend tests. All commits NOT pushed.** Bottleneck note for scale: SIGMA is one-value-per-request; coalescing to 1 s/port keeps it healthy, but **batching values to SIGMA** (if the API ever supports it) is the next lever for very many fast signals.

### 2026-08-11 — Edge-side pulse counting for Comptage; demo module; cache-busting

- **Edge-side pulse counting (commit `29dd07f`, 523 backend tests).** A Comptage channel was sending the raw bit (0/1) — a *state*, not a piece count. Counting must be on the edge (the collector sees every Low→High pulse; SIGMA only gets a value on the forward cadence and would miss pulses between samples). New `CounterStore` (SQLite, locked) keeps a **persistent** per-(master,port) rising-edge tally — survives restart so SIGMA never sees the count jump back. `Collector` now emits the cumulative count for a **published Comptage** channel; everything else stays 0/1. Wired via `TelemetryService(counter_store=…)` ← `CounterStore(db_path)`. Also fixed a latent bug: a draft (signal_id None) tagged points with the string `"None"` instead of `""`. **Accuracy is bounded by the collect cadence** — catches pulses slower than a sweep; high-speed counting needs a dedicated fast DI poll (later phase). Hicham's SCOTCHEUSE/ROTATIF/emb01/emb02 are typed Comptage, so once reconnected they'll report climbing piece counts, not 1/0.
- **Cache-busting (commits `6f93b3b`, demo mirror).** After every `vite build` the browser served the OLD cached `index.html` → stale bundle (new fields invisible, publish clicks no-op'd — bit Hicham twice). Added a middleware in **both** `serve_local.py` and `demo.py` that sets `Cache-Control: no-cache/no-store` on HTML; hashed JS/CSS stay cacheable. Verified: `/` → no-cache; assets untouched.
- **Demo remote-IO module.** `demo.py` now has a fake ifm AL4042 (16 channels, a few toggling High) so the whole channel→signal UI can be explored offline. Seeded straight into inventory (kind=remote_io; DCP scan is master-only); `driver_lookup` routes its IP (192.168.1.20) to a new `FakeRemoteIo`. **CAVEAT:** the demo shares the real `secrets/sigma.json`, so **do NOT publish in the demo** (creates a real, immutable SIGMA signal from fake data) — drafts only.
- **State note:** the real module (192.168.1.102) is currently **disconnected** — "ne répond pas" is expected; published config (CH03/07/11/15) persists and resumes on reconnect.

### 2026-08-10 (am-4) — First real module signals live in SIGMA; published-signal config now visible

**Milestone — the AL4042 module is streaming to SIGMA.** Hicham configured channels in the UI but nothing appeared, because the "Créer le signal SIGMA" clicks hit the **cached old bundle** (stale JS) so the signals stayed local drafts, never created in SIGMA. Published them via the API (`POST …/ports/{n}/signal/publish`). Now live and forwarding (value = DI High/Low → 1/0, ~30 s cadence, verified in SIGMA `signal-values`):

| Signal | Channel | Name | Machine |
|---|---|---|---|
| #87 | CH03 (P2/pin4) | SCOTCHEUSE | PACK-01 (66) |
| #88 | CH07 (P4/pin4) | ROTATIF | ROT-01 (41) |
| #89 | CH11 (P6/pin4) | emb01 | EMB-01 (45) |
| #90 | CH15 (P8/pin4) | emb02 | EMB-02 (49) |

- **CH09 "ENROBEUSE"** is named but has no machine/signal yet — publish pending (likely ENR-01).
- **UI fix (commit `7e5dba5`):** a published signal used to lock to just "Signal #N publié — verrouillé", hiding its binding. Now it shows machine/type/unit/id-IoT **read-only** in both `DiChannelPanel` and `PortConfigPanel`. 76 frontend tests.
- **Recurring gotcha — stale JS bundle:** after every `vite build`, the browser serves the OLD bundle from cache; the fix is a hard-refresh / cache-bust. This bit Hicham twice (channel signal block invisible; publish clicks no-op). **TODO: add no-cache headers for `index.html` in `serve_local.py`** so `served/` is always picked up fresh.
- **State note:** Hicham disconnected from the module afterwards, so `192.168.1.102` is now unreachable — the config page correctly shows "ne répond pas", and live values pause until it's reconnected. Published signals + their associations persist regardless.

### 2026-08-10 (am-3) — SIGMA signal per remote-IO channel (machine + unit), like a master port

Made every module channel configurable with a machine + unit + type — i.e. a channel can now become a SIGMA signal, same as a master IO-Link port. Commit `dd02990`, `517` backend + `76` frontend tests, NOT pushed. Live-verified on the AL4042.

- **Backend keying bug fixed** (was blocking channel signals entirely): the signal/alarm API's `_designation(port)` always returned `Xxx`, but the collector labels a remote-IO channel `CHxx`. So a published channel signal never matched its readings → nothing forwarded. Now `_designation(mac, port)` is **kind-aware** (delegates to the collector's `designation(kind, port)`): `CHxx` for `remote_io`, `Xxx` for a master. All 8 callers updated. Tests: channel keys as CH03, master still X02.
- **Frontend:** `DiChannelPanel` gained the **Signal SIGMA** block (type Comptage + optional unit + machine picker + id IoT), with **one unified "Enregistrer"** (device settings + signal draft) and a separate irreversible **"Créer le signal SIGMA"** — mirrors the master port's one-button pattern. `ConnectorView` now passes `mac` to the panel. A channel's High/Low → 1/0.
- **Live check:** channel 7 (P4/pin4, "ROTATIF") shows the block; **id IoT = `IOT-<mac>-CH07`** (proves the CHxx keying); 13 real SIGMA machines in the picker; "Créer le signal SIGMA" gated until a machine is chosen. NOTE: after a frontend rebuild the browser cached the old bundle — hard-reload / cache-bust to pick up `served/`.
- **Next to make a channel actually stream to SIGMA:** pick a channel → machine → publish (irreversible), then the collector forwards its 1/0. Still no channel published yet.

### 2026-08-10 (am-2) — Remote-IO read perf: getdatamulti batch + driver-profile cache (config page unblocked)

The AL4042 module's config page failed with "Ce maître ne répond pas". Root cause was **not** the device (it pings, IoT-Core answers, `getdatamulti` of 80 leaves = 0.33 s): a full `read_ports` was **~14 s** and, run every collect sweep, **saturated the module's HTTP server**, so the config page's own read collided and timed out. Two fixes (commit `e9a8f8d`, `515` backend tests, NOT pushed):

1. **Batch the read** — `read_ports` did ~80 sequential `getdata` (5 leaves × 16 ch). Now ONE ifm IoT-Core **`getdatamulti`** request. Fixed in the **live path `AutoDriver._read_remote_io`** (the one actually used — the module's driver is `auto`, NOT `IfmIoDriver`; I fixed IfmIoDriver too but it wasn't the hot path). Absent pins are omitted from the batch, so no separate sequential port-count on the hot path. `getdatamulti` datatosend = leading-slash datapoint addresses; the device omits over-range/absent ones and keeps top-level code 200.
2. **Cache the driver** — `get_driver("auto", ip)` builds a fresh `AutoDriver` each call, throwing away its cached `gettree` profile → **~3 s gettree every read**. `serve_local.py` now wraps `driver_lookup` to reuse one instance per `(name, ip)`. Only the static device shape is cached; live High/Low is always re-read.

**Result:** module read **14–20 s → 3.4 s first call (gettree), ~0.6 s after**. Config page loads; all 16 channels show live High/Low (e.g. P4/pin4 = channel 7 = High, named "ROTATIF"). ifm `gettree` on the AL4042 ≈ 3 s — worth knowing.

**Still pending for live module→SIGMA:** no signal is configured on any module channel yet (sigma_signals empty) → nothing forwards. Next: map a real channel → machine → publish, then the collector streams its 1/0 to SIGMA. (Also: the collector still reads no-signal devices every sweep — a future "skip devices with no published signals" would cut needless load further.)

### 2026-08-10 (am) — Factory run: InfluxDB restart + SigmaRegistry concurrency fix; SIGMA delivery confirmed

Hicham ran the **real** app on the factory floor (`serve_local.py` / launch name `iolink-live`, port 8080; NIC 192.168.1.249 on the .1 segment). Discovery found real hardware: ifm **AL1590** master (192.168.1.12) + ifm **AL4042** Remote I/O (192.168.1.102, online). Latest built UI is in `served/`. NOT pushed.

- **InfluxDB was down** → started it. Gotcha: two installs — WinGet `influxd` **v2.7.12** refused the data (migration `create authorizationhashedindexv1 bucket` from a newer version); the data is owned by **`C:\Program Files\InfluxData\influxd.exe` v2.9.1**. Start **that** one. Now `pass — ready for queries and writes`. App link verified: token authenticates, bucket `sigmatest` present (`secrets/influx.json` → localhost:8086, org `sigma_org`).
- **Bug fixed — `sqlite3.InterfaceError` in telemetry (`last_error="InterfaceError"`):** `SigmaRegistry` had `check_same_thread=False` but **no lock** (missed when the other registries got locks earlier). The collect + forward threads share one connection → concurrent cursors throw. Consequence: stuttered forwarding and **duplicate values in SIGMA** (set_forwarded_upto failing after a successful send → re-send). Fix: `threading.RLock` + serialise every method (commit `7417a64`, `513` backend tests, +concurrency regression test). After app restart, `last_error` cleared to `""` and the backlog drains cleanly.
- **Does the signal reach SIGMA? YES — confirmed on the SIGMA side.** Signals 65–69 (`TEST telemetry…`, `STRESS-TEST-*`) exist and hold values; backlog draining = watermarks advancing = SIGMA accepting. **Caveats:** (a) what's flowing now is the **buffered backlog** (InfluxDB data timestamped Aug 4), not live readings, because the **collector can't reach the live masters** — `read_ports` on AL1590/AL4042 returns `unreachable_connecttimeout` (network/device reachability, separate issue to chase); (b) pre-fix **duplicates** exist in SIGMA (≈7× per timestamp on signal 65) from the InterfaceError re-sends — no new dupes now that it's fixed.
- **Pending:** why the masters time out on `read_ports` from the app (discovery sees them, port reads don't) — likely IoT-Core HTTP path/port/firewall on the factory net. Chase next to get **live** telemetry (not just backlog) into SIGMA.

### 2026-08-08 (pm-7) — One "Enregistrer" for the whole port (device + SIGMA)

Follow-on to pm-6. Hicham: "I want just one button for both parts." A port still had the device-config save (top) AND the SIGMA "Enregistrer le signal" — two buttons both reading "Enregistrer", looking like duplicates. Collapsed to a **single bottom "Enregistrer"** that commits the whole port in one click: the device write (pin modes, name, unit) + the SIGMA signal draft + the IO-Link event alarms (or a DI alarm). Commit `54cee9b`, NOT pushed. **72 frontend tests pass**, rebuilt to `served/`, verified live on X02 (one click → device + signal + event-alarm calls together, no SIGMA writes).

- **`saveAll()`**: `writeDevice()` then the per-mode SIGMA save; a device-write failure does **not** abort the SIGMA save (independent concerns, each surfaces its own error).
- **"Créer le signal SIGMA" stays a separate button** — publishing a SIGMA signal is **irreversible** (can't rename/delete), so it must never be folded into a routine save. It now also writes the device first, so a publish commits everything. Demoted to a ghost button so the irreversible action is the *less* prominent one.
- `saveAlarm()` guards machine+message itself now (the gating moved off the removed per-section button). `.port-actions` row with a divider.
- Decision recorded: an alert carries `machineId` only, **no `lineId`** — machine-centric on purpose (see pm-5); a machine may be on several lines and a SIGMA alert has one line slot.

### 2026-08-08 (pm-6) — Unify an IO-Link port's signal + events (one machine, one save)

UX fix Hicham asked for: on an IO-Link port the event-alarm block duplicated the machine picker and had its own save button. An IO-Link port is one measuring point on one machine, so its telemetry signal and its event alarms belong to the **same** machine — folded the event controls into the Signal SIGMA block. Commit `823992b`, NOT pushed. **71 frontend tests pass**, frontend rebuilt to `served/`, verified live on X02.

- **One machine picker** (the signal's) — the event block's second picker is gone; events reuse `machineId`.
- **One save**: `saveSignal`/`publishSignal` now also `persistEventAlarm()` — "Enregistrer le signal" saves the signal draft *and* the event alarm; publish does too. Forwarding **off** at save → `deleteEventAlarm` (clears any stored alarm). New `persistEventAlarm()` refuses (shows an error) if forwarding is on but no machine is chosen.
- On a **published** (locked) port the signal buttons are gone, so events keep a small dedicated "Enregistrer les alarmes" save; the machine is already fixed by the published signal.
- Event state lifted into `PortConfigPanel` (evtEnabled/evtType/evtCatalogue…), loaded in the signal effect (adopts the event alarm's machine only if no signal draft set one). Deleted `EventAlarmBlock.jsx`/`.test.jsx`; coverage migrated into `PortConfigPanel.test.jsx` (single-picker, folded-save, off→delete, catalogue, load-existing).
- **Open follow-up (noted, not done):** deleting an event-alarm *config* doesn't clear its `sigma_event_open` dedupe rows, so a re-enable can be wrongly deduped (bit a repeated demo run). Minor; a live re-arm clears it. Also the IODD-event decode was proven end-to-end with a crafted IODD (0x4000 → "Surchauffe capteur") — existing Phase-1 parsing, no code change.

### 2026-08-08 (pm-5) — Flap damping (clear-debounce) for BOTH alarm paths + line question

**Flap damping — built + live-verified.** Both alarm paths re-armed the instant the signal dropped, so a chattering input raised a *new* SIGMA alert on every rising edge (observed live: the toggling demo made 3 alerts for 1 fault). Fixed with **clear-debounce at the re-arm step**: first raise stays instant, but re-arm now requires the signal to stay clear continuously for `rearm_after` seconds. A signal flapping within the window yields exactly one alert; only a sustained clear re-arms (a later edge is then a genuine new episode). SIGMA alert always stays open for a human. Spec: `docs/superpowers/specs/2026-08-08-flap-damping-design.md`. TDD. **512 backend + 70 frontend tests pass.** Branch `feat/remote-io-ifm-support`, NOT pushed.

- **One rule, both watchers, independent keys:** `AlarmWatcher` (TOR/DI) keys the debounce timer on `(mac, port)`; `EventWatcher` (IO-Link) on `(mac, port, event_code)` — so on an IO-Link sensor a flapping over-temp code debounces independently and never masks a distinct short-circuit code (test proves the short-circuit still raises immediately mid-debounce).
- **State:** transient in-memory `_pending_clear` dict on each watcher (no schema change). `open_alert_id` is still persisted, so restart safety is unchanged; only the debounce timer resets on restart (at worst lengthens one re-arm). `rearm_after` is a watcher ctor arg (default **30 s**), wired through `TelemetryService`. Per-port override deferred.
- **Existing re-arm tests updated** to the debounced contract (advance an injected mutable clock past the window); added flap tests: flapping→one alert, mid-window flick-back cancels the timer, per-code independence.
- **Live proof (with cleanup):** restarted demo on the new code, configured a TOR alarm on the toggling X03 wire, let it flap ~25 s → **exactly 1 SIGMA alert (#10)** created (was 3+ before), then ack→resolve→delete back to `[1,2]`.

**Line-association decision (no code change):** an alert carries `machineId` only, never `lineId` — SIGMA shows `-` in the LIGNE column because it does not back-fill line from machine. Confirmed machine 40 (PET-01) knows its lines (`lineId:12, lineIds:[12,13]`), so attaching a line *is* possible. But a machine can be on multiple lines and a SIGMA alert has a single `lineId` slot; a shared machine failing hits every line it's on. **Hicham's call: keep alerts machine-centric for now** (the machine carries the impact; don't pick/duplicate a line). So no lineId is sent — current behavior is intended, not a bug.

### 2026-08-07 (pm-4) — IO-Link event alarms → SIGMA alerts (Phase 1, built + live-verified)

An **IO-Link sensor's events** (structured code + qualifier) now auto-raise SIGMA alerts — message + severity come from the event + IODD, so the only per-port choice is the machine. Distinct from the Pin 2 DI alarm (a dumb wire, manual message). Spec: `docs/superpowers/specs/2026-08-07-iolink-event-alarms-design.md` (Phase 1 done; Phase 2 = real per-brand event read, needs hardware). Branch `feat/remote-io-ifm-support`, NOT pushed. TDD. **508 backend + 70 frontend tests pass.**

- **Severity mapping (IO-Link → SIGMA, confirmed enums):** Error→`critical`, Warning→`warning`, Notification→`info`. Type default `maintenance` (per-port override). Message = `"<IODD text> (0x<code>)"`, FR-preferred, generic `"Événement IO-Link 0x<code>"` when the IODD lacks the code.
- **IODD event parsing** (`iolink/iodd/parser.py` + `types.py`): extract `<EventCollection>` → `{code: IoddEvent(code, type, name, description)}` on `DeviceDescription.events` (was listed as a known child but skipped). `ParamService.describe(vendor, device)` added so the watcher can decode.
- **`iolink/gateway/event_alarms.py`:** `event_to_alert` (pure mapping incl. unknown-code fallback), `EventAlarmRegistry` (config table + `sigma_event_open` dedupe **per (port, event code)** — a port can have several events open at once), `EventWatcher` (appear→raise, dedupe, disappear→re-arm; failed raise not recorded → retries). Locked for thread-safety.
- **Telemetry:** `EventWatcher` runs in the loop when SIGMA + event registry + `param_service.describe` are present (no InfluxDB). **API:** GET/POST/DELETE `/api/masters/{mac}/ports/{port}/event-alarm` + GET `.../events` (the IODD-decoded event catalogue). **Demo:** `demo.py` port 2 raises a toggling over-temp event (0x4000) so it's provable.
- **Frontend:** new `EventAlarmBlock.jsx` on IO-Link ports — a "Transférer les événements IO-Link vers SIGMA" toggle + machine picker + type + the decoded **event catalogue** (severity-coloured chips). Own component to keep `PortConfigPanel` lean; 5 tests.
- **Live e2e (with cleanup):** configured event forwarding on X02 → the demo event fired → `EventWatcher` raised **real SIGMA alert #5** (`severity=critical` from the Error qualifier, machineId 40, status open); dedupe = 1; cleaned up (ack→resolve→delete) back to the 2 pre-existing alerts. UI confirmed: X02 shows both "Signal SIGMA" and "Alarmes événements IO-Link".
- **Phase 2 (pending, needs hardware):** the real per-brand `read_events` (ifm IoT-Core event datapoint TBD) + live-validate on a sensor that actually raises an event. Everything above the driver is done.

### 2026-08-07 (pm-3) — DI alarms → SIGMA alerts (full feature, backend + UI)

New capability: a **DI port marked as an alarm** raises a **SIGMA alert** when it goes High — distinct from telemetry (Pin 4 = value on a timeline; the alarm DI = "something's wrong, come look"). Spec: `docs/superpowers/specs/2026-08-07-di-alarms-to-sigma-alerts-design.md`. Branch `feat/remote-io-ifm-support`, NOT pushed. TDD throughout. **487 backend + 65 frontend tests pass.**

- **SIGMA alert API (read live from `api-sigma.qrcodeready.com/api/docs?format=json`):** `POST/GET /api/monitoring/alerts`, `.../{id}` GET/PUT/DELETE, `.../{id}/acknowledge`, `.../{id}/resolve`. Unlike signals, alerts are a **full lifecycle** (open→acknowledge→resolve), deletable, tied to a **machine** (+ optional signalId), with **message/severity/type/occurredAt**. Sample real alert: `{message:"Temperature machine elevee", severity:"high", type:"maintenance", status:"open"}`.
- **Decision (with Hicham): auto-raise, human resolves, with dedupe.** One open alert per port; raise on Low→High, dedupe while High, **re-arm on clear** (SIGMA alert stays open for maintenance — an alarm that self-clears is often an intermittent fault, must leave a trail). No auto-resolve (future per-alarm toggle). Master Pin 2 as a *separate readable channel* stays out of scope (per-brand); the watcher is pin-agnostic and fires on any DI value the driver exposes (demo proves it via the toggling master DI).
- **Backend** (commit 3b7f090): `sigma_client.create_alert`/`resolve_alert`; new `iolink/gateway/alarms.py` = `AlarmRegistry` (SQLite `sigma_alarms`, persisted `open_alert_id`) + `AlarmWatcher` (raise/dedupe/re-arm, failed raise stays armed to retry); `telemetry.py` runs the watcher in the loop when SIGMA is configured (**no InfluxDB needed** — alarms read live, don't buffer); `api.py` GET/POST/DELETE `/api/masters/{mac}/ports/{port}/alarm`. 21 new tests.
- **Frontend**: on a DI port a **Signal/Alarme** segmented toggle. Alarme form = Message · Sévérité (Faible/Moyenne/Élevée/Critique) · Type (Maintenance/Qualité/Production) · Machine (shared searchable picker, factored into `machinePicker()`). No publish step — live once saved. Loads an existing def straight into Alarme mode; shows "Alarme active #id" when one is open. 3 new tests.
- **Live-verified (no side effects):** alarm endpoints via curl (GET null→POST→GET def→DELETE→null); UI drives X03→DI→Alarme showing header "Alarme SIGMA" + the full form. Confirmed **no stray alert** was raised (SIGMA still has only its 2 pre-existing demo alerts).
- **END-TO-END TEST DONE ✅ (2026-08-07, with Hicham's go-ahead):** set demo X03→DI + an alarm def → the AlarmWatcher caught a High and raised a **real SIGMA alert (id 4)** on machine 40, `severity=warning type=maintenance status=open`; **dedupe verified = exactly 1 alert** on sustained High; cleaned up (acknowledge→resolve→delete) back to the 2 pre-existing alerts. Full pipeline proven live: DI High → watcher → `POST /api/monitoring/alerts` → SIGMA.
- **Two bugs found & fixed during the test:**
  1. **Concurrency crash:** the new alarm loop + the collect loop both hit the shared `Inventory` sqlite connection → `IndexError` (one connection can't take concurrent cursors; `forward_loop` never touched `inv`, so `collect_loop` had it alone before). Fixed with a `threading` lock guarding every `Inventory` method (and `AlarmRegistry` too — shared by the loop + API threads). The pre-existing `SigmaRegistry` collect/forward sharing is a latent same-class risk, left as-is (out of scope, rarely triggered since the forwarder needs InfluxDB up).
  2. **Wrong enums:** SIGMA rejected `severity:"high"` (`Unknown alert severity`). Authoritative values from `/api/admin/settings/reference-options`: **severity ∈ {critical, warning, info}**, **type ∈ {maintenance, quality, process, safety}**. Frontend dropdowns + default (`warning`) corrected. Also learned the lifecycle is strict: **open→acknowledged→resolved** (can't skip to resolve) — fine for v1 (watcher only raises; humans resolve in SIGMA).
- Tests: **487 backend + 65 frontend green** after the fixes.

### 2026-08-07 (pm-2) — Master Pin 4 DI collected end-to-end (close the digital gap)

Decision (with Hicham, after a long hardware discussion): **finish the master for Pin 4 only, end-to-end.** Pin 2 as a second signal stays a MODULE concern — the master driver reads one value per connector, and reading Pin 2 (I/Q) separately is per-brand and unverifiable on Hicham's blocked Wellauto master. So the master owns Pin 4 (IO-Link or a single DI); the module owns multi-sensor connectors. Branch `feat/remote-io-ifm-support`, NOT pushed. TDD. 466 backend tests pass.

- **The gap found:** `collector.collect_once` did analog **XOR** digital by device kind — a master ran `_analog_points` only, which skips non-IO-Link ports. So a Pin 4 DI signal created in the UI would exist in SIGMA but **never receive values**. (Forwarder is value-agnostic; driver `_read_master` already returns High/Low for DI; UI already built — the collector was the only gap.)
- **Fix** (`iolink/gateway/collector.py`): a master now collects **analog + digital** (`_analog_points(...) + _digital_points(...)`). IO-Link ports read valueless via `read_ports`, so the digital pass emits only the DI ports — no double-count (asserted in a test). Module path unchanged.
- **Tests** (`tests/test_collector.py`): added `read_ports`/`di`/`iolink` to the fake driver + `set_di` helper; 3 new tests — master DI → digital 1/0 point alongside analog (no double-write of the IO-Link port), published DI carries its signal_id, Low → 0.0. RED verified (X03 point missing) before GREEN.
- **Demo** (`demo.py read_ports`): a DI port now returns a live toggling High/Low (phase-shifted per port), like the analog pressure sweep — so the digital path has something visibly changing; also lights the connector's live DI LED. **Live-proven:** X03 set to DI toggled `Low→Low→High` via `GET /api/masters/{mac}/ports`.
- **Not observable here:** Hicham's demo has influx+sigma *configured* but InfluxDB currently reads `unreachable`, so the live Influx→SIGMA hop can't be watched from this session; that + the permanent publish are Hicham's to trigger. Code path proven by tests.
- **Boundary:** Pin 2 on the master remains out of scope (per-brand driver work); revisit only if a target master is confirmed to expose the I/Q input.

### 2026-08-07 (pm) — Drop DO entirely; DI signal type is Comptage-only

Direction change from Hicham: **focus on sensors**. A sensor is DI or IO-Link, never DO (DO drives actuators — the PLC's job). So we removed DO from the product and slimmed the DI signal type. Branch `feat/remote-io-ifm-support`, NOT pushed. Frontend tests: 62 passing. Verified live in `demo.py` on :8099.

- **Removed DO** from `PIN4_MODES` and `PIN2_MODES` (`frontend/src/constants.js`) — Pin 4 = {IO-Link, DI, Désactivé}, Pin 2 = {DI, Désactivé}. Simplified `portLed`/`portSub` to DI-only. Module (remote-I/O) UI was already DI-only (input-only device, no mode selector), so nothing to remove there. Backend/drivers left permissive re: a stored "DO" (defensive, unreachable from the UI now) — not worth risky backend surgery.
- **DI type = Comptage only:** `DIGITAL_SIGNAL_TYPES` trimmed to just `{value:"Comptage", unit:"count", editable:true}` (dropped TOR/État). So a DI port defaults to Comptage → unit `count` (editable, e.g. pcs/coups), with "Type personnalisé…" still available as an escape hatch. SIGMA's required unit is never empty.
- **This supersedes the auto-fill DO-name feature** from the earlier 2026-08-07 entry below: that logic (`digitalName`/`initialName`/`autoName`) was DO-specific and has been removed. DI keeps a plain user-typed name.
- **`PortConfigPanel.jsx`:** `isDigital = cq === "DI"`; reset/onCqChange digital checks drop DO; removed the autoName machinery. Tests updated (removed the two DO/DI auto-name tests; the digital-types test now asserts Comptage-only + no TOR/État/analog; the unit test asserts the optional field shows by default at `count`).
- **Live proof:** X03 → Pin4 options {IO-Link, DI, Désactivé}; Pin2 {DI, Désactivé}; DI Type list {Comptage, Type personnalisé…}, default Comptage, unit `count`, optional-unit field visible. `served/` rebuilt.
- **Next (agreed):** add the Signal SIGMA block to `DiChannelPanel` so a **module** DI channel (incl. the Pin-2 half of a connector, which the remote-I/O driver already reads) becomes its own SIGMA signal — reusing this digital-signal logic. Master Pin 2 stays out of scope (per-brand driver work).

### 2026-08-07 — DO signal name auto-fills from the port designation

Small UX addition on the DI/DO signal block (branch `feat/remote-io-ifm-support`, NOT pushed). Frontend tests: 11 in PortConfigPanel.test.jsx passing (added 2). Verified live in Hicham's `demo.py` on :8099.

- **Rationale (decided with Hicham):** for a **DO** port we still keep the full SIGMA config (type/idIoT/machine/unit) — SIGMA requires them and a value with no machine is an orphan. But a DO monitors an actuator whose name is rarely meaningful, so we remove the last bit of friction by defaulting the signal **name** to the port designation. **DI stays empty** (a sensor deserves a real label typed by the user).
- **Impl** (`frontend/src/components/PortConfigPanel.jsx`): `digitalName(mode, portNum)` → `"DO X03"`, and `initialName(port)` (default only when mode is DO and no stored name). New `autoName` state flags an auto-generated name so it follows the mode: switching **to** DO fills `DO X0n` (unless a name was hand-typed), switching **away** from DO drops an auto name so it never lingers on a DI/IO-Link port; any manual edit clears the flag and the name then sticks.
- **Live proof:** X03 → DO shows name `DO X03`, Type `TOR`, unit `bool`; flipping X03 → DI clears the name to empty. `served/` rebuilt.

### 2026-08-06 — Signal block polish: searchable machine picker + DI/DO signals

More refinements to the port-config SIGMA signal block (same branch `feat/remote-io-ifm-support`, NOT pushed). Commits: 05e31da, 336afe1, 8edce08, 3ec7f9b, 8cc1ff1. Frontend tests: 61 passed. Verified live in `demo.py` (Hicham's own instance on :8099, which has real `secrets/sigma.json` so the machine list is the real 10 SIGMA machines).

- **Searchable/typable Machine field** (05e31da): replaced the `<select>` with a text input; a `machineText` state holds what's typed and `onMachineText` resolves the numeric `machineId` by exact code/label match (so publish stays gated on a real machine). Load effect now sets `machineText` to the chosen machine's label when a draft loads.
- **Brand-colored Machine text** (336afe1): the typed machine renders in the app accent `#3743F6` (was near-black `--text`). Needed a specificity bump — `.field input.signal-machine` (the shared `.field input` rule was overriding a plain `.signal-machine`).
- **Custom app-styled machine dropdown** (8edce08): the native `<datalist>` popup rendered in the OS **dark** style and can't be CSS-styled, so it clashed. Replaced it with a controlled suggestion list — `machineOpen` state, `.machine-combo`/`.machine-list` CSS (white card, hairline border, indigo hover), substring filter on code+label (`machineMatches`), `onMouseDown preventDefault` + `onClick` to select, blur-close on a 120ms timeout so a click registers.
- **DI/DO ports can become SIGMA signals** (3ec7f9b): the block was gated to IO-Link only; now `showSignal = isIoLink || isDigital` (`isDigital = cq==='DI'||cq==='DO'`). The machine/signal load effect runs for signal-capable ports (dep changed `isIoLink`→`showSignal`). A digital signal carries **no unit** — `signalUnit = isIoLink ? (ioddUnit||unit) : ""` (shown as "—"), used in save/publish so a digital port never sends the stale °C default. Identity/ISDU effect stays IO-Link only.
- **Digital-only types on DI/DO** (8cc1ff1): new `DIGITAL_SIGNAL_TYPES` in `constants.js` = TOR / État / Comptage. `typeOptions = isDigital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES`; `isPresetType` checks the active list. `onCqChange` swaps the type list AND resets the default when Pin 4 flips between an analog and a digital mode (unless published); the reset effect also picks the default by the port's initial mode. "Type personnalisé…" stays on both.

**Concept confirmed with Hicham (no code impact):** the app is **read + configure only** — it discovers/configures ports and reads values for SIGMA, it NEVER drives an actuator (that is the PLC's job). Configuring a port *as* DO is fine (config); driving the DO's value is not the app's role. Decision: **DO ports MAY become signals, but purely as read-only monitoring** of the output's current state — which is already how it works (collector reads High/Low, never writes).

**OPEN / pending:**
- **RESOLVED 2026-08-06 — empty unit:** confirmed live that SIGMA REJECTS `unit=""` (`{"success":false,"message":"Field is required.","errors":{"unit":["Field is required."]}}`, nothing created). The digital-unit scheme (already in commit 8cc1ff1) handles it: TOR/État→`bool`, Comptage→`count` (editable). Added fix (846ccde): a custom digital type now defaults to `bool` (editable) instead of empty. Hicham chose to KEEP bool/count over switching to `0/1`. So digital publish sends a valid non-empty unit.
- The **real publish test** (never actually clicked publish — would create a permanent signal).
- Canonical recognized-`type` list still deferred (`Débit`, `TOR`, `État`, `Comptage`, custom strings may fall back to the dashboard's name+unit guess until confirmed).
- `git push`.

### 2026-08-05 (pm) — Signal-type refinements: auto-type from IODD, Débit, custom type

Follow-on polish to the port-config SIGMA signal feature (same branch `feat/remote-io-ifm-support`, NOT pushed). Commits: 073a71d, edd7b00, d9d8367, ec65e45, c954509.

- **Auto-type from the IODD** (073a71d): the `Type` dropdown now auto-selects from the decoded IODD unit via `unitToType()` in `constants.js` — bar/MPa/kPa/psi→Pression, °C/°F/K→Température, rpm/m/s/Hz→Vitesse, A/mA→Courant. Only for a fresh port (a saved draft's type wins) and never once published; effect keyed on `ioddUnit`, so a manual override sticks. The **Unité** already auto-fills from the IODD (`ioddUnit` locks the field, "d'après l'IODD du capteur") — confirmed, was already built.
- **Débit added** (edd7b00): new `Débit` type + flow-unit mapping (l/min, l/h, m³/h, l/s, gpm → Débit).
- **Custom type** (d9d8367, then ec65e45): added a "Type personnalisé…" option that reveals a free-text field so any category can be sent; publish disabled while type is empty. Added then **removed** "Autre" per request — the custom entry covers it.
- **Removed the "déduit de l'unité IODD (bar)" helper line** under Type (c954509) per request — the auto-fill stays, just without the caption.

**LIVE VERIFICATION method that works in the demo:** the demo's **port 2 (X02) is a real PN7070/PN7570 pressure sensor** (`demo.py read_process_data` returns a 0..420 sweep). Install its IODD by POSTing the zip to the running server: `curl -X POST --data-binary @docs/iodd-samples/ifm-00018F_V104326821-20140909-IODD1.1.zip http://localhost:8099/api/iodd` (raw body, not multipart). Then X02 decodes to bar → Unité locks to bar → Type auto-selects Pression. NOTE: `demo.py` wipes its temp DB on every restart, so the IODD must be re-uploaded after each server start. Port 1 (X01, TA2105) has no IODD and stays manual.

**Tests:** frontend 57 passed (added `constants.test.js` for `unitToType` + PortConfigPanel cases); backend still 463/2-skip. Verified live on X02.

**Still pending:** the canonical recognized-`type` list (deferred — `Débit`/custom strings may fall back to the dashboard's name+unit guess until confirmed); the **real publish test** (set up a clean draft on X02, never clicked publish); `git push`.

### 2026-08-05 — BUILT: port-config → SIGMA signal (draft + publish), all 4 tasks done

Implemented the feature spec'd yesterday. Each IO-Link port can now become a typed SIGMA signal from the port panel. Plan: `docs/superpowers/plans/2026-08-05-port-config-sigma-signals.md`. Built test-first, 4 commits on `feat/remote-io-ifm-support` (537cd5d, f6425f8, 089f285, 3fb00b4). NOT pushed (Hicham pushes).

- **Task 1 — registry** (`iolink/gateway/registry.py`): added `type`+`iot_number` columns (in-place PRAGMA migration), `signal_id` now nullable = draft(NULL)/published(set). `save_draft()` (refuses to overwrite a published row), `mark_published()`. `min_forwarded_upto()` filters `signal_id IS NOT NULL` so drafts never enter the forward path.
- **Task 2 — `GET /api/sigma/machines`** (`iolink/api.py`): returns `{id, code, label}` **code-first** — user picks by machine Code (PET-01), app sends the numeric `machineId`. `[]` when SIGMA unconfigured/offline; no token leak.
- **Task 3 — draft/publish endpoints**: `GET/POST …/ports/{port}/signal` (draft), `POST …/signal/publish` (dedupe on `(machineId, iotNumber, port)`, else `create_signal`, then lock). 409 unconfigured/already-published, 404 no-draft, 502 SIGMA error. `SignalDraftRequest{type,name,iotNumber,machineId,unit}`.
- **Task 4 — frontend** (`PortConfigPanel.jsx` + `constants.js SIGNAL_TYPES` + `api.js` + `styles.css`): "Signal SIGMA" block below Mesure — Type dropdown, id IoT (auto-suggest `IOT-<mac>-X0n`, editable), Machine dropdown (code-first), read-only Port+Unité, "Enregistrer le signal" (draft) + confirmed "Créer le signal SIGMA" (permanent). Published port shows `Signal #N publié — verrouillé`.

**Tests:** backend 463 passed / 2 skipped; frontend 49 passed. **Live-verified** in `demo.py` (which has real `secrets/sigma.json`): the block rendered, machine dropdown pulled the REAL 10 SIGMA machines, `/sigma/machines` + `/signal` both 200. Did NOT click publish (would create a permanent signal). The repeated `process-data?role=maintenance` 409s in the console are PRE-EXISTING (Mesure strip polling a demo port with no IODD), unrelated to this feature.

**Design note (type):** send a RECOGNIZED type string (`Temperature`/`Pression`/`Vitesse`/`Courant`) — SIGMA's dashboard shows the stored type when recognized, else guesses from name+unit. Full canonical type list still deferred. `SIGNAL_TYPES` uses the confirmed set for now. See memory `sigma-signal-type-problem.md`.

**Pending:** canonical type list; optional commit of the spec/plan (done as part of build? — plan committed, spec NOT yet committed); `git push`.

### 2026-08-04 (pm) — SIGMA `type` finding + port-config signal-fields spec (IN PROGRESS, resume tomorrow)

Working on a new feature: turn each **IO-Link port** into a properly-typed **SIGMA signal** from inside the port-config panel. Design brainstormed + spec written; implementation NOT started. Continue tomorrow inchallah.

**KEY LIVE FINDING — the "Autre" / signal-`type` situation changed (verified against real SIGMA):**
- SIGMA now **stores** `type` (the `machine-signals` model has a `type` column; POST accepts it, GET returns it). BETAP added it since the old note.
- The dashboard **displays the stored `type` WHEN it is a recognized category** (e.g. `Temperature`, `Pression`, `Vitesse`); if `type` is null or a junk value it falls back to guessing from name+unit.
- Proven by a controlled probe: created signal **id 86 `ZPROBE-TYPECHECK`** on PET-01 (machineId 40) with stored `type="Temperature"` but `unit="bar"` → the machine page renders it as **"Temperature"**, NOT the "Pression" the bar-guess would give. Our earlier 21 stress-test signals showed "Pression" only because they stored the junk value `type="telemetry"`.
- **Consequence:** send an explicit recognized `type` on create and the dashboard is correct — no naming hacks. (id 86 is now a permanent extra test row on PET-01; can't delete. Pending: canonical list of recognized `type` strings — deferred by Hicham.)

**Confirmed SIGMA create-signal contract** (what the app sends): `POST /api/production/machine-signals` with `{machineId, iotNumber, port, name, unit, type}` → returns the signal incl. `id`. This is the only NEW call the feature needs; login/machines/value-send already exist in `sigma_client.py`.

**Design decisions locked (brainstorming):** fields per IO-Link port = `type` (dropdown, recognized categories), `name` (reuse existing), `iotNumber` (manual with auto-suggest `IOT-<master>-<port>`), `port` (auto), `unit` (from IODD), `machineId` (**per-port** machine, not per-master). Staged flow: save **draft** locally (editable) → explicit **"Créer le signal SIGMA"** publish (permanent, confirm dialog). Store drafts by extending `sigma_signals` with `type`+`iot_number` columns; empty `signal_id` = draft; forwarder must filter `signal_id IS NOT NULL`.

**Spec written (approved by Hicham, NOT yet committed):** `docs/superpowers/specs/2026-08-04-port-config-sigma-signals-design.md`. It **supersedes** the per-port/publish parts of the P1 plan (`2026-07-31-sigma-gateway-p1.md` Tasks 3–5 — wrong `type="telemetry"` default, per-master machine) and reuses the built `sigma_client` + `registry`.

**NEXT (tomorrow):** Hicham approved the UI placement (mockup shown: new "Signal SIGMA" block goes at the bottom of the IO-Link port panel, after "Mesure"). Remaining: (1) optionally commit the spec, (2) run the writing-plans skill to produce the step-by-step implementation plan, (3) build it. Memory `sigma-signal-type-problem.md` already updated with the corrected finding.

### 2026-08-04 — LIVE-VALIDATED: InfluxDB telemetry + SIGMA forwarding end-to-end

First live validation of the telemetry pipeline against the real InfluxDB and the real SIGMA account. **It works end to end.**

**InfluxDB setup:** Hicham already had **InfluxDB OSS v2.9.1** installed at `C:\Program Files\InfluxData\` with existing data (org `sigma_org`, 33 MB). Do NOT wipe it. (winget also installed a 2.7.12 which is OLDER and refuses to start against v2.9.1 data — ignore/uninstall it; always start the Program Files v2.9.1 `influxd.exe`.) Server must be running for telemetry. Config `secrets/influx.json` (git-ignored) = url `http://localhost:8086`, org `sigma_org`, bucket **`sigmatest`** (NOTE: the bucket field must be the NAME, not the ID — the write API accepts an ID but the Flux read needs the name; this bit us once). Token via the InfluxDB UI at localhost:8086.

**Live round-trip proven:** write a point → read it back via Flux. Both the v2 write API and the Flux/annotated-CSV read path work against real InfluxDB.

**SIGMA — TWO real findings from live testing:**
1. **Envelope bug fixed (commit 0736901).** The real API wraps every reply in `{success, message, data, errors}`, and lists are nested a second level under `data.items` — not the bare list the client assumed, so `machines()`/`signals()` came back empty. Worse, SIGMA can return **HTTP 200 with `success:false`**; trusting the status line alone would let the forwarder advance its watermark past a REJECTED value = silent loss. `_call` now treats the `success` flag as the verdict. Regression tests added.
2. **The "Autre" mislabelling is confirmed and FIXED.** All 28 of Hicham's existing SIGMA signals have **`type: None`** — the cause of the long-standing "Autre"/"signal" label. Our code always sends `type:"telemetry"`; the test signal we created came back with **`type:"telemetry"` stored**, not None. So creating signals through this app should label them correctly.

**End-to-end forwarder test (option B — dedicated test signal):**
- Created a PERMANENT test signal in SIGMA (signals can't be deleted): **id 65**, machineId 40 (PET-01), iotNumber `IOLINK-COMMISSIONER-TEST`, port X02, name "TEST telemetry (IO-Link commissioner)", unit bar, type telemetry.
- Seeded points into InfluxDB tagged signal_id 65 → ran `Forwarder.forward_once()` → values landed in SIGMA (read back via `GET /api/monitoring/signal-values?signalId=65`, correct values + recordedAt).
- **Idempotency confirmed:** second run forwarded 0. Watermark advances only on SIGMA acceptance.
- **Backlog gauge works:** 5→0 and 55→0.

**SIGMA CAP — MEASURED:** ~**5.3 values/sec** sustained (one POST per value, ~190 ms cloud round-trip). Verdict: the one-value-per-request ceiling is NOT a problem at normal rates (28 signals at 1/10s ≈ 2.8/s < 5.3). It only bites for sub-second live × many signals TO SIGMA. Design holds: InfluxDB is live (Grafana), SIGMA is paced at ~5/s, backlog gauge flags any overrun, nothing lost (buffers in InfluxDB). This answers spec open-question — do not over-engineer the pace; it's fine.

**Tests: 447 backend passed / 2 skipped** (test-isolation fix a5ef9d9: the now-present real secrets files made the "unconfigured" API tests see config; monkeypatch load_config→None).

**Still NOT done:** the SIGMA P1 publisher (Tasks 3–5 of the sigma-gateway plan — the publish-to-SIGMA UI + dedupe/drift) is still unbuilt; today's forwarding used a hand-created signal, not the publisher. No real IO-Link SENSOR yet, so the collector's live read path is unproven on hardware (only the InfluxDB→SIGMA half is live-proven). `git push -u origin feat/remote-io-ifm-support` still pending — Hicham runs it.


### 2026-07-31 (later) — InfluxDB telemetry pipeline built (gateway P2 reshaped around InfluxDB)

Decision with Hicham: the client uses **InfluxDB**. Reshaped the gateway's P2 telemetry around it and BUILT it end to end (unit layer). Spec `docs/superpowers/specs/2026-07-31-influxdb-telemetry-design.md`, plan `docs/superpowers/plans/2026-07-31-influxdb-telemetry.md`.

**Architecture (Approach A, agreed):** InfluxDB + SQLite, both LOCAL on the edge box, each for what it's good at.
- **InfluxDB** = the values over time. Local → always reachable → it IS the store-and-forward buffer. This DELETED the old SQLite queue + rate-cap + retention-cap from the P2 spec.
- **SQLite** = config (inventory, ports, port→signalId registry, IODDs, machineId). Relational lookup, not time-series.
- **SIGMA** has its own cloud DB; the edge only pushes signals via API. SIGMA values are **forwarded from InfluxDB**, not queued.
- App writes to a LOCAL InfluxDB only; central-vs-local (undecided) is an InfluxDB replication / deployment concern, kept out of app code.

**Collector runs LIVE** (Hicham: "read in live time"), not on a 10s interval. Live is real only to InfluxDB (Grafana renders near-real-time); SIGMA stays paced because its API is one-value-per-request — the forwarder drains InfluxDB at a sustainable rate so nothing is lost, it only lags. Interval is a per-master floor, default 0.

**Built, all in `iolink/gateway/`:**
- `influx_client.py` — v2 write (line protocol) + read (Flux query, annotated-CSV parse). Token scrubbed from every message; empty tag omitted (a digital channel's blank unit would be malformed line protocol); inert without `secrets/influx.json`.
- `collector.py` — polls each readable port, writes one point per reading. Analog reuses the SAME decode as the Mesure strip (`ParamService.read_process_data`) so a PN7070 lands as 3.0 bar not raw 300; remote-IO channel → digital 0/1, no unit. `iot_503` empty port SKIPPED (never a fake zero). App sets the timestamp (device clocks drift). One bad port never stops the sweep. Writes ONLY to InfluxDB.
- `forwarder.py` — drains signalled points to SIGMA one at a time, per-signal watermark in SQLite (`sigma_forward`) advanced ONLY on a value SIGMA accepted → nothing lost, nothing double-sent, survives crash/outage. **Fixed a stall bug:** reading from ts 0 each run would re-fetch a full batch of already-forwarded points and never reach new ones; now starts at `min_forwarded_upto()` across published signals (a never-forwarded signal counts as 0 so its backlog isn't skipped). `backlog()` exposes SIGMA lag — the gauge the live test watches to MEASURE whether the one-value-per-request cap is a real problem (Hicham's call: test it, don't assume).
- `telemetry.py` + `api.py` wiring — `GET /api/telemetry/status`; collector/forwarder run as daemon threads on startup, each half off if its config is absent. `last_error` only ever holds a short status code, never a detail, so no token can reach the endpoint.

**Tests: 444 backend passed / 2 skipped** (+56 this session across influx client, collector, forwarder, watermark, telemetry API). Demo boots clean with telemetry inert (no secrets).

**BLOCKED on Hicham — live validation (plan Task 5):** needs `secrets/influx.json` (url/token/org/bucket) + `secrets/sigma.json`, both git-ignored, created by Hicham (never asked for in chat). Then: collector into real local InfluxDB against AL1590/AL4042; forwarder into real SIGMA; **the SIGMA-cap test** (run at real signal count, watch `backlog` — flat = fine, climbing = capped, record the sustainable rate); pull-the-link resilience test.

**Still pending / unchanged:** SIGMA P1 connector (client + registry built earlier this session, publisher/API/UI Tasks 3–5 NOT built — deferred in favour of telemetry); no real IO-Link sensor so all of S1/S2/S3/S3b + telemetry unverified on hardware; `git push -u origin feat/remote-io-ifm-support` — Hicham must run it.


### 2026-07-31 — S3b follow-through: unit codes, and the port panel cut back to what earns its place

Continues the 2026-07-29 S3b entry below. Ten commits, all on `feat/remote-io-ifm-support`, **still not pushed**.

**Unit symbols without the missing standards file.** `IODD-StandardDefinitions*.xml` still ships in no package and IODDfinder's downloads are 401-gated, so `unit_symbol` was always `""`. Three codes are now DERIVED rather than guessed: the PN7070 presents the same 14 bits through three menus with gradients 1, 0.1 and 14.504 relative to the stored value, and since 1 bar = 0.1 MPa and 14.5038 psi exactly, those factors identify **1132 MPa** and **1141 psi** uniquely, which fixes **1137 bar**. The arithmetic forces the mapping, so it does not breach the never-guess rule in `units.py`. Table stays three entries; `loaded` still reports **False**, because three codes is not a unit table and claiming otherwise would hide the missing document. Nothing may be added there that cannot be derived the same way.

**Hicham removed the parameter form and the expert ISDU panel from the UI.** His reasoning, and it holds: editing a sensor's switch points is the vendor tool's job (ifm moneo / LR Device) and nothing in this app depends on it. Both components and their tests are deleted; `git log` has them. **The backends stay** — `read_process_data` shares `iolink/iodd/params.py`, and `read_isdu` is what resolves sensor identity AND reads the IODD condition variables, so removing either would break the reading. The unused endpoints are harmless without a caller.

**Three UI defects found by Hicham while looking at it, all real:**

1. *The IODD upload was unreachable once an IODD existed.* It had been nested inside the "no IODD for this sensor" branch, so it vanished the moment one was installed — no adding a file ahead of the sensor arriving, no replacing one after a firmware update. Now a `Fichiers IODD` disclosure that is always present, open by default only when one is missing. **This was nearly deleted outright with the parameter block; it is the whole point of the feature.**
2. *Deleting an IODD gave no idea what it would cost.* One IODD serves every sensor of a model, so a delete is never local to one port. `GET /api/iodd` now carries `used_by_ports` / `used_by_masters` from a SQL group-by over the live inventory (`Inventory.count_ports_by_device`), and the confirm line spends it: *"Utilisé par 3 ports sur 2 maîtres. Leurs valeurs ne seront plus interprétées."* Zero is stated explicitly — "used by nothing" is the reassurance that makes a delete safe, and silence reads the same as an unknown.
3. *Two unrelated things both said "bar".* The `Unité` dropdown is a hand-picked label stored in SQLite and never written to an ifm device; the unit beside the reading is decoded from the IODD's `unitCode`. Nothing kept them in agreement, so a port could be labelled °C while displaying `335 bar` directly beneath it. Worse, a stored label goes stale silently: the PN7070 keeps its unit at **index 551 (0 MPa, 1 bar, 2 psi)**, so switching the sensor to psi moves the reading and not the label. When the IODD supplies a unit it is now shown, locked, and saved; the manual picker remains for ports with no other source (DI/DO, or an IO-Link sensor with no IODD).

**Also fixed:** the `units_loaded === false` notice announced "no unit table installed" while the form displayed `bar`, and a singular delete count read *"1 port. Leurs valeurs"* — wrong French agreement.

**Verified live in the demo, not just in tests:** locked `bar` on X02 with the dropdown gone, the full dropdown still on X01, `Enregistrer` storing `unit='bar'` for port 2 and `'°C'` for port 1, the delete confirmation and `Annuler` leaving the IODD listed, and the strip polling throughout. No console errors.

**Tests: 366 backend passed / 2 skipped, 47 frontend passed.**

**Housekeeping:** the S3b spec and plan were first written to `C:/Users/Administrateur/docs/superpowers/` (the path CLAUDE.md names) but every recent project spec lives in the **repo** at `docs/superpowers/`, which is what the other account can actually see. Both are now copied into the repo. **CLAUDE.md's spec path is stale and should be corrected to the repo path.**

**Next:** the SIGMA edge gateway (`docs/superpowers/specs/2026-07-28-sigma-edge-gateway-design.md`), whose dependency on decoded process data is now cleared.

**Still pending:** no real IO-Link sensor, so S1/S2/S3/S3b remain unverified against hardware. `IODD-StandardDefinitions1.1.xml` still absent for units beyond the three derived pressure codes. **`git push -u origin feat/remote-io-ifm-support` — Hicham must run it.**


### 2026-07-29 (latest) — S3b: the app now decodes what the sensor MEASURES, not just its settings

**Scope correction, prompted by Hicham.** S3 built parameter editing (a sensor's *settings*). What he actually wanted from IODD support was value translation — "the app reads the IODD file and translates the values coming from that sensor." Those are the two different halves of an IODD, and only the settings half existed. This session built the other half.

**The bug, in one line:** `V_ProcessDataInput` is only DECLARED in a device file (`<StdVariableRef>`); its definition lives in `IODD-StandardDefinitions1.1.xml`, which ships in NO device package. `_collect_variables()` only walks `<Variable>` elements carrying an `index`, so every menu reference to process data resolved to `None` and the sensor's reading was **silently dropped** from the tree.

**Fix:** the parser synthesises the pseudo-variable from `<ProcessDataIn>` instead. The device file describes its own process data completely, so the external StandardDefinitions file is not needed for this (it is still needed for unit SYMBOLS).

**Verified against the real PN7070 fixture, not the spec:**
- Process data is a **RecordT**, not a number: a 14-bit signed measurement at `bitOffset=2` plus two boolean switch bits (OUT2 at bit 1, OUT1 at bit 0) inside one 16-bit word. Decoding that word as a plain int16 gives a value **4x too large**.
- There is **no `ProcessDataRefCollection`** in this file. Menus reference process data through ordinary `RecordItemRef` elements carrying `gradient`/`offset`/`unitCode`/`displayFormat` — identical to parameters, and gated by the same `<Condition>`. So `_scaled()`, `_condition()` and the whole codec were reused unchanged.
- The gradients cross-check the unit codes without any unit table: **1137 = bar (gradient 1), 1132 = MPa (0.1), 1141 = psi (14.504)** — 14.504 is exactly bar->psi and 0.1 exactly bar->MPa. Index **551** is the PN7070's unit selector: **0 = MPa, 1 = bar, 2 = psi.**

**Second bug found and fixed (this one mattered):** `int.from_bytes(b"", "big")` is `0`, and `0` is a legal unit setting. An unreadable/empty condition payload was therefore treated as the VALUE zero, silently selecting whichever menu variant was gated on 0 and presenting it as fact — the demo displayed **MPa for a sensor set to bar**. An empty payload now counts as unread (every variant stays visible) rather than inventing a wrong one. A condition genuinely set to 0 still filters, and there is a test for each case.

**Design decisions:**
- `Param.source` (`"isdu"` | `"pdin"`) drives where the bytes come from. Process-data keys are `pd:<subindex>`, never `index:subindex` — process data has no ISDU index, and the 0 it would default to is a legal index on real devices. `writable` is forced `False` for `pdin` even when the IODD declares it rw.
- `index = -1` for process data, deliberately: an accidental ISDU read must fail loudly rather than quietly hit index 0.
- **Polling costs one request.** The menu-gating variables are read once and cached per `(mac, port)`; only the value itself is re-read each tick. A write clears that cache, because the unit selection is itself a writable parameter. An unreadable condition is NOT cached, so a transient failure does not disable a menu until restart.
- Process data failing never hides the settings form — they read over different channels.
- UI pauses polling while the tab is hidden and stops after 3 consecutive real failures rather than retrying a dead master forever. Added an in-flight guard: a master slower than the poll interval would otherwise accumulate overlapping requests whose reply order is not guaranteed.

**New:** `iolink/iodd/parser.py` (`_process_data_variable`, `_record_items`), `ParamService.read_process_data()`, `driver.read_process_data()` + capability `can_read_pdin` + `DeviceProfile.pdin_path` (ifm path `iolinkmaster/port[N]/iolinkdevice/pdin/getdata`), `GET /api/masters/{mac}/ports/{port}/process-data` (`no_device` -> 404, `pdin_unsupported` -> 501, matching `isdu_unsupported`), `frontend/src/components/ProcessDataStrip.jsx`.

**Verified live in the demo** (port X02, real PN7070 IODD): value sweeps 222 -> 303 -> 338 -> 369 and **OUT1 flips to "actif" exactly as it crosses 300**, the demo's threshold. Labels are the IODD's own French (`Etat de commutation [OUT2]`, `inactif`/`actif`), never hardcoded. X01 (no IODD) renders nothing and logs no error.

**Tests: 359 backend passed / 2 skipped, 51 frontend passed.**

**Still pending:**
- `IODD-StandardDefinitions1.1.xml` is still missing, so `unit_symbol` is `""` and the strip shows `369` rather than `369 bar`. The never-guess rule in `units.py` stands. IODDfinder's download routes are all 401-gated.
- No real IO-Link sensor yet -> S1/S2/S3/S3b are all unverified against hardware.
- `ProcessDataOut` (writing process data) deliberately out of scope.
- Spec/plan: `docs/superpowers/specs/2026-07-29-iodd-process-data-design.md`, `docs/superpowers/plans/2026-07-29-iodd-process-data.md`.
- **Branch `feat/remote-io-ifm-support` still needs `git push` — Hicham must run it.**


### 2026-07-29 (later) — AL1590 live probe: it has its own IODD stack; S3 becomes hybrid

**Both devices are ONLINE:** AL1590 `192.168.1.12`, AL4042 `192.168.1.102`. **ICMP ping fails on both — do not use ping to decide whether they are up.** Use DCP scan or an IoT-Core request. `POST /api/scan` on the running app found them immediately.

**AL1590 addressing:** `gettree` **must** be sent as `/gettree` (leading slash); bare `gettree` returns 404. IoT-Core 5.3.2, 630 leaves, tree saved during the session. `iolinkmaster/numberofports` does **not** exist on this firmware — ports are enumerated as `iolinkmaster/port[N]/...` directly.

**The master carries a full IODD stack** (components `ifm.IoddManager 4.1.2.0`, `ifm.IoddParser`, `ifm.IoTCore.Profile.IoddExtender`):

- `ioddmanager/get_iodd_inventory` — **34 IODDs already stored**, incl. PN7070 family (`device_id` 401) and an IO-Link **1.0** file. Returns `vendor_id`/`device_id`/`device_name`/file path.
- `ioddmanager/decode_parameter` / `encode_parameter` — the master does the bit-level codec. **Requires `variable_id`** (the IODD `Variable id`), not an index — its API is IODD-native. Full contract not yet known: no sensor was connected to probe it.
- `ioddmanager/download_iodd` + `autodownload_iodd` (observed `false`) — **the master can fetch from IODDfinder, which our app cannot** (see the 401 note in the earlier entry).
- `get_iodd_info` returns metadata **including `vendor_logo` as a raw PNG byte array** — responses can be very large; don't dump them blind.

**Decision: S3 goes hybrid**, both sources behind one `IoddProvider` interface. **`LocalProvider` (our store+parser+codec) is built FIRST**, `NativeProvider` (the master's ioddmanager) second — the portable path is the one that must exist for the factory-agnostic rule, and building ifm-first would shape the interface around `variable_id` and break on the first Balluff/Turck master. `DeviceDescription`/`Param` are ours; no ifm concept may escape `native.py`. Spec updated accordingly (§2.1, §3, §12, §13).

**BUG FOUND AND FIXED in today's S1 code.** `iolink/identity.py` looked for a leaf named `serialnumber`; the AL1590's real leaf is **`serial`**. It would have silently fallen through to ISDU and lost `vendor_id`/`device_id` — which are the IODD lookup key, so S3 would have failed to resolve anything. `_LEAF_FIELDS` now maps each field to a tuple of candidate leaf names, first answer wins. **The bug survived every test because the test fake used my wrong name** — a reminder that fakes only prove internal consistency.

**Task 11 step 2 is ANSWERED → Task 8 (`read_leaf`) is needed and will work.** Confirmed leaves: `iolinkmaster/port[N]/iolinkdevice/{vendorid, deviceid, serial, productname, revision, status}`.

**Empty ports answer `503 "No IO-Link device connected"`.** That is "port empty", NOT a read failure — `identity.py` currently conflates the two and should distinguish them.

**Also found, outside S3 scope but valuable:**
- `iolinkmaster/port[N]/datastorage/` (+ `size`, `maxsize`) — per-port **Data Storage**, i.e. **S4 backup/restore largely done in firmware**. NOTE: Data Storage is *not* an IODD — it's an opaque copy of a sensor's parameter values, no labels or units. Do not conflate them.
- `getdatamulti` / `setdatamulti` — batched reads/writes, which would remove the per-parameter round-trip cost flagged in the S1 design.

**Still no IO-Link sensor connected** — every port returns 503. Hardware verification of S1 Tasks 11.3–11.5 and of `NativeProvider` remains blocked on that.

### 2026-07-29 — S3 design: IODD parameterisation (spec only, not implemented)

- Spec: `docs/superpowers/specs/2026-07-29-iodd-parameterisation-design.md`. Purpose decided: **commissioning** (configure a sensor correctly); correct units for the SIGMA gateway are a downstream benefit of the same codec, not the goal.
- **Verified live 2026-07-29 — IODDfinder cannot be used programmatically.** The search API is open (`GET https://ioddfinder.io-link.com/api/drivers?productName=PN7070` returns real records — ifm PN7070 = vendorId **310**, deviceId **399**, ioddId **105**, IO-Link 1.1), but **every download route returns 401 Unauthorized** without an account. `/api/drivers/download/zip?ioddId=105` "succeeds" but ignores the parameter and returns the driver-list JSON. **Do not build an automatic IODD fetch** — it would need credentials on every customer edge box. Upload is the only sourcing path, which also suits offline plant networks.
- Four design decisions, all agreed: **follow the vendor's `MenuCollection`** rather than a flat list or our own curation (keeps it vendor-agnostic); **upload-only** store keyed by `(vendor_id, device_id)` read from the file's own `DeviceIdentity`; **staged writes** with per-parameter verdicts (written/differs/refused/unreadable) — IO-Link has no transaction, so no atomicity is claimed; default to the **Maintenance** role menu set with a switch to Specialist.
- Architecture: `iolink/iodd/` = `store.py`, `parser.py` (**pure**), `codec.py` (**pure**), `params.py`. The two risky units have no driver/inventory/FastAPI imports so they are exhaustively testable without hardware.
- Key hazards recorded: `bitOffset`/`bitLength` extraction for `RecordT`; `physical = raw × gradient + offset` scaling (reversing it silently mis-sets a switch point); **read-modify-write for records** because subindex writes are not universally supported, with a **re-read immediately before patching** so a concurrent change in the same index isn't silently overwritten.
- **Blocked on sample files.** Hicham is manually downloading 3 IODDs → `docs/iodd-samples/` (ifm PN7070 for 1.1, any IO-Link 1.0 device, one non-ifm vendor). Implementation must not start before they exist; task 1 of the plan is verifying the §4/§5 assumptions against them. If a sample contradicts the spec, the file wins.
- Reminder for whoever picks this up: **an IODD is never loaded into a sensor.** It lives in the app; a port *resolves* to one via `(vendor_id, device_id)`, never stores a binding — a stored binding goes stale on a sensor swap and would write to the wrong indices.

### 2026-07-29 — S1+S2: sensor identity and expert ISDU access (spec, plan, implementation)

- **Design + plan written.** `docs/superpowers/specs/2026-07-29-iolink-sensor-identity-isdu-design.md` and `docs/superpowers/plans/2026-07-29-iolink-sensor-identity-isdu.md`. Scope deliberately limited to **S1 (identity block) + S2 (raw ISDU)**; S3 (IODD store/parser/codec) and S4 (parameter backup/restore) get their own specs later.
- **Key clarification for the record:** an **IODD is not loaded into the sensor**. It is a vendor XML datasheet stored in *our app*, keyed by `(vendorID, deviceID)`, that explains what a sensor's indices mean. Ports never own an IODD — they *resolve* to one from what the port reports, so a sensor swap can't leave a stale binding writing to the wrong indices.
- **Implemented (backend, Tasks 1–7):**
  - `iolink/isdu.py` — pure IO-Link standard index map (0x10 vendor name, 0x12 product name, 0x15 serial, 0x16/0x17 revisions; 0x02 SystemCommand; 24 = app-specific tag) + string/uint/hex codecs. No I/O.
  - `IfmDriver.read_isdu` / `write_isdu`; **`write_port_name` and the tag read now go through them**, so index 24 is no longer hardcoded in two places. `binascii` dropped.
  - `AutoDriver.read_isdu` / `write_isdu` driven by new `DeviceProfile.isdu_read_path` / `isdu_write_path`, detected from `gettree`. Read and write detected **separately** — a master may expose one without the other. `detect_remote_io` explicitly reports both as false.
  - `Port`/`PortInfo` gained `vendor_id`, `device_id`, `vendor_name`, `product_name`, `serial`, `hw_rev`, `fw_rev` (+ `identity_read_at`, `identity_confirmed_at` on `Port`). Schema **auto-migrated** by the existing dataclass-driven ALTER TABLE — no migration code. `_PORT_INT_COLS` extended so the two IDs store as INTEGER.
  - `iolink/identity.py` — `IdentityService`. Reads **master tree leaves first, ISDU second** (VendorID/DeviceID are in Direct Parameter Page 1, *not* ISDU-addressable, so ISDU-only masters honestly leave them empty). Skips every port whose mode ≠ IO-Link. Compares `serial` to the stored baseline → `swap: "" | "replaced" | "removed"`; a **failed read never flags a swap** and never touches the baseline.
  - `iolink/isdu_service.py` — expert access with server-side guards: **index 2 refused** (`isdu_index_forbidden`), value must be echoed in a `confirm` field (`isdu_confirm_mismatch`), bad hex rejected before any device call (`isdu_bad_hex`), and **every write is followed by a read-back** returned as `readback` + `readback_status` (`ok`/`differs`/`unsupported`).
  - API: `GET /api/masters/{mac}/identity`, `POST .../identity/refresh`, `POST .../ports/{port}/identity/confirm`, `POST` + `PUT .../ports/{port}/isdu`. 501 when the driver can't do ISDU.
- **Implemented (frontend, Tasks 9–10):** `SensorIdentity.jsx` (product + short serial, tooltip with the full block, "Capteur remplacé/retiré" badge + Confirmer) and `IsduPanel.jsx` (collapsed by default, hidden unless `can_read_isdu`, write section hidden unless `can_write_isdu`, write disabled until value/confirm match). Wired into `PortConfigPanel.jsx` (+ `mac` prop threaded from `ConnectorView.jsx`); `api.js` gained a `put` helper; `mockApi.js` stubbed so the demo build still works.
- **Design rules recorded in the spec:** a confirmed swap updates the baseline and **nothing else** — port name, unit, mode and the SIGMA `signalId` all stay put, because a SIGMA signal is the *measuring point*, not the sensor (and SIGMA signals are immutable anyway).
- **Tests: 217 backend passed / 2 skipped** (was 168/2) and **36 frontend passed** (was 29); `npm run build` OK.
- **New frontend devDependencies:** `@testing-library/react` + `@testing-library/jest-dom`, plus `frontend/vitest.setup.js` and a `setupFiles` entry in `vite.config.js`. Until now *no* frontend test rendered JSX — they only exercised exported helpers. Flagged for Hicham: this is a new capability for the whole suite, not just these two components.
- **NOT done — hardware-gated (Tasks 8 and 11):** the AL1590 (recorded 192.168.1.12) is not answering and **no IO-Link sensor is on the bench yet** (Hicham is sourcing one). Still to verify on metal: whether the AL1590 exposes `iolinkdevice/vendorid` / `serialnumber` as tree leaves (**this decides whether Task 8 — `read_leaf` — is implemented or skipped**; the ISDU fallback already works and is tested), a real sensor's identity values, the index-24 round trip through the new generic path, a real swap, and the AL4042 negative test (`can_read_isdu` false → 501).
- **Uncommitted.** This work sits on top of the already-uncommitted `feat/remote-io-ifm-support` changes; nothing was committed or pushed.

### 2026-07-28 — UI fix: modules are no longer labelled "maîtres"

- **Bug (Hicham spotted):** the inventory listed the ifm AL4042 as a *maître* and counted it in the "Maîtres" KPI. The backend was already correct (`kind:"remote_io"` + `classification:"other_device"` for the AL4042 vs `kind:"iolink_master"` + `likely_master` for the AL1590) — **the frontend simply ignored `kind`.**
- Fix (frontend only, no Python touched): new `KindBadge.jsx` (`kindLabel`: `iolink_master`→"Maître", `remote_io`→"Module E/S", unknown→null, mirroring `InterfaceBadge`); `MetricsRow` now shows **two** counts, "Maîtres" and "Modules E/S"; table header `maître`→`appareil`; rename aria-label/placeholder → "l'appareil"; the row action reads **"Configurer les voies"** for `remote_io` and "Configurer les ports" otherwise; `ScanBar` h1 + `frontend/index.html` title → "Appareils IO-Link"; `.kind-badge` styles added next to `.iface-badge`.
- Verified live at 127.0.0.1:8080 — AL1590 → "Maître", AL4042 → "Module E/S", KPIs read Maîtres 1 / Modules E/S 1. Frontend suite **25 tests pass** (incl. new `kindLabel` test), `npm run build` OK. NOTE: the browser caches `index.html`, so a cache-busting reload is needed to see a new build.
- Hardware was unplugged during this session (the PC lost its 192.168.1.x address), so both devices show offline — unrelated to the fix.

### 2026-07-28 — SIGMA edge gateway design written + committed (supersedes the PLC supervision spec)

- Spec: `docs/superpowers/specs/2026-07-28-sigma-edge-gateway-design.md`. The 2026-07-27 PLC supervision spec is marked **SUPERSEDED** in its own header (heartbeat + MQTT + Mosquitto all dropped; its health reasoning returns as P4).
- **Two SIGMA API facts verified while writing it, both shaping the design:**
  - `/api/production/machine-signals/{id}` is **GET only** — no PUT/PATCH/DELETE. **A SIGMA signal is immutable once created**: the app can never rename, re-unit or delete one. Hence publication is an explicit user action (not a side effect of saving a port name) and local renames are shown as **drift**, not synced.
  - `POST /api/monitoring/signal-values` takes **one value per request** — no batch array. That sets the queue drain rate and forces a rate cap + retention cap.
- Design in one line: new `iolink/gateway/` package — `sigma_client` / `registry` / `publisher` / `queue` / `collector` / `plc_ingress`. One signal pipeline, two ingress adapters, outbound-only egress. Ingress adapters only enqueue; resolution/retry/backoff live once behind the queue.
- **Identity resolution (the crux):** the app is factory-agnostic (`line`/`machine` are free text) but SIGMA needs a numeric `machineId` — resolved by fetching `GET /api/production/machines` at publish time and letting the user pick, storing the id per master. Nothing factory-specific enters the codebase. Dedupe on `(machineId, iotNumber, port)` against SIGMA's own list, so publish is idempotent and survives loss of the local DB.
- Phase order (build what we can prove on hardware we own): **P1** connector → **P2** IO-Link telemetry + store-and-forward → **P3** PLC ingress → **P4** supervision. P1/P2 are live-validatable today; P3 is simulator-only until a PLC exists and must be journalled as such.
- Open questions recorded in §13 (duplicate handling, JWT lifetime, whether missing `type` really causes the "Autre" mislabelling, PLC→edge reachability). None block P1.

### 2026-07-28 — KEY HARDWARE FINDING: the AL4042 *stages* its IP — it applies at boot, not on write

- **Symptom (Hicham): "why now I can't change the IP".** Reproduced: `POST .../ip` to move the AL4042 .25 → .26 returned **HTTP 409 after 31 s** and the device stayed at .25.
- **Root cause — a device behaviour we had never observed:** after the failed call the device *answering at .25* reported `fieldbussetup/network/ipaddress = 192.168.1.26`. **The write had succeeded.** The ifm **fieldbus** network block is only STORED by `setblock`; it is applied at the next boot. The AL1590's **br0/IoT** interface applies immediately — so the app's "verify at the new address" assumption held for one interface and silently failed for the other. Earlier in the session the AL4042 *did* appear to move .250 → .25 only because it was power-cycled during the cable rewiring.
- `/firmware/reboot` exists on the AL4042 (same container as the already-used `/firmware/signal`); device services are `factoryreset, install, reboot, setblock, setdata, signal, getdata…`.
- **Fix:**
  - Drivers gained `reboot(ip)` (via `address_write`, the reply is lost by definition) and `is_reachable(ip)` — a deliberately cheap `timeout=2, retries=0` liveness probe.
  - `IpService.set_ip(..., restart=False)`: verification now **polls** (`_reachable`, injectable `sleep`) — 3 tries when not restarting, 12 when restarting so a rebooting device has time. If the new address never appears **but the device still answers on the old one**, the outcome is `pending_restart`, NOT `verify_failed`: the write worked and the user needs to restart, not retry.
  - New `POST /api/masters/{mac}/reboot`; `IpRequest.restart` (default **False** — a restart drops the device's I/O and must not happen to a running machine unasked).
  - Frontend: "Redémarrer pour appliquer" checkbox (IoT-Core devices only), honest note text, and `pending_restart` renders as *"Adresse enregistrée — redémarrez l'appareil pour appliquer X"* instead of an error.
- **Trap avoided:** `_reachable` first polled via `identify()`, which carries the default `timeout=10, retries=2` — 6 polls would have been ~3 minutes, far worse than the bug. Hence the cheap `is_reachable` probe; `identify` remains a one-shot fallback for drivers without it.
- **Live-validated on the AL4042:** `restart:false` → **409 `{"detail":"pending_restart"}` in 10.6 s** (was 31 s + wrong verdict); `restart:true` → **`{"ok":true}` in 4.6 s**, device physically moved .25→.26 (ARP + ping confirmed), inventory updated, then moved back to **.25** the same way. Backend **168 passed / 2 skipped** (2 new service tests with a staging fake), frontend 29/29, build OK.
- Current hardware state: **AL4042 online at 192.168.1.25**; AL1590 recorded at 192.168.1.12 and not answering.

### 2026-07-28 — Fix: IP change took ~31 s (retrying a response that can never arrive)

- **Symptom (Hicham):** after the block-write fix, changing an IP left the modal sitting on "Écriture (DCP)…" for ~30 s.
- **Cause:** an address write is *self-destructive* — the device applies the new IP immediately, so its reply is sent from an address that no longer exists and never arrives. `iot_request` then did what it always does: `timeout=10`, `retries=2` → 10 + 0.3 + 10 + 0.6 + 10 ≈ **31 s of dead time on a write that had already succeeded.** With a stale inventory IP you paid it twice (`_has_br0` probe + the write) ≈ 60 s.
- **Fix:** new `address_write(send)` helper + `ADDR_WRITE = {"timeout": 3, "retries": 0}` in `vendors/base.py`. An address write no longer retries, and a **transport** failure is treated as the expected outcome; an `iot_*` refusal still raises, because that means the device answered and said no. `IpService` already verifies by re-identifying at the new address — that is the real proof. Applied to `IfmIoDriver.set_ip`, `AutoDriver.set_ip` (fieldbus block) and `AutoDriver._set_ip_br0` (all three calls — if br0 was already static, the address write moves the device and the later calls are lost, and mode is already correct in that case).
- **Also hardened `_has_br0`:** it used to swallow *any* `DriverError` as "no br0", so an unreachable device would silently fall through and reconfigure the **fieldbus** interface instead of the IoT one. Now only a definitive device answer means False; `unreachable_*` propagates. Probe also dropped to `timeout=5, retries=1`.
- **Frontend:** the modal announced "Écriture (DCP)…" even when the write went over IoT-Core — new exported `writeTransport(master)` mirrors `IpService`'s routing and the label/help text now tell the truth; a busy hint with a spinner explains the device is briefly unreachable by design; Annuler is disabled mid-write. 4 new Vitest cases for `writeTransport`.
- **Measured on hardware:** `POST /api/masters/.../ip` on the AL4042 → `{"ok":true}` in **3.6 s** (was ~31 s). Device intact at .25, gateway 192.168.1.1, dhcp 0. Backend **166 passed / 2 skipped** (incl. new no-retry + still-raises-on-refusal tests), frontend **29/29**, build OK.
- Caveat: the timed run wrote the device's *current* address, so the response was not actually lost. The lost-response path is covered by unit test (`test_set_ip_survives_lost_response_and_does_not_retry`); the worst case is now bounded at 3 s by `ADDR_WRITE` rather than 31 s.

### 2026-07-28 — Fix: AL4042 IP change failed ("config réseau verrouillée") — wrong write pattern, NOT a lock

- **Symptom (Hicham):** setting the AL4042 to 192.168.1.25 failed with *"Erreur : refusé par l'appareil (config réseau verrouillée)"*. The message was a **frontend guess** — `App.jsx` mapped *any* `iot_*` backend status to "config réseau verrouillée", hiding the real code.
- **Diagnosis on the live device** (AL4042 @ .250, fw `AL4x4x_fw_modtcp_1.4.0.154`): not locked at all — `dhcp` already read `0` (static) and `ipaddress` read fine. Probing showed:
  - `/fieldbussetup/network/ipaddress/setdata` → **400**, even writing back the value it already had
  - `/fieldbussetup/network/subnetmask/setdata` → **400**
  - `/fieldbussetup/network/setblock` with a **partial** `datatoset` (ip+mask only) → **400**
  - `/fieldbussetup/network/setblock` with a **complete** `datatoset` (`ipaddress`+`subnetmask`+`ipdefaultgateway`+`dhcp`) → **200** ✅
- **Contract (confirmed on hardware):** `fieldbussetup/network` is a **block parameter**. Per-leaf `setdata` is not supported, and a partial block is rejected — all four fields must go in one `setblock` under `datatoset`. (The tree marks these leaves `profiles:["parameter","datarequired"]` next to a `setblock` service.) This is the same lesson as the AL1590 `br0` fix on 2026-07-22, which was never applied to the fieldbus path.
- **Fix:** `IfmIoDriver.set_ip` and `AutoDriver.set_ip` (fieldbus branch) now send one complete `setblock`; an omitted gateway is **read back from the device** rather than cleared (new `IfmIoDriver._current`), and `dhcp` is forced to `0` so a static address survives a reboot. Old test `test_set_ip_writes_network_block` asserted the *wrong* contract and was replaced by `test_set_ip_writes_one_complete_block` (asserts zero per-leaf setdata + exact block) and `test_set_ip_fills_omitted_gateway_from_device`.
- **Frontend:** `iot_*` now renders the device's actual code — *"refusé par l'appareil (code 400)"* — instead of guessing a cause. The wrong guess is what made this look like a device lock for weeks.
- **Live-validated end to end:** `POST /api/masters/00:02:01:70:15:5b/ip` with the device's current IP and an **empty** gateway → `{"ok":true}`; device still reachable, gateway **preserved** at 192.168.1.1, `dhcp` still 0. Backend **166 passed**, frontend 25/25, build OK.
- NOTE: the IP modal's help text still says *"Le maître est adressé par sa MAC (DCP)"* even for a module, where the write actually goes over IoT-Core. Wording fix pending.

### 2026-07-28 — Fix: inventory action buttons bled outside the card

- **Bug (Hicham screenshotted):** the row action buttons rendered outside the white card, over the page background. Cause: the actions cell has an intrinsic width of **438px** (three labelled `white-space: nowrap` buttons), pushing the table to 933px, while `.card` only had `overflow-x: auto` **below 760px** — leaving a dead zone from 760px up to ~1000px where the table simply overflowed a `overflow: visible` card. At `.wrap` max-width 980 the labelled table could in fact **never** fit its own content box (908px), so it was slightly clipped even at full desktop width.
- Fix, three parts: `.card` gets `overflow-x: auto` at **every** width (content scrolls inside its container instead of bleeding); `.wrap` max-width **980 → 1040** so the labelled row genuinely fits on desktop; below **1080px** the two secondary actions collapse to icon-only via a new `.btn-label` span, with `title` added to match the existing `aria-label` so a collapsed button still explains itself. The primary "Configurer les ports/voies" keeps its text at all widths.
- Verified: 1280px → table fits, no scroll, labels shown; 800px → actions cell 438→**293px**, labels collapsed, tooltips present, card scrolls 60px internally instead of overflowing; 375px → no page-level horizontal scroll, metrics 2-up. Build OK, **25/25 tests pass**.

### 2026-07-28 — UI polish pass (styles.css only)

- **Layout bug fixed from the same session:** `.metrics` was hardcoded `repeat(3, 1fr)` while the Modules E/S tile made it four — now `repeat(auto-fit, minmax(150px, 1fr))`, so future tiles can't break the row. Mobile keeps its 2-column override.
- **Hierarchy bug fixed:** `.kind-badge` and `.iface-badge` were both solid `#3743F6` pills sitting side by side. Kind (what the device *is*) is now a tinted pill — accent for a master, neutral for a module; interface role (which interface we reached) is a small monospace outlined tag, matching the addresses it annotates. Duplicate base rules merged.
- **Status lamp (the one deliberate flourish):** `.dot` gained a halo ring + soft glow when lit and sits flat/inert when off, so online/offline reads before any text — the same LED vocabulary already used in the connector faceplate.
- Typography: `.mono` now uses `tabular-nums`; table headers and metric labels set as uppercase letterspaced 11px labels; metric values 26px/600 tabular.
- Consistency + quality floor: button radius 8→10px to match inputs; `prefers-reduced-motion` block added for the spinners and toast.
- Verified: `npm run build` OK, **25/25 frontend tests pass**, no horizontal overflow at 1280px or 375px, metrics grid 4-up desktop / 2-up mobile. Devices were offline during this pass (plant cable unplugged), so the lit-lamp state was verified by computed style rather than on real online rows.

### 2026-07-28 — Design direction: edge gateway feeding SIGMA (brainstorm, NOT specced/built yet)

- Read the real SIGMA API (`https://sigma.qrcodeready.com/api/docs` — Nelmio/Swagger; the spec lives in `script#swagger-data`, there is **no** `/api/docs.json`). 87 endpoints, auth = **JWT Bearer** via `POST /api/login`.
- **Key finding:** `POST /api/production/machine-signals` takes `{machineId, iotNumber, port, name, type, unit}` — *exactly* this app's port-config data model — and returns a **`signalId`**; values then go to `POST /api/monitoring/signal-values` `{signalId, value, recordedAt, status, payload}`. SIGMA also exposes `machines/{id}/start|stop|status` and `production/downtimes`.
- Possible root cause for the long-standing "Autre/signal" type bug: `type` is **not required** on `machine-signals`, so signals created without it fall back to a generic label. **Not verified.**
- **Direction agreed with Hicham (design only):** the app becomes an **industrial edge gateway** — one signal pipeline with two ingress adapters (IO-Link masters *polled by* the app; PLCs *POST* plain HTTP/JSON with **names** to the app), a signal registry holding name⇄signalId, and a **store-and-forward** queue, pushing outbound-only to SIGMA. PLCs never talk to SIGMA directly (no TLS/JWT/signalId in PLC code). Supervision then falls out for free — this **supersedes** the heartbeat/MQTT design in `docs/superpowers/specs/2026-07-27-plc-supervision-design.md` (Mosquitto no longer needed).
- Hard constraints established: DCP is layer-2 **and** the edge box is behind NAT → **the edge always initiates**, SIGMA can never call in; one edge box **per network segment**, not per factory.
- Proposed build order (prove on hardware already owned first): P0 package + clean API for handover · P1 SIGMA connector (machine-signals→signalId) · P2 IO-Link telemetry + store-and-forward · P3 PLC ingress · P4 supervision view · P5 login/roles/audit log.
- Deployment/security direction: Docker image with pinned tags; secrets mounted at runtime, never baked into the image; **per-site scoped SIGMA account + short-lived tokens** so a compromised edge box has a one-site blast radius; licence enforced by phoning SIGMA. Updates need: version endpoint, DB backup before forward-only migration, `/api/v1` versioning, version reported to SIGMA.
- Architecture explainer artifact: https://claude.ai/code/artifact/9dd1ba4b-9288-41be-99a8-b730edaea11f

### 2026-07-28 — Daisy-chain topology validated live (AL4042 back online)

- Physical wiring changed to line topology: **PC → AL4042 port 1 → AL4042 port 2 → AL1590 IoT port** (no external switch). The AL4042's internal 2-port switch forwards the AL1590's traffic.
- Gotcha confirmed in practice: plugging the AL4042 into an AL1590 **fieldbus** port isolates it (fieldbus and IoT are separate networks inside the master) — it must go on the IoT-side segment.
- One-click "Lancer la découverte" now shows BOTH devices online, one row each (no duplicates): AL1590 `00:02:01:10:c1:aa` @ 192.168.1.10, AL4042 `00:02:01:70:15:5b` @ 192.168.1.250 — AL4042 found via the IoT-Core sweep.
- Added `iolink-live` (serve_local.py :8080) and `iolink-demo` (demo.py :8099) entries to `~/.claude/launch.json` for the in-app browser preview.

### 2026-07-22 — Fix: IoT-interface IP-set (was DcpTimeoutError) + multiprotocol dedupe (commit e7f6760)
- **Bug 1 (Hicham hit live):** changing the AL1590 IoT interface IP failed — `IpService` routed all non-`remote_io` masters to DCP, but the IoT port doesn't accept DCP IP-set → `DcpTimeoutError`. Fix: route IoT-interface masters (`kind==remote_io` OR `interface_role in ("iot","single")`) to the vendor driver's IoT-Core `set_ip`; DCP only for `fieldbus`. `AutoDriver.set_ip` now detects `network/br0` (the IoT interface's OWN network, separate from the fieldbus at `fieldbussetup/network`) and writes it via `br0/ipv4/address0/setblock` with payload `{"datatoset":{"address":...,"subnetmask":...}}` then `br0/ipv4/mode/setdata {"newvalue":1}` (1=Static, 2=DHCP — it was on DHCP, hence the 169.254 link-local). Safe order: address block first, mode last.
- **Live-validated:** API IP change moved the AL1590 IoT interface `169.254.9.9 → 192.168.1.9 → 192.168.1.10` (returns `{"ok":true}`; device physically reachable at the new IP). The device is currently at **192.168.1.10** on the plant segment (was link-local before).
- **Bug 2 (surfaced after):** once on the plant subnet, the master showed as TWO rows — add-by-IP read the *fieldbus* MAC (`…C1:A7` from `fieldbussetup/network/macaddress`) while DCP had the *IoT* MAC (`…c1:aa`). Fix: `AutoDriver.identify` and `IfmIoDriver.identify` now prefer `network/br0/macaddress` (the interface actually reached) and lowercase-normalize, so add-by-IP keys to the SAME MAC as DCP → single merged row. Live-validated: scan now yields one AL1590 entry.
- 163 backend tests (new IoT-master routing regression test). Note: MACs are now normalized to lowercase in the IoT-Core identify paths (DCP already returned lowercase).

### 2026-07-22 — OPC UA driver (standardized companion spec) — built + live-validated on AL1590
- New `OpcUaDriver` (`iolink/vendors/opcua.py`) targets the **standardized OPC UA IO-Link companion spec** (`http://opcfoundation.org/UA/IOLink/`, ns resolved by URI) so it's vendor-neutral. Same VendorDriver contract → frontend/API unchanged. Built subagent-driven (Tasks 1–5, 7), 8 support modules/tests; Task 6 (live) done by controller. Full suite **160 passed / 2 skipped**. asyncua 2.0.1 added to requirements.
- **Security (AL1590 OPC UA @ 4843/TLS):** SignAndEncrypt only (no None); anonymous is a device toggle (Communication→OPC UA). Self-signed client cert (git-ignored `secrets/opcua/`) accepted by the server. Per-device auth (anonymous | user/pass) in git-ignored `opcua_config.json`.
- **Live-validated on the real AL1590:** probe→8, read all 8 port modes over the standardized ns=3 (incl. bracketed `port[N]` browse names). **Writes validated:** cycled port 8 through DO/Disabled/IO-Link/DI, confirmed via standardized readback.
- **KEY hardware finding → hybrid write:** the standardized `Configuration/PortMode` is **read-only**, and its `UpdateConfiguration` method needs config values (CycleTime/VendorID/…) the ifm firmware returns `BadNotImplemented` for → a pure-standardized write is not achievable on this device. Decision (Hicham): **hybrid** — if the ifm IoT-Core namespace (`http://ifm.com/IoTCore/`) is present, write via the ifm `iolinkmaster/port[N]/mode/setdata` method with JSON `{"value":N}` (0=Disabled,1=DI,2=DO,3=IO-Link) — **validated**; else fall back to standardized `UpdateConfiguration` (non-ifm, **UNVALIDATED** — no such hardware yet). Spec updated: `docs/superpowers/specs/2026-07-22-opcua-driver-design.md`.
- **Perf:** `_find_master` made breadth-first (IOLinkMasterSet sits at top of Objects) → read/write dropped from **~16s to ~2.5s** per op on the AL1590. Connect-per-operation (no persistent session) — acceptable for commissioning; persistent-session optimization still deferred.
- **Deferred / open:** port **naming** over OPC UA is `can_write_name=False` (standard model has no clean per-port name write). The `_insecure`/`_endpoint` test-seam lives in the production `OpcUaDriver` (guarded: registry always builds it with secure defaults) — flagged for final review. Standardized-write fallback needs a non-ifm OPC UA master to validate. `unblocked`: turn the AL1590's OPC UA Anonymous toggle back OFF and set a username/password once we validate the user/pass path.

### 2026-07-22 — Obsidian vault set up as the project "second brain"
- Created a linked knowledge base at `C:\Users\Administrateur\Documents\Obsidian Vault\SIGMA Commissioner\` (18 notes, MOC home + Hardware/Concepts/Architecture folders, all `[[wikilinked]]`, 0 broken links). Covers hardware ([[ifm AL1590/AL4042]], Wellauto), concepts (IO-Link basics, Discovery protocols, AutoDriver, Port config, PROFINET DA-AR, OPC UA, IODD vs GSDML), roadmap, server install, AI-for-SIGMA, open questions, session log, design constraints.
- This vault is a HUMAN-FACING knowledge brain (graph view, cross-links). `JOURNAL.md` here remains the authoritative cross-account history; the vault's Session Log is a lightweight mirror. Both Claude accounts can read/write the vault directly (plain .md files).

### 2026-07-21 — Multi-protocol scan: EtherNet/IP ListIdentity + IoT-Core subnet sweep (commit 94636e5)
- Hicham hit "scan finds nothing" with the AL4042 connected — DCP is PROFINET-only, the AL4042 ignores it (had to Add-by-IP manually). Built auto-discovery for non-DCP devices.
- **Correction to earlier claim:** the AL4042 does NOT speak EtherNet/IP — port 44818 is closed (ListIdentity got no reply, unicast either). It's Modbus TCP (502) + IoT-Core HTTP (80) only. So ListIdentity alone wouldn't have found it; the IoT-Core sweep is what does.
- `/api/scan` now runs `extra_scans` (injectable list of callables → candidate IPs) after DCP, feeding candidates through AddByIpService (identify or skip): `enip.py` (raw CIP ListIdentity 0x0063 broadcast + parser, zero deps — had a sockaddr offset bug at first, sin_addr is at body offset 6 not 8) and `sweep.py` (threaded TCP-80 connect sweep of edge subnet, /24 in ~1.2s). `create_app` gains `extra_scans` + `add_drivers` params. serve_local wires both.
- Live: one click of "Lancer la découverte" now auto-finds + adds the AL4042 (`ip_probed:1, ip_added:1`, scan ~11s total incl. DCP). 146 backend tests green (9 new).
- Also this session: explained DCP-vs-AL4042 to Hicham; AL4042 re-added by IP after DB wipe; AL1590 still offline (link-local 169.254.9.9 unreachable — cable/reboot; DCP rediscovery will refresh its IP when reconnected).

### 2026-07-21 — Smart interface dedupe: fully-offline master stays visible (commit b52ec7e)
- Hicham hit the flagged trade-off live: AL1590 went offline (unreachable at 169.254.9.9, likely cable/reboot — link-local IP can change on reboot) → stats said "Maîtres 1 / En ligne 0" but the table was empty (old online-only filter hid it).
- Implemented the smarter version: `visibleMasters()` in frontend/src/lib/validation.js groups interfaces by vendor MAC block (first 5 octets); an offline interface is hidden ONLY when a sibling interface of the same physical master is online. Fully offline master → one red "hors ligne" row. InventoryTable now uses it. 4 new unit tests (22 frontend total). Verified live: offline AL1590 shows as hors-ligne row.
- Known limitation: if BOTH interfaces of one master are in the DB and both offline, both rows show (no way to pick "the" primary without serial pairing). Acceptable — not misleading, just verbose.

### 2026-07-21 — Port config validated live on AL1590 + DI/DO ports show live pin state (commits 1694926, 74a72b4)
- **Live port-config validation (fresh DB, real AL1590 @169.254.9.9, driver `auto`):** cycled port 8 through IO-Link → DI → DO → Disabled → IO-Link via API with hardware readback after each write — all accepted. The old "won't accept re-config" bug (DO-PNP/DO-NPN `bad_mode`) is confirmed dead. Also validated the full UI flow: Configurer les ports → X08 → DI → Enregistrer → hardware readback OK.
- **Implemented the deferred port-LED split** (supersedes the 2026-07-20 deferred design and reverts 027153b's "DI/DO always green"): per Hicham, DI/DO ports show their **live pin state** — sub-label under the port + LED: **High = green, Low = light gray**; IO-Link ports keep device-presence coloring (red/gray/green). Legend gains "DI/DO : High/Low" rows.
  - Backend: `AutoDriver._read_master` reads `iolinkmaster/port[N]/iqin` (fallback `iqout`) for DI/DO-mode ports → `PortInfo.value` = "High"/"Low". On the AL1590 tree, ports 1–4 expose `iqout`, ports 5–8 `iqin`. Verified live: port 8 (DI, sensor wired) reads `value:"High"`; UI DOM shows X08 green + "High", X01–X07 unchanged.
  - Frontend: `portLed` (DI/DO → value-based), new `portSub`, `M12Connector` `sub`/`subColor` props, legend.
- Tests: 137 backend passed. `iolink_local.db` accidentally committed by `git add -A` → untracked + gitignored (74a72b4). Note: the port value is read at page load only (no polling) — a periodic refresh of the connector view is a possible next step.
- Also answered/verified (web sources): every IO-Link master port supports plain DI via SIO fallback (IEC 61131-9 mandates backward-compat with IEC 60947-5-2 binary sensors); DO near-universal but per-master; analog 4-20mA never.

### 2026-07-20 — Inventory shows only the CONNECTED interface (hide offline)
- A multiprotocol master (e.g. AL1590) appears as two DCP entries — fieldbus (`…a7`, PROFINET) + IoT (`…aa`, REST/OPC-UA) — cluttering the inventory with a duplicate. Per Hicham: **only show the interface that is connected.** `InventoryTable` now filters `masters` to `m.online` (single-cable setups have only one interface online at a time → one live row per master). Rebuilt `served/`; 18 frontend tests green.
- **Trade-off (flagged to Hicham):** this also hides a master when it's *fully* offline (all interfaces down / device unplugged) — it vanishes from the table rather than showing as "hors ligne". If we want fully-offline masters to stay visible and only drop the *duplicate* offline interface, the smarter version is: hide an offline interface only when a **sibling interface of the same physical device is online** (group by MAC-block/serial). Deferred pending Hicham's preference.

### 2026-07-20 — DEFERRED design: split port-LED semantics by mode (DI/DO vs IO-Link)
- **Problem:** the current `portLed` makes ALL DI/DO ports green ("Configuré") regardless of what's connected — misleading (an empty DI port looks configured/active). Confirmed on the real AL1590: a master **cannot detect whether a plain sensor is wired to a DI port** — no per-port wire-break/open-load/current diagnostic exists (only `processdatamaster/current` = master total; `portevent`/`porteventlist` are IO-Link-only). A DI pin only gives High/Low voltage (Low = 0–5 V band; empty port and idle PNP sensor both sit ~0 V → indistinguishable).
- **Decision (to implement later):** color each port by what the master can actually know —
  - **IO-Link ports:** device-presence (the ORIGINAL logic, which is correct — IO-Link communicates, so `no connected_device → red`; device present but unnamed → grey; configured → green). Keep this.
  - **DI/DO ports:** LIVE SIGNAL — green = input High, grey/dim = Low (empty *or* idle). Same coloring the AL4042 remote-IO channels already use.
  - Impl: backend `_read_master` reads `iolinkmaster/port[N]/iqin` for DI/DO ports → `PortInfo.value`; frontend `portLed` branches: DI/DO → value-based, else device-based. Revert the current "DI/DO always green" (commit 027153b) as part of this.
- Hicham asked to save this and move to planning the next work.

### 2026-07-20 — Fix "config not accepted": DO-PNP/DO-NPN mode mismatch
- **Bug:** the port panel offered Pin-4 modes `DO-PNP` / `DO-NPN`, but every driver's mode map only knows `DO` (`_MODE_LABEL_TO_INT`/`_MODE_TO_INT` = Disabled/DI/DO/IO-Link). Selecting a DO output → `write_port_mode` raises `DriverError("bad_mode")` → `POST /ports/{n}` returns **HTTP 502 `{"detail":"bad_mode"}`** ("config not accepted"). Also unreadable: a port read back as `DO` wasn't in `PIN4_MODES`, so `initialCq` mis-rendered it as Disabled. (DI/IO-Link were fine — verified DI→IO-Link→DI all 200 via API.)
- **Fix:** the master mode is simply DI/DO/IO-Link/Disabled — there is no separate PNP/NPN *mode* (that's an output-stage detail, not a port mode). Collapsed `PIN4_MODES` to a single `{value:"DO", label:"Sortie numérique (DO)"}` (`frontend/src/constants.js`), matching the backend and `PIN2_MODES`. Now write + read round-trip. Rebuilt `served/`; verified live (DO → HTTP 200; Pin-4 options = IO-Link/DI/DO/Disabled). Frontend 18 tests green.

### 2026-07-20 — Live validation of the REST round + port status for DI/DO
- **Reviewed + live-validated the multiprotocol REST update** (implemented by the other account) against the real AL1590 IoT interface (169.254.9.9): backend 137 pass / frontend 18 pass; AutoDriver now reports `can_write_name=True, name_write_kind=appspecifictag` on real hardware (was False pre-update). The V2 name-write, `name_readback` gate, `interface_role`, and graceful `configurable:false` all check out. Verdict: mergeable.
- **Replaced the synthesized `tests/fixtures/tree_al1590.json` with a real 634-endpoint live capture** (commit be13871); detector yields identical profile, full suite green.
- **`portLed` now marks DI/DO ports as "Configuré" (green)** even with no IO-Link device (`frontend/src/constants.js`). Before, a port set to DI/DO for a plain non-IO-Link sensor stayed RED "Déconnecté" because the LED keyed only off `connected_device` — misleading for correctly-configured digital ports (e.g. AL1590 X8 with a non-IO-Link sensor). Rule now: `mode==="DI"||"DO"` → green; else the old device-presence logic. Rebuilt `served/`, verified live in the app (X08=GREEN, X01–X07=RED). Requested by Hicham.
- Note: multiprotocol master shows two inventory entries — the IoT interface (`role=iot`, online, configurable via REST) and the fieldbus interface (a legacy row shows `role=single` because it predates the feature; a fresh DCP scan of the fieldbus side would classify it `fieldbus`). Cable currently on the IoT port, so the fieldbus side reads offline.

### 2026-07-20 — Multiprotocol REST port config (V2 name write, interface_role, graceful config)
- **Purpose:** make port config work on any master exposing a self-describing REST (ifm IoT-Core) interface, and degrade gracefully for fieldbus-only masters instead of erroring. Implements spec `docs/superpowers/specs/2026-07-20-multiprotocol-master-config-design.md` via plan `docs/superpowers/plans/2026-07-20-multiprotocol-master-config.md`.
- **IoT-Core V2 name write:** detector now recognizes `applicationspecifictag/setdata` as a second name-write mechanism alongside `iolwriteacyclic` (`DeviceProfile.name_write_kind` = `"appspecifictag"`|`"iolwriteacyclic"`|`None`; prefers appspecifictag). AutoDriver writes it as a plain `{"value": name}` string (not hex). Commit 91de1e9, 34445c4.
- **`write_port_name` now returns `bool`** across the Protocol and all four drivers (auto/ifm/generic/ifm_io); an IoT-Core `503` (empty/non-IO-Link port) is a **soft failure** returning `False`, never an exception.
- **Fixed the false `name_written=true` bug** (`iolink/ports.py`): `name_written` now comes from the driver's real result. Commit 4d07067. The master-path read-back verify was initially dropped for ALL drivers (AutoDriver masters don't echo the tag back, and a 503 soft-fail must not raise) — the final review correctly caught that this also stripped ifm/generic of a real safety net, so it was **restored behind a capability** (see the fix bullet below).
- **`interface_role`** (`"iot"`|`"fieldbus"`|`"single"`) derived at classify time from the DCP family string (`" IoT Port"` suffix → iot; add-by-IP → single; else fieldbus), propagated through both `Master(...)` sites, persisted with SQLite auto-migration + NULL→`"single"` coalesce for legacy rows. Commit f82b791.
- **Graceful config:** `GET /api/masters/{mac}/ports` returns HTTP 200 `{configurable: false, reason: "unreachable"|"no_selfdescribing_interface", ports: []}` instead of a 502 when the master has no self-describing interface. Commit 4042579.
- **Frontend:** IoT/Fieldbus interface badge on inventory rows; a friendly "port config needs a REST/OPC-UA interface" panel replacing the error toast. No new dependencies (the project has no @testing-library — tests exercise exported pure helpers). Commits fbf6c98, 9b3c00c.
- **Final review + fixes (commit ad872a6).** A whole-plan review returned "merge with fixes" — no Critical, two Important, both objecting to decisions the plan had deliberately mandated. Hicham chose to fix both:
  1. **Name read-back verify restored behind a `name_readback` capability.** Dropping it wholesale was only necessary for AutoDriver; `IfmDriver` (reads the tag via `iolreadacyclic` idx 24) and `GenericDriver` (reads the row `tag`) DO echo the name and had silently lost the check — a device that rejects/truncates a name write would have reported `name_written=true`. Now: ifm/generic → `"name_readback": True`, ifm_io → `False`, AutoDriver → `False` via `setdefault` (a future detector can override). Gate is `if name_written and caps.get("name_readback") and got.name != name` — the `name_written` conjunct is what keeps a 503 soft-fail from ever raising. `verify_failed` otherwise still trips only when the port disappears.
  2. **Driver errors behind `configurable:false` are now logged.** Every `DriverError` becomes a friendly coarse `reason`, which made a genuine fault on an IoT-Core-capable master indistinguishable from a true fieldbus-only one. `iolink/ports.py` now logs mac + driver + the original `exc.status` (stdlib `logging`, first logger in `iolink/`; response dict unchanged).
  Re-reviewed: both resolved, no new issues, verdict **ready to merge**.
- **Tests:** backend full suite `python -m pytest` → **137 passed, 2 skipped** (the 2 skips are `@pytest.mark.hardware` tests that skip when the ifm device is offline — normal; the 1 warning is a pre-existing third-party Starlette/httpx deprecation). Frontend `npx vitest run` → 5 test files, 18 tests, all passed. `npm run build` succeeded, output refreshed in `served/`.
- **Status/pending:** all work is on branch `feat/remote-io-ifm-support`, **not merged to master**. Pending: live re-validation of the V2 name-write path against the real AL1590 (device currently offline — it was left on a temporary IP that resets on power cycle), and the `@pytest.mark.hardware` AL4042 tests. Still deferred per the spec roadmap: OPC UA, IODD on the REST path, Modbus TCP + register map, EtherNet/IP, PROFINET.
- Note the AL1590 `gettree` fixture (`tests/fixtures/tree_al1590.json`) is **synthesized**, not a live capture — worth replacing with a real capture when the device is back.

### 2026-07-17 — AL1590 is PROFINET-only (no IoT-Core) + 2 DCP bugs fixed
- Tested a **real ifm AL1590 IO-Link master** (MAC 00:02:01:10:c1:a7) on the .1 Ethernet segment. Two bugs found & fixed:
  - `fix(dcp)` **02b586a**: classified as AL1320 (see prior entry).
  - `fix(dcp)` **6c404ea**: `DcpDriver.set_ip`/`blink` passed a pnio_dcp `Device` object where the lib wants a **MAC string** → master IP-set & blink would raise (`Device has no .split`). Never caught: DCP set-IP/blink on a real master was never hardware-tested. Now verified live (temp IP-set + blink OK).
- **KEY FINDING: the AL1590 exposes NO TCP management API** — port 80 (IoT-Core), 443, 8080, 502 (Modbus), 4840 (OPC UA) all **closed**. It's a **pure PROFINET master**: discoverable/IP-settable/blinkable via DCP (layer-2), but IO-Link **port config requires PROFINET acyclic records** (PLC/GSDML), which the app does not implement. So the **AutoDriver cannot introspect it** (no `gettree`), and its port count is NOT readable via the app — needs the datasheet or a PROFINET record layer. This is the "reachable + auto-detected but NOT self-describing → needs a map" bucket. Catalog port_count=8 for AL1590 is an unconfirmed placeholder. Device left at temporary IP 192.168.1.30 (resets on power cycle).
- **Implication:** the self-describing AutoDriver covers IoT-Core/OPC-UA masters (e.g. AL19xx DataLine) + IoT-Core remote-IO (AL4042); PROFINET-only StandardLine masters (AL13xx/AL15xx w/o IoT-Core) need a future PROFINET record driver. Consider: does the app need a PROFINET acyclic (RPC over UDP 34964) port-config path?
- **NEXT FEATURE (chosen by Hicham, DEFERRED — brainstorm not finished):** build a PROFINET acyclic-record port-config path so PROFINET-only masters (AL1590) become configurable. Started brainstorming 2026-07-17 then paused. Open feasibility question raised but unanswered: IO-Link param read/write over PROFINET normally happens inside a PLC's Application Relation (AR) — doing it laptop-only would mean the app acting as a PROFINET IO-Controller (heavy stack; no easy Python lib). First question to resolve on resume: is there a PLC in the loop, or is the edge app the sole controller? Resume via superpowers:brainstorming.

### 2026-07-17 — AutoDriver (self-describing IoT-Core) built + live full-stack + AL1590 DCP fix
- **AutoDriver** added (`iolink/vendors/auto.py` + `detectors.py` + `profile.py`): introspects a device's own IoT-Core `gettree`, detects `iolink_master` vs `remote_io` from the tree shape, derives capabilities, and drives read/write from discovered endpoints — zero per-model code. Built via subagent-driven TDD (plan in `docs/superpowers/plans/2026-07-13-autodriver-iotcore.md`), task-by-task review + whole-branch review. Key fixes from review: `_get` tolerates absent paths but re-raises `unreachable`; **leading-slash tree-relative adr** (must match ifm/ifm_io wire format); `write_channel` maps app keys→device leaves + int coercion.
- Made `"auto"` a true drop-in for `ifm_io`: reads debounce/hold, plus `blink`/`identify`/`set_ip`. Wired via `get_driver(name, ip)`; **AL4042 catalog flipped to `driver:"auto"`**.
- **Live full-stack validated against real AL4042 (192.168.1.250):** fresh app → Ajouter par IP → classified `auto` → AutoDriver introspected (380 endpoints) → 16 channels read with live High/Low → wrote invert+debounce round-trip (0→1, 0→20) via UI → read back → reverted → Localiser (`/firmware/signal` 200). Opt-in `@pytest.mark.hardware` suite passes live.
- **AL1590 misclassification fix (`fix(dcp)` 02b586a):** a NEW ifm master reported as **AL1320**. Root cause: `dcp.py` read non-existent `d.name`/`d.NameOfStation`, so `type_string` was empty and classify() fell back to OUI → first ifm master. pnio_dcp actually exposes **`.family`** ("ifm IO-Link Master AL1590") + `.name_of_station`. Fixed the attrs, un-anchored ifm `type_pattern`s (`^AL132`→`AL132\d`) so they match the full DCP family string, added an **AL1590 catalog entry routed to `driver:"auto"`** (self-describing, no port-count hardcode; catalog port_count 8 is a placeholder confirmed on connect). Regression tests added.
- Tests: 112 backend pass (2 hardware skip when device offline). All AutoDriver work committed on `feat/remote-io-ifm-support` (tips 2dbf360, 02b586a); not pushed.
- **Pending:** assign AL1590 an IP (still 0.0.0.0) then read its ports to validate the AutoDriver **master** path on real master hardware (only unit-tested so far). OPC UA (protocol #2), security, monitoring still deferred.

### 2026-07-17 — Journal system created
- Added CLAUDE.md + this JOURNAL.md so both Claude Code accounts share full project context. No code changes.
