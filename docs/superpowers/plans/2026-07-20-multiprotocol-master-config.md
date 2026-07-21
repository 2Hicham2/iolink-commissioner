# Multiprotocol IO-Link master port config (REST) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the commissioner configure ports on any IO-Link master that exposes a self-describing REST (ifm IoT-Core) interface — including IoT-Core **V2** masters like the AL1590 whose port name lives in `applicationspecifictag` — and degrade gracefully (label + clear message, never a 5xx) for masters reachable over fieldbus only.

**Architecture:** Extend the existing self-describing `AutoDriver` path. The detector learns a second name-write mechanism (`applicationspecifictag` vs `iolwriteacyclic`); `write_port_name` becomes a real success signal that soft-fails on empty ports; `PortService` records `name_written` from that signal instead of unconditionally; a new `interface_role` label ("iot"/"fieldbus"/"single") is derived at classify time and surfaced in the UI; and the ports read returns a structured `configurable:false` result instead of erroring when a master has no self-describing interface.

**Tech Stack:** Python 3 + FastAPI + SQLite (backend, pytest); React + Vite plain JS building to `served/` (frontend, Vitest). No new runtime dependencies.

## Global Constraints

- **Factory-agnostic:** never hardcode SIGMA-specific lines/machines/articles. (Not exercised here, but do not violate.)
- **Leading-slash tree-relative adr:** every IoT-Core request adr passed to `_req`/`iot_request` must be tree-relative and is normalized to a leading slash — match the exact wire format the proven `ifm`/`ifm_io` drivers use. Never send absolute `http://…` adr.
- **Brand colors:** `#3743F6` accent, `#F0F5F8` background, `#FFFFFF` cards; keep semantic green/amber/red for status.
- **All existing tests keep passing:** baseline is 112 backend pytest (2 `@pytest.mark.hardware` skip when the device is offline) + the frontend Vitest suite. Never reduce coverage; update a test only when this plan explicitly says its behavior changed.
- **TDD, DRY, YAGNI, frequent commits.** Run tests from the repo root with `python -m pytest`; run frontend tests with `cd frontend && npx vitest run`.
- **No new dependencies of any kind, including devDependencies.** In particular there is no `@testing-library/react` and no jest-dom setup: frontend tests exercise **exported pure helpers** (see `DiChannelPanel.jsx` / `lib/channels.js`), never rendered components.
- **Branch:** all work lands on `feat/remote-io-ifm-support` (the active branch; do not create a new one).

---

## File Structure

| File | Responsibility | Change |
|------|----------------|--------|
| `iolink/vendors/profile.py` | `DeviceProfile` dataclass | add `name_write_kind` field |
| `iolink/vendors/detectors.py` | derive a profile from `gettree` | detect `applicationspecifictag` name-write |
| `tests/fixtures/tree_al1590.json` | AL1590 V2 tree fixture | **create** |
| `iolink/vendors/base.py` | `VendorDriver` Protocol + `iot_request` | `write_port_name` returns `bool` |
| `iolink/vendors/auto.py` | self-describing driver | V2 name write + 503 soft-fail + bool return |
| `iolink/vendors/ifm.py`, `generic.py`, `ifm_io.py` | concrete drivers | `write_port_name` returns `bool` |
| `iolink/ports.py` | `PortService` | `name_written` from driver result; graceful `configurable:false` |
| `iolink/models.py` | dataclasses | `interface_role` on `ClassifiedDevice` + `Master` |
| `iolink/classifier.py` | classify a `RawDevice` | derive `interface_role` |
| `iolink/services.py` | build `Master` from scan / add-by-ip | propagate `interface_role` |
| `iolink/inventory.py` | SQLite persistence | coalesce `interface_role` on read (column auto-migrates) |
| `frontend/src/components/InterfaceBadge.jsx` | interface-role chip | **create** |
| `frontend/src/components/InventoryTable.jsx` | inventory rows | render badge |
| `frontend/src/components/NotConfigurable.jsx` | graceful config panel | **create** |
| `frontend/src/components/ConnectorView.jsx` | port config view | show graceful panel when `configurable:false` |
| `frontend/src/styles.css`, `mockApi.js` | styling + demo data | badge styles; demo interface_role + a non-configurable sample |

---

## Task 1: Detector learns the `applicationspecifictag` name-write path (+ AL1590 fixture)

**Files:**
- Modify: `iolink/vendors/profile.py`
- Modify: `iolink/vendors/detectors.py:40-56` (`detect_iolink_master`)
- Create: `tests/fixtures/tree_al1590.json`
- Test: `tests/test_detectors.py`

**Interfaces:**
- Produces: `DeviceProfile.name_write_kind: str | None` — one of `"appspecifictag"`, `"iolwriteacyclic"`, `None`. `detect_iolink_master(tree) -> DeviceProfile | None` now sets `name_write_kind` and `name_write_path` accordingly. For AL1590-shaped trees: `name_write_kind == "appspecifictag"`, `name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag"`, `capabilities["can_write_name"] is True`.

- [ ] **Step 1: Create the AL1590 fixture**

Run this once from the repo root to write a structurally faithful 8-port V2 tree (mode get/set, productname, `applicationspecifictag` get/set, **no** `iolwriteacyclic`):

```bash
python - <<'PY'
import json, pathlib
def svc(*names): return [{"identifier": n, "type": "service"} for n in names]
def struct(ident, subs): return {"identifier": ident, "type": "structure", "subs": subs}
ports = []
for i in range(1, 9):
    ports.append(struct(f"port[{i}]", [
        struct("mode", svc("getdata", "setdata")),
        struct("iolinkdevice", [
            struct("productname", svc("getdata")),
            struct("applicationspecifictag", svc("getdata", "setdata")),
        ]),
    ]))
tree = {"cid": 1, "code": 200, "adr": "gettree", "data": {
    "identifier": "00-02-01-10-C1-AA", "type": "device", "subs": [
        struct("iolinkmaster", [struct("numberofports", svc("getdata"))] + ports),
        struct("deviceinfo", [struct("productcode", svc("getdata")),
                              struct("vendor", svc("getdata"))]),
    ]}}
out = pathlib.Path("tests/fixtures/tree_al1590.json")
out.write_text(json.dumps(tree, indent=2))
print("wrote", out)
PY
```

- [ ] **Step 2: Add the `name_write_kind` field to `DeviceProfile`**

In `iolink/vendors/profile.py`, add the field after `name_write_path`:

```python
@dataclass(frozen=True)
class DeviceProfile:
    """What a detector emits: how to address ONE device, derived from its tree."""
    kind: str                                  # "iolink_master" | "remote_io"
    port_count: int
    capabilities: dict = field(default_factory=dict)
    mode_path: str | None = None               # "iolinkmaster/port[{i}]/mode"
    productname_path: str | None = None        # "iolinkmaster/port[{i}]/iolinkdevice/productname"
    name_write_path: str | None = None         # "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    name_write_kind: str | None = None         # "appspecifictag" | "iolwriteacyclic" | None
```

- [ ] **Step 3: Write the failing detector tests**

Append to `tests/test_detectors.py`:

```python
def test_detect_master_appspecifictag_name_write_al1590():
    from iolink.vendors.detectors import detect_iolink_master
    p = detect_iolink_master(_load("tree_al1590.json"))
    assert p is not None
    assert p.kind == "iolink_master"
    assert p.port_count == 8
    assert p.capabilities["can_write_name"] is True
    assert p.name_write_kind == "appspecifictag"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag"

def test_detect_master_iolwriteacyclic_name_write_al1350():
    from iolink.vendors.detectors import detect_iolink_master
    p = detect_iolink_master(_load("tree_al1350.json"))
    assert p.name_write_kind == "iolwriteacyclic"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `python -m pytest tests/test_detectors.py -k "appspecifictag or iolwriteacyclic" -v`
Expected: FAIL (`name_write_kind` is `None` / attribute defaults not set).

- [ ] **Step 5: Implement the detector change**

Replace the body of `detect_iolink_master` in `iolink/vendors/detectors.py`:

```python
def detect_iolink_master(tree: dict) -> DeviceProfile | None:
    paths = flatten_tree(tree)
    ports = _count_indexed(paths, "iolinkmaster/port[")
    if ports == 0:
        return None
    can_mode = any(re.match(r"iolinkmaster/port\[\d+\]/mode/setdata", p) for p in paths)
    has_appspecifictag = any(
        re.search(r"iolinkmaster/port\[\d+\]/iolinkdevice/applicationspecifictag/setdata", p)
        for p in paths)
    has_iolwrite = any("iolwriteacyclic/setdata" in p for p in paths)
    # Prefer applicationspecifictag (plain string, simpler) when both exist.
    if has_appspecifictag:
        name_write_kind = "appspecifictag"
        name_write_path = "iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag"
    elif has_iolwrite:
        name_write_kind = "iolwriteacyclic"
        name_write_path = "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    else:
        name_write_kind = None
        name_write_path = None
    return DeviceProfile(
        kind="iolink_master",
        port_count=ports,
        capabilities={"can_write_mode": can_mode,
                      "can_write_name": name_write_kind is not None,
                      "can_write_unit": False},
        mode_path="iolinkmaster/port[{i}]/mode" if can_mode else None,
        productname_path="iolinkmaster/port[{i}]/iolinkdevice/productname",
        name_write_path=name_write_path,
        name_write_kind=name_write_kind,
    )
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `python -m pytest tests/test_detectors.py -v`
Expected: PASS (all detector tests, including the two new ones and the pre-existing `test_detect_iolink_master_from_al1350_tree`).

- [ ] **Step 7: Commit**

```bash
git add iolink/vendors/profile.py iolink/vendors/detectors.py tests/fixtures/tree_al1590.json tests/test_detectors.py
git commit -m "feat(detectors): detect applicationspecifictag name-write (AL1590 V2)"
```

---

## Task 2: `write_port_name` returns success; AutoDriver writes V2 tag and soft-fails on 503

**Files:**
- Modify: `iolink/vendors/base.py:16` (Protocol signature)
- Modify: `iolink/vendors/auto.py:114-121` (`write_port_name`)
- Modify: `iolink/vendors/ifm.py:61-67`, `iolink/vendors/generic.py:45-46`, `iolink/vendors/ifm_io.py:104-106`
- Test: `tests/test_auto_driver.py`

**Interfaces:**
- Consumes: `DeviceProfile.name_write_kind` / `name_write_path` from Task 1.
- Produces: `VendorDriver.write_port_name(ip, port, name) -> bool` — returns `True` when the device write succeeded, `False` when it soft-failed (empty/non-IO-Link port → IoT-Core code `503`) or when there is no device-side name to write (remote-IO app label, or a master with no `name_write_path`). Never raises for a `503`. AutoDriver `appspecifictag` path POSTs `{"value": name}` (plain UTF-8, not hex); `iolwriteacyclic` path keeps the index-24 hex encoding.

- [ ] **Step 1: Write the failing AutoDriver name-write tests**

Append to `tests/test_auto_driver.py`:

```python
def _fake_request_al1590(record):
    tree = _tree("tree_al1590.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr.endswith("/applicationspecifictag/setdata"):
            record.append((adr, data))
            return {"code": 200}
        raise KeyError(adr)
    return req

def test_write_port_name_appspecifictag_posts_plain_value():
    rec = []
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_al1590(rec))
    ok = d.write_port_name("1.2.3.4", 8, "Conveyor")
    assert ok is True
    adr, data = rec[0]
    assert adr == "iolinkmaster/port[8]/iolinkdevice/applicationspecifictag/setdata"
    assert data == {"value": "Conveyor"}

def test_write_port_name_soft_fails_on_503():
    tree = _tree("tree_al1590.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        raise DriverError("iot_503")
    d = AutoDriver(ip="1.2.3.4", request=req)
    assert d.write_port_name("1.2.3.4", 8, "Conveyor") is False   # no raise

def test_write_port_name_iolwriteacyclic_still_hex():
    rec = []
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr.endswith("/iolwriteacyclic/setdata"):
            rec.append((adr, data)); return {"code": 200}
        raise KeyError(adr)
    d = AutoDriver(ip="1.2.3.4", request=req)
    ok = d.write_port_name("1.2.3.4", 1, "AB")
    assert ok is True
    adr, data = rec[0]
    assert data["index"] == 24 and data["value"] == "4142"   # "AB" hex

def test_write_port_name_returns_false_for_remote_io():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al4042.json")}))
    assert d.write_port_name("1.2.3.4", 1, "x") is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_auto_driver.py -k "write_port_name" -v`
Expected: FAIL (current `write_port_name` returns `None` and knows nothing of `appspecifictag`).

- [ ] **Step 3: Implement `AutoDriver.write_port_name`**

Replace `write_port_name` in `iolink/vendors/auto.py`:

```python
    def write_port_name(self, ip, port, name) -> bool:
        """Write the port name to the device. Returns True on a real device
        write, False when there is nothing to write on the device (remote-IO
        app label, or no name-write path) or the port is empty (IoT-Core 503).
        Never raises for a 503 — an empty/non-IO-Link port is a soft failure."""
        prof = self._profile(ip)
        if not prof or prof.kind != "iolink_master" or not prof.name_write_path:
            return False   # remote-IO / no device-side name → app label only
        adr = prof.name_write_path.format(i=port) + "/setdata"
        try:
            if prof.name_write_kind == "appspecifictag":
                self._req(ip, adr, data={"value": name})
            else:  # iolwriteacyclic (index 24, hex)
                import binascii
                hexval = binascii.hexlify(name.encode("utf-8")).decode("ascii").upper()
                self._req(ip, adr, data={"index": 24, "subindex": 0, "value": hexval})
        except DriverError as exc:
            if "503" in exc.status:
                return False   # no IO-Link device connected on this port
            raise
        return True
```

- [ ] **Step 4: Make the concrete drivers return `bool`**

`iolink/vendors/base.py` — update the Protocol signature:

```python
    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        ...
```

`iolink/vendors/ifm.py` — return `True` after the write:

```python
    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        hexval = binascii.hexlify(name.encode("utf-8")).decode("ascii").upper()
        self._req(
            ip,
            f"/iolinkmaster/port[{port}]/iolinkdevice/iolwriteacyclic/setdata",
            data={"index": 24, "subindex": 0, "value": hexval},
        )
        return True
```

`iolink/vendors/generic.py`:

```python
    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        self._do("put", f"http://{ip}/iolink/ports/{port}/tag", json={"tag": name})
        return True
```

`iolink/vendors/ifm_io.py` (remote-IO: app label, no device write):

```python
    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        # DI channels have no per-channel device tag; name is stored app-side.
        return False
```

- [ ] **Step 5: Run the driver tests to verify they pass**

Run: `python -m pytest tests/test_auto_driver.py tests/test_ifm_driver.py tests/test_generic_driver.py tests/test_ifm_io_driver.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add iolink/vendors/base.py iolink/vendors/auto.py iolink/vendors/ifm.py iolink/vendors/generic.py iolink/vendors/ifm_io.py tests/test_auto_driver.py
git commit -m "feat(auto): V2 applicationspecifictag name write + 503 soft-fail; write_port_name returns bool"
```

---

## Task 3: `PortService` records `name_written` from the driver's real result

**Files:**
- Modify: `iolink/ports.py:75-95` (`set_port` master path)
- Test: `tests/test_ports_service.py`

**Interfaces:**
- Consumes: `write_port_name(...) -> bool` from Task 2.
- Produces: `PortService.set_port(...)` on the master path returns `{"ok": True, "name_written": <bool>, "unit_written": <bool>, "mode_written": <bool>}`. The stored `Port.name_written` equals the driver's returned success. The read-back verify no longer requires `got.name == name` (AutoDriver masters don't echo the tag through `read_ports`); it still raises `PortError("verify_failed")` when the port disappears (`got is None`).

- [ ] **Step 1: Update the affected tests to the new contract**

In `tests/test_ports_service.py`, make `FakeVendor.write_port_name` report success:

```python
    def write_port_name(self, ip, port, name):
        self.named.append((port, name))
        self._names[port] = name
        return True
```

Replace `test_set_port_verify_failed` (the old name-mismatch check no longer raises) with a name-not-written test plus a port-missing verify test:

```python
def test_set_port_name_not_written_when_driver_soft_fails(tmp_path):
    class SoftFail(FakeVendor):
        def write_port_name(self, ip, port, name):
            self.named.append((port, name))
            return False                      # e.g. empty port / 503
    v = SoftFail()
    inv, svc = _svc(tmp_path, v)
    svc.read_ports("AA:01")
    res = svc.set_port("AA:01", 1, "Conveyor temp", "")   # no raise
    assert res["name_written"] is False
    assert inv.list_ports("AA:01")[0].name_written is False
    assert inv.list_ports("AA:01")[0].name == "Conveyor temp"   # app-side name kept

def test_set_port_verify_failed_when_port_missing(tmp_path):
    class Gone(FakeVendor):
        def read_ports(self, ip):
            return []                         # requested port not present
    v = Gone()
    inv, svc = _svc(tmp_path, v)
    try:
        svc.set_port("AA:01", 1, "Conveyor temp", "")
        assert False, "expected PortError"
    except PortError as e:
        assert e.status == "verify_failed"
```

Also update `test_set_port_name_stores_unit_as_label_when_unsupported` to assert the new return field alongside its existing assertions:

```python
    res = svc.set_port("AA:01", 1, "Conveyor temp", "°C")
    assert res["name_written"] is True
```

(Add that line after the existing `svc.set_port(...)` call in that test; keep the rest.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ports_service.py -v`
Expected: FAIL (`set_port` has no `name_written` in its return; old verify still keyed on name).

- [ ] **Step 3: Implement the `set_port` master-path change**

In `iolink/ports.py`, replace the master-path block (currently lines ~75-95, the part after the `remote_io` branch returns) with:

```python
        # --- IO-Link master path ---
        name_written = bool(driver.write_port_name(m.ip, port, name))
        unit_written = False
        if unit and caps.get("can_write_unit"):
            driver.write_port_unit(m.ip, port, unit)
            unit_written = True
        mode_written = False
        if mode and caps.get("can_write_mode"):
            driver.write_port_mode(m.ip, port, mode)
            mode_written = True
        live = {p.port: p for p in driver.read_ports(m.ip)}
        got = live.get(port)
        if got is None:
            raise PortError("verify_failed")
        existing = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        self._inv.upsert_port(Port(
            master_mac=mac, port=port,
            connected_device=existing.connected_device if existing else "",
            mode=mode or (existing.mode if existing else ""),
            name=name, unit=unit, name_written=name_written, unit_written=unit_written))
        return {"ok": True, "name_written": name_written,
                "unit_written": unit_written, "mode_written": mode_written}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ports_service.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iolink/ports.py tests/test_ports_service.py
git commit -m "fix(ports): record name_written from driver result (no false-true on empty port)"
```

---

## Task 4: `interface_role` label — model, classifier, discovery/add, persistence

**Files:**
- Modify: `iolink/models.py:46-55` (`ClassifiedDevice`), `iolink/models.py:58-74` (`Master`)
- Modify: `iolink/classifier.py`
- Modify: `iolink/services.py:38-44` (scan), `iolink/services.py:145-148` (add)
- Modify: `iolink/inventory.py:146-156` (`_row_to_master`)
- Test: `tests/test_classifier.py`, `tests/test_inventory.py`, `tests/test_addbyip.py`

**Interfaces:**
- Produces: `Master.interface_role: str` and `ClassifiedDevice.interface_role: str`, each defaulting to `"single"`. `classify(dev, catalog)` derives the role: a `type_string` ending in `"IoT Port"` → `"iot"`; a device from `source == "add_by_ip"` → `"single"`; otherwise → `"fieldbus"`. The SQLite `interface_role` column auto-migrates (added by the existing field-driven `ALTER` loop); `_row_to_master` coalesces `NULL`/`""` → `"single"`.

- [ ] **Step 1: Write the failing classifier tests**

Append to `tests/test_classifier.py`:

```python
def test_interface_role_iot_from_iot_port_family():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:10:c1:aa", ip="169.254.9.9",
                    type_string="ifm electronic gmbh IO-Link Master AL1590 IoT Port",
                    source="dcp")
    assert classify(dev, cat).interface_role == "iot"

def test_interface_role_fieldbus_from_plain_master_family():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:10:c1:a7", ip="169.254.9.9",
                    type_string="ifm electronic gmbh IO-Link Master AL1590",
                    source="dcp")
    assert classify(dev, cat).interface_role == "fieldbus"

def test_interface_role_single_for_add_by_ip():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:70:15:5b", ip="192.168.1.250",
                    type_string="AL4042", source="add_by_ip")
    assert classify(dev, cat).interface_role == "single"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_classifier.py -k interface_role -v`
Expected: FAIL (`ClassifiedDevice` has no `interface_role`).

- [ ] **Step 3: Add the model fields**

`iolink/models.py` — add to `ClassifiedDevice`:

```python
@dataclass
class ClassifiedDevice:
    raw: RawDevice
    classification: Classification
    confidence: str
    brand: Optional[str] = None
    model: Optional[str] = None
    port_count: Optional[int] = None
    driver: Optional[str] = None
    kind: str = "iolink_master"
    interface_role: str = "single"
```

Add to `Master` (after `kind`):

```python
    kind: str = "iolink_master"
    interface_role: str = "single"
    online: bool = True
    last_seen: str = ""
```

- [ ] **Step 4: Derive the role in the classifier**

Replace `iolink/classifier.py` with:

```python
from iolink.catalog import Catalog
from iolink.models import RawDevice, ClassifiedDevice, Classification


def _interface_role(dev: RawDevice) -> str:
    ts = (dev.type_string or "").rstrip()
    if ts.endswith("IoT Port"):
        return "iot"                 # the self-describing config interface
    if dev.source == "add_by_ip":
        return "single"              # added over its only (IoT-Core) interface
    return "fieldbus"                # a DCP interface with no self-describing IP API


def classify(dev: RawDevice, catalog: Catalog) -> ClassifiedDevice:
    role = _interface_role(dev)
    entry = catalog.match_vendor_device(dev.vendor_id, dev.device_id)
    if entry:
        cls = Classification.CONFIRMED_MASTER if entry.is_master else Classification.OTHER_DEVICE
        return _from_entry(dev, entry, cls, "high", role)

    entry = catalog.match_type_string(dev.type_string) or catalog.match_oui(dev.oui)
    if entry:
        cls = Classification.LIKELY_MASTER if entry.is_master else Classification.OTHER_DEVICE
        return _from_entry(dev, entry, cls, "medium", role)

    return ClassifiedDevice(raw=dev, classification=Classification.UNKNOWN,
                            confidence="none", interface_role=role)


def _from_entry(dev, entry, classification, confidence, interface_role) -> ClassifiedDevice:
    return ClassifiedDevice(
        raw=dev,
        classification=classification,
        confidence=confidence,
        brand=entry.brand,
        model=entry.model,
        port_count=entry.port_count,
        driver=entry.driver,
        kind=entry.kind,
        interface_role=interface_role,
    )
```

- [ ] **Step 5: Propagate the role when building `Master`**

`iolink/services.py` — in `DiscoveryService.scan`, add `interface_role=c.interface_role` to the `Master(...)`:

```python
                self._inv.upsert(Master(
                    mac=dev.mac, classification=c.classification.value,
                    brand=c.brand, model=c.model, driver=c.driver,
                    ip=dev.ip, netmask=dev.netmask, gateway=dev.gateway,
                    name=dev.name, port_count=c.port_count or 0,
                    interface_role=c.interface_role,
                    online=True, last_seen=now,
                ))
```

In `AddByIpService.add`, add it to that `Master(...)` too:

```python
        m = Master(mac=dev.mac, classification=c.classification.value,
                   brand=c.brand, model=c.model, driver=c.driver,
                   kind=c.kind, interface_role=c.interface_role,
                   ip=ip, port_count=c.port_count or 0,
                   online=True, last_seen=now)
```

- [ ] **Step 6: Coalesce the column on read**

`iolink/inventory.py` — in `_row_to_master`, after the `kind` coalesce:

```python
        if d.get("kind") in (None, ""):
            d["kind"] = "iolink_master"
        if d.get("interface_role") in (None, ""):
            d["interface_role"] = "single"
        return Master(**d)
```

- [ ] **Step 7: Write the persistence/round-trip tests**

Append to `tests/test_inventory.py`:

```python
def test_interface_role_round_trips(tmp_path):
    from iolink.inventory import Inventory
    from iolink.models import Master
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="AA:01", classification="confirmed_master",
                      driver="auto", interface_role="iot", ip="1.2.3.4"))
    assert inv.get("AA:01").interface_role == "iot"

def test_interface_role_defaults_single_for_legacy_rows(tmp_path):
    import sqlite3
    from iolink.inventory import Inventory
    db = str(tmp_path / "legacy.db")
    inv = Inventory(db)          # creates schema incl. the new column
    # simulate a pre-migration row: NULL interface_role
    inv._conn.execute('INSERT INTO masters ("mac","classification") VALUES (?,?)',
                      ("BB:02", "likely_master"))
    inv._conn.commit()
    assert inv.get("BB:02").interface_role == "single"
```

Append to `tests/test_addbyip.py` a role assertion (reuse that file's existing fake-driver setup pattern; add to an existing successful-add test or a new one):

```python
def test_add_by_ip_sets_single_interface_role(tmp_path):
    from iolink.catalog import Catalog
    from iolink.inventory import Inventory
    from iolink.services import AddByIpService
    class FakeDrv:
        def identify(self, ip):
            return {"mac": "00:02:01:70:15:5b", "type_string": "AL4042"}
    inv = Inventory(str(tmp_path / "t.db"))
    svc = AddByIpService(Catalog.load_default(), inv, drivers=[FakeDrv()])
    m = svc.add("192.168.1.250")
    assert m.interface_role == "single"
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `python -m pytest tests/test_classifier.py tests/test_inventory.py tests/test_addbyip.py tests/test_services.py -v`
Expected: PASS. (`AL4042` classifies via the `AL404\d` catalog pattern → `remote_io`, `interface_role="single"`.)

- [ ] **Step 9: Commit**

```bash
git add iolink/models.py iolink/classifier.py iolink/services.py iolink/inventory.py tests/test_classifier.py tests/test_inventory.py tests/test_addbyip.py
git commit -m "feat(classifier): derive interface_role (iot/fieldbus/single) + persist"
```

---

## Task 5: Graceful `configurable:false` from the ports read

**Files:**
- Modify: `iolink/ports.py` (imports + `read_ports`)
- Test: `tests/test_ports_service.py`, `tests/test_api_ports.py`

**Interfaces:**
- Produces: `PortService.read_ports(mac)` returns `{"driver", "capabilities", "configurable": True, "ports": [...]}` for reachable self-describing masters; and `{"driver", "capabilities": {}, "configurable": False, "reason": <str>, "ports": []}` (no exception) when the vendor driver raises `DriverError` reading ports. `reason` is `"unreachable"` when the driver error status starts with `"unreachable"`, else `"no_selfdescribing_interface"`. `PortError` (`not_found`, `no_ip`) is still raised as before.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_ports_service.py`:

```python
def test_read_ports_not_configurable_when_driver_unrecognized(tmp_path):
    from iolink.vendors.base import DriverError
    class NoSelfDescribe:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unrecognized")
    inv, svc = _svc(tmp_path, NoSelfDescribe())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is False
    assert res["reason"] == "no_selfdescribing_interface"
    assert res["ports"] == []

def test_read_ports_not_configurable_when_unreachable(tmp_path):
    from iolink.vendors.base import DriverError
    class Down:
        def capabilities(self): return {}
        def read_ports(self, ip): raise DriverError("unreachable_connecterror")
    inv, svc = _svc(tmp_path, Down())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is False
    assert res["reason"] == "unreachable"

def test_read_ports_configurable_true_for_normal_master(tmp_path):
    inv, svc = _svc(tmp_path, FakeVendor())
    res = svc.read_ports("AA:01")
    assert res["configurable"] is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ports_service.py -k configurable -v`
Expected: FAIL (`read_ports` raises `DriverError` / has no `configurable` key).

- [ ] **Step 3: Implement the graceful read**

`iolink/ports.py` — add the import near the top:

```python
from iolink.vendors.base import DriverError
```

Replace `read_ports` with:

```python
    def read_ports(self, mac: str) -> dict:
        m = self._master(mac)
        driver = self._lookup(m.driver, m.ip)
        try:
            live = driver.read_ports(m.ip)
        except DriverError as exc:
            reason = ("unreachable" if exc.status.startswith("unreachable")
                      else "no_selfdescribing_interface")
            return {"driver": m.driver, "capabilities": {},
                    "configurable": False, "reason": reason, "ports": []}
        stored = {p.port: p for p in self._inv.list_ports(mac)}
        ports = []
        for pi in live:
            s = stored.get(pi.port)
            p = Port(master_mac=mac, port=pi.port,
                     connected_device=pi.connected_device, mode=pi.mode,
                     name=s.name if s else pi.name,
                     unit=s.unit if s else pi.unit,
                     name_written=s.name_written if s else False,
                     unit_written=s.unit_written if s else False,
                     value=pi.value, invert=pi.invert, debounce_ms=pi.debounce_ms,
                     hold_time_ms=pi.hold_time_ms, hold_level=pi.hold_level,
                     pin=pi.pin, phys_port=pi.phys_port)
            self._inv.upsert_port(p)
            ports.append(asdict(p))
        return {"driver": m.driver, "capabilities": driver.capabilities(),
                "configurable": True, "ports": ports}
```

- [ ] **Step 4: Update the API-layer test for the new non-error path**

In `tests/test_api_ports.py`, any test asserting a `502` for a ports-read driver failure must now assert `200` with `configurable is False`. Find such a test (a fake driver whose `read_ports` raises), and change its expectation:

```python
    r = client.get(f"/api/masters/{mac}/ports")
    assert r.status_code == 200
    body = r.json()
    assert body["configurable"] is False
```

(If `test_api_ports.py` has no such case, add the assertion to a new test that registers a master whose driver raises `DriverError` on `read_ports` and confirms `200` + `configurable:false`. Leave the `no_ip`/`not_found` → 409/404 tests unchanged.)

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_ports_service.py tests/test_api_ports.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add iolink/ports.py tests/test_ports_service.py tests/test_api_ports.py
git commit -m "feat(ports): return configurable:false instead of 5xx for non-self-describing masters"
```

---

## Task 6: Frontend — interface-role badge in the inventory

**Files:**
- Create: `frontend/src/components/InterfaceBadge.jsx`
- Create: `frontend/src/components/InterfaceBadge.test.jsx`
- Modify: `frontend/src/components/InventoryTable.jsx`
- Modify: `frontend/src/styles.css`
- Modify: `frontend/src/mockApi.js` (add `interface_role` to demo masters)

**Interfaces:**
- Consumes: `master.interface_role` (`"iot"` | `"fieldbus"` | `"single"`) delivered on `/api/masters` (from Task 4).
- Produces: `<InterfaceBadge role={string} />` renders the text `IoT` for `"iot"`, `Fieldbus` for `"fieldbus"`, and `null` (nothing) for `"single"` / unknown.

- [ ] **Step 1: Write the failing component test**

> **Testing convention:** this project has **no** `@testing-library/react` — the existing frontend tests (`DiChannelPanel.test.jsx`, `lib/channels.test.js`) test **exported pure helpers**, not rendered components. Follow that convention; do **not** add test dependencies.

Create `frontend/src/components/InterfaceBadge.test.jsx`:

```jsx
import { describe, it, expect } from "vitest";
import { badgeLabel } from "./InterfaceBadge.jsx";

describe("InterfaceBadge badgeLabel", () => {
  it("labels the iot role", () => {
    expect(badgeLabel("iot")).toBe("IoT");
  });
  it("labels the fieldbus role", () => {
    expect(badgeLabel("fieldbus")).toBe("Fieldbus");
  });
  it("has no label for single", () => {
    expect(badgeLabel("single")).toBe(null);
  });
  it("has no label for an unknown or missing role", () => {
    expect(badgeLabel(undefined)).toBe(null);
    expect(badgeLabel("wat")).toBe(null);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/InterfaceBadge.test.jsx`
Expected: FAIL (module `InterfaceBadge.jsx` not found).

- [ ] **Step 3: Implement the component**

Create `frontend/src/components/InterfaceBadge.jsx` (export the pure helper alongside the default component, mirroring how `DiChannelPanel.jsx` exports `buildChannelPayload`):

```jsx
const LABELS = { iot: "IoT", fieldbus: "Fieldbus" };

export function badgeLabel(role) {
  return LABELS[role] ?? null;
}

export default function InterfaceBadge({ role }) {
  const label = badgeLabel(role);
  if (!label) return null;
  return <span className={"iface-badge iface-" + role}>{label}</span>;
}
```

- [ ] **Step 4: Render it in the inventory row**

`frontend/src/components/InventoryTable.jsx` — import at the top:

```jsx
import InterfaceBadge from "./InterfaceBadge.jsx";
```

In `Row`, add the badge next to the model cell:

```jsx
      <td>
        {((m.brand || "") + " " + (m.model || "")).trim() || "—"}
        <InterfaceBadge role={m.interface_role} />
      </td>
```

- [ ] **Step 5: Add badge styles**

Append to `frontend/src/styles.css`:

```css
.iface-badge {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  vertical-align: middle;
}
.iface-iot { background: #3743F6; color: #fff; }
.iface-fieldbus { background: #E2E8F0; color: #475569; }
```

- [ ] **Step 6: Add `interface_role` to the demo masters**

In `frontend/src/mockApi.js`, add an `interface_role` field to the mock master objects (e.g. one `"iot"`, others `"single"`) so the GitHub Pages demo shows the badge. Match the existing mock-master object shape.

- [ ] **Step 7: Run the frontend tests to verify they pass**

Run: `cd frontend && npx vitest run`
Expected: PASS (new InterfaceBadge test + existing suite).

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/InterfaceBadge.jsx frontend/src/components/InterfaceBadge.test.jsx frontend/src/components/InventoryTable.jsx frontend/src/styles.css frontend/src/mockApi.js
git commit -m "feat(ui): interface-role badge (IoT/Fieldbus) on inventory rows"
```

---

## Task 7: Frontend — graceful "not configurable" panel

**Files:**
- Create: `frontend/src/components/NotConfigurable.jsx`
- Create: `frontend/src/components/NotConfigurable.test.jsx`
- Modify: `frontend/src/components/ConnectorView.jsx`
- Modify: `frontend/src/mockApi.js` (one demo master returns `configurable:false`)

**Interfaces:**
- Consumes: the ports payload `{ configurable: false, reason: string, ports: [] }` from Task 5.
- Produces: `<NotConfigurable reason={string} />` renders a clear, non-error panel. `ConnectorView` shows it (instead of the connector grid) when `data.configurable === false`.

- [ ] **Step 1: Write the failing component test**

> **Testing convention:** no `@testing-library/react` in this project — test the exported pure helper, as in Task 6. Do **not** add test dependencies.

Create `frontend/src/components/NotConfigurable.test.jsx`:

```jsx
import { describe, it, expect } from "vitest";
import { notConfigurableMessage } from "./NotConfigurable.jsx";

describe("NotConfigurable notConfigurableMessage", () => {
  it("tells the user the master is offline when unreachable", () => {
    expect(notConfigurableMessage("unreachable")).toMatch(/ne répond pas/i);
  });
  it("explains a REST/OPC-UA interface is needed otherwise", () => {
    expect(notConfigurableMessage("no_selfdescribing_interface")).toMatch(/OPC UA/);
  });
  it("falls back to the interface message for an unknown reason", () => {
    expect(notConfigurableMessage(undefined)).toMatch(/OPC UA/);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/NotConfigurable.test.jsx`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement the component**

Create `frontend/src/components/NotConfigurable.jsx`:

```jsx
import { Info } from "lucide-react";

export function notConfigurableMessage(reason) {
  if (reason === "unreachable") {
    return "Ce maître ne répond pas sur son interface de configuration. Vérifiez qu'il est en ligne et réessayez.";
  }
  return "La configuration des ports nécessite une interface REST (IoT-Core) ou OPC UA. Ce maître n'est joignable que par le bus de terrain — utilisez son interface IoT, ou il n'est pas encore pris en charge.";
}

export default function NotConfigurable({ reason }) {
  return (
    <div className="port-empty">
      <Info size={30} aria-hidden="true" />
      <p>{notConfigurableMessage(reason)}</p>
    </div>
  );
}
```

- [ ] **Step 4: Wire it into `ConnectorView`**

`frontend/src/components/ConnectorView.jsx` — import it:

```jsx
import NotConfigurable from "./NotConfigurable.jsx";
```

After the `if (!data) return (...)` loading guard and before `const ports = data.ports;`, add:

```jsx
  if (data.configurable === false) return (
    <section className="card" style={{ padding: 16 }}>
      <button className="btn-ghost" onClick={onBack}><ArrowLeft size={15} /> Inventaire</button>
      <div className="muted mono" style={{ fontSize: 12, margin: "6px 0 12px" }}>
        {master.brand} {master.model} · {master.ip}
      </div>
      <NotConfigurable reason={data.reason} />
    </section>
  );
```

- [ ] **Step 5: Add a non-configurable demo master to the mock**

In `frontend/src/mockApi.js`, make the `ports(mac)` mock return `{ configurable: false, reason: "no_selfdescribing_interface", ports: [] }` for one demo master (ideally the one tagged `interface_role: "fieldbus"` from Task 6), and return `{ configurable: true, ... }` on the existing configurable path. Match the existing mock shape.

- [ ] **Step 6: Run the frontend tests to verify they pass**

Run: `cd frontend && npx vitest run`
Expected: PASS (all frontend tests).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/components/NotConfigurable.jsx frontend/src/components/NotConfigurable.test.jsx frontend/src/components/ConnectorView.jsx frontend/src/mockApi.js
git commit -m "feat(ui): graceful 'port config not available over this interface' panel"
```

---

## Task 8: Full verification, frontend build, journal

**Files:**
- Modify: `JOURNAL.md`
- Build artifact: `served/` (regenerated)

**Interfaces:** none (integration + docs).

- [ ] **Step 1: Run the whole backend suite**

Run: `python -m pytest -v`
Expected: PASS — the prior 112 plus the tests added here (2 `@pytest.mark.hardware` still skip when hardware is offline). If any pre-existing test broke, fix the cause before continuing.

- [ ] **Step 2: Run the whole frontend suite**

Run: `cd frontend && npx vitest run`
Expected: PASS.

- [ ] **Step 3: Build the frontend to `served/`**

Run: `cd frontend && npm run build`
Expected: build succeeds; `served/` is refreshed (FastAPI serves it; Node is build-time only).

- [ ] **Step 4: Append a dated journal entry**

Add to `JOURNAL.md` under "## Session log" (newest first), summarizing: applicationspecifictag V2 name write + 503 soft-fail, `write_port_name` now returns bool across all drivers, `name_written` recorded from the real result (false-true bug fixed), `interface_role` label + persistence, graceful `configurable:false` ports read, and the frontend badge + panel. Note test counts and that work is on `feat/remote-io-ifm-support`, not merged. List remaining pending items (live AL1590 re-validation of the name-write path; OPC UA / Modbus-map / PROFINET still deferred).

- [ ] **Step 5: Commit**

```bash
git add JOURNAL.md served
git commit -m "docs(journal): multiprotocol REST-config round (V2 name write, interface_role, graceful config) + build"
```

---

## Self-Review (completed by plan author)

**Spec coverage:**
- Spec §1 (V2 port-name write + false-`name_written` fix) → Tasks 1, 2, 3. ✅
- Spec §2 (interface-role labeling; SQLite migration) → Task 4. ✅
- Spec §3 (graceful `configurable:false`, no 5xx) → Task 5. ✅
- Spec §4 (frontend badge + graceful message) → Tasks 6, 7. ✅
- Spec "Testing (TDD)" list — detector fixture test, AutoDriver name-write (appspecifictag/503/iolwriteacyclic), PortService `name_written`, classifier role, ports-endpoint `configurable:false` → covered in Tasks 1-5. The live `@pytest.mark.hardware` AL1590 test is deferred (hardware currently offline); noted in the journal as pending.

**Placeholder scan:** no TBD/"handle edge cases"/"similar to"/bare "write tests" — every code and test step carries complete content. The two `mockApi.js` steps (6.6, 7.5) and the `test_api_ports.py` step (5.4) describe edits against files whose exact current shape must be read at execution time; each specifies the precise field/return contract to produce.

**Type consistency:** `write_port_name(...) -> bool` is defined in Task 2 and consumed in Task 3; `DeviceProfile.name_write_kind`/`name_write_path` defined in Task 1, consumed in Task 2; `interface_role` defined in Task 4, consumed in Tasks 6/7; `configurable`/`reason` produced in Task 5, consumed in Task 7. Names match across tasks.
