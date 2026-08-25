# OPC UA Driver — Design Spec

**Date:** 2026-07-22
**Status:** Approved (brainstorming), ready for implementation plan
**Author:** Hicham + Claude

## Goal

Add a second self-describing protocol so the app can configure IO-Link masters whose IoT interface speaks **OPC UA** (not REST/IoT-Core). Together, **REST + OPC UA cover any IO-Link master with an IoT interface** — the product's new north star.

## Scope decision (2026-07-22)

- **IN:** REST (done) + OPC UA (this spec) = port configuration for any master with an IoT interface.
- **DROPPED:** IODD sensor-parameter config, and GSDML — therefore **PROFINET DA-AR is also dropped**. Fieldbus-only masters remain **discover / set-IP / blink only** (no port config). This was the XL, licensed-stack item; not worth the time.

## Target: the standardized OPC UA IO-Link companion spec

The driver targets the **vendor-neutral OPC Foundation IO-Link Information Model**
(`http://opcfoundation.org/UA/IOLink/`, namespace index varies per server — resolve by URI, never hardcode the index). This is exposed by any spec-compliant master (ifm, Balluff, Turck…), so one driver covers all brands. The ifm AL1590 exposes it (namespace `ns=3` on that device) and is our test bench.

**Rejected alternative:** the ifm-proprietary namespace (`ns=5` on the AL1590) mirrors the REST tree exactly but is ifm-only — and any master exposing it also answers REST, which we already support. So it adds no coverage.

### Live-captured node model (AL1590, per port `port[i]`)

Under `DeviceSet → IOLinkMasterSet → <master>/iolinkmaster.port[i]`:

| Node (BrowseName path) | Node class | Use |
|---|---|---|
| `Configuration.PortMode` | Variable (enum) | **read + write** the port mode |
| `Configuration.UpdateConfiguration` | Method | **apply** a changed configuration |
| `Configuration.ConfiguredDevice.{VendorID,DeviceID}` | Variable | expected device identity |
| `Capabilities.PortClass` | Variable (enum) | Class A / Class B |
| `Capabilities.Pin2Support` | Variable | pin-2 capability |
| `Information.Status` | Variable (enum) | live port/device status |
| `Information.Baudrate`, `ActualCycleTime`, `Quality` | Variable | diagnostics |
| `SIOProcessData` | Object | live DI/DO value when in SIO mode |

**PortMode enum (live-confirmed):**
`0=DEACTIVATED, 1=IOL_MANUAL, 2=IOL_AUTOSTART, 3=DI (DI_C/Q Pin4), 4=DO (DO_C/Q Pin4)`.

Mapping to our internal labels:
| App label | OPC UA PortMode |
|---|---|
| Disabled | DEACTIVATED (0) |
| IO-Link | IOL_AUTOSTART (2) — write; read: IOL_MANUAL(1) or IOL_AUTOSTART(2) both → "IO-Link" |
| DI | DI (3) |
| DO | DO (4) |

(Enum values MUST be resolved from each server's `PortMode.EnumStrings` at runtime, not hardcoded — the numeric mapping above is the AL1590's and matches the companion spec, but the driver reads `EnumStrings` to be brand-safe.)

## Architecture

### New unit: `OpcUaDriver` (`iolink/vendors/opcua.py`)

Implements the existing `VendorDriver` contract so **nothing downstream changes** — the frontend, `PortService`, and API stay as-is. It produces the same `PortInfo` / capabilities shape as `AutoDriver`.

Interface (same as other drivers):
- `probe(ip) -> int | None` — connect, browse for `IOLinkMasterSet`, return port count (or None if not an OPC UA IO-Link master).
- `read_ports(ip) -> list[PortInfo]` — per port: mode (from `PortMode`), live DI/DO value (from `SIOProcessData` when in DI/DO), connected-device info (from `Information`/`ConfiguredDevice`).
- `write_port_mode(ip, port, mode)` — **hybrid (revised after live validation 2026-07-22):** the standardized `Configuration.PortMode` node is **read-only** on the AL1590, and its `UpdateConfiguration` method needs config values (CycleTime/VendorID/…) the ifm firmware returns `BadNotImplemented` for. So: if the **ifm IoT-Core namespace** (`http://ifm.com/IoTCore/`) is present, write via the ifm `iolinkmaster/port[N]/mode/setdata` method with the JSON payload string `{"value":N}` (ifm ints: 0=Disabled,1=DI,2=DO,3=IO-Link) — **validated live**. Otherwise fall back to the standardized `UpdateConfiguration` (non-ifm masters; unvalidated pending such hardware).
- `write_port_name(ip, port, name) -> bool` — returns **False** (standard model has no clean per-port name write; capability off). See Deferred.
- `write_port_unit(...)` — raises `DriverError("unit_not_writable")`.
- `capabilities() -> dict` — `{can_write_mode: True, can_write_name: False, can_write_unit: False, name_readback: False}`.

### Async→sync bridge

asyncua is async; the app is sync (FastAPI sync endpoints, sync drivers). v1 uses a **connect-per-operation** pattern: each driver method calls `asyncio.run(self._op(ip, ...))`, which opens a secured session, does the work, and disconnects. Commissioning is occasional (not real-time), so the ~1–2 s TLS/session cost is acceptable. A persistent-session optimization is explicitly deferred.

### Security & credentials

- **Client application certificate:** a self-signed cert generated once via `asyncua.crypto.cert_gen`, stored in a local **git-ignored** `secrets/opcua/` dir (`client_cert.der` + `client_key.pem`) and reused. The AL1590 accepted a self-signed cert on the secure channel.
- **Secure channel:** `Basic256Sha256` + `SignAndEncrypt` (what the AL1590 requires; negotiated from server endpoints, falling back across the offered policies).
- **User authentication:** per-device, one of `anonymous | username/password`, from a **git-ignored** local config (`opcua_config.json`, IP/MAC → creds). Never committed, never logged, never placed in diagrams/docs. Anonymous is used for dev only; production uses username/password.
- **Trust failures:** if a server rejects our client cert, raise `DriverError("opcua_cert_untrusted")` and the UI shows a clear instruction ("trust this certificate in the device's OPC UA settings"), not a raw stack trace.

### Config storage (`opcua_config.json`, git-ignored)

```json
{
  "169.254.9.9": { "auth": "anonymous", "security": "Basic256Sha256/SignAndEncrypt" },
  "192.168.1.60": { "auth": "userpass", "username": "commissioner", "password": "***", "security": "Basic256Sha256/SignAndEncrypt" }
}
```
Loaded by the driver; absent entry → default (anonymous, Basic256Sha256/SignAndEncrypt).

### Discovery integration

- Add port **4843** (and optionally 4840) to the sweep's probe set so OPC UA-only masters are surfaced.
- Add `OpcUaDriver.identify(ip)` to the add-by-IP / candidate pipeline: connect, read `Server` + `DeviceSet`, return `{mac, type_string, port_count}` → classified, stored with `driver="opcua"`.
- Selection: a device that answers OPC UA (and is an IO-Link master per the companion spec) is assigned `driver="opcua"`. The registry (`get_driver`) gains an `"opcua"` case.

## Data flow (read ports)

```
UI → GET /api/masters/{mac}/ports → PortService.read_ports
   → get_driver("opcua", ip) → OpcUaDriver.read_ports(ip)
   → asyncio.run: connect (cert+auth) → browse IOLinkMasterSet
     → per port: read PortMode (+EnumStrings map), SIOProcessData, Information
   → list[PortInfo]  (same shape as AutoDriver)
```

## Error handling

- Unreachable / TLS / timeout → `DriverError("unreachable_*")` (matches existing convention; PortService already maps to a clean "unreachable" reason).
- Cert rejected → `DriverError("opcua_cert_untrusted")`.
- Bad user token / auth → `DriverError("opcua_auth_failed")`.
- Not an IO-Link OPC UA master (no `IOLinkMasterSet`) → `probe` returns None; `read_ports` raises `DriverError("no_iolink_model")`.
- One broken port must not fail the whole read (skip + log), mirroring AutoDriver.

## Testing strategy

- **Unit (no hardware):** host a minimal **fake OPC UA server** with asyncua exposing a small standardized IO-Link model (2 ports, `PortMode` + `EnumStrings` + `UpdateConfiguration` + `SIOProcessData`). Test: probe, read_ports, mode enum mapping (both IOL_* → "IO-Link"), write_port_mode round-trip (calls UpdateConfiguration), capabilities, auth-failure and unreachable error paths.
- **Live validation (AL1590):** at each task — read all 8 ports, write port 8 through DEACTIVATED/DI/DO/IO-Link and confirm via readback, confirm live DI/DO High/Low.

## Deferred (not in v1)

- **Port naming over OPC UA** — standard model has no clean per-port name write; `can_write_name=False` (UI already degrades gracefully, like remote-IO).
- Unit config; IODD/sensor parameters; persistent-session performance; non-ifm brand validation (no hardware yet).

## Out of scope / dropped permanently (2026-07-22 decision)

- IODD sensor-parameter configuration.
- GSDML and **PROFINET DA-AR** (fieldbus-only port config). Fieldbus-only masters stay discover/IP/blink.
