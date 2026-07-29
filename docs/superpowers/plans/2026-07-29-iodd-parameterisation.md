# IODD Parameterisation (S3) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn raw ISDU indices into labelled sensor parameters with units, ranges and validation, driven by the vendor's IODD.

**Architecture:** A pure datatype model and codec convert bytes ⇄ typed values. A pure parser turns IODD XML into that model. A store keeps uploaded IODDs keyed by `(vendor_id, device_id)`. Both the local stack and a master's own IODD manager sit behind one `IoddProvider` interface, so the service, API and UI never know which answered.

**Tech Stack:** Python 3 stdlib (`xml.etree.ElementTree`, `zipfile`, `sqlite3`), FastAPI, pytest; React + Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-07-29-iodd-parameterisation-design.md`

## Global Constraints

- **FACTORY-AGNOSTIC.** No hardcoded parameter names, indices, or device assumptions. Everything displayed comes from the IODD.
- Brand colours: accent `#3743F6`, background `#F0F5F8`, cards `#FFFFFF`. UI copy in **French**.
- `parser.py` and `codec.py` must import **no** driver, inventory, or FastAPI. If a task tempts you to add such an import, the design is being violated — stop and report.
- `DeviceDescription` and `Param` are **ours**. No ifm concept (`variable_id`, IoT-Core paths, ifm JSON shapes) may appear outside `iolink/iodd/native.py`.
- Integers are **big-endian**. Scaling is `physical = raw × gradient + offset`.
- Record writes use **read-modify-write**, re-reading immediately before patching.
- Server errors are surfaced verbatim; the frontend never reinterprets them.
- Backend baseline is **219 passed / 2 skipped**; frontend **36 passed**. Anything lower is a regression to investigate, not to accept.
- Tests: `.venv/Scripts/python.exe -m pytest` from the repo root; `npm test` in `frontend/`.
- Commit after each task. **Do not push.**

## Dependency note

**Task 1 is a human step and blocks only Task 3.** Tasks 2, 4 and 5a need no IODD file
and can proceed immediately. Do them while the fixtures are being obtained.

---

### Task 1: Obtain IODD fixtures (human step)

**Files:**
- Create: `docs/iodd-samples/` containing at least three IODD ZIPs

**Blocks:** Task 3 only.

The AL1590 stores 34 IODDs at `/etc/ifm/iotcore/iodd`, but **IoT-Core exposes no
file-read endpoint** — verified 2026-07-29, only `copy_iodd` / `delete_iodd` /
`download_iodd`, all of which write rather than read. Fixtures must therefore come
from IODDfinder's web UI (free account) or a vendor site.

- [ ] **Step 1: Download three IODD packages**

Required variety, because each exercises a different parser path:

| # | What | Why |
|---|---|---|
| 1 | **ifm PN7070** (vendorId 310, deviceId 399 or 401) | IO-Link **1.1** reference, real switch-point parameters |
| 2 | Any **IO-Link 1.0** device | 1.0 has **no role menu sets** — a different code path |
| 3 | Any **non-ifm** vendor (SICK, Balluff, Baumer) | Vendors structure menus differently; ifm-only fixtures would bake ifm habits into the parser |

- [ ] **Step 2: Place and commit them**

```bash
git add docs/iodd-samples/ && git commit -m "test: add real IODD fixtures for the parser"
```

- [ ] **Step 3: Record what was obtained**

Append to `JOURNAL.md`: which files, their vendor/device IDs, and their IODD
versions. Task 3's tests reference these values, so they must be written down.

---

### Task 2: Datatype model and codec

**Files:**
- Create: `iolink/iodd/__init__.py`, `iolink/iodd/types.py`, `iolink/iodd/codec.py`
- Test: `tests/test_iodd_codec.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `Datatype`, `Param`, `Menu`, `DeviceDescription` dataclasses; `decode(param, raw) -> object`, `encode(param, value) -> bytes`, `patch(param, whole, value) -> bytes`, `ValidationError`.

**Needs no IODD file.** The codec works on datatype descriptors, so it is written
and fully tested before the parser exists.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_iodd_codec.py
import pytest

from iolink.iodd import codec
from iolink.iodd.types import Datatype, Param


def _p(**kw):
    dt = Datatype(kind=kw.pop("kind", "UIntegerT"),
                  bit_length=kw.pop("bit_length", 16),
                  bit_offset=kw.pop("bit_offset", 0),
                  gradient=kw.pop("gradient", None),
                  offset=kw.pop("offset", None))
    return Param(index=kw.pop("index", 61), subindex=kw.pop("subindex", 0),
                 name=kw.pop("name", "SP1"), description="", access="rw",
                 datatype=dt, unit=kw.pop("unit", "bar"), **kw)


def test_uinteger_is_big_endian():
    assert codec.decode(_p(), b"\x0b\xb8") == 3000


def test_integer_is_signed():
    assert codec.decode(_p(kind="IntegerT"), b"\xff\xff") == -1


def test_boolean():
    assert codec.decode(_p(kind="BooleanT", bit_length=1), b"\x01") is True
    assert codec.decode(_p(kind="BooleanT", bit_length=1), b"\x00") is False


def test_string_strips_padding():
    assert codec.decode(_p(kind="StringT", bit_length=64), b"Cuve 3\x00\x00") == "Cuve 3"


def test_gradient_and_offset_scale_the_raw_value():
    # 3000 raw, gradient 0.01 -> 30.00 bar
    assert codec.decode(_p(gradient=0.01), b"\x0b\xb8") == pytest.approx(30.0)


def test_encode_reverses_the_scaling():
    assert codec.encode(_p(gradient=0.01), 30.0) == b"\x0b\xb8"


def test_scaling_round_trips():
    p = _p(gradient=0.01, offset=-5.0)
    assert codec.decode(p, codec.encode(p, 12.34)) == pytest.approx(12.34)


def test_bit_offset_selects_the_right_field():
    """A RecordT packs several values into one index. bit_offset counts from
    the LEAST significant bit of the whole payload."""
    whole = b"\x12\x34"                      # 0x1234
    lo = _p(bit_length=8, bit_offset=0)
    hi = _p(bit_length=8, bit_offset=8)
    assert codec.decode(lo, whole) == 0x34
    assert codec.decode(hi, whole) == 0x12


def test_patch_replaces_only_the_target_bits():
    whole = b"\x12\x34"
    hi = _p(bit_length=8, bit_offset=8)
    assert codec.patch(hi, whole, 0xAB) == b"\xab\x34"


def test_patch_leaves_neighbours_untouched_for_unaligned_fields():
    whole = b"\xff\xff"
    mid = _p(bit_length=4, bit_offset=4)
    assert codec.patch(mid, whole, 0) == b"\xff\x0f"


def test_encode_rejects_a_value_outside_the_range():
    p = _p(minimum=0.0, maximum=10.0, gradient=0.01)
    with pytest.raises(codec.ValidationError):
        codec.encode(p, 99.0)


def test_encode_rejects_a_value_outside_the_enum():
    p = _p(values={0: "NPN", 1: "PNP"})
    with pytest.raises(codec.ValidationError):
        codec.encode(p, 7)


def test_encode_refuses_a_read_only_parameter():
    p = _p(access="ro")
    with pytest.raises(codec.ValidationError):
        codec.encode(p, 1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_codec.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iolink.iodd'`

- [ ] **Step 3: Write the model**

```python
# iolink/iodd/__init__.py
```

```python
# iolink/iodd/types.py
"""The vocabulary S3 is written in.

These types are OURS. A provider backed by a master's own IODD manager
translates into them; no vendor concept (ifm's variable_id, IoT-Core paths)
may appear outside iolink/iodd/native.py.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Datatype:
    kind: str                    # UIntegerT | IntegerT | BooleanT | Float32T
                                 # | StringT | OctetStringT | RecordT | ArrayT
    bit_length: int
    bit_offset: int = 0          # from the LSB of the whole index payload
    gradient: float | None = None
    offset: float | None = None
    display_format: str = ""     # e.g. "Dec.2"


@dataclass(frozen=True)
class Param:
    index: int
    subindex: int
    name: str
    description: str
    access: str                  # "ro" | "wo" | "rw"
    datatype: Datatype
    unit: str = ""
    minimum: float | None = None
    maximum: float | None = None
    values: dict = field(default_factory=dict)   # raw -> label, for enums

    @property
    def writable(self) -> bool:
        return self.access in ("rw", "wo")


@dataclass(frozen=True)
class Menu:
    name: str
    params: list = field(default_factory=list)   # list[Param]
    submenus: list = field(default_factory=list) # list[Menu]


@dataclass(frozen=True)
class DeviceDescription:
    vendor_id: int
    device_id: int
    vendor_name: str = ""
    product_name: str = ""
    iodd_version: str = ""
    menus: dict = field(default_factory=dict)    # role -> list[Menu]
    warnings: list = field(default_factory=list)
```

- [ ] **Step 4: Write the codec**

```python
# iolink/iodd/codec.py
"""Bytes <-> typed values for one IODD parameter.

Pure: no network, no driver, no state. This is the highest-risk unit in S3,
which is exactly why it has no dependencies and can be exhaustively tested.
"""
import struct

from iolink.iodd.types import Param


class ValidationError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _raw_int(param: Param, whole: bytes) -> int:
    """Extract this parameter's bits from the whole index payload.

    bit_offset counts from the LEAST significant bit of the payload read as one
    big-endian integer. Getting this direction wrong is the single most likely
    silent bug in S3, so it is asserted directly in the tests.
    """
    dt = param.datatype
    total = int.from_bytes(whole, "big")
    return (total >> dt.bit_offset) & ((1 << dt.bit_length) - 1)


def _scale(param: Param, raw: float) -> float:
    dt = param.datatype
    if dt.gradient is None and dt.offset is None:
        return raw
    return raw * (dt.gradient if dt.gradient is not None else 1.0) \
        + (dt.offset if dt.offset is not None else 0.0)


def _unscale(param: Param, value: float) -> int:
    dt = param.datatype
    if dt.gradient is None and dt.offset is None:
        return int(round(value))
    return int(round((value - (dt.offset or 0.0))
                     / (dt.gradient if dt.gradient is not None else 1.0)))


def decode(param: Param, whole: bytes) -> object:
    dt = param.datatype
    if dt.kind == "StringT":
        return whole.decode("utf-8", "replace").rstrip("\x00").strip()
    if dt.kind == "OctetStringT":
        return whole.hex().upper()
    if dt.kind == "Float32T":
        return _scale(param, struct.unpack(">f", whole[:4].ljust(4, b"\x00"))[0])

    raw = _raw_int(param, whole)
    if dt.kind == "BooleanT":
        return bool(raw)
    if dt.kind == "IntegerT" and raw >= (1 << (dt.bit_length - 1)):
        raw -= 1 << dt.bit_length          # two's complement
    return _scale(param, raw)


def validate(param: Param, value) -> None:
    if not param.writable:
        raise ValidationError("read_only")
    if param.values and value not in param.values:
        raise ValidationError("not_in_enum")
    if param.minimum is not None and value < param.minimum:
        raise ValidationError("below_minimum")
    if param.maximum is not None and value > param.maximum:
        raise ValidationError("above_maximum")


def encode(param: Param, value) -> bytes:
    validate(param, value)
    dt = param.datatype
    nbytes = max(1, (dt.bit_offset + dt.bit_length + 7) // 8)
    if dt.kind == "StringT":
        return str(value).encode("utf-8")
    if dt.kind == "OctetStringT":
        return bytes.fromhex(str(value))
    if dt.kind == "Float32T":
        return struct.pack(">f", float(value))

    raw = 1 if value else 0 if dt.kind == "BooleanT" else _unscale(param, value)
    if dt.kind == "IntegerT" and raw < 0:
        raw += 1 << dt.bit_length
    return (raw << dt.bit_offset).to_bytes(nbytes, "big")


def patch(param: Param, whole: bytes, value) -> bytes:
    """Replace only this parameter's bits inside the whole index payload.

    Used for RecordT writes, where several parameters share one index and a
    plain write would destroy its neighbours.
    """
    validate(param, value)
    dt = param.datatype
    raw = _unscale(param, value) if dt.kind != "BooleanT" else (1 if value else 0)
    if dt.kind == "IntegerT" and raw < 0:
        raw += 1 << dt.bit_length
    mask = ((1 << dt.bit_length) - 1) << dt.bit_offset
    total = int.from_bytes(whole, "big")
    total = (total & ~mask) | ((raw << dt.bit_offset) & mask)
    return total.to_bytes(len(whole), "big")
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_codec.py -v`
Expected: 13 passed

- [ ] **Step 6: Commit**

```bash
git add iolink/iodd/ tests/test_iodd_codec.py && git commit -m "feat(iodd): datatype model and pure value codec"
```

---

### Task 3: IODD parser

**Files:**
- Create: `iolink/iodd/parser.py`
- Test: `tests/test_iodd_parser.py`

**Blocked on Task 1.** Do not start without the fixtures.

**Interfaces:**
- Consumes: `iolink.iodd.types`.
- Produces: `parse_iodd(xml: bytes) -> DeviceDescription`, `IoddParseError`.

- [ ] **Step 1: Read a real fixture before writing anything**

Open the ifm fixture and confirm, against §4.2 of the spec:
- the `IODevice` → `ProfileBody` → `DeviceIdentity` path and its `vendorId`/`deviceId`
- that names are `textId` references resolved via `ExternalTextCollection`
- whether `DatatypeRef` is used, and how `RecordItem` carries `bitOffset`
- which XML namespace the file declares

**If a fixture contradicts the spec, the fixture wins.** Correct the spec, note it
in `JOURNAL.md`, then continue. Write the test values in Step 2 from what you
actually read — do not invent them.

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_iodd_parser.py
import zipfile
from pathlib import Path

import pytest

from iolink.iodd.parser import IoddParseError, parse_iodd

SAMPLES = Path(__file__).resolve().parent.parent / "docs" / "iodd-samples"


def _xml(zip_name_fragment: str) -> bytes:
    """Pull the device XML out of a sample package."""
    path = next(p for p in SAMPLES.glob("*.zip")
                if zip_name_fragment.lower() in p.name.lower())
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xml")
                    and "iodd" in n.lower())
        return z.read(name)


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_identity_comes_from_the_file():
    d = parse_iodd(_xml("ifm"))
    assert d.vendor_id == 310
    assert d.device_id > 0
    assert d.vendor_name


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_labels_are_resolved_not_left_as_textids():
    d = parse_iodd(_xml("ifm"))
    params = [p for menu in d.menus["maintenance"] for p in menu.params]
    assert params, "expected at least one parameter in the maintenance role"
    assert all(not p.name.startswith("TI_") for p in params)


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_iolink_10_files_have_a_single_menu_tree():
    d = parse_iodd(_xml("IODD1.0"))
    assert set(d.menus) == {"default"}


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_writable_parameters_carry_a_datatype_and_bit_length():
    d = parse_iodd(_xml("ifm"))
    params = [p for menu in d.menus["maintenance"] for p in menu.params]
    for p in params:
        assert p.datatype.bit_length > 0
        assert p.access in ("ro", "wo", "rw")


def test_garbage_input_raises_not_crashes():
    with pytest.raises(IoddParseError):
        parse_iodd(b"<not-an-iodd/>")


def test_unknown_elements_are_warned_not_fatal():
    """An IODD with one odd element must still yield a usable description."""
    xml = b"""<?xml version="1.0"?>
    <IODevice><ProfileBody>
      <DeviceIdentity vendorId="1" deviceId="2" vendorName="X"/>
      <DeviceFunction><SomethingWeDoNotKnow/></DeviceFunction>
    </ProfileBody></IODevice>"""
    d = parse_iodd(xml)
    assert d.vendor_id == 1
    assert d.warnings
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_parser.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iolink.iodd.parser'`

- [ ] **Step 4: Write the parser**

Implement `parse_iodd(xml: bytes) -> DeviceDescription` using
`xml.etree.ElementTree`, following spec §4.3:

- Strip the XML namespace before matching tags (IODD files declare one; matching
  on `{ns}Tag` everywhere is unreadable and version-fragile).
- Build a `textId -> str` map from `ExternalTextCollection`, preferring **French,
  then English, then the primary language**. When a `textId` resolves to nothing,
  fall back to **the textId itself**, never to an empty string — an untranslated
  field must stay identifiable rather than blank.
- Build a `datatypeId -> Datatype` map from `DatatypeCollection`, then resolve
  every `DatatypeRef`.
- Walk `VariableCollection` into `Param`s. Flatten each `RecordItem` into its own
  `Param` carrying the parent's `index` and the item's `subindex`/`bitOffset`.
- Walk `MenuCollection`. For IODD 1.1 emit `menus["maintenance"]` and
  `menus["specialist"]` from the role menu sets; for IODD 1.0 emit
  `menus["default"]`.
- Never raise on an unrecognised element — append to `warnings` and continue.
  Raise `IoddParseError` only when `DeviceIdentity` is missing or unreadable.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_parser.py -v`
Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add iolink/iodd/parser.py tests/test_iodd_parser.py && git commit -m "feat(iodd): parse IODD XML into the device description model"
```

---

### Task 4: IODD store

**Files:**
- Create: `iolink/iodd/store.py`
- Test: `tests/test_iodd_store.py`

**Needs no fixture for its own tests** — a minimal valid IODD XML written inline is
enough to exercise accept/reject/replace/delete.

**Interfaces:**
- Consumes: `parse_iodd` (Task 3) — import it lazily inside the method so this task can be built and tested before Task 3 lands.
- Produces: `IoddStore(data_dir, db_path)` with `add(zip_bytes) -> dict`, `get(vendor_id, device_id) -> DeviceDescription | None`, `list() -> list[dict]`, `delete(vendor_id, device_id) -> bool`; `IoddStoreError`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_iodd_store.py
import io
import zipfile

import pytest

from iolink.iodd.store import IoddStore, IoddStoreError

MINIMAL = b"""<?xml version="1.0"?>
<IODevice><ProfileBody>
  <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
  <DeviceFunction/>
</ProfileBody></IODevice>"""


def _zip(xml=MINIMAL, name="dev-IODD1.1.xml"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, xml)
    return buf.getvalue()


def _store(tmp_path):
    return IoddStore(str(tmp_path / "iodd"), str(tmp_path / "t.db"))


def test_add_keys_by_the_files_own_identity(tmp_path):
    s = _store(tmp_path)
    res = s.add(_zip())
    assert (res["vendor_id"], res["device_id"]) == (310, 399)
    assert s.get(310, 399) is not None


def test_key_ignores_the_filename(tmp_path):
    """The key must come from DeviceIdentity, never from the uploaded name."""
    s = _store(tmp_path)
    res = s.add(_zip(name="totally-misleading-999.xml"))
    assert (res["vendor_id"], res["device_id"]) == (310, 399)


def test_unparseable_upload_is_rejected(tmp_path):
    s = _store(tmp_path)
    with pytest.raises(IoddStoreError):
        s.add(_zip(xml=b"<nope/>"))
    assert s.list() == []


def test_a_zip_without_xml_is_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", b"hello")
    with pytest.raises(IoddStoreError):
        _store(tmp_path).add(buf.getvalue())


def test_reupload_replaces_and_says_so(tmp_path):
    s = _store(tmp_path)
    s.add(_zip())
    res = s.add(_zip())
    assert res["replaced"] is True
    assert len(s.list()) == 1


def test_delete_removes_it(tmp_path):
    s = _store(tmp_path)
    s.add(_zip())
    assert s.delete(310, 399) is True
    assert s.get(310, 399) is None
    assert s.delete(310, 399) is False


def test_get_misses_cleanly(tmp_path):
    assert _store(tmp_path).get(1, 2) is None
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_store.py -v`
Expected: FAIL — no module `iolink.iodd.store`

- [ ] **Step 3: Implement**

`IoddStore` extracts the ZIP in memory, locates the device XML (the `.xml` member
whose name contains `iodd`, else the only `.xml`), parses it, and only then writes
anything. Store the XML under `data_dir/<vendor_id>-<device_id>.xml` and a SQLite
row (`vendor_id`, `device_id`, `product_name`, `iodd_version`, `uploaded_at`,
`path`), primary key `(vendor_id, device_id)`. Cache parsed descriptions in a dict
keyed the same way, invalidated on `add` and `delete`.

Reject with `IoddStoreError("iodd_invalid")` when the ZIP has no XML or parsing
fails. **Nothing is written on rejection** — the test asserts this.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_store.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add iolink/iodd/store.py tests/test_iodd_store.py && git commit -m "feat(iodd): upload store keyed by the file's own device identity"
```

---

### Task 5: LocalProvider and the provider protocol

**Files:**
- Create: `iolink/iodd/provider.py`
- Test: `tests/test_iodd_provider.py`

**Interfaces:**
- Consumes: `IoddStore`, `codec`.
- Produces: `IoddProvider` protocol; `LocalProvider(store)` implementing `describe`, `decode`, `encode`, `patch`, and the property `name = "local"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_iodd_provider.py
from iolink.iodd.provider import LocalProvider
from iolink.iodd.types import Datatype, DeviceDescription, Menu, Param


class FakeStore:
    def __init__(self, desc=None):
        self._desc = desc

    def get(self, vendor_id, device_id):
        return self._desc


def _desc():
    p = Param(index=61, subindex=0, name="SP1", description="", access="rw",
              datatype=Datatype(kind="UIntegerT", bit_length=16, gradient=0.01),
              unit="bar")
    return DeviceDescription(vendor_id=310, device_id=399,
                             menus={"maintenance": [Menu(name="Param", params=[p])]})


def test_describe_returns_none_when_the_store_has_nothing():
    assert LocalProvider(FakeStore()).describe(310, 399) is None


def test_describe_returns_the_stored_description():
    d = LocalProvider(FakeStore(_desc())).describe(310, 399)
    assert d.vendor_id == 310


def test_decode_applies_the_iodd_scaling():
    prov = LocalProvider(FakeStore(_desc()))
    param = _desc().menus["maintenance"][0].params[0]
    assert prov.decode(param, b"\x0b\xb8") == 30.0


def test_encode_reverses_it():
    prov = LocalProvider(FakeStore(_desc()))
    param = _desc().menus["maintenance"][0].params[0]
    assert prov.encode(param, 30.0) == b"\x0b\xb8"


def test_provider_is_named():
    assert LocalProvider(FakeStore()).name == "local"
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_provider.py -v`
Expected: FAIL — no module `iolink.iodd.provider`

- [ ] **Step 3: Implement**

```python
# iolink/iodd/provider.py
"""The boundary between "where a device description came from" and
everything that uses one.

ParamService, the API and the UI are written once against this protocol, so a
provider backed by a master's own IODD manager can be added later without
touching any of them.
"""
from typing import Protocol

from iolink.iodd import codec
from iolink.iodd.types import DeviceDescription, Param


class IoddProvider(Protocol):
    name: str

    def describe(self, vendor_id: int, device_id: int) -> DeviceDescription | None:
        """Menus, parameters and datatypes. None when this provider has none."""

    def decode(self, param: Param, raw: bytes) -> object: ...
    def encode(self, param: Param, value) -> bytes: ...
    def patch(self, param: Param, whole: bytes, value) -> bytes: ...


class LocalProvider:
    """Our own stack: uploaded IODD + our parser + our codec. Always available,
    works on any master, which is why it is the default and was built first."""

    name = "local"

    def __init__(self, store):
        self._store = store

    def describe(self, vendor_id: int, device_id: int):
        return self._store.get(vendor_id, device_id)

    def decode(self, param, raw):
        return codec.decode(param, raw)

    def encode(self, param, value):
        return codec.encode(param, value)

    def patch(self, param, whole, value):
        return codec.patch(param, whole, value)
```

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_provider.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add iolink/iodd/provider.py tests/test_iodd_provider.py && git commit -m "feat(iodd): provider protocol and local provider"
```

---

### Task 6: ParamService

**Files:**
- Create: `iolink/iodd/params.py`
- Test: `tests/test_iodd_params.py`

**Interfaces:**
- Consumes: `Inventory`, a driver lookup, providers.
- Produces: `ParamService(inventory, driver_lookup, providers)` with `read(mac, port, role) -> dict` and `write(mac, port, changes: dict[str, object]) -> list[dict]`; `ParamError(status)`.

**Serialised parameter shape** — this is the contract Task 7 and Task 8 consume, so
it must match exactly:

```python
{"key": "61:1",          # f"{index}:{subindex}" — the write key AND the React key
 "name": "SP1", "description": "", "access": "rw",
 "value": 30.0,          # decoded, scaled
 "unit": "bar",
 "minimum": 0, "maximum": 100,
 "values": {},           # raw -> label; empty when not an enum
 "kind": "UIntegerT"}    # datatype kind, so the UI can pick a control
```

`read` returns `{"provider": "local", "role": "maintenance",
"roles": ["maintenance", "specialist"], "menus": [...]}`. The `roles` list is what
the UI's role switch is built from, and is `["default"]` for an IODD 1.0 file — the
switch is hidden when there is only one.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_iodd_params.py
import pytest

from iolink.inventory import Inventory
from iolink.iodd.params import ParamError, ParamService
from iolink.iodd.types import Datatype, DeviceDescription, Menu, Param
from iolink.models import Master, Port


def _params():
    lo = Param(index=61, subindex=1, name="SP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=8, bit_offset=0),
               unit="bar", minimum=0, maximum=100)
    hi = Param(index=61, subindex=2, name="rP1", description="", access="rw",
               datatype=Datatype(kind="UIntegerT", bit_length=8, bit_offset=8),
               unit="bar")
    ro = Param(index=62, subindex=0, name="Serial", description="", access="ro",
               datatype=Datatype(kind="StringT", bit_length=64))
    return lo, hi, ro


class FakeProvider:
    name = "local"

    def __init__(self, desc):
        self._desc = desc

    def describe(self, vendor_id, device_id):
        return self._desc

    def decode(self, param, raw):
        from iolink.iodd import codec
        return codec.decode(param, raw)

    def encode(self, param, value):
        from iolink.iodd import codec
        return codec.encode(param, value)

    def patch(self, param, whole, value):
        from iolink.iodd import codec
        return codec.patch(param, whole, value)


class FakeDriver:
    def __init__(self):
        self.isdu = {61: b"\x12\x34", 62: b"ABC"}
        self.reads = []
        self.writes = []

    def capabilities(self):
        return {"can_read_isdu": True, "can_write_isdu": True}

    def read_isdu(self, ip, port, index, subindex=0):
        self.reads.append(index)
        return self.isdu.get(index, b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self.writes.append((index, raw))
        self.isdu[index] = raw


def _svc(tmp_path, provider, drv):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master", driver="ifm",
                      ip="10.0.0.1", port_count=8))
    inv.upsert_port(Port(master_mac="aa", port=1, mode="IO-Link",
                         vendor_id=310, device_id=399))
    return ParamService(inv, lambda n, ip=None: drv, [provider]), inv


def _desc():
    lo, hi, ro = _params()
    return DeviceDescription(vendor_id=310, device_id=399,
                             menus={"maintenance": [Menu(name="P", params=[lo, hi, ro])]})


def test_read_returns_decoded_values(tmp_path):
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), FakeDriver())
    out = svc.read("aa", 1, "maintenance")
    vals = {p["name"]: p["value"] for m in out["menus"] for p in m["params"]}
    assert vals["SP1"] == 0x34
    assert vals["rP1"] == 0x12


def test_read_serialises_the_agreed_param_shape(tmp_path):
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), FakeDriver())
    out = svc.read("aa", 1, "maintenance")
    p = out["menus"][0]["params"][0]
    assert p["key"] == "61:1"                  # index:subindex, the write key
    assert set(p) >= {"key", "name", "access", "value", "unit",
                      "minimum", "maximum", "values", "kind"}
    assert out["provider"] == "local"
    assert out["roles"] == ["maintenance"]


def test_read_uses_one_isdu_read_per_index_not_per_parameter(tmp_path):
    """SP1 and rP1 share index 61; reading them twice would be wasteful and
    could return two different payloads."""
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), drv)
    svc.read("aa", 1, "maintenance")
    assert drv.reads.count(61) == 1


def test_read_without_an_iodd_is_a_clean_miss(tmp_path):
    svc, _ = _svc(tmp_path, FakeProvider(None), FakeDriver())
    with pytest.raises(ParamError) as exc:
        svc.read("aa", 1, "maintenance")
    assert exc.value.status == "no_iodd"


def test_read_without_identity_cannot_resolve(tmp_path):
    svc, inv = _svc(tmp_path, FakeProvider(_desc()), FakeDriver())
    p = inv.list_ports("aa")[0]
    p.vendor_id = None
    inv.upsert_port(p)
    with pytest.raises(ParamError) as exc:
        svc.read("aa", 1, "maintenance")
    assert exc.value.status == "no_identity"


def test_write_patches_only_the_target_bits(tmp_path):
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), drv)
    svc.write("aa", 1, {"61:2": 0xAB})
    assert drv.isdu[61] == b"\xab\x34"        # neighbour SP1 untouched


def test_write_rereads_immediately_before_patching(tmp_path):
    """The value loaded when the form opened may be stale."""
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), drv)
    drv.reads.clear()
    svc.write("aa", 1, {"61:2": 0xAB})
    assert 61 in drv.reads                     # re-read, not assumed


def test_write_reports_per_parameter_verdicts(tmp_path):
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), FakeDriver())
    res = svc.write("aa", 1, {"61:1": 5})
    assert res[0]["verdict"] == "written"


def test_validation_blocks_the_write_entirely(tmp_path):
    """One invalid field means no hardware is touched at all."""
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), drv)
    with pytest.raises(ParamError) as exc:
        svc.write("aa", 1, {"61:1": 999, "61:2": 3})
    assert exc.value.status == "param_out_of_range"
    assert drv.writes == []


def test_read_only_parameters_cannot_be_written(tmp_path):
    drv = FakeDriver()
    svc, _ = _svc(tmp_path, FakeProvider(_desc()), drv)
    with pytest.raises(ParamError):
        svc.write("aa", 1, {"62:0": "X"})
    assert drv.writes == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_params.py -v`
Expected: FAIL — no module `iolink.iodd.params`

- [ ] **Step 3: Implement**

`ParamService` resolves `(vendor_id, device_id)` from the stored `Port` (S1). No
identity → `ParamError("no_identity")`. It asks each provider in order until one
returns a description; none → `ParamError("no_iodd")`.

`read` walks the chosen role's menus, groups parameters by index, reads each index
**once** via `read_isdu`, and decodes every parameter from that payload.

`write` takes changes keyed `"index:subindex"`. It **validates every change first**
and raises `ParamError("param_out_of_range")` before touching hardware if any fails.
Then, per index: **re-read the index**, apply `provider.patch` for each change
belonging to it, write once, read back, and emit a verdict per parameter —
`written` / `differs` / `refused` / `unreadable`. A `DriverError` on one index is
caught, recorded as `refused` with the verbatim status, and the remaining indices
still proceed.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -q`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add iolink/iodd/params.py tests/test_iodd_params.py && git commit -m "feat(iodd): parameter service with staged writes and per-parameter verdicts"
```

---

### Task 7: API endpoints

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_iodd.py`

**Interfaces:**
- Produces: `POST /api/iodd`, `GET /api/iodd`, `DELETE /api/iodd/{vendor_id}/{device_id}`, `GET /api/masters/{mac}/ports/{port}/params`, `PUT /api/masters/{mac}/ports/{port}/params`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_api_iodd.py
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

MINIMAL = b"""<?xml version="1.0"?>
<IODevice><ProfileBody>
  <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
  <DeviceFunction/>
</ProfileBody></IODevice>"""


def _zip(xml=MINIMAL):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dev-IODD1.1.xml", xml)
    return buf.getvalue()


def test_upload_accepts_a_valid_package(iodd_client):
    client, _ = iodd_client
    r = client.post("/api/iodd", files={"file": ("x.zip", _zip(), "application/zip")})
    assert r.status_code == 200
    assert r.json()["vendor_id"] == 310


def test_upload_rejects_garbage(iodd_client):
    client, _ = iodd_client
    r = client.post("/api/iodd",
                    files={"file": ("x.zip", _zip(b"<nope/>"), "application/zip")})
    assert r.status_code == 422
    assert r.json()["detail"] == "iodd_invalid"
    assert client.get("/api/iodd").json() == []


def test_list_and_delete(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", files={"file": ("x.zip", _zip(), "application/zip")})
    assert len(client.get("/api/iodd").json()) == 1
    assert client.delete("/api/iodd/310/399").status_code == 200
    assert client.get("/api/iodd").json() == []


def test_params_without_an_iodd_is_409(iodd_client):
    client, _ = iodd_client
    r = client.get("/api/masters/00:02:01:00:00:01/ports/1/params")
    assert r.status_code == 409
    assert r.json()["detail"] == "no_iodd"
```

Add an `iodd_client` fixture following the style of `tests/test_api_identity.py`
(read it first). It must build the app with a fake vendor driver that reports
`can_read_isdu`, and seed a master via `POST /api/scan`.

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_iodd.py -v`
Expected: FAIL — 404 on every route

- [ ] **Step 3: Implement**

Add to `create_app`: an `IoddStore` (data dir alongside `db_path`), a
`LocalProvider`, and a `ParamService`. Wire the five routes, mapping
`IoddStoreError` → 422, and `ParamError` via
`{"not_found": 404, "no_ip": 409, "no_iodd": 409, "no_identity": 409,
"param_out_of_range": 422, "isdu_unsupported": 501}`, defaulting to 502.
`DriverError` → 502 with its status verbatim.

Upload uses FastAPI's `UploadFile`. **Cap the accepted size** (5 MB is ample; the
largest real IODD packages are well under 1 MB) and reject larger with
`422 iodd_too_large` — an upload endpoint without a bound is a denial-of-service
waiting to happen.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -q`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add iolink/api.py tests/test_api_iodd.py && git commit -m "feat(api): IODD upload/list/delete and port parameter endpoints"
```

---

### Task 8: Frontend — parameter form and IODD management

**Files:**
- Create: `frontend/src/components/ParamForm.jsx`, `ParamForm.test.jsx`, `IoddManager.jsx`
- Modify: `frontend/src/components/PortConfigPanel.jsx`, `frontend/src/api.js`, `frontend/src/mockApi.js`, `frontend/src/styles.css`

- [ ] **Step 1: Write the failing test**

```jsx
// frontend/src/components/ParamForm.test.jsx
import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import ParamForm from "./ParamForm";

const menu = (params) => [{ name: "Paramètres", params, submenus: [] }];

describe("ParamForm", () => {
  it("renders an enum as a dropdown", () => {
    render(<ParamForm menus={menu([{ key: "61:0", name: "Logique", access: "rw",
      value: 1, values: { 0: "NPN", 1: "PNP" } }])} />);
    expect(screen.getByRole("combobox")).toBeInTheDocument();
  });

  it("renders a range as a bounded number input", () => {
    render(<ParamForm menus={menu([{ key: "61:1", name: "SP1", access: "rw",
      value: 30, unit: "bar", minimum: 0, maximum: 100 }])} />);
    const input = screen.getByRole("spinbutton");
    expect(input).toHaveAttribute("min", "0");
    expect(input).toHaveAttribute("max", "100");
  });

  it("does not allow editing a read-only parameter", () => {
    render(<ParamForm menus={menu([{ key: "62:0", name: "Serial",
      access: "ro", value: "ABC" }])} />);
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("disables save until something changes", () => {
    render(<ParamForm menus={menu([{ key: "61:1", name: "SP1", access: "rw",
      value: 30, minimum: 0, maximum: 100 }])} />);
    expect(screen.getByRole("button", { name: /enregistrer/i })).toBeDisabled();
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run (in `frontend/`): `npm test -- ParamForm`
Expected: FAIL — cannot resolve `./ParamForm`

- [ ] **Step 3: Implement**

`ParamForm` renders menu sections; per parameter it chooses a control by shape —
`values` → `<select>`, `minimum`/`maximum` → `<input type="number">` with `min`/`max`,
boolean → checkbox, otherwise text. Read-only parameters render as plain text with
their unit. Track dirty keys; **Enregistrer** is disabled until at least one field
changed and every changed field is valid. On save, `PUT` the changed keys and render
the returned per-parameter verdicts.

**Role switch:** render a Maintenance ⇄ Specialist toggle from the `roles` list the
API returns, re-fetching with `?role=`. **Hide it entirely when `roles` has one
entry** — an IODD 1.0 file has no role sets, and a switch with one option is noise.

`IoddManager` lists stored IODDs with product name and version, offers upload, and
offers delete with a confirmation.

In `PortConfigPanel`, show `ParamForm` when the params endpoint resolves; on `409
no_iodd` show "Aucun IODD pour ce capteur" plus an upload control. **Keep the S2
expert panel visible in both cases** — an engineer sometimes needs an index the
vendor never exposed.

Server errors verbatim from `detail`. French copy. Brand colours.

- [ ] **Step 4: Run to verify it passes**

Run (in `frontend/`): `npm test && npm run build`
Expected: all pass, build succeeds

- [ ] **Step 5: Commit**

```bash
git add frontend/src && git commit -m "feat(ui): IODD-driven parameter form and IODD management"
```

---

### Task 9: NativeProvider (the ifm fast path)

**Files:**
- Create: `iolink/iodd/native.py`
- Test: `tests/test_iodd_native.py`

**Do this task LAST of the code tasks.** It is an optimisation over an interface
that Tasks 5–8 have already proven. Building it earlier would let ifm concepts
shape the interface.

**Partly blocked:** `decode_parameter`'s full contract is unknown — it is confirmed
to require `variable_id`, but the remaining fields could not be probed because no
sensor was connected. Probe it with a sensor attached before writing the encode /
decode methods.

- [ ] **Step 1: Probe the real contract**

With a sensor connected to the AL1590:

```bash
curl -s -X POST http://192.168.1.12/ -d '{"code":"request","cid":1,"adr":"/ioddmanager/get_iodd_info","data":{"vendor_id":310,"device_id":399}}'
```

Determine how to obtain `variable_id` values and what `decode_parameter` needs
besides them. Record the findings in `JOURNAL.md`. **If the contract cannot deliver
our `Param` shape, stop and report** — `LocalProvider` already works, and a partial
native provider is worse than none.

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_iodd_native.py
from iolink.iodd.native import NativeProvider


class FakeIot:
    """Stands in for a master's IoT-Core, recording every call."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, adr, data=None):
        self.calls.append((adr, data))
        return self.responses.get(adr, {})


def test_describe_returns_none_when_the_master_has_no_iodd():
    iot = FakeIot({"/ioddmanager/get_iodd_inventory": {"data": []}})
    assert NativeProvider(iot).describe(310, 399) is None


def test_describe_emits_our_types_not_ifm_shapes():
    iot = FakeIot({"/ioddmanager/get_iodd_inventory":
                   {"data": [{"vendor_id": 310, "device_id": 399,
                              "device_name": "PN7070"}]}})
    d = NativeProvider(iot).describe(310, 399)
    from iolink.iodd.types import DeviceDescription
    assert isinstance(d, DeviceDescription)
    assert d.vendor_id == 310


def test_provider_is_named():
    assert NativeProvider(FakeIot({})).name == "native"
```

- [ ] **Step 3: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_iodd_native.py -v`
Expected: FAIL — no module `iolink.iodd.native`

- [ ] **Step 4: Implement**

`NativeProvider` wraps an IoT-Core caller. `describe` reads
`ioddmanager/get_iodd_inventory`, finds the matching `(vendor_id, device_id)`, and
builds a `DeviceDescription`. `decode`/`encode` delegate to
`ioddmanager/decode_parameter` / `encode_parameter`.

**Every ifm concept stops here.** `variable_id`, IoT-Core paths and ifm JSON shapes
must not appear in any other module — the tests assert the returned types are ours.

Detect availability from the device tree (`ioddmanager/decode_parameter` present)
and expose it as a driver capability `can_native_iodd`.

- [ ] **Step 4b: Add explicit per-master provider selection (spec §3.3)**

A provider preference is stored per master — `local` (default) or `native` — and
`ParamService` tries the selected one first, falling back to the other when
`describe` returns `None`. Add:

- `Master.iodd_provider: str = "local"` in `iolink/models.py` (auto-migrates).
- `POST /api/masters/{mac}/iodd-provider` taking `{"provider": "local"|"native"}`,
  rejecting `native` with `422 native_unsupported` when the driver lacks
  `can_native_iodd`.
- A selector in the UI, shown only when the master supports both.

Selection is **explicit, never automatic**: the two providers can disagree, and a
silent switch would make that disagreement invisible — which is precisely what the
cross-check test in Step 5 exists to catch.

Test that selection is honoured and that fallback still happens:

```python
def test_selected_provider_is_tried_first(tmp_path):
    ...

def test_falls_back_when_the_selected_provider_has_no_iodd(tmp_path):
    ...
```

Write both against two `FakeProvider`s with distinct `name` values, asserting on
the `provider` field the read response returns.

- [ ] **Step 5: Add the cross-check test**

```python
def test_both_providers_agree_on_a_device_they_can_both_describe():
    """If ifm's firmware and our codec disagree, one of them is wrong and this
    test says so. Skipped until a device exists that both can describe."""
```

Implement it once a sensor with a stored IODD is available on both sides. Until
then it may be `pytest.mark.skip` with that reason stated explicitly.

- [ ] **Step 6: Run and commit**

Run: `.venv/Scripts/python.exe -m pytest tests/ -q`

```bash
git add iolink/iodd/native.py tests/test_iodd_native.py && git commit -m "feat(iodd): native provider backed by the master's IODD manager"
```

---

### Task 10: Hardware verification

**Files:** none — produces a `JOURNAL.md` entry.

**Blocked on an IO-Link sensor.** The AL1590 is online at `192.168.1.12` with 34
IODDs stored; only the sensor is missing.

Reminders from the last session, so time is not lost re-learning them:
- **ICMP ping fails on these devices even when they are up.** Use `POST /api/scan`
  or an IoT-Core request to check liveness.
- `gettree` must be sent as `/gettree` with a leading slash on the AL1590.
- The server caches Python — restart the preview server after backend edits.
- The browser caches `index.html` — force-reload after `npm run build`.

- [ ] **Step 1: Confirm identity resolves**

With the sensor connected, refresh identity and confirm `vendor_id` and `device_id`
are populated. **Without them nothing in S3 can resolve** — that is exactly the bug
the `serial`/`serialnumber` fix addressed.

- [ ] **Step 2: Upload the matching IODD and read parameters**

Upload the sensor's IODD, open the port, and confirm the parameter form renders with
labels, units and sensible current values. Cross-check two or three values against
the sensor's datasheet — a plausible-looking wrong scaling is the failure mode here.

- [ ] **Step 3: Write one non-destructive parameter**

Change something reversible (a switch point, not an output mode), save, confirm the
verdict is `written`, and confirm the read-back matches. Then restore the original.

- [ ] **Step 4: Verify a record write did not damage its neighbours**

Pick an index carrying several parameters. Note all their values, change one, and
confirm the others are unchanged. **This is the read-modify-write path and the most
dangerous thing in S3.**

- [ ] **Step 5: Verify the native provider agrees**

Switch the master to the native provider and confirm the same parameters decode to
the same values. **A disagreement is a real bug** — determine which side is wrong
before going further.

- [ ] **Step 6: Record and commit**

Append a dated entry to `JOURNAL.md`: which sensor, which IODD, the values checked
against the datasheet, whether both providers agreed, and anything that behaved
differently from this plan.

```bash
git add JOURNAL.md docs/ && git commit -m "docs: record IODD parameterisation hardware verification"
```

---

## Notes for the implementer

- **Run the full suite after every task.** Baseline 219 backend / 36 frontend.
- **Do not push.** Commit locally; Hicham decides when to push.
- If a real IODD contradicts the spec, **the file wins** — fix the spec and note it
  in `JOURNAL.md`.
- If any task tempts you to import a driver into `parser.py` or `codec.py`, or to
  let a `variable_id` escape `native.py`, stop and report rather than working
  around it. That boundary is the design.
