# IO-Link Sensor Identity & ISDU Access — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the commissioner a generic ISDU read/write channel and a cached, swap-aware sensor identity block for every IO-Link port.

**Architecture:** A pure decoder module (`iolink/isdu.py`) sits under a service (`iolink/identity.py`) that reads identity through two sources — the master's own tree leaves first, acyclic ISDU second — and compares each read against the baseline stored in the `ports` table. Vendor drivers gain `read_isdu`/`write_isdu`; drivers that cannot do acyclic access report the capability as false and the API refuses the call.

**Tech Stack:** Python 3, FastAPI, SQLite (stdlib `sqlite3`), pytest; React + Vite (plain JS), Vitest.

**Spec:** `docs/superpowers/specs/2026-07-29-iolink-sensor-identity-isdu-design.md`

## Global Constraints

- **FACTORY-AGNOSTIC.** Never hardcode SIGMA-specific lines, machines, or articles.
- Brand colours: accent `#3743F6`, background `#F0F5F8`, cards `#FFFFFF`.
- UI copy is **French**, matching the existing frontend.
- `bytes` is the driver interface type for ISDU payloads. Hex encoding stays inside the driver.
- Index 2 (SystemCommand) is refused **server-side**, never only in the UI.
- No blind writes: every ISDU write is followed by a read-back whose result is returned.
- Identity is read **only** for ports whose `mode == "IO-Link"`.
- A confirmed sensor swap changes the baseline and **nothing else** — not the port name, unit, mode, or any SIGMA signal.
- Tests run with `.venv/Scripts/python.exe -m pytest` from the repo root; frontend tests with `npm test` in `frontend/`.
- Commit after each task. Do not push.

---

### Task 1: Pure ISDU index map and decoders

**Files:**
- Create: `iolink/isdu.py`
- Test: `tests/test_isdu.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `STANDARD_INDICES: dict[int, str]`, `SYSTEM_COMMAND: int`, `decode_string(raw: bytes) -> str`, `encode_string(text: str) -> bytes`, `decode_uint(raw: bytes) -> int | None`, `hex_to_bytes(s: str) -> bytes`, `bytes_to_hex(b: bytes) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_isdu.py
import pytest

from iolink import isdu


def test_standard_indices_cover_the_identity_block():
    assert isdu.STANDARD_INDICES[0x10] == "vendor_name"
    assert isdu.STANDARD_INDICES[0x12] == "product_name"
    assert isdu.STANDARD_INDICES[0x15] == "serial"
    assert isdu.STANDARD_INDICES[0x16] == "hw_rev"
    assert isdu.STANDARD_INDICES[0x17] == "fw_rev"
    assert isdu.SYSTEM_COMMAND == 2


def test_decode_string_strips_trailing_nuls_and_spaces():
    assert isdu.decode_string(b"PN7070\x00\x00") == "PN7070"
    assert isdu.decode_string(b"ifm     ") == "ifm"
    assert isdu.decode_string(b"") == ""


def test_decode_string_survives_undecodable_bytes():
    # A garbage read must not crash a whole port scan.
    assert isdu.decode_string(b"\xff\xfe") == ""


def test_encode_decode_string_round_trip():
    assert isdu.decode_string(isdu.encode_string("Cuve 3")) == "Cuve 3"


def test_decode_uint_is_big_endian_any_width():
    assert isdu.decode_uint(b"\x01\x36") == 310
    assert isdu.decode_uint(b"\x00\x00\x2a") == 42
    assert isdu.decode_uint(b"") is None


def test_hex_round_trip_is_uppercase():
    assert isdu.bytes_to_hex(b"\x0b\xb8") == "0BB8"
    assert isdu.hex_to_bytes("0bb8") == b"\x0b\xb8"
    assert isdu.hex_to_bytes("") == b""


def test_hex_to_bytes_rejects_garbage():
    with pytest.raises(ValueError):
        isdu.hex_to_bytes("ZZ")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_isdu.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iolink.isdu'`

- [ ] **Step 3: Write the implementation**

```python
# iolink/isdu.py
"""IO-Link standard parameter indices and their encodings.

Pure: no network, no driver, no state. Indices 0x10-0x18 are fixed by the
IO-Link Interface Specification for every vendor, which is what makes the
identity block brand-agnostic.

NOTE: VendorID and DeviceID are deliberately absent. They live in Direct
Parameter Page 1 (bytes 0x07-0x0B), not in the ISDU address space, and are
not readable through the acyclic channel on every master. They are obtained
from the master's own tree leaves instead — see iolink/identity.py.
"""

# Write-only. Can factory-reset a running sensor; refused by the API.
SYSTEM_COMMAND = 2

# index -> the SensorIdentity field it populates
STANDARD_INDICES = {
    0x10: "vendor_name",
    0x12: "product_name",
    0x15: "serial",
    0x16: "hw_rev",
    0x17: "fw_rev",
}

# Index 24 is the application-specific tag. It is NOT part of the identity
# block: the app already surfaces it as the port name (see ifm.py write_port_name).
APPLICATION_SPECIFIC_TAG = 24


def decode_string(raw: bytes) -> str:
    """Decode an IO-Link StringT. Devices pad with NULs or spaces, and a
    garbage read must degrade to "" rather than break a whole port scan."""
    try:
        return raw.decode("utf-8").rstrip("\x00").strip()
    except UnicodeDecodeError:
        return ""


def encode_string(text: str) -> bytes:
    return text.encode("utf-8")


def decode_uint(raw: bytes) -> int | None:
    """Decode an unsigned big-endian integer of any byte width."""
    if not raw:
        return None
    return int.from_bytes(raw, "big")


def bytes_to_hex(b: bytes) -> str:
    return b.hex().upper()


def hex_to_bytes(s: str) -> bytes:
    """Raises ValueError on non-hex input, so a bad expert-mode payload is
    rejected before it reaches a device."""
    return bytes.fromhex(s)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_isdu.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add iolink/isdu.py tests/test_isdu.py && git commit -m "feat(isdu): add pure IO-Link index map and decoders"
```

---

### Task 2: ISDU read/write on IfmDriver

**Files:**
- Modify: `iolink/vendors/ifm.py`
- Test: `tests/test_ifm_driver_isdu.py`

**Interfaces:**
- Consumes: `iolink.isdu.hex_to_bytes`, `bytes_to_hex`, `encode_string`, `decode_string`, `APPLICATION_SPECIFIC_TAG`.
- Produces: `IfmDriver.read_isdu(ip, port, index, subindex=0) -> bytes`, `IfmDriver.write_isdu(ip, port, index, subindex, raw: bytes) -> None`, and `capabilities()` gaining `can_read_isdu: True`, `can_write_isdu: True`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ifm_driver_isdu.py
from iolink.vendors.ifm import IfmDriver


class FakeClient:
    """Records every request and replays canned responses, keyed by adr."""

    def __init__(self, responses=None):
        self.calls = []
        self._responses = responses or {}

    def __call__(self, ip, adr, data=None, **kw):
        self.calls.append({"ip": ip, "adr": adr, "data": data})
        return self._responses.get(adr, {"data": {"value": ""}})


def _driver(responses=None):
    client = FakeClient(responses)
    return IfmDriver(client=client), client


def test_read_isdu_sends_index_and_returns_bytes():
    drv, client = _driver({
        "/iolinkmaster/port[3]/iolinkdevice/iolreadacyclic/getdata":
            {"data": {"value": "0BB8"}}})
    assert drv.read_isdu("10.0.0.1", 3, 0x15, 0) == b"\x0b\xb8"
    assert client.calls[0]["data"] == {"index": 0x15, "subindex": 0}


def test_read_isdu_returns_empty_bytes_for_an_empty_value():
    drv, _ = _driver()
    assert drv.read_isdu("10.0.0.1", 1, 0x10) == b""


def test_write_isdu_sends_uppercase_hex():
    drv, client = _driver()
    drv.write_isdu("10.0.0.1", 2, 24, 0, b"\x0b\xb8")
    assert client.calls[0]["adr"].endswith("iolwriteacyclic/setdata")
    assert client.calls[0]["data"] == {"index": 24, "subindex": 0, "value": "0BB8"}


def test_write_port_name_goes_through_write_isdu():
    """Index 24 must stop being hardcoded in two places."""
    drv, client = _driver()
    drv.write_port_name("10.0.0.1", 1, "Cuve 3")
    assert client.calls[0]["data"]["index"] == 24
    assert client.calls[0]["data"]["value"] == "4375766520 33".replace(" ", "")


def test_capabilities_report_isdu_support():
    drv, _ = _driver()
    caps = drv.capabilities()
    assert caps["can_read_isdu"] is True
    assert caps["can_write_isdu"] is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_ifm_driver_isdu.py -v`
Expected: FAIL — `AttributeError: 'IfmDriver' object has no attribute 'read_isdu'`

- [ ] **Step 3: Write the implementation**

Replace the import block, `capabilities`, the tag read inside `read_ports`, and `write_port_name` in `iolink/vendors/ifm.py`:

```python
from typing import List, Optional

from iolink import isdu
from iolink.models import PortInfo

# ifm IoT-core port mode numeric values
_MODE_TO_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}
_INT_TO_MODE = {v: k for k, v in _MODE_TO_INT.items()}
```

```python
    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False, "can_write_mode": True,
                "name_readback": True, "can_read_isdu": True, "can_write_isdu": True}

    def read_isdu(self, ip: str, port: int, index: int, subindex: int = 0) -> bytes:
        res = self._req(
            ip, f"/iolinkmaster/port[{port}]/iolinkdevice/iolreadacyclic/getdata",
            data={"index": index, "subindex": subindex})
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def write_isdu(self, ip: str, port: int, index: int, subindex: int,
                   raw: bytes) -> None:
        self._req(
            ip, f"/iolinkmaster/port[{port}]/iolinkdevice/iolwriteacyclic/setdata",
            data={"index": index, "subindex": subindex,
                  "value": isdu.bytes_to_hex(raw)})
```

In `read_ports`, replace the `tag_res` / `hexv` / `try: tag = ...` block with:

```python
            tag = isdu.decode_string(
                self.read_isdu(ip, i, isdu.APPLICATION_SPECIFIC_TAG))
```

Replace `write_port_name` entirely:

```python
    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        self.write_isdu(ip, port, isdu.APPLICATION_SPECIFIC_TAG, 0,
                        isdu.encode_string(name))
        return True
```

Delete the now-unused `import binascii` at the top of the file.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_ifm_driver_isdu.py tests/ -v`
Expected: all pass. The existing ifm driver tests must still pass — if any assert on `binascii` behaviour, they are asserting the same bytes and should be unaffected.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/ifm.py tests/test_ifm_driver_isdu.py && git commit -m "feat(ifm): generic ISDU read/write, port name uses it"
```

---

### Task 3: ISDU on AutoDriver via DeviceProfile

**Files:**
- Modify: `iolink/vendors/profile.py`, `iolink/vendors/detectors.py`, `iolink/vendors/auto.py`
- Test: `tests/test_auto_driver_isdu.py`

**Interfaces:**
- Consumes: Task 1 and Task 2 interfaces.
- Produces: `DeviceProfile.isdu_read_path`, `DeviceProfile.isdu_write_path` (templates using `{i}`); `AutoDriver.read_isdu` / `write_isdu` with the same signatures as `IfmDriver`; `capabilities()` reporting `can_read_isdu` / `can_write_isdu` derived from those paths.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_auto_driver_isdu.py
from iolink.vendors.auto import AutoDriver
from iolink.vendors.detectors import detect_iolink_master

_TREE_PATHS = [
    "iolinkmaster/numberofports/getdata",
    "iolinkmaster/port[1]/mode/setdata",
    "iolinkmaster/port[1]/iolinkdevice/productname/getdata",
    "iolinkmaster/port[1]/iolinkdevice/iolreadacyclic/getdata",
    "iolinkmaster/port[1]/iolinkdevice/iolwriteacyclic/setdata",
]


def _tree():
    """Minimal gettree response shaped like the real one: a nested dict whose
    leaves the detector flattens into the paths above."""
    return {"adr": "", "subs": [{"adr": p} for p in _TREE_PATHS]}


def test_detector_records_isdu_paths():
    prof = detect_iolink_master(_tree())
    assert prof.isdu_read_path == "iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
    assert prof.isdu_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    assert prof.capabilities["can_read_isdu"] is True
    assert prof.capabilities["can_write_isdu"] is True


def test_detector_reports_no_isdu_when_the_tree_lacks_it():
    tree = {"adr": "", "subs": [{"adr": "iolinkmaster/port[1]/mode/setdata"}]}
    prof = detect_iolink_master(tree)
    assert prof.isdu_read_path is None
    assert prof.capabilities["can_read_isdu"] is False


def test_auto_driver_reads_isdu_through_the_profile_path():
    calls = []

    def request(ip, adr, data=None, **kw):
        calls.append({"adr": adr, "data": data})
        if adr == "/gettree":
            return _tree()
        return {"data": {"value": "0BB8"}}

    drv = AutoDriver(request=request)
    assert drv.read_isdu("10.0.0.1", 1, 0x15) == b"\x0b\xb8"
    assert calls[-1]["adr"] == \
        "/iolinkmaster/port[1]/iolinkdevice/iolreadacyclic/getdata"
    assert calls[-1]["data"] == {"index": 0x15, "subindex": 0}


def test_auto_driver_refuses_isdu_when_unsupported():
    def request(ip, adr, data=None, **kw):
        if adr == "/gettree":
            return {"adr": "", "subs": [{"adr": "iolinkmaster/port[1]/mode/setdata"}]}
        return {"data": {"value": ""}}

    drv = AutoDriver(request=request)
    try:
        drv.read_isdu("10.0.0.1", 1, 0x15)
    except NotImplementedError:
        return
    raise AssertionError("expected NotImplementedError")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_auto_driver_isdu.py -v`
Expected: FAIL — `AttributeError: 'DeviceProfile' object has no attribute 'isdu_read_path'`

**Before writing code:** open `iolink/vendors/detectors.py` and read how it flattens the tree into `paths` and how it already detects `iolwriteacyclic` at line 56. Reuse that flattening — do not write a second one. If the real `gettree` shape differs from the `_tree()` fixture above, fix the fixture to match the real shape, not the detector.

- [ ] **Step 3: Write the implementation**

Add to `iolink/vendors/profile.py`:

```python
    isdu_read_path: str | None = None          # "iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
    isdu_write_path: str | None = None         # "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
```

In `detect_iolink_master` in `iolink/vendors/detectors.py`, alongside the existing
`can_mode` / name-write detection, add:

```python
    can_read_isdu = any(
        re.match(r"iolinkmaster/port\[\d+\]/iolinkdevice/iolreadacyclic/getdata", p)
        for p in paths)
    can_write_isdu = any(
        re.match(r"iolinkmaster/port\[\d+\]/iolinkdevice/iolwriteacyclic/setdata", p)
        for p in paths)
```

and pass into the returned `DeviceProfile`:

```python
        isdu_read_path=("iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
                        if can_read_isdu else None),
        isdu_write_path=("iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
                         if can_write_isdu else None),
```

and add both flags to the profile's `capabilities` dict.

In `detect_remote_io`, set `can_read_isdu: False` and `can_write_isdu: False` in
its capabilities — a remote-IO module has no acyclic channel at all.

Add to `AutoDriver` in `iolink/vendors/auto.py`:

```python
    def read_isdu(self, ip: str, port: int, index: int, subindex: int = 0) -> bytes:
        prof = self._profile(ip)
        if prof is None or not prof.isdu_read_path:
            raise NotImplementedError("isdu_unsupported")
        res = self._req(ip, prof.isdu_read_path.format(i=port) + "/getdata",
                        data={"index": index, "subindex": subindex})
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def write_isdu(self, ip: str, port: int, index: int, subindex: int,
                   raw: bytes) -> None:
        prof = self._profile(ip)
        if prof is None or not prof.isdu_write_path:
            raise NotImplementedError("isdu_unsupported")
        self._req(ip, prof.isdu_write_path.format(i=port) + "/setdata",
                  data={"index": index, "subindex": subindex,
                        "value": isdu.bytes_to_hex(raw)})
```

with `from iolink import isdu` added to the imports.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: all pass, including the pre-existing detector tests.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/ tests/test_auto_driver_isdu.py && git commit -m "feat(auto): ISDU access driven by the discovered device profile"
```

---

### Task 4: Identity fields on the Port model

**Files:**
- Modify: `iolink/models.py`, `iolink/inventory.py`, `iolink/ports.py`
- Test: `tests/test_inventory_identity.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `Port` and `PortInfo` gain `vendor_id: int | None`, `device_id: int | None`, `vendor_name: str`, `product_name: str`, `serial: str`, `hw_rev: str`, `fw_rev: str`, `identity_read_at: str`, `identity_confirmed_at: str`. `PortService.read_ports` carries all nine over from the stored row.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_inventory_identity.py
from iolink.inventory import Inventory
from iolink.models import Port


def test_identity_round_trips_through_sqlite(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert_port(Port(master_mac="aa", port=1, vendor_id=310, device_id=1234,
                         vendor_name="ifm", product_name="PN7070",
                         serial="000224320402", hw_rev="AA", fw_rev="1.2",
                         identity_read_at="2026-07-29T10:00:00Z"))
    got = inv.list_ports("aa")[0]
    assert got.vendor_id == 310            # int, not "310"
    assert got.device_id == 1234
    assert got.serial == "000224320402"
    assert got.identity_read_at == "2026-07-29T10:00:00Z"
    assert got.identity_confirmed_at == ""


def test_identity_columns_are_added_to_an_existing_db(tmp_path):
    """The schema auto-migrates, so an old db must open without error."""
    path = str(tmp_path / "old.db")
    Inventory(path)                        # creates whatever the current model says
    inv = Inventory(path)                  # reopening must be a no-op, not a crash
    inv.upsert_port(Port(master_mac="bb", port=2, serial="X1"))
    assert inv.list_ports("bb")[0].serial == "X1"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_inventory_identity.py -v`
Expected: FAIL — `TypeError: Port.__init__() got an unexpected keyword argument 'vendor_id'`

- [ ] **Step 3: Write the implementation**

Add to both `PortInfo` and `Port` in `iolink/models.py`:

```python
    vendor_id: Optional[int] = None
    device_id: Optional[int] = None
    vendor_name: str = ""
    product_name: str = ""
    serial: str = ""
    hw_rev: str = ""
    fw_rev: str = ""
```

and to `Port` only:

```python
    identity_read_at: str = ""
    identity_confirmed_at: str = ""
```

In `iolink/inventory.py`, extend `_PORT_INT_COLS` so the two ID columns are stored
as INTEGER rather than TEXT:

```python
_PORT_INT_COLS = ("port", "name_written", "unit_written",
                  "invert", "debounce_ms", "hold_time_ms", "phys_port",
                  "vendor_id", "device_id")
```

and in `list_ports`, coerce them alongside the existing int coercions:

```python
            for c in ("debounce_ms", "hold_time_ms", "phys_port",
                      "vendor_id", "device_id"):
                d[c] = None if d[c] is None else int(d[c])
            for c in ("value", "pin", "vendor_name", "product_name", "serial",
                      "hw_rev", "fw_rev", "identity_read_at",
                      "identity_confirmed_at"):
                if d.get(c) is None:
                    d[c] = ""
```

In `iolink/ports.py:49-57`, identity is **cached, not live** — carry it from the
stored row when building each `Port`:

```python
            p = Port(master_mac=mac, port=pi.port,
                     connected_device=pi.connected_device, mode=pi.mode,
                     name=s.name if s else pi.name,
                     unit=s.unit if s else pi.unit,
                     name_written=s.name_written if s else False,
                     unit_written=s.unit_written if s else False,
                     value=pi.value, invert=pi.invert, debounce_ms=pi.debounce_ms,
                     hold_time_ms=pi.hold_time_ms, hold_level=pi.hold_level,
                     pin=pi.pin, phys_port=pi.phys_port,
                     vendor_id=s.vendor_id if s else None,
                     device_id=s.device_id if s else None,
                     vendor_name=s.vendor_name if s else "",
                     product_name=s.product_name if s else "",
                     serial=s.serial if s else "",
                     hw_rev=s.hw_rev if s else "",
                     fw_rev=s.fw_rev if s else "",
                     identity_read_at=s.identity_read_at if s else "",
                     identity_confirmed_at=s.identity_confirmed_at if s else "")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: all pass. `tests/test_ports.py` must still pass — a port read with no
stored identity yields empty strings and `None`, which is the intended default.

- [ ] **Step 5: Commit**

```bash
git add iolink/models.py iolink/inventory.py iolink/ports.py tests/test_inventory_identity.py && git commit -m "feat(model): persist sensor identity per port"
```

---

### Task 5: IdentityService — read, two sources, swap detection

**Files:**
- Create: `iolink/identity.py`
- Test: `tests/test_identity_service.py`

**Interfaces:**
- Consumes: `iolink.isdu`, driver `read_isdu`, driver `capabilities()`, `Inventory.list_ports` / `upsert_port`.
- Produces: `SensorIdentity` dataclass; `IdentityError(status)`; `IdentityService(inventory, driver_lookup, now=...)` with `refresh(mac) -> list[dict]`, `cached(mac) -> list[dict]`, `confirm(mac, port) -> dict`. Each returned dict is the port's identity plus `swap: "" | "replaced" | "removed"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_identity_service.py
import pytest

from iolink.identity import IdentityService, IdentityError
from iolink.inventory import Inventory
from iolink.models import Master, Port, PortInfo


class FakeDriver:
    """A master with two IO-Link ports and one DI port."""

    def __init__(self, leaves=None, isdu=None, caps=None):
        self.leaves = leaves or {}
        self.isdu = isdu or {}
        self.isdu_reads = []
        self._caps = caps or {"can_read_isdu": True}

    def capabilities(self):
        return self._caps

    def read_ports(self, ip):
        return [PortInfo(port=1, mode="IO-Link"),
                PortInfo(port=2, mode="DI"),
                PortInfo(port=3, mode="IO-Link")]

    def read_leaf(self, ip, port, leaf):
        return self.leaves.get((port, leaf))

    def read_isdu(self, ip, port, index, subindex=0):
        self.isdu_reads.append((port, index))
        return self.isdu.get((port, index), b"")


def _svc(tmp_path, drv):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="aa", classification="confirmed_master",
                      driver="ifm", ip="10.0.0.1", port_count=3))
    return IdentityService(inv, lambda name, ip: drv,
                           now=lambda: "2026-07-29T10:00:00Z"), inv


def test_refresh_skips_ports_that_are_not_iolink(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"S1", (3, 0x15): b"S3"})
    svc, _ = _svc(tmp_path, drv)
    out = svc.refresh("aa")
    assert {r["port"] for r in out} == {1, 3}
    assert all(port in (1, 3) for port, _ in drv.isdu_reads)


def test_refresh_prefers_master_leaves_over_isdu(tmp_path):
    drv = FakeDriver(
        leaves={(1, "vendorid"): 310, (1, "deviceid"): 1234,
                (1, "productname"): "PN7070", (1, "serialnumber"): "000224"},
        isdu={(1, 0x12): b"WRONG", (1, 0x15): b"WRONG"})
    svc, _ = _svc(tmp_path, drv)
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["vendor_id"] == 310
    assert got["product_name"] == "PN7070"
    assert got["serial"] == "000224"
    assert (1, 0x12) not in drv.isdu_reads     # leaf answered; no ISDU needed


def test_refresh_falls_back_to_isdu_when_leaves_are_absent(tmp_path):
    drv = FakeDriver(isdu={(1, 0x10): b"ifm", (1, 0x12): b"PN7070",
                           (1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["vendor_name"] == "ifm"
    assert got["serial"] == "000224"
    assert got["vendor_id"] is None            # not ISDU-addressable; honest gap


def test_first_read_sets_the_baseline_without_flagging(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["swap"] == ""
    assert inv.list_ports("aa")[0].serial == "000224"


def test_changed_serial_is_flagged_as_replaced(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    drv.isdu[(1, 0x15)] = b"000891"
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["swap"] == "replaced"
    assert got["previous_serial"] == "000224"


def test_emptied_serial_is_removed_not_replaced(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, _ = _svc(tmp_path, drv)
    svc.refresh("aa")
    drv.isdu[(1, 0x15)] = b""
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["swap"] == "removed"


def test_a_failed_read_never_flags_a_swap(tmp_path):
    """A transport failure is not evidence that the sensor changed."""
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")

    def boom(ip, port, index, subindex=0):
        raise RuntimeError("unreachable_timeout")

    drv.read_isdu = boom
    got = [r for r in svc.refresh("aa") if r["port"] == 1][0]
    assert got["swap"] == ""
    assert got["error"] == "read_failed"
    assert inv.list_ports("aa")[0].serial == "000224"   # baseline untouched


def test_confirm_updates_the_baseline_and_nothing_else(tmp_path):
    drv = FakeDriver(isdu={(1, 0x15): b"000224"})
    svc, inv = _svc(tmp_path, drv)
    svc.refresh("aa")
    stored = inv.list_ports("aa")[0]
    stored.name, stored.unit = "Cuve 3", "bar"
    inv.upsert_port(stored)
    drv.isdu[(1, 0x15)] = b"000891"
    svc.refresh("aa")

    svc.confirm("aa", 1)
    after = inv.list_ports("aa")[0]
    assert after.serial == "000891"
    assert after.identity_confirmed_at == "2026-07-29T10:00:00Z"
    assert after.name == "Cuve 3"          # untouched
    assert after.unit == "bar"             # untouched


def test_refresh_refuses_a_driver_without_isdu(tmp_path):
    drv = FakeDriver(caps={"can_read_isdu": False})
    svc, _ = _svc(tmp_path, drv)
    with pytest.raises(IdentityError) as exc:
        svc.refresh("aa")
    assert exc.value.status == "isdu_unsupported"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_identity_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iolink.identity'`

- [ ] **Step 3: Write the implementation**

```python
# iolink/identity.py
"""Sensor identity: what is physically plugged into each IO-Link port.

Identity is cached in the ports table rather than read on every page load.
The stored copy is not only a cache — it is the baseline that makes sensor-swap
detection possible.
"""
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timezone

from iolink import isdu
from iolink.inventory import Inventory

logger = logging.getLogger(__name__)

# Master tree leaves, tried before ISDU: cheaper, and the only way to get
# vendor/device ID, which are not in the ISDU address space at all.
_LEAF_FIELDS = {"vendorid": "vendor_id", "deviceid": "device_id",
                "productname": "product_name", "serialnumber": "serial"}


class IdentityError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


@dataclass
class SensorIdentity:
    vendor_id: int | None = None
    device_id: int | None = None
    vendor_name: str = ""
    product_name: str = ""
    serial: str = ""
    hw_rev: str = ""
    fw_rev: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class IdentityService:
    def __init__(self, inventory: Inventory, driver_lookup, now=_utc_now):
        self._inv = inventory
        self._lookup = driver_lookup
        self._now = now

    def _master(self, mac: str):
        m = self._inv.get(mac)
        if m is None:
            raise IdentityError("not_found")
        if not m.ip:
            raise IdentityError("no_ip")
        return m

    def cached(self, mac: str) -> list[dict]:
        self._master(mac)
        return [self._as_row(p) for p in self._inv.list_ports(mac)
                if p.serial or p.product_name]

    def refresh(self, mac: str) -> list[dict]:
        m = self._master(mac)
        drv = self._lookup(m.driver, m.ip)
        if not drv.capabilities().get("can_read_isdu"):
            raise IdentityError("isdu_unsupported")

        stored = {p.port: p for p in self._inv.list_ports(mac)}
        out = []
        for pi in drv.read_ports(m.ip):
            # Only an IO-Link port can answer. Skipping the rest is what keeps
            # a mixed master from paying six requests per dead port.
            if pi.mode != "IO-Link":
                continue
            prev = stored.get(pi.port)
            try:
                ident = self._read_one(drv, m.ip, pi.port)
            except Exception as exc:
                logger.warning("identity read failed on %s port %s: %s",
                               mac, pi.port, exc)
                row = self._as_row(prev) if prev else {"port": pi.port}
                row.update({"port": pi.port, "swap": "", "error": "read_failed"})
                out.append(row)
                continue
            out.append(self._merge(mac, pi.port, prev, ident))
        return out

    def confirm(self, mac: str, port: int) -> dict:
        self._master(mac)
        stored = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        if stored is None:
            raise IdentityError("not_found")
        # The pending identity was already written by refresh(); confirming only
        # records that a human accepted it. Name, unit and mode are untouched by
        # design: a replacement sensor measures the same thing in the same place.
        stored.identity_confirmed_at = self._now()
        self._inv.upsert_port(stored)
        return self._as_row(stored)

    def _read_one(self, drv, ip: str, port: int) -> SensorIdentity:
        ident = SensorIdentity()
        read_leaf = getattr(drv, "read_leaf", None)
        for leaf, field in _LEAF_FIELDS.items():
            if read_leaf is None:
                break
            val = read_leaf(ip, port, leaf)
            if val in (None, ""):
                continue
            if field in ("vendor_id", "device_id"):
                try:
                    setattr(ident, field, int(val))
                except (TypeError, ValueError):
                    pass
            else:
                setattr(ident, field, str(val))
        for index, field in isdu.STANDARD_INDICES.items():
            if getattr(ident, field):
                continue                    # a leaf already answered this one
            setattr(ident, field,
                    isdu.decode_string(drv.read_isdu(ip, port, index)))
        return ident

    def _merge(self, mac: str, port: int, prev, ident: SensorIdentity) -> dict:
        prev_serial = prev.serial if prev else ""
        swap = ""
        if prev_serial and ident.serial != prev_serial:
            swap = "removed" if not ident.serial else "replaced"

        row = prev if prev is not None else _blank_port(mac, port)
        for key, val in asdict(ident).items():
            setattr(row, key, val)
        row.identity_read_at = self._now()
        if not prev_serial:
            # First ever read: this IS the baseline, not a change.
            row.identity_confirmed_at = self._now()
        self._inv.upsert_port(row)

        out = self._as_row(row)
        out["swap"] = swap
        if swap:
            out["previous_serial"] = prev_serial
        return out

    @staticmethod
    def _as_row(p) -> dict:
        return {"port": p.port, "vendor_id": p.vendor_id, "device_id": p.device_id,
                "vendor_name": p.vendor_name, "product_name": p.product_name,
                "serial": p.serial, "hw_rev": p.hw_rev, "fw_rev": p.fw_rev,
                "identity_read_at": p.identity_read_at,
                "identity_confirmed_at": p.identity_confirmed_at,
                "swap": "", "error": ""}


def _blank_port(mac: str, port: int):
    from iolink.models import Port
    return Port(master_mac=mac, port=port)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_identity_service.py -v`
Expected: 9 passed

**Note on `read_leaf`:** no driver implements it yet — `getattr` returns `None` and
the service falls through to ISDU. Task 8 adds it to `IfmDriver` once the AL1590
confirms the leaves exist. The fallback path is correct and shippable on its own.

- [ ] **Step 5: Commit**

```bash
git add iolink/identity.py tests/test_identity_service.py && git commit -m "feat(identity): cached sensor identity with swap detection"
```

---

### Task 6: Identity API endpoints

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_identity.py`

**Interfaces:**
- Consumes: `IdentityService`, `IdentityError`.
- Produces: `GET /api/masters/{mac}/identity`, `POST /api/masters/{mac}/identity/refresh`, `POST /api/masters/{mac}/ports/{port}/identity/confirm`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_api_identity.py
from fastapi.testclient import TestClient


def test_refresh_returns_identity_rows(identity_client):
    client, drv = identity_client
    r = client.post("/api/masters/aa/identity/refresh")
    assert r.status_code == 200
    assert r.json()[0]["serial"] == "000224"


def test_refresh_maps_unsupported_driver_to_501(identity_client):
    client, drv = identity_client
    drv._caps = {"can_read_isdu": False}
    r = client.post("/api/masters/aa/identity/refresh")
    assert r.status_code == 501
    assert r.json()["detail"] == "isdu_unsupported"


def test_unknown_master_is_404(identity_client):
    client, _ = identity_client
    assert client.post("/api/masters/zz/identity/refresh").status_code == 404


def test_confirm_returns_the_updated_row(identity_client):
    client, drv = identity_client
    client.post("/api/masters/aa/identity/refresh")
    drv.isdu[(1, 0x15)] = b"000891"
    client.post("/api/masters/aa/identity/refresh")
    r = client.post("/api/masters/aa/ports/1/identity/confirm")
    assert r.status_code == 200
    assert r.json()["serial"] == "000891"
    assert r.json()["identity_confirmed_at"]


def test_cached_get_does_not_touch_the_device(identity_client):
    client, drv = identity_client
    client.post("/api/masters/aa/identity/refresh")
    before = len(drv.isdu_reads)
    r = client.get("/api/masters/aa/identity")
    assert r.status_code == 200
    assert len(drv.isdu_reads) == before
```

Add an `identity_client` fixture to `tests/conftest.py`, reusing whatever
app-construction helper the existing API tests use. Read `tests/test_api.py` first
and follow its fixture style rather than inventing a new one; the fixture must
build the app with a `FakeDriver` (from `tests/test_identity_service.py`, import it
or move it to `conftest.py`) and a master `aa` at `10.0.0.1` already in inventory.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_identity.py -v`
Expected: FAIL — 404 on every route (they do not exist yet)

- [ ] **Step 3: Write the implementation**

In `iolink/api.py`, import `IdentityService, IdentityError` from `iolink.identity`,
construct `identity_svc = IdentityService(inventory, driver_lookup)` next to where
`PortService` is constructed, and add:

```python
    _IDENTITY_STATUS = {"not_found": 404, "no_ip": 409, "isdu_unsupported": 501}

    def _identity_fail(exc: IdentityError):
        raise HTTPException(status_code=_IDENTITY_STATUS.get(exc.status, 502),
                            detail=exc.status)

    @app.get("/api/masters/{mac}/identity")
    def get_identity(mac: str):
        try:
            return identity_svc.cached(mac)
        except IdentityError as exc:
            _identity_fail(exc)

    @app.post("/api/masters/{mac}/identity/refresh")
    def refresh_identity(mac: str):
        try:
            return identity_svc.refresh(mac)
        except IdentityError as exc:
            _identity_fail(exc)
        except DriverError as exc:
            raise HTTPException(status_code=502, detail=exc.status)

    @app.post("/api/masters/{mac}/ports/{port}/identity/confirm")
    def confirm_identity(mac: str, port: int):
        try:
            return identity_svc.confirm(mac, port)
        except IdentityError as exc:
            _identity_fail(exc)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add iolink/api.py tests/test_api_identity.py tests/conftest.py && git commit -m "feat(api): identity read, refresh and swap confirm endpoints"
```

---

### Task 7: Expert ISDU API with the safety model

**Files:**
- Modify: `iolink/api.py`
- Create: `iolink/isdu_service.py`
- Test: `tests/test_api_isdu.py`

**Interfaces:**
- Consumes: driver `read_isdu`/`write_isdu`, `iolink.isdu`.
- Produces: `IsduService(inventory, driver_lookup)` with `read(mac, port, index, subindex) -> dict` and `write(mac, port, index, subindex, value_hex, confirm_hex) -> dict`; `IsduError(status)`; routes `POST` and `PUT /api/masters/{mac}/ports/{port}/isdu`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_api_isdu.py
def test_read_returns_hex_and_decoded_text(isdu_client):
    client, drv = isdu_client
    drv.isdu[(1, 0x12)] = b"PN7070"
    r = client.post("/api/masters/aa/ports/1/isdu",
                    json={"index": 18, "subindex": 0})
    assert r.status_code == 200
    assert r.json()["value"] == "504E37303730"
    assert r.json()["text"] == "PN7070"


def test_write_requires_a_matching_confirm(isdu_client):
    client, _ = isdu_client
    r = client.put("/api/masters/aa/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "0BB8", "confirm": "0BB9"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_confirm_mismatch"


def test_write_reads_back_and_returns_what_the_device_holds(isdu_client):
    client, drv = isdu_client
    r = client.put("/api/masters/aa/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "0BB8", "confirm": "0BB8"})
    assert r.status_code == 200
    assert r.json()["readback"] == "0BB8"


def test_system_command_write_is_refused_by_the_server(isdu_client):
    client, drv = isdu_client
    r = client.put("/api/masters/aa/ports/1/isdu",
                   json={"index": 2, "subindex": 0,
                         "value": "80", "confirm": "80"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_index_forbidden"
    assert drv.writes == []            # nothing reached the device


def test_system_command_read_is_allowed(isdu_client):
    client, _ = isdu_client
    assert client.post("/api/masters/aa/ports/1/isdu",
                       json={"index": 2, "subindex": 0}).status_code == 200


def test_bad_hex_is_rejected_before_the_device(isdu_client):
    client, drv = isdu_client
    r = client.put("/api/masters/aa/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "ZZ", "confirm": "ZZ"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_bad_hex"
    assert drv.writes == []


def test_unsupported_driver_is_501(isdu_client):
    client, drv = isdu_client
    drv._caps = {"can_read_isdu": False, "can_write_isdu": False}
    r = client.post("/api/masters/aa/ports/1/isdu",
                    json={"index": 18, "subindex": 0})
    assert r.status_code == 501
```

Extend the `FakeDriver` used by the fixtures with a `writes` list and a
`write_isdu` that appends to it and stores into `self.isdu` so the read-back works.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_isdu.py -v`
Expected: FAIL — 404 on every route

- [ ] **Step 3: Write the implementation**

```python
# iolink/isdu_service.py
"""Expert-mode acyclic parameter access.

Every guard here is server-side on purpose: a check that only exists in the
frontend is not a guard, and this endpoint writes to live equipment.
"""
from iolink import isdu
from iolink.inventory import Inventory


class IsduError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class IsduService:
    def __init__(self, inventory: Inventory, driver_lookup):
        self._inv = inventory
        self._lookup = driver_lookup

    def _driver(self, mac: str, need_write: bool):
        m = self._inv.get(mac)
        if m is None:
            raise IsduError("not_found")
        if not m.ip:
            raise IsduError("no_ip")
        drv = self._lookup(m.driver, m.ip)
        cap = "can_write_isdu" if need_write else "can_read_isdu"
        if not drv.capabilities().get(cap):
            raise IsduError("isdu_unsupported")
        return m, drv

    def read(self, mac: str, port: int, index: int, subindex: int = 0) -> dict:
        m, drv = self._driver(mac, need_write=False)
        raw = drv.read_isdu(m.ip, port, index, subindex)
        return {"index": index, "subindex": subindex,
                "value": isdu.bytes_to_hex(raw),
                "text": isdu.decode_string(raw),
                "uint": isdu.decode_uint(raw)}

    def write(self, mac: str, port: int, index: int, subindex: int,
              value_hex: str, confirm_hex: str) -> dict:
        # Order matters: reject on cheap, local grounds before touching a device.
        if index == isdu.SYSTEM_COMMAND:
            raise IsduError("isdu_index_forbidden")
        if value_hex.strip().upper() != confirm_hex.strip().upper():
            raise IsduError("isdu_confirm_mismatch")
        try:
            raw = isdu.hex_to_bytes(value_hex.strip())
        except ValueError:
            raise IsduError("isdu_bad_hex")

        m, drv = self._driver(mac, need_write=True)
        drv.write_isdu(m.ip, port, index, subindex, raw)

        # A 200 on the write proves the master accepted the frame, not that the
        # sensor stored the value. Only a read-back does.
        try:
            back = drv.read_isdu(m.ip, port, index, subindex)
            readback = isdu.bytes_to_hex(back)
            status = "ok" if readback == isdu.bytes_to_hex(raw) else "differs"
        except Exception:
            readback, status = None, "unsupported"
        return {"index": index, "subindex": subindex,
                "written": isdu.bytes_to_hex(raw),
                "readback": readback, "readback_status": status}
```

In `iolink/api.py` add the request model and routes:

```python
class IsduReadRequest(BaseModel):
    index: int
    subindex: int = 0


class IsduWriteRequest(BaseModel):
    index: int
    subindex: int = 0
    value: str
    # Must repeat `value` exactly. This is what makes the frontend's
    # confirmation dialog meaningful rather than decorative.
    confirm: str
```

```python
    _ISDU_STATUS = {"not_found": 404, "no_ip": 409, "isdu_unsupported": 501,
                    "isdu_index_forbidden": 422, "isdu_confirm_mismatch": 422,
                    "isdu_bad_hex": 422}

    @app.post("/api/masters/{mac}/ports/{port}/isdu")
    def read_isdu(mac: str, port: int, req: IsduReadRequest):
        try:
            return isdu_svc.read(mac, port, req.index, req.subindex)
        except IsduError as exc:
            raise HTTPException(status_code=_ISDU_STATUS.get(exc.status, 502),
                                detail=exc.status)
        except DriverError as exc:
            raise HTTPException(status_code=502, detail=exc.status)

    @app.put("/api/masters/{mac}/ports/{port}/isdu")
    def write_isdu(mac: str, port: int, req: IsduWriteRequest):
        try:
            return isdu_svc.write(mac, port, req.index, req.subindex,
                                  req.value, req.confirm)
        except IsduError as exc:
            raise HTTPException(status_code=_ISDU_STATUS.get(exc.status, 502),
                                detail=exc.status)
        except DriverError as exc:
            raise HTTPException(status_code=502, detail=exc.status)
```

with `isdu_svc = IsduService(inventory, driver_lookup)` constructed alongside the
other services.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add iolink/isdu_service.py iolink/api.py tests/test_api_isdu.py && git commit -m "feat(api): expert ISDU access with server-side guards"
```

---

### Task 8: Master tree leaves on IfmDriver (hardware-informed)

**Files:**
- Modify: `iolink/vendors/ifm.py`, `iolink/vendors/auto.py`
- Test: `tests/test_ifm_driver_isdu.py` (extend)

**Interfaces:**
- Consumes: nothing new.
- Produces: `read_leaf(ip, port, leaf) -> str | int | None` on both drivers, where `leaf` is one of `vendorid`, `deviceid`, `productname`, `serialnumber`.

**Do this task AFTER hardware verification step 2 in Task 11.** If the AL1590 turns out not to expose these leaves, skip this task entirely — the ISDU fallback already works and is tested. Record the finding in `JOURNAL.md` either way.

- [ ] **Step 1: Write the failing test**

```python
def test_read_leaf_returns_none_for_an_absent_leaf():
    drv, _ = _driver()
    assert drv.read_leaf("10.0.0.1", 1, "vendorid") in (None, "")


def test_read_leaf_reads_the_iolinkdevice_branch():
    drv, client = _driver({
        "/iolinkmaster/port[1]/iolinkdevice/vendorid/getdata":
            {"data": {"value": 310}}})
    assert drv.read_leaf("10.0.0.1", 1, "vendorid") == 310
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python.exe -m pytest tests/test_ifm_driver_isdu.py -v`
Expected: FAIL — `AttributeError: ... has no attribute 'read_leaf'`

- [ ] **Step 3: Implement**

```python
    def read_leaf(self, ip: str, port: int, leaf: str):
        """Identity straight from the master's own tree. Cheaper than ISDU, and
        the only source for vendor/device ID, which are not ISDU-addressable."""
        from iolink.vendors.base import DriverError
        try:
            res = self._req(
                ip, f"/iolinkmaster/port[{port}]/iolinkdevice/{leaf}/getdata")
        except DriverError as exc:
            if exc.status.startswith("unreachable"):
                raise
            return None            # device answered; this leaf isn't there
        return (res.get("data") or {}).get("value")
```

Add the equivalent to `AutoDriver`, reusing its existing `_get` helper, which
already implements this exact absent-vs-unreachable distinction (`auto.py:58-66`).

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: all pass. `test_refresh_prefers_master_leaves_over_isdu` in
`tests/test_identity_service.py` now exercises a real code path.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/ tests/test_ifm_driver_isdu.py && git commit -m "feat(ifm): read identity from master tree leaves before ISDU"
```

---

### Task 9: Frontend — identity column and swap badge

**Files:**
- Create: `frontend/src/components/SensorIdentity.jsx`
- Modify: `frontend/src/components/PortsModal.jsx` (or the current ports view — check the filename first), `frontend/src/styles.css`
- Test: `frontend/src/components/SensorIdentity.test.jsx`

**Interfaces:**
- Consumes: identity rows from `GET /api/masters/{mac}/identity` and `POST .../identity/refresh`.
- Produces: `<SensorIdentity row={...} onConfirm={fn} />`.

- [ ] **Step 1: Write the failing test**

```jsx
// frontend/src/components/SensorIdentity.test.jsx
import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import SensorIdentity from "./SensorIdentity";

describe("SensorIdentity", () => {
  it("shows the product name and a short serial", () => {
    render(<SensorIdentity row={{ port: 1, product_name: "PN7070",
                                  serial: "000224320402", swap: "" }} />);
    expect(screen.getByText("PN7070")).toBeInTheDocument();
    expect(screen.getByText(/320402/)).toBeInTheDocument();
  });

  it("flags a replaced sensor and offers a confirm", () => {
    const onConfirm = vi.fn();
    render(<SensorIdentity onConfirm={onConfirm}
      row={{ port: 1, product_name: "PN7070", serial: "000891",
             previous_serial: "000224", swap: "replaced" }} />);
    expect(screen.getByText(/remplacé/i)).toBeInTheDocument();
    expect(screen.getByText(/000224/)).toBeInTheDocument();
  });

  it("distinguishes a removed sensor from a replaced one", () => {
    render(<SensorIdentity row={{ port: 1, serial: "", previous_serial: "000224",
                                  swap: "removed" }} />);
    expect(screen.getByText(/retiré/i)).toBeInTheDocument();
  });

  it("renders nothing for a port with no identity", () => {
    const { container } = render(<SensorIdentity row={{ port: 1, serial: "" }} />);
    expect(container.textContent.trim()).toBe("—");
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run (in `frontend/`): `npm test -- SensorIdentity`
Expected: FAIL — cannot resolve `./SensorIdentity`

- [ ] **Step 3: Implement**

```jsx
// frontend/src/components/SensorIdentity.jsx
const SWAP_LABEL = {
  replaced: "Capteur remplacé",
  removed: "Capteur retiré",
};

function shortSerial(serial) {
  return serial.length > 6 ? `…${serial.slice(-6)}` : serial;
}

export default function SensorIdentity({ row, onConfirm }) {
  if (!row || (!row.serial && !row.product_name && !row.swap)) return <>—</>;

  const title = [row.vendor_name, row.product_name, row.serial,
                 row.hw_rev && `HW ${row.hw_rev}`, row.fw_rev && `FW ${row.fw_rev}`]
    .filter(Boolean).join(" · ");

  return (
    <div className="sensor-identity" title={title}>
      <span className="sensor-name">{row.product_name || "—"}</span>
      {row.serial && <span className="mono sensor-serial">{shortSerial(row.serial)}</span>}
      {row.swap && (
        <div className="swap-badge">
          <strong>{SWAP_LABEL[row.swap]}</strong>
          {row.previous_serial && (
            <span className="mono"> {row.previous_serial} → {row.serial || "∅"}</span>
          )}
          {onConfirm && (
            <button type="button" className="btn-mini"
                    onClick={() => onConfirm(row.port)}>Confirmer</button>
          )}
        </div>
      )}
    </div>
  );
}
```

Add to `frontend/src/styles.css`, following the existing badge conventions:

```css
.sensor-identity { display: flex; flex-direction: column; gap: 2px; }
.sensor-name { font-weight: 600; }
.sensor-serial { font-size: 12px; opacity: .7; }
.swap-badge {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  margin-top: 4px; padding: 4px 8px; border-radius: 6px;
  background: #FFF4E5; color: #8A5300; font-size: 12px;
}
@media (prefers-color-scheme: dark) {
  .swap-badge { background: #3A2A10; color: #FFCE7A; }
}
```

Wire it into the ports view: a "Capteur" column rendering `<SensorIdentity>`, a
**"Rafraîchir l'identité"** button on the master that calls the refresh endpoint
and shows the existing `.busy-hint` while in flight, and an `onConfirm` handler
posting to the confirm endpoint then reloading.

- [ ] **Step 4: Run to verify it passes**

Run (in `frontend/`): `npm test && npm run build`
Expected: all tests pass, build succeeds

- [ ] **Step 5: Commit**

```bash
git add frontend/src && git commit -m "feat(ui): sensor identity column and swap badge"
```

---

### Task 10: Frontend — expert ISDU panel

**Files:**
- Create: `frontend/src/components/IsduPanel.jsx`, `frontend/src/components/IsduPanel.test.jsx`
- Modify: the ports view, `frontend/src/styles.css`

**Interfaces:**
- Consumes: `POST` / `PUT /api/masters/{mac}/ports/{port}/isdu`.
- Produces: `<IsduPanel mac={} port={} caps={} />`.

- [ ] **Step 1: Write the failing test**

```jsx
// frontend/src/components/IsduPanel.test.jsx
import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import IsduPanel from "./IsduPanel";

describe("IsduPanel", () => {
  it("is hidden when the driver cannot do ISDU", () => {
    const { container } = render(
      <IsduPanel mac="aa" port={1} caps={{ can_read_isdu: false }} />);
    expect(container.textContent.trim()).toBe("");
  });

  it("disables write until the confirm field matches", () => {
    render(<IsduPanel mac="aa" port={1}
                      caps={{ can_read_isdu: true, can_write_isdu: true }} />);
    expect(screen.getByRole("button", { name: /écrire/i })).toBeDisabled();
  });

  it("does not offer write when the driver is read-only", () => {
    render(<IsduPanel mac="aa" port={1}
                      caps={{ can_read_isdu: true, can_write_isdu: false }} />);
    expect(screen.queryByRole("button", { name: /écrire/i })).toBeNull();
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run (in `frontend/`): `npm test -- IsduPanel`
Expected: FAIL — cannot resolve `./IsduPanel`

- [ ] **Step 3: Implement**

Build a collapsed `<details>` panel titled **"Accès expert (ISDU)"**, rendered only
when `caps.can_read_isdu`. It holds index / subindex number inputs and a read
button showing hex, decoded text and the unsigned value; and — only when
`caps.can_write_isdu` — a value field, a confirm field, and an **Écrire** button
disabled until the two match and both are non-empty.

Server errors are displayed verbatim from the response `detail`. Do **not** map
them to friendly guesses in the client: `isdu_index_forbidden` and
`isdu_bad_hex` are already precise, and inventing a nicer message is how the
"config réseau verrouillée" bug happened. Prefix the panel with a short warning
line: *"Écriture directe sur un appareil en service. Vérifiez l'index."*

- [ ] **Step 4: Run to verify it passes**

Run (in `frontend/`): `npm test && npm run build`
Expected: all pass, build succeeds

- [ ] **Step 5: Commit**

```bash
git add frontend/src && git commit -m "feat(ui): expert ISDU panel"
```

---

### Task 11: Hardware verification

**Files:** none — this task produces a `JOURNAL.md` entry.

**Blocked on:** the AL1590 answering, and an IO-Link sensor on the bench. Steps 3–6
cannot start before the sensor arrives. Steps 1–2 can be done as soon as the
AL1590 is back.

- [ ] **Step 1: Bring the AL1590 back**

It is recorded at `192.168.1.12` and not answering. Confirm with:

```bash
curl -s -X POST http://192.168.1.12/ -d "{\"code\":\"request\",\"cid\":1,\"adr\":\"/deviceinfo/productcode/getdata\"}"
```

If it does not answer, check cabling and the PC NIC address before assuming a
device fault. Record the outcome in `JOURNAL.md`.

- [ ] **Step 2: Determine which identity source it offers**

```bash
curl -s -X POST http://192.168.1.12/ -d "{\"code\":\"request\",\"cid\":1,\"adr\":\"gettree\"}" > tree.json
```

Search the tree for `vendorid`, `deviceid`, `serialnumber` under
`iolinkmaster/port[N]/iolinkdevice/`. **This decides whether Task 8 is done or
skipped.** Record the answer in `JOURNAL.md` and in §13 of the spec.

- [ ] **Step 3: Read a real sensor's identity**

With the sensor plugged in, run the app and `POST /api/masters/{mac}/identity/refresh`.
Confirm `serial` is non-empty and identical across two consecutive refreshes.
An unstable serial means the decode is wrong — stop and fix before proceeding.

- [ ] **Step 4: Round-trip the application-specific tag**

Set a port name through the normal UI, re-read, confirm it comes back. This proves
the generic `write_isdu` path did not regress the behaviour that worked before.

- [ ] **Step 5: Verify swap detection on real hardware**

Unplug the sensor, refresh → expect `swap: "removed"`. Plug it back, refresh →
expect `swap: "replaced"` back to the original serial. Confirm, and check the port
name and unit are unchanged. If a second sensor is available, use it instead for a
truer test.

- [ ] **Step 6: Negative test on the AL4042**

Add the AL4042 (192.168.1.25) and confirm `can_read_isdu` is false, no identity
column appears, no expert panel appears, and `POST .../identity/refresh` returns
`501`.

- [ ] **Step 7: Record and commit**

Append a dated entry to `JOURNAL.md` (newest first) covering: which identity source
the AL1590 offers, the real sensor's identity values, whether Task 8 was done or
skipped, and anything that behaved differently from this plan.

```bash
git add JOURNAL.md docs/superpowers/specs/ && git commit -m "docs: record IO-Link identity hardware verification"
```

---

## Notes for the implementer

- **Run the full suite after every task**, not just the new file. The baseline is
  168 backend passed / 2 skipped and 29 frontend passed; anything lower is a
  regression to investigate, not to accept.
- **The server caches Python.** After editing backend code, restart the preview
  server before retesting by hand — a stale process has cost hours on this project
  before.
- **The browser caches `index.html`.** After `npm run build`, force-reload before
  concluding a UI change did not work.
- **Do not push.** Commit locally; Hicham decides when to push.
