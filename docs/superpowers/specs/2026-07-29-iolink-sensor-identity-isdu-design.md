# IO-Link Sensor Identity & ISDU Access — Design

**Date:** 2026-07-29
**Status:** Approved (design), not yet implemented
**Scope:** S1 (identity block) + S2 (raw ISDU expert mode)
**Successor specs:** S3 (IODD store/parser/codec) and S4 (parameter backup/restore) are deliberately out of scope and will get their own specs.

---

## 1. What this adds

Today the commissioner knows about **masters and ports**. It does not know what is
*plugged into* a port beyond a product-name string the master happens to offer.

This spec adds two capabilities:

- **S1 — Identity.** For every IO-Link port, read the sensor's standard identity
  block (vendor, product, serial, revisions, application-specific tag), cache it,
  and detect when the physical sensor has been replaced.
- **S2 — Expert ISDU access.** A generic index/subindex read/write channel, so an
  engineer who knows a parameter's index can read or set it without waiting for
  IODD support.

**Goal in one line:** the app can tell you *what* is plugged into each port, and
let an expert read or write any parameter by index.

### Why this is worth building before S3

1. `(vendorID, deviceID)` is the lookup key for an IODD. S3 cannot exist without it.
2. It isolates the ISDU transport, so any later codec bug in S3 is unambiguously a
   codec bug.
3. Indices 0x10–0x18 are fixed by the IO-Link specification for every vendor, so
   this works on hardware we have never seen — it satisfies the project's
   FACTORY-AGNOSTIC constraint with no catalog entry and no vendor driver.
4. It gives the SIGMA gateway real signal identity ("X02, ifm PN7070, s/n 000224320402")
   and gives maintenance teams sensor-swap detection, both for one extra read.

---

## 2. Constraints and existing facts

These are established, not assumptions:

- **The acyclic channel already works.** `iolink/vendors/ifm.py:45` performs an ISDU
  read and `iolink/vendors/ifm.py:62` an ISDU write, both against index 24. The
  transport is proven on hardware; only its generalisation is new.
- **`Port` field additions migrate themselves.** `iolink/inventory.py:42-49` derives
  the `ports` table from the `Port` dataclass and `ALTER TABLE`s any missing column
  at startup. New identity fields need no migration code.
- **`DeviceProfile` is the extension point for `AutoDriver`.** `iolink/vendors/profile.py`
  already carries per-device paths, and `iolink/vendors/detectors.py:56` already
  detects `iolwriteacyclic`.
- **Not every device can do this.** The remote-IO driver (`ifm_io.py`) has no
  `/iolinkmaster` branch at all, and the OPC UA driver exposes no acyclic channel.
  Both must report the capability as false rather than fail at call time.
- **A SIGMA signal is the measuring point, not the sensor.** Signals are immutable
  in the SIGMA API (see `2026-07-28-sigma-edge-gateway-design.md` §2). A sensor
  swap must therefore never create a new signal.

### Hardware status (2026-07-29)

- **ifm AL4042** (192.168.1.25) — a 16-DI remote-IO module. **Cannot do any of this.**
  It has no `/iolinkmaster` branch. Useful only as the negative test: it must report
  `can_read_isdu: false`.
- **ifm AL1590** — recorded at 192.168.1.12, currently not answering. Must be
  revived before any hardware verification.
- **An IO-Link sensor** — not on the bench. Being sourced.

Consequence: the implementation plan must order hardware-dependent tasks last.

---

## 3. Architecture

Three units, each with one responsibility.

```
                 ┌────────────────────────────────────────────┐
   HTTP API ───► │ IdentityService  (iolink/identity.py)      │
                 │  read → compare to baseline → swap state   │
                 └───────┬────────────────────────┬───────────┘
                         │                        │
              ┌──────────▼──────────┐   ┌─────────▼──────────┐
              │ isdu.py  (pure)     │   │ Inventory (ports)  │
              │ index map + decoders│   │ stored baseline    │
              └──────────┬──────────┘   └────────────────────┘
                         │
              ┌──────────▼────────────────────────────────────┐
              │ driver.read_isdu / write_isdu                 │
              │  IfmDriver · AutoDriver  (IfmIo/OPC UA: no)   │
              └───────────────────────────────────────────────┘
```

### 3.1 Driver protocol extension

Two methods added to the port-capable driver protocol:

```python
def read_isdu(self, ip: str, port: int, index: int, subindex: int = 0) -> bytes
def write_isdu(self, ip: str, port: int, index: int, subindex: int, raw: bytes) -> None
```

`bytes` is the interface, not hex strings. Hex is an ifm transport detail and stays
inside the driver.

**`IfmDriver`** — known paths:

- read: `/iolinkmaster/port[{p}]/iolinkdevice/iolreadacyclic/getdata`
  with `{"index": i, "subindex": s}`; response `data.value` is an uppercase hex string.
- write: `/iolinkmaster/port[{p}]/iolinkdevice/iolwriteacyclic/setdata`
  with `{"index": i, "subindex": s, "value": "<HEX>"}`.

**`AutoDriver`** — paths come from the profile. `DeviceProfile` gains
`isdu_read_path` and `isdu_write_path` (templates using `{i}`), populated by
`detect_iolink_master` from the discovered tree. When either is `None`, the
corresponding capability is false.

**`IfmIoDriver`, OPC UA driver** — do not implement the methods. Capability false.

`IfmDriver.write_port_name` and the tag read inside `read_ports` are **rewritten in
terms of `write_isdu`/`read_isdu`**. Index 24 stops being hardcoded in two places.

### 3.2 `iolink/isdu.py` — pure, no I/O

Holds the IO-Link standard index map and the decoders. No network, no driver
reference, fully unit-testable.

| Index | Name | Type |
|---|---|---|
| 0x02 (2) | SystemCommand | write-only — **forbidden**, see §6 |
| 0x10 (16) | VendorName | string |
| 0x11 (17) | VendorText | string |
| 0x12 (18) | ProductName | string |
| 0x13 (19) | ProductID | string |
| 0x14 (20) | ProductText | string |
| 0x15 (21) | SerialNumber | string |
| 0x16 (22) | HardwareRevision | string |
| 0x17 (23) | FirmwareRevision | string |
| 0x18 (24) | ApplicationSpecificTag | string, writable |

Decoders required for S1: `decode_string` (UTF-8, trailing NULs and whitespace
stripped), `decode_uint` (big-endian, any byte width). `encode_string` for the
tag write. Nothing else — S3 brings the full type system.

**Important caveat, recorded deliberately:** `VendorID` and `DeviceID` are **not
ISDU indices**. They live in Direct Parameter Page 1 (bytes 0x07–0x08 and
0x09–0x0B) and are not readable through the acyclic ISDU channel on every master.
This is the reason for the two-source strategy below.

### 3.3 `iolink/identity.py` — the service

```python
@dataclass
class SensorIdentity:
    vendor_id: int | None = None
    device_id: int | None = None
    vendor_name: str = ""
    product_name: str = ""
    serial: str = ""
    hw_rev: str = ""
    fw_rev: str = ""
```

**The application-specific tag is deliberately absent.** Index 24 is already
surfaced as `Port.name` (`iolink/vendors/ifm.py:59`) and written by
`write_port_name`. Adding an `app_tag` field would create two fields holding one
value that could disagree. Index 24 stays the port name; identity covers the
read-only block only.

**Two sources, tried in order:**

1. **Master tree leaves** — `iolinkdevice/vendorid`, `/deviceid`, `/productname`,
   `/serialnumber`. ifm masters expose these; they are cheaper and avoid the
   Direct-Parameter-Page problem entirely.
2. **ISDU fallback** — indices 0x10/0x12/0x15/0x16/0x17/0x18 for masters that do not
   expose leaves. `vendor_id`/`device_id` stay `None` when only this path is
   available; that is an honest gap, not a failure.

Which source the AL1590 actually offers is a hardware question and is resolved by a
verification task in the plan before the service is finalised.

**Cost control:** identity is read only for ports whose `mode == "IO-Link"`. DI, DO
and Disabled ports are skipped without a single request. On a mixed 8-port master
this is usually a small fraction of the worst case.

### 3.4 Capabilities

`capabilities()` gains `can_read_isdu` and `can_write_isdu`. The frontend hides
expert mode and the identity panel when they are false, and the API refuses the
call with `501 isdu_unsupported` regardless of what the frontend does.

---

## 4. Read strategy and caching

**Cache, with explicit refresh.**

- Identity is read once, persisted against the port, and served instantly from
  SQLite on every later page load.
- A per-master **"Rafraîchir l'identité"** action re-reads all IO-Link ports.
- `identity_read_at` records when the live read happened.

The stored copy is not only a cache: it is the **baseline** that makes swap
detection possible. Reading lazily on expand was rejected for exactly this reason —
it leaves nothing to compare against, and leaves the SIGMA gateway with no identity
to publish without a user click.

---

## 5. Sensor swap detection

`serial` is the swap key. It is the only identity field guaranteed unique to a
physical device.

| Stored | Live | Result |
|---|---|---|
| `""` | `"000224…"` | first read — baseline set silently |
| `"000224…"` | `"000224…"` | unchanged |
| `"000224…"` | `"000891…"` | **swap flagged** |
| `"000224…"` | `""` | **sensor removed** — flagged, distinct from swap |
| `"000224…"` | read failed | no change, no flag — a failed read is not evidence |

A flagged port shows both identities and a confirm action. Confirming updates the
baseline and sets `identity_confirmed_at`.

**Rule: confirming a swap changes nothing else.** Port name, unit, mode, and the
SIGMA `signalId` all stay exactly as they were. A replacement sensor measures the
same thing at the same place; the measuring point did not move. Any future feature
that wants to react to a swap must do so explicitly, never implicitly.

No swap history is stored in S1. It belongs with S4, where backup/restore gives it
something to be useful for.

---

## 6. Expert ISDU mode (S2)

### Safety model

- **Index 2 (SystemCommand) is refused by the API**, returning `422
  isdu_index_forbidden`. Enforcement is server-side because a UI-only guard is not
  a guard. It stays blocked until a concrete use case justifies unblocking it —
  writing to it can factory-reset a running sensor.
- **Writes must echo their own payload.** The request carries the intended bytes as
  a hex string plus a `confirm` field repeating them; a mismatch is rejected with
  `422 isdu_confirm_mismatch`. This is what makes the frontend confirmation dialog
  meaningful rather than decorative.
- **Every write is followed by a read-back**, whose result is returned to the
  caller. A write is never reported as successful on the strength of an HTTP 200
  alone. Indices that are genuinely write-only read back as `null` with
  `readback: "unsupported"` — reported, not hidden.
- **Errors surface verbatim** as `isdu_<code>`, matching the honesty rule already
  applied to `iot_*` status codes. No guessing at causes in the UI.

### Reads

Reads are unrestricted across all indices, including index 2 (which typically
returns an ISDU error — that is fine and is reported as such).

---

## 7. API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/masters/{mac}/identity` | cached identity for all ports |
| `POST` | `/api/masters/{mac}/identity/refresh` | live re-read of all IO-Link ports |
| `POST` | `/api/masters/{mac}/ports/{port}/identity/confirm` | accept a flagged swap |
| `POST` | `/api/masters/{mac}/ports/{port}/isdu` | expert read `{index, subindex}` |
| `PUT` | `/api/masters/{mac}/ports/{port}/isdu` | expert write `{index, subindex, value, confirm}` |

Status codes: `404` unknown master/port, `501 isdu_unsupported`, `422
isdu_index_forbidden` / `isdu_confirm_mismatch`, `502 isdu_<code>` for a device-side
refusal, `502 unreachable_*` for transport failure.

Existing endpoints are unchanged. `GET /api/masters/{mac}/ports` keeps its current
shape and simply carries the new `Port` fields.

---

## 8. Data model

New fields on `Port` (and mirrored on `PortInfo` where read live):

`vendor_id`, `device_id`, `vendor_name`, `product_name`, `serial`, `hw_rev`,
`fw_rev`, `identity_read_at`, `identity_confirmed_at`.

There is no `app_tag` field: index 24 is already `Port.name` (see §3.3).

`vendor_id` and `device_id` are integers; the rest are text. `_PORT_INT_COLS` in
`iolink/inventory.py` must be extended with the two integer fields, otherwise they
are stored as TEXT and comparisons silently misbehave.

`connected_device` (the master's product-name string) is retained and unchanged, so
nothing that reads it today breaks.

---

## 9. Frontend

- **Port table** gains a sensor column: product name plus a truncated serial, with a
  tooltip carrying the full identity.
- **Swap badge** on a flagged port, in the warning colour, with old → new and a
  confirm button.
- **"Rafraîchir l'identité"** action on the master, showing a busy hint — the read
  is slow by nature and must not look like a hang. This reuses the `.busy-hint`
  pattern already in `styles.css`.
- **Expert panel**, collapsed by default, shown only when `can_read_isdu`. Write
  requires typing the value twice (the echo/confirm above). Index 2 is rejected in
  the form with the server's message, not a client-side guess.

Brand colours as per project rules: `#3743F6` accent, `#F0F5F8` background,
`#FFFFFF` cards.

---

## 10. Testing

| Layer | Approach |
|---|---|
| `isdu.py` decoders | Pure unit tests. Round-trip encode/decode, trailing NULs, empty bytes, multi-byte ints. |
| Driver ISDU | Fake transport following the `_network_handler` pattern in `tests/test_ifm_io_driver.py`. Asserts exact adr and payload shape, and hex-vs-bytes conversion. |
| Capability gating | Remote-IO and OPC UA drivers report false; API returns 501. |
| IdentityService | Fake driver. Covers both sources, the source-priority order, and every row of the §5 table — especially "read failed ⇒ no flag". |
| API | Forbidden index, confirm mismatch, read-back reporting, error mapping. |
| Frontend | Vitest for the swap badge and the expert form's confirm rule. |

**Hardware verification, ordered last:**

1. AL1590 back on the network and answering.
2. Determine which identity source it offers (tree leaves vs ISDU only).
3. Read a real sensor's identity block; confirm serial is non-empty and stable.
4. Round-trip the application-specific tag (index 24) through the new generic path.
5. Physically swap or move the sensor; confirm the swap flag appears and confirming clears it.
6. AL4042 negative test: `can_read_isdu` is false and no identity UI appears.

Steps 3–5 are blocked on sourcing a sensor. Everything before them is buildable now.

---

## 11. Non-goals

- IODD download, storage, parsing, or any labelled parameter form (S3).
- Parameter backup/restore or sensor cloning (S4).
- Swap history / audit trail (S4).
- Master-side Data Storage configuration (separate concern, not sensor parameterisation).
- Cyclic process-data decoding — the SIGMA gateway spec covers value delivery.
- Unblocking SystemCommand (index 2).

---

## 12. Decisions on record

| Decision | Rationale |
|---|---|
| S1+S2 only; S3/S4 separate specs | IODD parser/codec is its own subsystem; specifying it before touching a real sensor would be guesswork |
| Cache identity, refresh on demand | Fast page loads, and the stored copy *is* the swap baseline |
| Skip non-IO-Link ports | Avoids paying request cost for ports that can never answer |
| Prefer master tree leaves over ISDU | Cheaper, and VendorID/DeviceID are not ISDU-addressable |
| Swap flagged, never auto-applied | A replaced sensor is a real maintenance event and deserves to be seen |
| A swap never changes the SIGMA signal | The signal is the measuring point; SIGMA signals are immutable anyway |
| Index 2 blocked server-side | It can factory-reset live equipment; a UI guard is not a guard |
| Write echo + read-back | A blind ISDU write reported as success is a lie |
| `bytes` at the driver interface | Hex is an ifm transport detail, not a domain concept |

---

## 13. Open questions

1. **Does the AL1590 expose `iolinkdevice/vendorid` and `/serialnumber` as tree
   leaves?** Resolved by hardware task; the design works either way but the
   fallback path leaves `vendor_id` empty.
2. **Do any masters return ISDU strings padded with NULs or spaces?** The decoder
   strips both defensively; worth confirming against real data.
3. **Which sensor to buy?** Any IO-Link device with a published IODD works for S1.
   A pressure or distance sensor is the most useful for S3 later.
