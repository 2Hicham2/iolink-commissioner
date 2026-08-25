# S3b — IODD process data decoding

**Date:** 2026-07-29
**Status:** approved, in build
**Supersedes nothing.** Extends S3 (IODD parameterisation).

## Problem

The app can read and write a sensor's *settings* (S3). It cannot show the
sensor's *reading*. A pressure sensor on port X02 streams `0x012C` and the app
has nothing to say about it.

This is the half of the IODD that the user actually asked for: "we add the IODD
file for that sensor and then the app translates the values coming from that
sensor."

## Goal

`X02 — Pression: 3.00 bar` where today there is a raw word or nothing.

Non-goal: writing process data out (`ProcessDataOut`). Deferred; no fixture
device uses it and no user need is established.

## What the fixtures actually say

Verified against `docs/iodd-samples/ifm-00018F_V104326821-20140909-IODD1.1.zip`
(the real PN7070), not against the specification.

### Process data is a record, not a number

```xml
<ProcessDataIn id="V_PdInT" bitLength="16">
  <Datatype xsi:type="RecordT" bitLength="16" subindexAccessSupported="false">
    <RecordItem bitOffset="2" subindex="1">
      <SimpleDatatype xsi:type="IntegerT" bitLength="14">
        <ValueRange lowerValue="421" upperValue="1200"/>   <!-- overload -->
        <ValueRange lowerValue="0" upperValue="420"/>      <!-- measuring -->
    <RecordItem bitOffset="1" subindex="2">
      <SimpleDatatype xsi:type="BooleanT"/>               <!-- switch OUT2 -->
    <RecordItem bitOffset="0" subindex="3">
      <SimpleDatatype xsi:type="BooleanT"/>               <!-- switch OUT1 -->
```

Two bytes carrying **three** values: a 14-bit signed measurement and the two
switching outputs. Anyone decoding "the process value" as a plain int16 gets a
number four times too large.

### Scaling lives on the menu reference — again

There is **no** `ProcessDataRefCollection` in this file. The menus reference
process data through ordinary `RecordItemRef` elements:

```xml
<RecordItemRef variableId="V_ProcessDataInput" subindex="1"
               gradient="1"      displayFormat="Dec.0" unitCode="1137"/>  <!-- bar -->
<RecordItemRef variableId="V_ProcessDataInput" subindex="1"
               gradient="0.1"    displayFormat="Dec.2" unitCode="1132"/>  <!-- MPa -->
<RecordItemRef variableId="V_ProcessDataInput" subindex="1"
               gradient="14.504" displayFormat="Dec.1" unitCode="1141"/>  <!-- psi -->
```

Same `gradient`/`offset`/`unitCode`/`displayFormat` attributes as parameters,
and gated by the same `<Condition>` on the unit-selection variable. **The
existing `_scaled()`, `_condition()` and `codec._scale()` handle all of this
unchanged.** The gradients cross-check the unit codes: 14.504 is exactly
bar→psi and 0.1 is exactly bar→MPa, which confirms 1137/1141/1132 independently
of any unit table.

### `V_ProcessDataInput` is a standard variable

```xml
<StdVariableRef id="V_ProcessDataInput" />
```

It is declared, never defined — its definition lives in
`IODD-StandardDefinitions1.1.xml`, which ships in no device package.
`_collect_variables()` only walks `<Variable>` elements with an `index`
attribute, so `V_ProcessDataInput` resolves to nothing and every
`RecordItemRef` to it returns `None`.

**That is the entire bug.** Process data is silently dropped from the menu tree.

## Design

### 1. Synthesise the pseudo-variable

The parser builds `V_ProcessDataInput` itself from `<ProcessDataIn>`: its
`items` are the `RecordItem`s, its access is `ro`, and it carries no ISDU
index. We do not need the StandardDefinitions file for this — the device file
already describes its own process data completely.

If `<ProcessDataIn>` has a non-record `Datatype`, it becomes a single item at
subindex 0.

### 2. `Param.source`

```python
source: str = "isdu"        # "isdu" | "pdin"
```

`key` becomes `pd:<subindex>` when `source == "pdin"`. A process-data item has
no ISDU index, so `index:subindex` would collide with a real index 0.

`writable` returns `False` for `pdin` regardless of declared access. Process
data is not writable through this path, and a form that offers to write it
would be lying.

### 3. Driver capability

```python
read_process_data(ip, port) -> bytes
```

- `DeviceProfile.pdin_path` — `"iolinkmaster/port[{i}]/iolinkdevice/pdin"`
- capability flag `can_read_pdin`
- ifm: `POST /iolinkmaster/port[N]/iolinkdevice/pdin/getdata` → `{"data":{"value":"<HEX>"}}`
- `iot_503` means the port is empty, exactly as in S1 — not a failure.

Detection follows the existing pattern: the leaf is present in the tree or it
is not. `detect_remote_io` sets it false.

### 4. Service

`ParamService.read()` fetches the pdin payload **once**, alongside the ISDU
payloads, and decodes `source == "pdin"` params from it. One extra request per
form load.

New `ParamService.read_process_data(mac, port, role)` returns **only** the
process-data rows, for polling. It reuses the resolved description and the
already-known condition values so a poll costs one request, not twenty.

Condition evaluation for a poll needs the unit-selection parameter, which is an
ISDU read. It is cached on the service per `(mac, port)` and invalidated by any
successful `write()` — the unit setting only changes when someone changes it,
and re-reading it every second to decide a menu variant would triple the bus
traffic for no benefit.

`write()` refuses `pd:` keys with `param_read_only`.

### 5. API

```
GET /api/masters/{mac}/ports/{port}/process-data?role=maintenance
    -> {"values": [ {key, name, value, unit_symbol, kind, error}, ... ],
        "read_at": "<iso>"}
```

Statuses reuse S3's map. `no_device` (from `iot_503`) is distinct from
`no_iodd`: the first means nothing is plugged in, the second means we cannot
interpret what is.

### 6. UI

A **live value strip** at the top of the port panel — above the parameter form,
because the reading is what an operator looks at and the settings are what they
occasionally change.

- Polls every 1000 ms while the port panel is open; stops when it is closed or
  the tab is hidden. No polling when there is no IODD.
- Booleans render as labelled state pills using the IODD's own
  `SingleValue` names, not "true"/"false".
- `displayFormat="Dec.2"` fixes the decimals. Without it the gradient shows
  `3.0000000000000004`.
- Three consecutive failures stop the poll and show the reason. A silent
  retry loop against a dead master is how you find out a week later.

## Unit table

Still missing. `unit_symbol` resolves to `""` and the strip shows `3.00` with
no unit until `IODD-StandardDefinitions1.1.xml` is dropped into the IODD data
directory. The never-guess rule from `units.py` stands.

The three codes this device uses are cross-checked by its own gradients
(1137 bar, 1132 MPa, 1141 psi), so a verified minimal table covering them is
defensible; anything beyond that waits for the official file.

## Out of scope

- `ProcessDataOut` writing
- Trending / history — this is a commissioning tool, SIGMA does history
- Event decoding (`EventCollection`)

## Risk

The only hardware-dependent piece is the `pdin` leaf path. It is verified
present on the AL1590 tree; on other brands the detector will simply report
`can_read_pdin: false` and the strip will not render. That degrades cleanly.
