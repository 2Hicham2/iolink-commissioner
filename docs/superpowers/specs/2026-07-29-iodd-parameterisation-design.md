# IODD Parameterisation (S3) — Design

**Date:** 2026-07-29
**Status:** Approved (design), not yet implemented
**Depends on:** `2026-07-29-iolink-sensor-identity-isdu-design.md` (S1+S2) — implemented, backend and frontend
**Successor:** S4 (parameter backup/restore) is out of scope and will get its own spec.

---

## 1. What this adds

S2 gave an engineer a raw index/subindex box: read index 61, get `0BB8`. Useful to
an expert, meaningless to everyone else.

S3 turns that into a **labelled parameter form**: "SP1 — point de commutation,
30.00 bar, plage 0–100". The knowledge that index 61 means "SP1", is a 16-bit
unsigned value, scales by 0.01, and is measured in bar comes from the sensor
vendor's **IODD** — an XML description of the device.

**Purpose, decided:** commissioning. The engineer opens a port and configures the
sensor correctly. Correct units for the SIGMA gateway are a downstream benefit of
the same codec, not the goal.

### The thing that is most often misunderstood

**An IODD is never loaded into a sensor.** It is a vendor-published XML file stored
in *this app*. The sensor already holds its parameter values and always did; the
IODD only explains what they mean. One IODD per device *model* serves every port
and every master in the plant that has that model.

A port therefore never *owns* an IODD. It **resolves** to one from the
`(vendor_id, device_id)` that S1 already reads. This matters: a stored port→IODD
binding would go stale the moment someone swaps in a different sensor model, and
the app would then show correct-looking labels while writing to the wrong indices.

---

## 2. Constraints and established facts

- **S1 already supplies the key.** `Port.vendor_id` and `Port.device_id` are read
  and cached by `iolink/identity.py`. Resolution needs no new device I/O.
- **S2 already supplies the transport.** `driver.read_isdu` / `write_isdu` and the
  `can_read_isdu` / `can_write_isdu` capabilities exist and are tested.
- **IODDfinder cannot be used programmatically by us.** Verified 2026-07-29: the
  search API (`/api/drivers`) is open, but every download route returns **401
  Unauthorized** without an account. An automatic fetch from our app would require
  storing credentials on every customer's edge box.
- **Some masters carry their own IODD stack.** Verified live on the ifm AL1590
  (IoT-Core 5.3.2, 2026-07-29) — see §2.1. This is what makes the design hybrid.
- **FACTORY-AGNOSTIC.** No hardcoded parameter names, indices, or device
  assumptions. Everything displayed comes from the IODD.
- **A vendor ID/device ID pair may have no IODD.** That is a normal state, not an
  error: the port falls back to the S2 expert panel.

### 2.1 What the ifm AL1590 already provides (verified live, 2026-07-29)

The master runs `ifm.IoddManager 4.1.2.0` and `ifm.IoddParser`, exposing:

| Endpoint | What it does |
|---|---|
| `ioddmanager/get_iodd_inventory` | Lists stored IODDs with `vendor_id`, `device_id`, `device_name`, file path |
| `ioddmanager/get_iodd_info` | Metadata for one IODD (version, release date, vendor, logo) |
| `ioddmanager/decode_parameter` | Raw value → typed value, **requires `variable_id`** |
| `ioddmanager/encode_parameter` | Typed value → raw |
| `ioddmanager/download_iodd` | Fetches from IODDfinder — the master has the access we lack |
| `ioddmanager/autodownload_iodd` | Auto-fetch toggle (observed `false`) |
| `ioddmanager/copy_iodd`, `delete_iodd`, `iodd_files`, `iodd_folder` | Store management |

**34 IODDs were already present**, including the PN7070 family (device 401) and an
IO-Link 1.0 file.

Two consequences:

1. The riskiest unit in this spec — the bit-level codec — **already exists in this
   master's firmware**, and can be used instead of ours where present.
2. `decode_parameter` is addressed by **`variable_id`** (the IODD's `Variable id`),
   not by index. The master's API is IODD-native, so using it still requires
   knowing the IODD's variable structure.

Also found and worth recording, though outside S3's scope:

- `iolinkmaster/port[N]/datastorage/` — per-port Data Storage. **That is S4
  (backup/restore) largely implemented in firmware.** Note this is *not* an IODD:
  Data Storage is an opaque copy of a sensor's parameter values, with no labels,
  units or meaning.
- `getdatamulti` / `setdatamulti` — batched reads and writes, which would remove
  the per-parameter round-trip cost. An optimisation for later, not S3 scope.

### Sample files

**No manual download is needed.** The AL1590 already stores 34 IODDs, including an
IO-Link 1.1 reference (PN7070 family, device 401) and an IO-Link 1.0 file. Fixtures
are pulled from the master and committed to `docs/iodd-samples/`. A non-ifm sample
is still worth adding for structural variety, but is no longer blocking.

**Implementation cannot start before fixtures exist.** The parser and codec assumptions
in §4 and §5 are stated from the IODD specification and are verified against these
files as the first task of implementation, before any dependent code is written. If
a sample contradicts this spec, the spec is wrong and gets corrected — the files
are the authority, not this document.

---

## 3. Architecture — hybrid, local-first

Two sources can describe a sensor: our own IODD store, or a master that carries its
own IODD stack. Both sit behind **one interface**, so `ParamService` never knows
which answered.

```
                        ┌──────────────────────────────┐
 port (S1 identity) ──► │        ParamService          │
   vendor_id/device_id  └──────────────┬───────────────┘
                                       │  IoddProvider (protocol)
                        ┌──────────────┴───────────────┐
                        ▼                              ▼
          LocalProvider (always present)     NativeProvider (opt-in)
           store + parser + codec             master's ioddmanager
                (all ours, pure)               (ifm AL1590 etc.)
                        │                              │
                        └──────────► driver ◄──────────┘
                                read_isdu / write_isdu
```

| Unit | Responsibility |
|---|---|
| `iolink/iodd/store.py` | Accept, validate and store an IODD package. Look up by `(vendor_id, device_id)`. List and delete. |
| `iolink/iodd/parser.py` | **Pure.** XML → `DeviceDescription`. No I/O, no network, no device. |
| `iolink/iodd/codec.py` | **Pure.** Raw bytes ⇄ typed Python values for one datatype. |
| `iolink/iodd/provider.py` | The `IoddProvider` protocol + `LocalProvider` (store+parser+codec). |
| `iolink/iodd/native.py` | `NativeProvider` — delegates to a master's own IODD manager. |
| `iolink/iodd/params.py` | Service. Pick a provider, read current values, validate and write staged changes. |

`parser.py` and `codec.py` never import a driver, the inventory, or FastAPI. That
boundary is what makes them exhaustively testable against the sample files.

### 3.1 The provider protocol

```python
class IoddProvider(Protocol):
    def describe(self, vendor_id: int, device_id: int) -> DeviceDescription | None:
        """Menus, parameters, datatypes. None when this provider has no IODD."""

    def decode(self, param: Param, raw: bytes) -> object: ...
    def encode(self, param: Param, value: object) -> bytes: ...
```

`DeviceDescription` and `Param` (§4.4) are **ours**, not ifm's. A native provider
translates into them. This is the whole point of the boundary: the UI, the service
and the API are written once against our vocabulary, and no ifm concept —
`variable_id`, IoT-Core paths, ifm's JSON shapes — reaches beyond `native.py`.

### 3.2 Build order, and why

**`LocalProvider` is built first and `NativeProvider` second.** This is deliberate
and is the main structural decision in this spec.

The local provider is the one that *must* exist: it is the only path that works on
a master we have never seen, which is the project's FACTORY-AGNOSTIC constraint.
Building the ifm path first would be faster in the short term, but the interface
would then be shaped by ifm's API — `decode_parameter` is addressed by
`variable_id`, a concept our own codec has no use for — and the mismatch would only
surface when a customer arrives with a Balluff or Turck master.

`NativeProvider` is therefore an **optimisation over a proven interface**, not a
foundation.

### 3.3 Selection

Per master, a stored preference: `local` (default) or `native`. `NativeProvider` is
offered only when the driver reports the capability (detected from the tree:
`ioddmanager/decode_parameter` present). Selection is explicit rather than
automatic, because the two providers can disagree, and a silent switch would make
that disagreement invisible.

When the chosen provider returns `None` from `describe`, the app falls back to the
other one before giving up. If neither has an IODD, the port shows the S2 expert
panel.

---

## 4. The parser

### 4.1 Package layout — corrected against real files, 2026-07-29

A package is a ZIP containing the device XML **plus one translation file per
language**, and optional images. Observed in the ifm PN7070 package: nine XML
members — `...-IODD1.1.xml` and `-de`, `-es`, `-fr`, `-it`, `-kr`, `-pt`, `-ru`,
`-zh` variants.

Three consequences, all verified:

1. **Select the device file by ROOT ELEMENT, never by filename.** Every member
   carries `IODD1.1` in its name. The device file's root is `<IODevice>`;
   a translation's root is `<ExternalTextDocument>`.
2. **Store the whole package.** Keeping only the device XML would discard every
   language, and the French labels this app needs live in `...-fr.xml`.
3. **Every observed file begins with a UTF-8 BOM.** `ET.fromstring` on bytes
   handles it; decoding to `str` first would not.

Namespaces differ by version — IODD 1.0 declares
`http://www.io-link.com/IODD/2009/11`, IODD 1.1 declares `.../2010/10` — which is
why the parser strips namespaces rather than matching them.

### 4.2 Structure walked

```
IODevice
├─ DocumentInfo                       version, release date
└─ ProfileBody
   ├─ DeviceIdentity  vendorId deviceId vendorName    ← the store key
   └─ DeviceFunction
      ├─ DatatypeCollection   reusable Datatype definitions, referenced by id
      ├─ VariableCollection   Variable  id index accessRights + Datatype/DatatypeRef
      └─ UserInterface
         └─ MenuCollection    Menu → MenuRef / VariableRef / RecordItemRef
            ├─ ObserverRoleMenuSet
            ├─ MaintenanceRoleMenuSet
            └─ SpecialistRoleMenuSet
ExternalTextCollection
   └─ PrimaryLanguage / Language xml:lang → Text id value
```

### 4.3 Rules the parser must follow

- **Every label is indirect.** Names, descriptions and enum labels are `textId`
  references. The device file carries `ExternalTextCollection` with a
  `PrimaryLanguage`; **other languages live in the sibling translation files**, each
  an `ExternalTextDocument` with a `Language xml:lang="fr"` element and `Text
  id`/`value` entries. Resolution therefore reads the device file's primary
  language and overlays the `-fr` member when present. Preference: **French →
  English → primary → the raw textId**. Falling back to the textId rather than to
  an empty string keeps an untranslated field identifiable instead of blank.
  Confirmed present in the ifm package: `TI_ProductDescr0` = "Capteur de pression
  électronique, 0...400 bar, G 1/4 A".
- **`DatatypeRef` must be resolved** against `DatatypeCollection`. A variable's
  type is frequently a reference, not an inline definition.
- **`accessRights`** (`ro` / `wo` / `rw`) is carried through to the UI. A read-only
  parameter is displayed, never editable.
- **Role menu sets.** The app defaults to **Maintenance** — the commissioning
  view — with a switch to **Specialist** for the complete set. Observer is not
  offered: it is a read-only operator view and this is a commissioning tool.
- **CORRECTED 2026-07-29: IODD 1.0 also has role menu sets.** This spec previously
  claimed 1.0 files expose a single menu tree. The real
  `ifm-...-IODD1.0.1.xml` fixture contains `ObserverRoleMenuSet`,
  `MaintenanceRoleMenuSet` and `SpecialistRoleMenuSet`, exactly as 1.1 does. The
  role handling is therefore version-independent, and no `menus["default"]`
  fallback is needed for these files. Keep the fallback only for a file that
  genuinely lacks role sets, and hide the UI switch whenever fewer than two roles
  are present.
- **`Datatype` kind comes from the `xsi:type` attribute**, not the tag name —
  `<Datatype xsi:type="UIntegerT" bitLength="16"/>`. Record items use
  `<SimpleDatatype xsi:type="..."/>`. The attribute is namespaced
  (`{http://www.w3.org/2001/XMLSchema-instance}type`).
- **Enums are `SingleValue value=` elements each containing their own `Name
  textId=`**, which must not be confused with the variable's own `Name`. Ranges
  are `ValueRange lowerValue/upperValue`.
- **Scaling is pervasive**, not exceptional: `unitCode`, `gradient`, `offset` and
  `displayFormat` appear 86 times in the ifm file and 26+ in the SICK one.
- **CORRECTED 2026-07-29: scaling belongs to the MENU REFERENCE, not the
  variable.** `gradient`, `offset`, `unitCode` and `displayFormat` sit on
  `<VariableRef>`, not on `<Datatype>`. The ifm PN7070 references `V_SP1` from
  three different menus with three different `unitCode`s — bar, psi and MPa —
  selected by a `<Condition>` on the unit-selection variable. **The device always
  stores raw; only the presentation changes.** Reading scaling from the datatype,
  as this spec originally implied, would have produced unscaled values for every
  parameter. The parser therefore synthesises a `Datatype` per menu reference,
  which leaves the already-tested codec untouched.
- **`<Condition variableId=... value=...>` gates menu visibility.** Not
  interpreted in S3 — every conditional menu is shown. Interpreting conditions is
  a candidate increment once the parameter form works.
- **A menu can reference a single record item**, not just a whole variable
  (`RecordItemRef`). The parser flattens each referenced item into its own
  displayable parameter carrying its parent's index.

### 4.4 Output

```python
@dataclass(frozen=True)
class Param:
    index: int
    subindex: int              # 0 for a whole variable
    name: str
    description: str
    access: str                # "ro" | "wo" | "rw"
    datatype: Datatype         # see §5
    unit: str                  # resolved symbol, e.g. "bar"; "" when none
    read_only_reason: str      # "" unless access forbids writing

@dataclass(frozen=True)
class DeviceDescription:
    vendor_id: int
    device_id: int
    vendor_name: str
    product_name: str
    iodd_version: str
    menus: dict[str, list[Menu]]   # role -> menu tree
```

Parsing never raises on unknown elements. Anything unrecognised is skipped and
recorded in a `warnings` list returned with the description — an IODD with one odd
element must still yield a usable form.

---

## 5. The codec

This is the highest-risk unit in S3. Everything here is byte- and bit-exact.

### 5.1 Datatypes supported

`BooleanT`, `UIntegerT`, `IntegerT`, `Float32T`, `StringT`, `OctetStringT`,
`ArrayT`, `RecordT`. Each carries `bitLength`; record items also carry
`bitOffset`.

Integers are **big-endian**, matching IO-Link. `bitOffset` is counted from the
**least significant bit of the whole index payload**, per the IODD specification —
this is verified against the sample files before any dependent code is written,
because getting it inverted is the single most likely silent bug in S3.

### 5.2 Scaling

IODD carries `gradient` and `offset` on the value definition:

```
physical = raw × gradient + offset
raw      = round((physical − offset) / gradient)
```

`displayFormat` (e.g. `Dec.2`) sets the decimal places shown. This is what turns
`300` into `3.00 bar`. Reversing it would silently mis-set a pressure switch, so
round-trip tests cover it per datatype.

### 5.3 Constraints

`ValueRange` (`lowerValue`/`upperValue`) and `SingleValue` (enumerations, each with
its own `textId` label) are carried into `Param` and enforced **client-side before
any write** and again server-side. A `SingleValue` set renders as a dropdown; a
`ValueRange` renders as a number input with min/max.

### 5.4 Writing into a record — the safe path

Several parameters share one index. IO-Link permits subindex-addressed writes, but
**not every device implements them**. The universal path is therefore:

```
read whole index → patch the target bits → write whole index back
```

Slower, always correct. A subindex write is used only where the IODD declares the
device supports it. When in doubt, read-modify-write.

A read-modify-write must **re-read immediately before patching**, never reuse the
value loaded when the form opened — otherwise a concurrent change elsewhere in the
same index is silently overwritten.

---

## 6. The store

- **Upload** (`POST /api/iodd`, multipart ZIP). The store extracts, locates the
  device XML, parses it, and rejects the upload if parsing fails — an
  unparseable IODD never enters the store.
- **Key:** `(vendor_id, device_id)` read from `DeviceIdentity` in the file itself,
  never from the filename or from user input.
- **Re-upload** of an existing key replaces it, and the response says so
  explicitly rather than silently overwriting.
- **Storage:** the **whole ZIP** on disk under a data directory, with a SQLite row
  carrying the key, product name, IODD version, upload time and file path. The
  package is kept intact rather than just the device XML, because translations are
  sibling members (§4.1). Parsed results are cached in memory per key, invalidated
  on replace.
- **Delete** removes both row and file. Ports resolving to it simply fall back to
  the expert panel.
- **Secrets rule unchanged:** the IODD directory holds vendor reference material,
  not secrets. The `docs/iodd-samples/` fixtures are committed deliberately.

---

## 7. Resolution and the parameter service

```
port → (vendor_id, device_id) from S1 → store lookup
   ├── hit  → parsed DeviceDescription → menus → read each Param via ISDU
   └── miss → "Aucun IODD pour ce capteur" + upload prompt + S2 expert panel
```

Reads are **on demand**, when the user opens the parameter view — not cached like
identity. A parameter value is live state that a machine can change; showing a
stale switch point would be worse than showing none. Identity is cached because it
only changes when hardware is physically swapped.

### Writes

Staged. Edits are local until **Enregistrer**, then each changed parameter is
written and read back, returning a per-parameter verdict:

| Verdict | Meaning |
|---|---|
| `written` | Written and the read-back matches |
| `differs` | Written, but the device holds a different value (coercion, rounding) |
| `refused` | The device rejected the write; the ISDU error code is reported verbatim |
| `unreadable` | Written, read-back unsupported (write-only parameter) |

**There is no transaction and none is claimed.** IO-Link offers no rollback; if
parameter 3 of 5 fails, the first two are already written, and "undoing" them
would be more writes that can also fail. Honest per-parameter results beat fake
atomicity.

Validation runs against the IODD's ranges and enums **before** the first write, so
a form with one invalid field touches no hardware at all.

---

## 8. API surface

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/iodd` | Upload a ZIP (multipart) |
| `GET` | `/api/iodd` | List stored IODDs |
| `DELETE` | `/api/iodd/{vendor_id}/{device_id}` | Remove one |
| `GET` | `/api/masters/{mac}/ports/{port}/params?role=maintenance` | Resolved menus + current values |
| `PUT` | `/api/masters/{mac}/ports/{port}/params` | Write staged changes; returns per-parameter verdicts |

Status codes: `404` unknown master/port, `409 no_iodd` when nothing resolves,
`422 iodd_invalid` on a rejected upload, `422 param_out_of_range` on failed
validation, `501 isdu_unsupported`, `502 isdu_<code>` for a device refusal.

The S2 expert endpoints stay exactly as they are. S3 sits beside them, and the
expert panel remains available on every port — including ports that do resolve an
IODD, because an engineer sometimes needs an index the vendor did not expose.

---

## 9. Frontend

- **Parameter view** on an IO-Link port: menu tree from the IODD, one section per
  menu, fields rendered by datatype — dropdown for `SingleValue` sets, number
  input with min/max for `ValueRange`, text for `StringT`, checkbox for `BooleanT`.
- **Role switch** Maintenance ⇄ Specialist, hidden for IODD 1.0 files.
- **Dirty-state** marking on changed fields, a single **Enregistrer**, and a
  per-parameter result list afterwards.
- **No IODD** → a clear message plus an upload control, with the S2 expert panel
  still present.
- **IODD management** screen: list, upload, delete.
- Errors shown verbatim from the server `detail`. No client-side reinterpretation —
  the "config réseau verrouillée" bug came from exactly that.
- French copy, brand colours `#3743F6` / `#F0F5F8` / `#FFFFFF`.

---

## 10. Testing

| Layer | Approach |
|---|---|
| Parser | Against the three sample IODDs once committed (§2). Asserts identity, menu structure, label resolution incl. fallback, `DatatypeRef` resolution, and IODD 1.0 vs 1.1 differences. |
| Codec | Pure unit tests per datatype: round-trip, explicit `bitOffset`/`bitLength` cases, gradient/offset scaling both directions, sign handling for `IntegerT`, and truncation behaviour for `StringT`. |
| Store | Upload accept/reject, key extracted from file content not filename, replace-not-duplicate, delete. |
| ParamService | Fake driver. Provider selection and fallback, resolution hit and miss, read-modify-write patching the right bits, staged-write verdicts, validation blocking a write. |
| NativeProvider | Fake IoT-Core transport. Asserts it emits our `DeviceDescription`/`Param` types and that no ifm concept leaks past it. Cross-check: for a device both providers can describe, their decoded values must agree — a disagreement is a bug in one of them and the test says which. |
| API | Upload rejection, `no_iodd`, out-of-range, error mapping. |
| Frontend | Vitest: field rendering per datatype, dirty tracking, disabled save on invalid input. |

**Hardware verification, last:** with the AL1590 and a real sensor, read the
parameter set, change one non-destructive parameter, verify the read-back, and
confirm the physical behaviour changed as expected.

---

## 11. Non-goals

- IODDfinder download *from our app* (gated behind auth). Note the master's own
  `download_iodd` is not blocked; exposing it is a candidate for a later increment.
- Batched `getdatamulti` / `setdatamulti` reads (optimisation, not S3).
- Bundling vendor IODDs in the product image (licensing question, not a technical one).
- Parameter backup/restore and sensor cloning (S4).
- Process-data (cyclic) decoding — the SIGMA gateway owns value delivery.
- IODD images, icons, and device documentation rendering.
- Editing or authoring IODDs.

---

## 12. Decisions on record

| Decision | Rationale |
|---|---|
| IODD lives in the app, never in the sensor | It is a datasheet, not firmware |
| Ports resolve, never bind | A stored binding goes stale on a sensor swap and would write to wrong indices |
| Follow the vendor's MenuCollection | The device's maker decided what matters; keeps us vendor-agnostic |
| Upload only | IODDfinder downloads are 401-gated and plant networks are offline |
| Default to the Maintenance role | The commissioning view; Specialist available for everything |
| Read-modify-write for records | Subindex writes are not universally supported; correctness beats speed |
| Re-read immediately before patching | Otherwise a concurrent change in the same index is silently lost |
| Staged writes, per-parameter verdicts | IO-Link has no transaction; claiming atomicity would be a lie |
| Values read on demand, not cached | A parameter is live state; a stale switch point is worse than none |
| Pure parser and codec | The risky logic must be testable without hardware |
| Hybrid behind one `IoddProvider` interface | Two sources exist; the service, UI and API should not care which answered |
| `LocalProvider` first, `NativeProvider` second | The portable path is the one that must exist; building ifm-first would shape the interface around ifm and break on the first other brand |
| `DeviceDescription`/`Param` are ours, not ifm's | No `variable_id` or IoT-Core concept may escape `native.py` |
| Provider selection is explicit per master | The two can disagree; a silent switch would hide that |
| Master Data Storage is not an IODD | DS is opaque parameter bytes (S4); an IODD is a description. Conflating them is the most common mistake here |

---

## 13. Open questions

1. ~~**Is `bitOffset` counted from the LSB of the whole index payload?**~~
   **RESOLVED 2026-07-29 — yes.** The SICK UM30 record lays out subindex 1 at
   `bitOffset="0"` with `bitLength="4"`, then subindex 2 at `bitOffset="4"`,
   ascending from the least significant bit. The codec's assumption is correct as
   written.
2. **Do the sample IODDs use `DatatypeRef` heavily enough to need a resolution
   cache?** Decided during the same task; a plain dict lookup is the default.
3. ~~**Which language do the ifm IODDs actually ship?**~~ **RESOLVED 2026-07-29 —
   French is present**, as a separate `-fr.xml` member, with real translated
   labels. The UI can be genuinely French.
4. **Does the AL1590 support subindex-addressed ISDU writes?** If yes, records get
   a faster path. The read-modify-write default works either way.
7. **How is `unitCode` turned into a symbol?** `Param.unit` currently holds the
   raw IO-Link unit code (`1137`, `1141`, `1013`), so the UI would display "1137"
   instead of "bar". The mapping is a standard table shipped in
   `IODD-StandardDefinitions*.xml`, which is **not** present in any of the three
   sample packages. **This must not be guessed** — mislabelling a pressure as a
   temperature is exactly the silent failure this design keeps trying to avoid.
   Resolve by obtaining the standard-definitions file, or by reading the unit
   symbol from the master's own IODD store, before the parameter form ships.
5. **What is `decode_parameter`'s full contract?** Confirmed it requires
   `variable_id`; the remaining fields are unknown because no sensor was connected
   when it was probed. Resolved during `NativeProvider`, which is built after
   `LocalProvider` and after a sensor is on the bench.
6. **Can IODD XML be read off the master over IoT-Core?** `get_iodd_inventory`
   returns file paths on the master's filesystem, and `iodd_files` lists the ZIPs,
   but no read-file endpoint was identified. If none exists, fixtures come from
   IODDfinder's web UI instead. Resolved in the plan's first task.
