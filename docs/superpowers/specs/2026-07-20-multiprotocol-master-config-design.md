# Multiprotocol IO-Link master port config (REST) — design

**Date:** 2026-07-20
**Status:** approved (brainstorm) → ready for implementation plan

## Goal

Make the commissioning app configure ports on **any IO-Link master that exposes a
self-describing IP interface** — REST (ifm IoT-Core) now, OPC UA next — with no
per-model code. Fieldbus-only masters (PROFINET) remain discover / set-IP / blink
only, and say so clearly instead of erroring.

**Real-world criterion:** already met for REST. Validated live on a real **ifm
AL1590** (8-port multiprotocol master): DCP scan found its IoT interface, the app
classified it `auto`, and the **AutoDriver read all 8 ports and wrote port 8 to DI
over REST through the app UI** — zero AL1590-specific code. This spec captures the
small polish that remains, plus the roadmap.

## What already works (do not rebuild)

- **DCP discovery** finds every PROFINET responder on the link, including a
  multiprotocol master's **IoT interface**, which answers DCP as
  `"ifm IO-Link Master <model> IoT Port"`.
- **Catalog + classifier** route ifm IoT-Core masters to `driver: "auto"` (the
  `AL159\d` pattern matches the `" IoT Port"` family string too).
- **AutoDriver over REST** (leading-slash adr) introspects `/gettree`, detects
  `iolink_master`, counts ports, reads each port's mode, and writes mode — all
  live-verified on the AL1590 through `PortService` and the app UI.

## The model: per-device probe, NO interface pairing

A multiprotocol master appears as **two independent DCP entries** — a fieldbus
interface and an IoT interface (different MACs, e.g. `…c1:a7` fieldbus vs `…c1:aa`
IoT; not sequential, so no reliable MAC pairing). We deliberately **do not merge
them**. Instead, per discovered device:

```
DCP scan → for each device:
   speaks REST (IoT-Core)?  ─yes→  configurable master (AutoDriver / REST)
   else speaks OPC UA?      ─yes→  configurable master (OPC UA)      [next round]
   else fieldbus only?      ─────→ fieldbus master: discover/IP/blink only,
                                    port config shows "not available here"
```

The interface that speaks REST/OPC-UA is the one you configure ports on. Each entry
stands on its own; the app **labels** them so it is obvious which is which.

## Scope

**In (this round — REST polish):**
1. **Port-name writing on IoT-Core V2 masters** (e.g. AL1590) via
   `applicationspecifictag`, and fix the false `name_written=true`.
2. **Interface-role labeling** so a master's fieldbus vs IoT/config entry is clear
   in the UI, driven by the `" IoT Port"` family suffix.
3. **Graceful "port config not available over this interface"** when a master is
   reachable but not self-describing over IP (fieldbus-only), instead of an error.

**Out (deferred roadmap, in priority order):**
- **OPC UA** — second self-describing protocol, for masters that offer only OPC UA
  (typically other brands). Slots into the same probe cascade. Needs TLS/cert
  handling (the AL1590's OPC UA is on 4843, secure).
- **IODD on the REST path** — configure the *connected sensor's* ISDU parameters
  with friendly names. Access already exists (`iolreadacyclic`/`iolwriteacyclic`);
  IODD only adds naming/validation.
- **Modbus TCP + register-map file** — real config channel for Modbus masters
  (port 502, standard library) once the client supplies a register map.
- **EtherNet/IP + EDS**, and **PROFINET** (needs a full IO-controller stack — a
  GSDML file alone is not enough).

## Components & changes

### 1. Detector + AutoDriver — V2 port-name write (`iolink/vendors/detectors.py`, `auto.py`)

**Problem:** `detect_iolink_master` derives `can_write_name` only from
`iolwriteacyclic/setdata`. The AL1590 (IoT-Core V2) has **no** `iolwriteacyclic/setdata`;
it exposes `/iolinkmaster/port[N]/iolinkdevice/applicationspecifictag/setdata`
(plain string) instead. So `can_write_name` came back `false`, and a save reported
`name_written=true` while writing nothing.

**Change — detector:** set `can_write_name = true` when **either**
`applicationspecifictag/setdata` **or** `iolwriteacyclic/setdata` exists under a
port. Record on `DeviceProfile`:
- `name_write_kind`: `"appspecifictag"` | `"iolwriteacyclic"` | `None`
- `name_write_path`: the template (e.g. `iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag`)

Prefer `appspecifictag` when both are present (simpler, plain string).

**Change — `AutoDriver.write_port_name(ip, port, name)`:**
- `appspecifictag` → POST `<name_write_path>/setdata` with `{"value": name}` (plain UTF-8 string, **not** hex).
- `iolwriteacyclic` → existing index-24 hex method.
- Return whether the device write **actually succeeded**. The app-specific tag lives
  in the connected IO-Link device, so on an empty/non-IO-Link port the master answers
  `503 "No IO-Link device connected"` → treat as **soft failure**: keep the app-side
  name, `name_written=false`. Never raise for 503 here.

**Change — `PortService.set_port` (`iolink/ports.py`):** set the stored port's
`name_written` **only from the driver's real result**, not unconditionally. (This is
the `name_written=true`-on-empty-save bug.)

### 2. Interface role — classifier + model (`iolink/classifier.py`, `iolink/models.py`, `iolink/discovery/dcp.py`)

- `DcpDriver.identify_all` already yields `type_string = family` (the fix from
  2026-07-17). A family ending in `" IoT Port"` marks the **IoT/config** interface.
- Add `Master.interface_role`: `"iot"` | `"fieldbus"` | `"single"`.
  - `"iot"` when the family string ends with `" IoT Port"`.
  - `"single"` for IoT-Core devices that expose one interface (e.g. AL4042) — config
    IP == the only IP; behaves exactly as today.
  - `"fieldbus"` otherwise (a master interface with no self-describing IP API).
- No pairing, no second IP field on the record. Each entry keeps its own IP.
- SQLite auto-migration adds the column (follow the existing migration pattern).

### 3. Graceful non-configurable response — ports endpoint (`iolink/ports.py`, `iolink/api.py`)

When `PortService.read_ports` runs for a master whose config API is **not
reachable** (AutoDriver probe returns `None` / raises `unreachable`), return a
structured, non-error result the frontend can render:
`{"driver": ..., "configurable": false, "reason": "no_selfdescribing_interface", "ports": []}`
instead of a 5xx. Reachable + self-describing masters return `configurable: true`
(default) as today.

### 4. Frontend — labels + graceful message (`frontend/src/...`)

- On each master row, show a small **interface badge**: `IoT` (config) vs `Fieldbus`,
  from `interface_role`. `single` shows no badge (unchanged look).
- When opening **Configurer les ports** on a non-configurable master, show a clear
  panel: *"Port configuration needs a REST/OPC-UA interface. This master is reachable
  over fieldbus only — use its IoT interface, or it isn't supported yet."* — instead
  of an error toast.
- No change to the existing master port view for configurable masters.

## Data flow (configurable REST master)

```
DCP scan → RawDevice(type_string="… AL1590 IoT Port", ip=169.254.9.9)
  → classify → Master(model=AL1590, driver="auto", interface_role="iot", ip=169.254.9.9)
UI "Configurer les ports"
  → GET /api/masters/{mac}/ports
    → PortService.read_ports → get_driver("auto", ip) → AutoDriver
      → /gettree → detect_iolink_master → read modes  → configurable:true, ports[8]
UI set port 8 = DI, Enregistrer
  → POST /api/masters/{mac}/ports/8
    → PortService.set_port → AutoDriver.write_port_mode(ip,8,"DI")  → device mode=1
       (+ write_port_name via appspecifictag if a name is set and a device is present)
```

## Error handling

- Config API unreachable → `configurable:false` result (not 5xx); UI shows the
  graceful panel.
- `write_port_name` on an empty/non-IO-Link port → `503` → soft failure,
  `name_written=false`, app-side name retained.
- `write_port_mode` bad/absent mode → existing `DriverError` paths.
- Fieldbus entry offline (e.g. cable on the IoT port) → existing liveness marks it
  offline; correct.

## Testing (TDD)

- **Detector unit tests** over a **recorded AL1590 `/gettree` fixture**
  (`tests/fixtures/tree_al1590.json`, captured live): asserts `kind=iolink_master`,
  `port_count=8`, `can_write_name=true`, `name_write_kind="appspecifictag"`.
- **AutoDriver name-write tests** (fake transport): `appspecifictag` path posts
  `{"value": name}` to the right adr; `503` → returns not-written (no raise);
  `iolwriteacyclic` path still hex-encodes index 24.
- **PortService test:** `name_written` reflects the driver's real result (regression
  for the false-`true` bug).
- **Classifier test:** `" IoT Port"` family → `interface_role="iot"`; plain master
  family → `"fieldbus"`; single-IP IoT-Core device → `"single"`.
- **Ports endpoint test:** unreachable config API → `configurable:false`, no 5xx.
- **Live opt-in** (`@pytest.mark.hardware`) against the AL1590 IoT interface: probe
  8 ports, write+read a mode round-trip.

## Deferred seams (so later work bolts on)

- **OPC UA** — a second detector/client behind the same probe cascade; REST wins when
  both are present. Certificate/anonymous-session handling required (4843/TLS).
- **IODD / Modbus-map / EDS** — file-backed drivers for the "needs a map" bucket;
  the neutral `VendorDriver` interface stays unchanged.

## Open questions

None blocking. (Whether to *hide* rather than *label* the fieldbus entry is a UI
preference — default is label + keep visible so the user sees the full device.)
