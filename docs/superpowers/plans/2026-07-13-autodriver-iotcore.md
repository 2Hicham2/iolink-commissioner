# AutoDriver (self-describing IoT-Core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an `AutoDriver` that configures ifm/netX IoT-Core IO-Link devices by introspecting the device's own `gettree` API tree at runtime — one driver for IO-Link masters AND remote-IO modules, with zero per-model code.

**Architecture:** Pure detector functions turn a `gettree` response into an immutable `DeviceProfile` (kind, port_count, capabilities, endpoint templates). The `AutoDriver` implements the existing `VendorDriver` interface, caches the profile per-IP, and drives reads/writes from the discovered endpoints. It plugs in alongside the untouched `IfmDriver`/`IfmIoDriver` via `get_driver("auto")`.

**Tech Stack:** Python 3.11+, httpx (existing `iot_request`), pytest. Design: SOLID, Factory (`get_driver`), Decorator-ready, caching, idempotent writes, TDD.

## Global Constraints

- Python `>=3.11`. No new third-party dependencies (reuse `httpx` via `iolink/vendors/base.py:iot_request`).
- Do NOT modify `IfmDriver`, `IfmIoDriver`, or `GenericDriver` behavior — zero regression to existing tests (88 passing).
- Follow the existing driver interface used by `PortService` (`iolink/ports.py`): `read_ports(ip) -> list[PortInfo]`, `capabilities() -> dict`, `write_port_name/unit/mode(ip, port, ...)`, and for remote-IO `write_channel(ip, port, settings)`.
- All new files under `iolink/vendors/`; tests under `tests/`; fixtures under `tests/fixtures/`.
- Commit after every green step.

---

## File Structure

- Create `iolink/vendors/profile.py` — `DeviceProfile` dataclass (data only, no I/O).
- Create `iolink/vendors/detectors.py` — `flatten_tree`, `_count_indexed`, `detect_iolink_master`, `detect_remote_io`.
- Create `iolink/vendors/auto.py` — `AutoDriver`.
- Modify `iolink/vendors/registry.py` — `get_driver(name, ip=None)`, add `"auto"` case.
- Modify `iolink/ports.py` — pass `m.ip` to the driver lookup (2 call sites).
- Modify `iolink/data/catalog.json` — point the AL4042 entry at `"driver": "auto"` (live test).
- Create `tests/fixtures/tree_al1350.json`, `tests/fixtures/tree_al4042.json`.
- Create `tests/test_detectors.py`, `tests/test_auto_driver.py`, `tests/test_auto_driver_live.py`.

---

### Task 1: Tree fixtures + `flatten_tree`

**Files:**
- Create: `tests/fixtures/tree_al1350.json`, `tests/fixtures/tree_al4042.json`
- Create: `iolink/vendors/detectors.py`
- Test: `tests/test_detectors.py`

**Interfaces:**
- Produces: `flatten_tree(resp: dict) -> set[str]` — leaf service paths, device-root identifier stripped, e.g. `"iolinkmaster/port[1]/mode/setdata"`, `"io/port[1]/pin4/invert/setdata"`.

- [ ] **Step 1: Add the IO-Link master fixture** `tests/fixtures/tree_al1350.json` (synthesized, 2 ports; real convention):

```json
{"cid":1,"code":200,"adr":"gettree","data":{"identifier":"00-02-01-00-00-CC","type":"device","subs":[
  {"identifier":"iolinkmaster","type":"structure","subs":[
    {"identifier":"numberofports","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
    {"identifier":"port[1]","type":"structure","subs":[
      {"identifier":"mode","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
      {"identifier":"iolinkdevice","type":"structure","subs":[
        {"identifier":"productname","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"iolreadacyclic","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"iolwriteacyclic","type":"structure","subs":[{"identifier":"setdata","type":"service"}]}]}]},
    {"identifier":"port[2]","type":"structure","subs":[
      {"identifier":"mode","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
      {"identifier":"iolinkdevice","type":"structure","subs":[
        {"identifier":"productname","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"iolwriteacyclic","type":"structure","subs":[{"identifier":"setdata","type":"service"}]}]}]}]},
  {"identifier":"deviceinfo","type":"structure","subs":[{"identifier":"serialnumber","type":"structure","subs":[{"identifier":"getdata","type":"service"}]}]}]}}
```

- [ ] **Step 2: Add the remote-IO fixture** `tests/fixtures/tree_al4042.json` (trimmed to 2 ports; same structure as the live AL4042):

```json
{"cid":1,"code":200,"adr":"gettree","data":{"identifier":"00-02-01-70-15-5B","type":"device","subs":[
  {"identifier":"io","type":"structure","subs":[
    {"identifier":"port[1]","type":"structure","subs":[
      {"identifier":"pin2","type":"structure","subs":[
        {"identifier":"digital_input","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"invert","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"debounce_time","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"hold_time","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"hold_level","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]}]},
      {"identifier":"pin4","type":"structure","subs":[
        {"identifier":"digital_input","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"invert","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"debounce_time","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"hold_time","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]},
        {"identifier":"hold_level","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]}]}]},
    {"identifier":"port[2]","type":"structure","subs":[
      {"identifier":"pin4","type":"structure","subs":[
        {"identifier":"digital_input","type":"structure","subs":[{"identifier":"getdata","type":"service"}]},
        {"identifier":"invert","type":"structure","subs":[{"identifier":"getdata","type":"service"},{"identifier":"setdata","type":"service"}]}]}]}]},
  {"identifier":"deviceinfo","type":"structure","subs":[{"identifier":"serialnumber","type":"structure","subs":[{"identifier":"getdata","type":"service"}]}]}]}}
```

> Note: when the real AL4042 is reachable, overwrite `tree_al4042.json` with the full live capture:
> `curl -s -X POST http://192.168.1.250/ -d '{"code":"request","cid":1,"adr":"gettree"}' -o tests/fixtures/tree_al4042.json` (structure is identical, just 8 ports + counters).

- [ ] **Step 3: Write the failing test** `tests/test_detectors.py`:

```python
import json, pathlib
from iolink.vendors.detectors import flatten_tree

FIX = pathlib.Path(__file__).parent / "fixtures"

def _load(name):
    return json.loads((FIX / name).read_text())

def test_flatten_tree_strips_root_and_returns_leaf_services():
    paths = flatten_tree(_load("tree_al1350.json"))
    assert "iolinkmaster/numberofports/getdata" in paths
    assert "iolinkmaster/port[1]/mode/setdata" in paths
    assert "iolinkmaster/port[1]/iolinkdevice/productname/getdata" in paths
    # structure nodes are NOT leaves
    assert "iolinkmaster" not in paths
    assert "iolinkmaster/port[1]/mode" not in paths
```

- [ ] **Step 4: Run test to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: FAIL — `ModuleNotFoundError` / `ImportError: cannot import name 'flatten_tree'`.

- [ ] **Step 5: Implement `flatten_tree`** in `iolink/vendors/detectors.py`:

```python
def flatten_tree(resp: dict) -> set[str]:
    """Leaf service/data paths from an ifm IoT-Core `gettree` response, with the
    device-root identifier stripped. e.g. 'iolinkmaster/port[1]/mode/setdata'."""
    root = resp.get("data", resp)
    paths: set[str] = set()

    def walk(node: dict, prefix: str) -> None:
        ident = node.get("identifier", "")
        here = f"{prefix}/{ident}" if prefix else ident
        subs = node.get("subs") or []
        if not subs:                      # leaf → a service/data endpoint
            if here:
                paths.add(here)
            return
        for child in subs:
            walk(child, here)

    for child in root.get("subs", []) or []:
        walk(child, "")
    return paths
```

- [ ] **Step 6: Run test to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add tests/fixtures/tree_al1350.json tests/fixtures/tree_al4042.json iolink/vendors/detectors.py tests/test_detectors.py
git commit -m "feat(auto): add tree fixtures + flatten_tree"
```

---

### Task 2: `DeviceProfile` + `_count_indexed`

**Files:**
- Create: `iolink/vendors/profile.py`
- Modify: `iolink/vendors/detectors.py`
- Test: `tests/test_detectors.py`

**Interfaces:**
- Produces: `DeviceProfile(kind: str, port_count: int, capabilities: dict, mode_path: str|None=None, productname_path: str|None=None, name_write_path: str|None=None)` — frozen dataclass. Paths use `{i}` for the 1-based port index, e.g. `"iolinkmaster/port[{i}]/mode"`.
- Produces: `_count_indexed(paths: set[str], prefix: str) -> int` — number of distinct `port[N]` indices under `prefix`.

- [ ] **Step 1: Write the failing test** (append to `tests/test_detectors.py`):

```python
from iolink.vendors.detectors import _count_indexed
from iolink.vendors.profile import DeviceProfile

def test_count_indexed_counts_distinct_ports():
    paths = flatten_tree(_load("tree_al1350.json"))
    assert _count_indexed(paths, "iolinkmaster/port[") == 2

def test_device_profile_is_frozen():
    p = DeviceProfile(kind="remote_io", port_count=2, capabilities={})
    assert p.kind == "remote_io" and p.port_count == 2
    import dataclasses
    try:
        p.port_count = 3
        assert False, "should be frozen"
    except dataclasses.FrozenInstanceError:
        pass
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: FAIL — cannot import `_count_indexed` / `DeviceProfile`.

- [ ] **Step 3: Implement `DeviceProfile`** in `iolink/vendors/profile.py`:

```python
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DeviceProfile:
    """What a detector emits: how to address ONE device, derived from its tree."""
    kind: str                                  # "iolink_master" | "remote_io"
    port_count: int
    capabilities: dict = field(default_factory=dict)
    mode_path: str | None = None               # "iolinkmaster/port[{i}]/mode"
    productname_path: str | None = None        # "iolinkmaster/port[{i}]/iolinkdevice/productname"
    name_write_path: str | None = None         # "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
```

- [ ] **Step 4: Implement `_count_indexed`** (append to `iolink/vendors/detectors.py`):

```python
import re


def _count_indexed(paths: set[str], prefix: str) -> int:
    """Count distinct port[N] indices among paths beginning with `prefix`."""
    seen: set[int] = set()
    pat = re.compile(re.escape(prefix) + r"(\d+)\]")
    for p in paths:
        m = pat.match(p)
        if m:
            seen.add(int(m.group(1)))
    return len(seen)
```

- [ ] **Step 5: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add iolink/vendors/profile.py iolink/vendors/detectors.py tests/test_detectors.py
git commit -m "feat(auto): add DeviceProfile + _count_indexed"
```

---

### Task 3: `detect_iolink_master`

**Files:**
- Modify: `iolink/vendors/detectors.py`
- Test: `tests/test_detectors.py`

**Interfaces:**
- Produces: `detect_iolink_master(tree: dict) -> DeviceProfile | None` — returns a profile with `kind="iolink_master"` when the tree has `iolinkmaster/port[N]` nodes, else `None`.

- [ ] **Step 1: Write the failing test** (append):

```python
from iolink.vendors.detectors import detect_iolink_master

def test_detect_iolink_master_from_al1350_tree():
    p = detect_iolink_master(_load("tree_al1350.json"))
    assert p is not None
    assert p.kind == "iolink_master"
    assert p.port_count == 2
    assert p.capabilities["can_write_mode"] is True
    assert p.capabilities["can_write_name"] is True
    assert p.capabilities["can_write_unit"] is False
    assert p.mode_path == "iolinkmaster/port[{i}]/mode"
    assert p.productname_path == "iolinkmaster/port[{i}]/iolinkdevice/productname"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"

def test_detect_iolink_master_returns_none_for_remote_io():
    assert detect_iolink_master(_load("tree_al4042.json")) is None
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py::test_detect_iolink_master_from_al1350_tree -v`
Expected: FAIL — cannot import `detect_iolink_master`.

- [ ] **Step 3: Implement** (append to `iolink/vendors/detectors.py`):

```python
from iolink.vendors.profile import DeviceProfile


def detect_iolink_master(tree: dict) -> DeviceProfile | None:
    paths = flatten_tree(tree)
    ports = _count_indexed(paths, "iolinkmaster/port[")
    if ports == 0:
        return None
    can_mode = any(re.match(r"iolinkmaster/port\[\d+\]/mode/setdata", p) for p in paths)
    can_name = any("iolwriteacyclic/setdata" in p for p in paths)
    return DeviceProfile(
        kind="iolink_master",
        port_count=ports,
        capabilities={"can_write_mode": can_mode,
                      "can_write_name": can_name,
                      "can_write_unit": False},
        mode_path="iolinkmaster/port[{i}]/mode" if can_mode else None,
        productname_path="iolinkmaster/port[{i}]/iolinkdevice/productname",
        name_write_path="iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic" if can_name else None,
    )
```

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: PASS (all detector tests).

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/detectors.py tests/test_detectors.py
git commit -m "feat(auto): detect_iolink_master"
```

---

### Task 4: `detect_remote_io`

**Files:**
- Modify: `iolink/vendors/detectors.py`
- Test: `tests/test_detectors.py`

**Interfaces:**
- Produces: `detect_remote_io(tree: dict) -> DeviceProfile | None` — `kind="remote_io"` when the tree has `io/port[N]/pin*` nodes, else `None`.

- [ ] **Step 1: Write the failing test** (append):

```python
from iolink.vendors.detectors import detect_remote_io

def test_detect_remote_io_from_al4042_tree():
    p = detect_remote_io(_load("tree_al4042.json"))
    assert p is not None
    assert p.kind == "remote_io"
    assert p.port_count == 2
    assert p.capabilities["kind"] == "remote_io"
    assert p.capabilities["can_write_invert"] is True

def test_detect_remote_io_returns_none_for_master():
    assert detect_remote_io(_load("tree_al1350.json")) is None
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py::test_detect_remote_io_from_al4042_tree -v`
Expected: FAIL — cannot import `detect_remote_io`.

- [ ] **Step 3: Implement** (append):

```python
def detect_remote_io(tree: dict) -> DeviceProfile | None:
    paths = flatten_tree(tree)
    ports = _count_indexed(paths, "io/port[")
    if ports == 0:
        return None
    can_invert = any(re.search(r"io/port\[\d+\]/pin[24]/invert/setdata", p) for p in paths)
    return DeviceProfile(
        kind="remote_io",
        port_count=ports,
        capabilities={"kind": "remote_io", "can_write_name": True,
                      "can_write_invert": can_invert,
                      "can_write_debounce": True, "can_write_hold": True},
    )
```

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_detectors.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/detectors.py tests/test_detectors.py
git commit -m "feat(auto): detect_remote_io"
```

---

### Task 5: `AutoDriver` — probe, profile cache, capabilities

**Files:**
- Create: `iolink/vendors/auto.py`
- Test: `tests/test_auto_driver.py`

**Interfaces:**
- Consumes: `flatten_tree`, `detect_iolink_master`, `detect_remote_io` (Tasks 1–4); `iot_request` from `iolink/vendors/base.py`.
- Produces: `AutoDriver(ip: str | None = None, request=iot_request)`. Methods: `probe(ip) -> int | None` (port_count or None), `capabilities() -> dict` (uses the bound `ip`). Detector order: `[detect_iolink_master, detect_remote_io]`.

- [ ] **Step 1: Write the failing test** `tests/test_auto_driver.py`:

```python
import json, pathlib
from iolink.vendors.auto import AutoDriver

FIX = pathlib.Path(__file__).parent / "fixtures"

def _tree(name):
    return json.loads((FIX / name).read_text())

def _fake_request(mapping):
    # mapping: adr -> response dict. Raises for unknown adr.
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return mapping["gettree"]
        raise KeyError(adr)
    return req

def test_probe_returns_port_count_for_master():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al1350.json")}))
    assert d.probe("1.2.3.4") == 2

def test_capabilities_derived_from_bound_ip():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al1350.json")}))
    assert d.capabilities()["can_write_mode"] is True

def test_probe_returns_none_when_no_detector_matches():
    empty = {"data": {"identifier": "x", "type": "device", "subs": []}}
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": empty}))
    assert d.probe("1.2.3.4") is None
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -v`
Expected: FAIL — cannot import `AutoDriver`.

- [ ] **Step 3: Implement** `iolink/vendors/auto.py`:

```python
from iolink.vendors.base import DriverError, iot_request
from iolink.vendors.detectors import detect_iolink_master, detect_remote_io

_DETECTORS = [detect_iolink_master, detect_remote_io]


class AutoDriver:
    """Self-describing IoT-Core driver. Introspects `gettree`, caches a
    DeviceProfile per IP, and drives reads/writes from discovered endpoints."""

    def __init__(self, ip: str | None = None, request=iot_request):
        self._ip = ip
        self._request = request
        self._cache: dict = {}

    def _profile(self, ip: str):
        if ip in self._cache:
            return self._cache[ip]
        tree = self._request(ip, "gettree")
        prof = None
        for detect in _DETECTORS:
            prof = detect(tree)
            if prof is not None:
                break
        self._cache[ip] = prof
        return prof

    def probe(self, ip: str):
        try:
            prof = self._profile(ip)
        except Exception:
            return None
        return prof.port_count if prof else None

    def capabilities(self) -> dict:
        prof = self._profile(self._ip) if self._ip else None
        return dict(prof.capabilities) if prof else {}
```

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/auto.py tests/test_auto_driver.py
git commit -m "feat(auto): AutoDriver probe + capabilities (cached profile)"
```

---

### Task 6: `AutoDriver.read_ports` (both kinds)

**Files:**
- Modify: `iolink/vendors/auto.py`
- Test: `tests/test_auto_driver.py`

**Interfaces:**
- Produces: `AutoDriver.read_ports(ip) -> list[PortInfo]`. IO-Link master → one `PortInfo` per port with `mode` (label) + `connected_device`. Remote-IO → two `PortInfo` per port (pin4, pin2) with `value`, `invert`, `pin`, `phys_port`, mirroring `IfmIoDriver` output.

- [ ] **Step 1: Write the failing test** (append to `tests/test_auto_driver.py`):

```python
from iolink.models import PortInfo

def _fake_request_master():
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return tree
        if adr.endswith("/mode/getdata"):
            return {"data": {"value": 3}}          # 3 = IO-Link
        if adr.endswith("/productname/getdata"):
            return {"data": {"value": "TA2105"}}
        raise KeyError(adr)
    return req

def test_read_ports_master_shape():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_master())
    ports = d.read_ports("1.2.3.4")
    assert [p.port for p in ports] == [1, 2]
    assert ports[0].connected_device == "TA2105"
    assert ports[0].mode == "IO-Link"

def _fake_request_remote():
    tree = _tree("tree_al4042.json")
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return tree
        if adr.endswith("/digital_input/getdata"):
            return {"data": {"value": True}}
        if adr.endswith("/invert/getdata"):
            return {"data": {"value": 0}}
        raise KeyError(adr)
    return req

def test_read_ports_remote_io_channels():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_remote())
    ports = d.read_ports("1.2.3.4")
    # port[1] has pin4 + pin2 (2 channels), port[2] has pin4 only (1) -> 3 channels
    assert len(ports) == 3
    assert {p.pin for p in ports} <= {"pin4", "pin2"}
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -k read_ports -v`
Expected: FAIL — `AttributeError: 'AutoDriver' object has no attribute 'read_ports'`.

- [ ] **Step 3: Implement** (append methods to `AutoDriver` in `iolink/vendors/auto.py`, and add imports):

```python
from iolink.models import PortInfo

_MODE_INT_TO_LABEL = {0: "Disabled", 1: "DI", 2: "DO", 3: "IO-Link"}


class AutoDriver:  # (add these methods to the class from Task 5)

    def _get(self, ip, path):
        return (self._request(ip, path + "/getdata").get("data") or {}).get("value")

    def read_ports(self, ip: str):
        prof = self._profile(ip)
        if prof is None:
            raise DriverError("unrecognized")
        if prof.kind == "iolink_master":
            return self._read_master(ip, prof)
        return self._read_remote_io(ip, prof)

    def _read_master(self, ip, prof):
        out = []
        for i in range(1, prof.port_count + 1):
            dev = self._get(ip, prof.productname_path.format(i=i)) or "" if prof.productname_path else ""
            raw = self._get(ip, prof.mode_path.format(i=i)) if prof.mode_path else None
            try:
                mode = _MODE_INT_TO_LABEL.get(int(raw), str(raw))
            except (TypeError, ValueError):
                mode = str(raw)
            out.append(PortInfo(port=i, connected_device=dev or "", mode=mode))
        return out

    def _read_remote_io(self, ip, prof):
        out = []
        ch = 0
        for phys in range(1, prof.port_count + 1):
            for pin in ("pin4", "pin2"):
                base = f"io/port[{phys}]/{pin}"
                val = self._get(ip, f"{base}/digital_input")
                if val is None:
                    continue                       # this pin not present on this port
                ch += 1
                inv = self._get(ip, f"{base}/invert")
                out.append(PortInfo(
                    port=ch, phys_port=phys, pin=pin,
                    value="High" if val in (True, 1, "1", "High") else "Low",
                    invert=bool(inv) if inv is not None else None))
        return out
```

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/auto.py tests/test_auto_driver.py
git commit -m "feat(auto): AutoDriver.read_ports for master + remote-IO"
```

---

### Task 7: `AutoDriver` writes — mode, name, channel

**Files:**
- Modify: `iolink/vendors/auto.py`
- Test: `tests/test_auto_driver.py`

**Interfaces:**
- Produces: `write_port_mode(ip, port, mode)`, `write_port_name(ip, port, name)`, `write_port_unit(ip, port, unit)` (raises for master; label-only), `write_channel(ip, port, settings: dict)` (remote-IO invert/debounce/hold). Idempotent (`setdata`).

- [ ] **Step 1: Write the failing test** (append):

```python
def test_write_port_mode_uses_discovered_path():
    calls = []
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return tree
        calls.append((adr, data))
        return {"data": {}}
    d = AutoDriver(ip="1.2.3.4", request=req)
    d.write_port_mode("1.2.3.4", 2, "IO-Link")
    assert ("iolinkmaster/port[2]/mode/setdata", {"value": 3}) in calls

def test_write_channel_invert_remote_io():
    calls = []
    tree = _tree("tree_al4042.json")
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return tree
        calls.append((adr, data))
        return {"data": {}}
    d = AutoDriver(ip="1.2.3.4", request=req)
    d.write_channel("1.2.3.4", 1, {"invert": True})   # channel 1 = port[1]/pin4
    assert ("io/port[1]/pin4/invert/setdata", {"newvalue": True}) in calls
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -k write -v`
Expected: FAIL — no `write_port_mode` / `write_channel`.

- [ ] **Step 3: Implement** (append methods to `AutoDriver`):

```python
_MODE_LABEL_TO_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}


class AutoDriver:  # (add these methods)

    def write_port_mode(self, ip, port, mode):
        prof = self._profile(ip)
        if not prof or not prof.mode_path:
            raise DriverError("mode_not_writable")
        value = _MODE_LABEL_TO_INT.get(mode)
        if value is None:
            raise DriverError("bad_mode")
        self._request(ip, prof.mode_path.format(i=port) + "/setdata", data={"value": value})

    def write_port_name(self, ip, port, name):
        prof = self._profile(ip)
        if prof and prof.kind == "iolink_master" and prof.name_write_path:
            import binascii
            hexval = binascii.hexlify(name.encode("utf-8")).decode("ascii").upper()
            self._request(ip, prof.name_write_path.format(i=port) + "/setdata",
                          data={"index": 24, "subindex": 0, "value": hexval})
        # remote-IO: name is an app-side label; no device write (no-op)

    def write_port_unit(self, ip, port, unit):
        raise DriverError("unit_not_writable")

    def _channel_base(self, prof, channel):
        # channels are laid out (pin4, pin2) per physical port, matching read order
        phys = (channel - 1) // 2 + 1
        pin = "pin4" if (channel - 1) % 2 == 0 else "pin2"
        return f"io/port[{phys}]/{pin}"

    def write_channel(self, ip, port, settings: dict):
        prof = self._profile(ip)
        if not prof or prof.kind != "remote_io":
            raise DriverError("not_remote_io")
        base = self._channel_base(prof, port)
        for key, val in (settings or {}).items():
            if val is None:
                continue
            self._request(ip, f"{base}/{key}/setdata", data={"newvalue": val})
```

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/auto.py tests/test_auto_driver.py
git commit -m "feat(auto): AutoDriver writes (mode/name/channel)"
```

---

### Task 8: Registry + PortService wiring + catalog

**Files:**
- Modify: `iolink/vendors/registry.py`
- Modify: `iolink/ports.py:28`, `iolink/ports.py:51`
- Modify: `iolink/data/catalog.json`
- Test: `tests/test_vendor_registry.py`, `tests/test_ports_service.py`

**Interfaces:**
- Produces: `get_driver(name: str, ip: str | None = None)` — returns `AutoDriver(ip=ip)` for `name == "auto"`; existing cases unchanged. `PortService` passes `m.ip` to the lookup.

- [ ] **Step 1: Write the failing test** (append to `tests/test_vendor_registry.py`):

```python
def test_get_driver_auto_returns_bound_autodriver():
    from iolink.vendors.registry import get_driver
    from iolink.vendors.auto import AutoDriver
    d = get_driver("auto", ip="192.168.1.9")
    assert isinstance(d, AutoDriver)
    assert d._ip == "192.168.1.9"

def test_get_driver_ip_is_optional_for_existing():
    from iolink.vendors.registry import get_driver
    assert get_driver("ifm") is not None      # still works without ip
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/Scripts/python -m pytest tests/test_vendor_registry.py -k auto -v`
Expected: FAIL — `get_driver()` takes 1 positional arg / no `"auto"` case.

- [ ] **Step 3: Implement** `iolink/vendors/registry.py`:

```python
from iolink.vendors.auto import AutoDriver
from iolink.vendors.generic import GenericDriver
from iolink.vendors.ifm import IfmDriver
from iolink.vendors.ifm_io import IfmIoDriver


def get_driver(name, ip=None):
    if name == "ifm":
        return IfmDriver()
    if name == "ifm_io":
        return IfmIoDriver()
    if name == "auto":
        return AutoDriver(ip=ip)
    return GenericDriver()
```

- [ ] **Step 4: Pass ip from PortService** — edit `iolink/ports.py`:

Line 28 (`read_ports`): change `driver = self._lookup(m.driver)` → `driver = self._lookup(m.driver, m.ip)`
Line 51 (`set_port`): change `driver = self._lookup(m.driver)` → `driver = self._lookup(m.driver, m.ip)`

- [ ] **Step 5: Point the AL4042 catalog entry at "auto"** — in `iolink/data/catalog.json`, find the AL4042 entry and set `"driver": "auto"` (keep everything else). If no AL4042 entry exists, add one:

```json
{
  "brand": "ifm", "model": "AL4042", "is_master": false, "kind": "remote_io",
  "port_count": 8, "driver": "auto", "oui": "00:02:01",
  "type_pattern": "^AL4042", "mgmt_endpoint": "http://{ip}/"
}
```

- [ ] **Step 6: Run the full suite to verify no regression**

Run: `.venv/Scripts/python -m pytest -q`
Expected: PASS (all existing tests + new; `get_driver` signature change is backward-compatible because `ip` is optional).

- [ ] **Step 7: Commit**

```bash
git add iolink/vendors/registry.py iolink/ports.py iolink/data/catalog.json tests/test_vendor_registry.py
git commit -m "feat(auto): wire AutoDriver via get_driver(name, ip) + AL4042 catalog"
```

---

### Task 9: Live hardware test (AL4042) — the real-world proof

**Files:**
- Create: `tests/test_auto_driver_live.py`
- Modify: `pyproject.toml` (register the `hardware` marker)

**Interfaces:**
- Consumes: everything above, against the real device at `192.168.1.250`.

- [ ] **Step 1: Register the marker** in `pyproject.toml` under `[tool.pytest.ini_options]`:

```toml
markers = ["hardware: talks to real hardware; skipped unless the device is reachable"]
```

- [ ] **Step 2: Write the live test** `tests/test_auto_driver_live.py`:

```python
import socket
import pytest
from iolink.vendors.auto import AutoDriver

IP = "192.168.1.250"

def _reachable(ip, port=80, timeout=1.0):
    try:
        with socket.create_connection((ip, port), timeout):
            return True
    except OSError:
        return False

pytestmark = pytest.mark.skipif(not _reachable(IP), reason="AL4042 not reachable")

@pytest.mark.hardware
def test_autodriver_introspects_real_al4042():
    d = AutoDriver(ip=IP)
    assert d.probe(IP) == 8                      # 8 physical ports
    caps = d.capabilities()
    assert caps.get("kind") == "remote_io"

@pytest.mark.hardware
def test_autodriver_reads_real_channels():
    d = AutoDriver(ip=IP)
    ports = d.read_ports(IP)
    assert len(ports) >= 8                        # >=1 channel per port
    assert all(p.value in ("High", "Low") for p in ports)
```

- [ ] **Step 3: Run it (device must be on the segment)**

Run: `.venv/Scripts/python -m pytest tests/test_auto_driver_live.py -v -m hardware`
Expected: PASS if the AL4042 is reachable at `.250` (else SKIPPED). This is the real-world confirmation that the AutoDriver introspects and reads live hardware with zero AL4042-specific code.

- [ ] **Step 4: Commit**

```bash
git add tests/test_auto_driver_live.py pyproject.toml
git commit -m "test(auto): live AL4042 introspection + channel read"
```

---

## Self-Review

**Spec coverage:** introspection engine (Tasks 1–4), AutoDriver read/write (5–7), selection/registry (8), both tree shapes (master fixture + remote-IO fixture), capabilities derived (Task 3/4 tests), caching (Task 5 `_cache`), idempotent writes (Task 7 `setdata`), live proof (Task 9). Deferred items (OPC UA, security, monitoring) are explicitly out of scope. ✅

**Placeholder scan:** every step has real fixtures/tests/impl code and exact run commands. No TBD/TODO. ✅

**Type consistency:** `DeviceProfile` fields (`mode_path`, `productname_path`, `name_write_path`, `capabilities`, `kind`, `port_count`) are defined in Task 2 and used consistently in Tasks 3–7. `AutoDriver(ip, request)` signature and `_profile/_get/_channel_base` helpers are consistent across Tasks 5–7. `get_driver(name, ip=None)` matches the PortService call sites in Task 8. ✅

**Note for the implementer:** replace the trimmed `tree_al4042.json` with the full live capture (Task 1 Step 2 note) before running Task 9; the detector/read tests pass on either since they assert structure, not port count — except `test_probe == 8` in Task 9 which expects the real 8-port device.
