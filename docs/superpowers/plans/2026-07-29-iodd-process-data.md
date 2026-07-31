# IODD Process Data (S3b) Implementation Plan

> **For agentic workers:** implement task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Show a sensor's live reading decoded through its IODD — `3.00 bar`, not `0x012C`.

**Architecture:** Process data reuses the S3 pipeline whole. The parser synthesises the
`V_ProcessDataInput` pseudo-variable from `<ProcessDataIn>`; params carry a `source`
flag; the service fetches one extra payload from the master's `pdin` leaf instead of
ISDU. Scaling, conditions, translations and the codec are unchanged.

**Tech Stack:** Python 3.11 + FastAPI + pytest; React/Vite + vitest.

## Global Constraints

- FACTORY-AGNOSTIC — no SIGMA-specific lines/machines/articles.
- Never guess a unit symbol. Unknown code -> `""`.
- `iot_503` means "no device on this port", never "read failed".
- Vendor concepts (ifm paths, JSON shapes) stay inside `iolink/vendors/`.
- Brand colours: `#3743F6` accent, `#F0F5F8` background, `#FFFFFF` cards.
- Run `python -m pytest` (backend) and `npm test` in `web/` (frontend) before each commit.

---

### Task 1: `Param.source`

**Files:**
- Modify: `iolink/iodd/types.py`
- Test: `tests/test_iodd_types.py`

**Interfaces:**
- Produces: `Param.source: str` (`"isdu"` | `"pdin"`), `Param.key` -> `"pd:<subindex>"`
  when source is `"pdin"`, `Param.writable` -> `False` when source is `"pdin"`.

- [ ] **Step 1: Write failing tests**

```python
from iolink.iodd.types import Datatype, Param

def _p(**kw):
    base = dict(index=0, subindex=1, name="p", description="", access="rw",
                datatype=Datatype(kind="UIntegerT", bit_length=8))
    base.update(kw)
    return Param(**base)

def test_isdu_param_keeps_index_subindex_key():
    assert _p(index=580).key == "580:1"

def test_process_data_param_uses_a_pd_key():
    # index 0 is a legal ISDU index, so "0:1" would collide.
    assert _p(source="pdin").key == "pd:1"

def test_process_data_is_never_writable():
    # The IODD may declare rw; process data still cannot be written this way.
    assert _p(source="pdin", access="rw").writable is False
```

- [ ] **Step 2: Run and watch it fail** — `python -m pytest tests/test_iodd_types.py -v`
- [ ] **Step 3: Implement** — add `source: str = "isdu"` to `Param`; branch `key` and `writable`.
- [ ] **Step 4: Full suite green** — `python -m pytest`
- [ ] **Step 5: Commit** — `feat(iodd): mark params with their data source`

---

### Task 2: Parse `<ProcessDataIn>`

**Files:**
- Modify: `iolink/iodd/parser.py`
- Test: `tests/test_iodd_parser.py`

**Interfaces:**
- Consumes: `Param.source` (Task 1).
- Produces: menus containing process-data params; `_collect_variables` result gains a
  `V_ProcessDataInput` entry with `{"index": None, "source": "pdin", "items": {...}}`.

Implementation notes:
- New `_process_data_variable(root, texts)` reads `<ProcessDataIn>`. `RecordT` -> one
  item per `RecordItem` (honouring `bitOffset`, `subindex`, `SimpleDatatype`,
  `ValueRange`, `SingleValue`). A non-record `Datatype` -> a single item at subindex 0.
- Register it under key `"V_ProcessDataInput"` in the variables dict.
- `_param_from_ref` must not require an `index`, and must pass `source` through.
- `_condition` must ignore a variable with no index (a condition can never be a
  process-data value) and return `None`.

- [ ] **Step 1: Write failing tests** (fixture-backed — the real PN7070)

```python
PN7070 = "docs/iodd-samples/ifm-00018F_V104326821-20140909-IODD1.1.zip"

def _pn7070():
    from iolink.iodd import store
    return store.parse_package(open(PN7070, "rb").read())

def _walk(menus):
    out = []
    for m in menus:
        out += m.params
        out += _walk(m.submenus)
    return out

def test_process_data_appears_in_the_menus():
    desc = _pn7070()
    pd = [p for p in _walk(desc.menus["maintenance"]) if p.source == "pdin"]
    assert pd, "process data was dropped"

def test_the_measurement_is_14_bits_at_offset_2():
    desc = _pn7070()
    value = next(p for p in _walk(desc.menus["maintenance"])
                 if p.source == "pdin" and p.key == "pd:1")
    assert value.datatype.kind == "IntegerT"
    assert value.datatype.bit_length == 14
    assert value.datatype.bit_offset == 2

def test_the_menu_reference_supplies_the_unit_and_gradient():
    desc = _pn7070()
    value = next(p for p in _walk(desc.menus["maintenance"])
                 if p.source == "pdin" and p.key == "pd:1")
    assert value.unit == "1137"          # bar, the default variant
    assert value.datatype.gradient == 1.0

def test_the_switch_outputs_are_booleans():
    desc = _pn7070()
    bits = [p for p in _walk(desc.menus["maintenance"])
            if p.source == "pdin" and p.key in ("pd:2", "pd:3")]
    assert len(bits) == 2
    assert all(b.datatype.kind == "BooleanT" for b in bits)
```

- [ ] **Step 2: Run and watch them fail** — `python -m pytest tests/test_iodd_parser.py -v`
- [ ] **Step 3: Implement `_process_data_variable` and wire it in**
- [ ] **Step 4: Full suite green.** The S3 parameter tests must be unaffected —
      if a parameter count changed, the pseudo-variable is leaking into ISDU reads.
- [ ] **Step 5: Commit** — `feat(iodd): parse ProcessDataIn into the menu tree`

---

### Task 3: Driver support for `pdin`

**Files:**
- Modify: `iolink/vendors/profile.py`, `iolink/vendors/ifm.py`,
  `iolink/vendors/auto.py`, `iolink/vendors/detectors.py`, `iolink/vendors/base.py`
- Test: `tests/test_vendors_ifm.py`, `tests/test_detectors.py`

**Interfaces:**
- Produces: `driver.read_process_data(ip, port) -> bytes`;
  capability `can_read_pdin: bool`; `DeviceProfile.pdin_path: str | None`.

- [ ] **Step 1: Write failing tests**

```python
def test_reads_process_data_as_bytes(fake_ifm):
    fake_ifm.responses["/iolinkmaster/port[2]/iolinkdevice/pdin/getdata"] = \
        {"data": {"value": "012C"}}
    assert fake_ifm.driver.read_process_data("192.168.1.11", 2) == b"\x01\x2c"

def test_an_empty_port_reads_as_empty_not_as_an_error(fake_ifm):
    # iot_503 is "nothing plugged in", the same meaning it carries in S1.
    fake_ifm.status["/iolinkmaster/port[3]/iolinkdevice/pdin/getdata"] = 503
    assert fake_ifm.driver.read_process_data("192.168.1.11", 3) == b""

def test_detector_reports_pdin_when_the_leaf_exists(al1590_tree):
    assert detect(al1590_tree).capabilities["can_read_pdin"] is True

def test_remote_io_has_no_process_data(al4042_tree):
    assert detect_remote_io(al4042_tree).capabilities["can_read_pdin"] is False
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement.** `AutoDriver.read_process_data` raises
      `NotImplementedError("pdin_unsupported")` when `pdin_path` is `None`.
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(vendors): read a port's process data`

---

### Task 4: Service

**Files:**
- Modify: `iolink/iodd/params.py`
- Test: `tests/test_iodd_params.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces: `ParamService.read_process_data(mac, port, role="maintenance") -> dict`
  with `{"values": [...], "read_at": str}`; `read()` rows now include `source`.

Implementation notes:
- `read()` fetches the pdin payload once when any param has `source == "pdin"`.
- `read_process_data()` caches the condition payloads per `(mac, port)`;
  `write()` clears that cache for the port it wrote to.
- `write()` raises `ParamError("param_read_only", key)` for a `pd:` key.

- [ ] **Step 1: Write failing tests**

```python
def test_read_decodes_the_live_value_through_the_gradient(svc):
    svc.driver.pdin[(2,)] = b"\x04\xb0"      # 1200 >> 2 = 300 raw
    rows = svc.read_process_data("00:02:01:00:00:AA", 2)["values"]
    assert next(r for r in rows if r["key"] == "pd:1")["value"] == 300.0

def test_an_empty_port_is_reported_as_no_device(svc):
    svc.driver.pdin[(3,)] = b""
    with pytest.raises(ParamError) as exc:
        svc.read_process_data("00:02:01:00:00:AA", 3)
    assert exc.value.status == "no_device"

def test_writing_process_data_is_refused(svc):
    with pytest.raises(ParamError) as exc:
        svc.write("00:02:01:00:00:AA", 2, {"pd:1": 5})
    assert exc.value.status == "param_read_only"

def test_a_poll_does_not_re_read_the_condition_every_time(svc):
    svc.read_process_data("00:02:01:00:00:AA", 2)
    before = svc.driver.isdu_reads
    svc.read_process_data("00:02:01:00:00:AA", 2)
    assert svc.driver.isdu_reads == before, "condition should be cached"

def test_a_write_invalidates_the_condition_cache(svc):
    svc.read_process_data("00:02:01:00:00:AA", 2)
    before = svc.driver.isdu_reads
    svc.write("00:02:01:00:00:AA", 2, {"580:0": 1})
    svc.read_process_data("00:02:01:00:00:AA", 2)
    assert svc.driver.isdu_reads > before
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(iodd): serve decoded process data`

---

### Task 5: API endpoint

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_iodd.py`

- [ ] **Step 1: Write failing tests**

```python
def test_process_data_endpoint_returns_decoded_values(client):
    res = client.get("/api/masters/00:02:01:00:00:AA/ports/2/process-data")
    assert res.status_code == 200
    assert res.json()["values"][0]["unit_symbol"] == ""     # no unit table yet

def test_an_empty_port_is_404_no_device(client):
    res = client.get("/api/masters/00:02:01:00:00:AA/ports/3/process-data")
    assert res.status_code == 404
    assert res.json()["detail"] == "no_device"
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement**, reusing S3's `ParamError` -> HTTP status map;
      add `no_device` -> 404.
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(api): process data endpoint`

---

### Task 6: Demo hardware

**Files:**
- Modify: `demo.py`

Port 2 (the real PN7070 ids) must serve a plausible, *moving* pdin word so the
strip visibly updates: 14-bit value at bit offset 2 plus two switch bits.

- [ ] **Step 1: Implement** `FakeVendor.read_process_data`, sweeping the raw
      measurement over the device's declared 0–420 range and toggling the
      switch bits at a threshold. Add `can_read_pdin: True` to `capabilities()`.
- [ ] **Step 2: Verify by hand** — `python demo.py`, then
      `curl http://127.0.0.1:8099/api/masters/00:02:01:00:00:AA/ports/2/process-data`
      twice; the value must differ.
- [ ] **Step 3: Commit** — `chore(demo): serve moving process data`

---

### Task 7: Live value strip

**Files:**
- Create: `web/src/components/ProcessDataStrip.jsx`
- Modify: `web/src/components/PortConfigPanel.jsx`, `web/src/api.js`,
  `web/src/mockApi.js`, `web/src/styles.css`
- Test: `web/src/components/ProcessDataStrip.test.jsx`

Requirements:
- Renders above the parameter form.
- Polls every 1000 ms; clears the interval on unmount and when
  `document.hidden`.
- Stops after 3 consecutive failures and shows the reason.
- Booleans render as labelled pills from the IODD's `values` map.
- `displayFormat="Dec.2"` fixes decimals; absent -> the value as returned.
- Renders nothing at all when the port has no IODD.

- [ ] **Step 1: Write failing tests** — a value renders with its decimals; the
      poll stops on unmount; three failures stop the poll.
- [ ] **Step 2: Run and watch them fail** — `npm test`
- [ ] **Step 3: Implement**
- [ ] **Step 4: `npm test` green**
- [ ] **Step 5: Commit** — `feat(web): live process data strip`

---

### Task 8: Verify live and journal

- [ ] **Step 1:** `python demo.py`, open port X02, confirm the strip shows a
      moving value with the right decimals and the two switch pills.
- [ ] **Step 2:** Confirm X01 (TA2105, no IODD) renders no strip and no crash.
- [ ] **Step 3:** Full backend + frontend suites green.
- [ ] **Step 4:** Append a dated entry to `JOURNAL.md`, newest first.
- [ ] **Step 5: Commit** — `docs: journal S3b`
