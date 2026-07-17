# IO-Link Commissioner — project journal

Shared state file across Hicham's two Claude Code accounts. Every Claude session: read this at start, append a dated entry after meaningful work (newest first). Never delete history.

## Current state (as of 2026-07-17)

- **M1 + M2 COMPLETE** on branch `master` (local repo, no remote): DCP/MAC discovery, classifier + device catalog, SQLite inventory, IP set/blink, FastAPI; vendor-driver framework with **generic** + **ifm** drivers (port name read/write with write-verify; unit stored as app label), port REST API, React+Vite connector-view frontend.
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
