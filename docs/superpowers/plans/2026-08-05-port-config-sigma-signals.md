# Port-Config SIGMA Signals — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let each IO-Link port on a master be turned into a properly-typed SIGMA signal, from inside the port-config panel — capture the fields as a local draft, then publish to SIGMA in one deliberate, permanent step.

**Architecture:** Extend the existing `SigmaRegistry` so a `sigma_signals` row can be a *draft* (`signal_id` NULL) or *published* (`signal_id` set). Three new FastAPI endpoints (machines list, save draft, publish). A new "Signal SIGMA" block at the bottom of the IO-Link port panel. Reuses the already-built `sigma_client` (create/machines) and `registry`.

**Tech Stack:** Python + FastAPI + SQLite (backend); React + Vite plain JS (frontend); pytest + vitest.

**Spec:** `docs/superpowers/specs/2026-08-04-port-config-sigma-signals-design.md`. This plan supersedes the per-port/publish parts of `docs/superpowers/plans/2026-07-31-sigma-gateway-p1.md` (Tasks 3–5).

## Global Constraints

- **FACTORY-AGNOSTIC** — never hardcode SIGMA lines/machines/articles. The machine list comes from SIGMA at runtime.
- **Publishing is permanent** — a SIGMA signal cannot be renamed or deleted (405). A published port is locked in the UI and refused a re-publish server-side.
- **Never leak a token** — the machines/publish endpoints degrade gracefully and never echo credentials.
- **Signal `type` must be a recognized category** (`Temperature`, `Pression`, `Vitesse`, …) — a junk value makes the dashboard fall back to guessing. Confirmed working values: `Temperature`, `Pression`, `Vitesse`. The full canonical list is deferred; the dropdown uses the confirmed set for now.
- Brand colors: `#3743F6` accent, `#F0F5F8` bg, `#FFFFFF` cards.
- Draft rows (`signal_id IS NULL`) must NEVER enter the forward path.

---

## File Structure

- `iolink/gateway/registry.py` (modify) — `type` + `iot_number` columns, nullable `signal_id`, `save_draft`, `mark_published`, forwarder-safety filter in `min_forwarded_upto`.
- `iolink/api.py` (modify) — `SignalDraftRequest` model; `_designation` helper; `GET /api/sigma/machines`; `GET/POST /api/masters/{mac}/ports/{port}/signal`; `POST …/signal/publish`.
- `frontend/src/constants.js` (modify) — `SIGNAL_TYPES`.
- `frontend/src/api.js` (modify) — `sigmaMachines`, `getSignal`, `saveSignalDraft`, `publishSignal`.
- `frontend/src/components/PortConfigPanel.jsx` (modify) — the "Signal SIGMA" block.
- `frontend/src/styles.css` (modify) — block styling.
- `tests/test_sigma_registry.py` (modify) — draft/publish + forwarder-safety.
- `tests/test_api_signals.py` (create) — the three endpoints, offline degradation, dedupe, lock.
- `frontend/src/components/PortConfigPanel.test.jsx` (create or extend) — block renders for IO-Link, auto-suggest, lock.

---

## Task 1: Registry — draft vs published state

**Files:**
- Modify: `iolink/gateway/registry.py`
- Test: `tests/test_sigma_registry.py`

**Interfaces:**
- Consumes: existing `sigma_signals` table `(master_mac, port, signal_id, published_name, published_unit, machine_id, published_at)`.
- Produces:
  - `SigmaSignal` dataclass gains `type: str = ""`, `iot_number: str = ""`; `signal_id` is now `int | None`.
  - `save_draft(master_mac, port, *, type, name, unit, iot_number, machine_id) -> None` — upsert leaving `signal_id` NULL; never overwrites a row that already has a `signal_id`.
  - `mark_published(master_mac, port, signal_id, published_at) -> None`.
  - `min_forwarded_upto()` now ignores rows with `signal_id IS NULL`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_sigma_registry.py`:

```python
def test_a_draft_round_trips_without_a_signal_id(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="Pression pâte",
                   unit="bar", iot_number="IOT-aa-X02", machine_id=40)
    got = reg.get("aa", "X02")
    assert got.signal_id is None
    assert got.type == "Pression"
    assert got.iot_number == "IOT-aa-X02"
    assert got.published_name == "Pression pâte"
    assert got.published_unit == "bar"
    assert got.machine_id == 40


def test_mark_published_sets_the_signal_id(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "2026-08-05T00:00:00Z")
    got = reg.get("aa", "X02")
    assert got.signal_id == 99
    assert got.published_at == "2026-08-05T00:00:00Z"


def test_save_draft_does_not_overwrite_a_published_row(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "2026-08-05T00:00:00Z")
    reg.save_draft("aa", "X02", type="Vitesse", name="changed", unit="rpm",
                   iot_number="i2", machine_id=41)
    got = reg.get("aa", "X02")
    assert got.signal_id == 99            # still published
    assert got.published_name == "n"      # untouched
    assert got.type == "Pression"


def test_min_forwarded_upto_ignores_drafts(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    # a published signal with a watermark
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "t")
    reg.set_forwarded_upto(99, 500)
    # a draft on another port — must not drag the floor back to 0
    reg.save_draft("aa", "X03", type="Vitesse", name="n2", unit="rpm",
                   iot_number="i3", machine_id=40)
    assert reg.min_forwarded_upto() == 500
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd /c/Users/Administrateur/Desktop/iolink-commissioner && .venv/Scripts/python.exe -m pytest tests/test_sigma_registry.py -q`
Expected: FAIL (`save_draft`/`mark_published` don't exist; `SigmaSignal` has no `type`).

- [ ] **Step 3: Add the columns + migration in `__init__`**

In `SigmaRegistry.__init__`, after the `CREATE TABLE IF NOT EXISTS sigma_signals(...)` and its `commit()`, before the `sigma_machines` create, add the same PRAGMA-reconcile migration `inventory.py` uses:

```python
        # New columns migrate in place (older DBs predate type/iot_number).
        have = {row[1] for row in
                self._conn.execute('PRAGMA table_info(sigma_signals)')}
        for col in ("type", "iot_number"):
            if col not in have:
                self._conn.execute(
                    f'ALTER TABLE sigma_signals ADD COLUMN "{col}" TEXT')
        self._conn.commit()
```

- [ ] **Step 4: Update the dataclass and `_row`**

```python
@dataclass
class SigmaSignal:
    master_mac: str
    port: str                 # "X02" for an M12 port, "CH03" for a channel
    signal_id: int | None     # None while a draft, set once published
    published_name: str
    published_unit: str
    machine_id: int
    published_at: str
    type: str = ""
    iot_number: str = ""
```

```python
    @staticmethod
    def _row(r) -> SigmaSignal:
        sid = r["signal_id"]
        return SigmaSignal(
            master_mac=r["master_mac"], port=r["port"],
            signal_id=None if sid is None else int(sid),
            published_name=r["published_name"],
            published_unit=r["published_unit"], machine_id=int(r["machine_id"]),
            published_at=r["published_at"] or "",
            type=r["type"] or "", iot_number=r["iot_number"] or "")
```

- [ ] **Step 5: Add `save_draft` and `mark_published`**

Place after `upsert`:

```python
    def save_draft(self, master_mac: str, port: str, *, type: str, name: str,
                   unit: str, iot_number: str, machine_id: int) -> None:
        """Store/replace an unpublished signal for a port. Refuses to touch a
        row that already carries a signal_id — a published signal is immutable."""
        self._conn.execute(
            'INSERT INTO sigma_signals ("master_mac", "port", "signal_id",'
            ' "published_name", "published_unit", "machine_id", "published_at",'
            ' "type", "iot_number")'
            ' VALUES (?, ?, NULL, ?, ?, ?, NULL, ?, ?)'
            ' ON CONFLICT("master_mac", "port") DO UPDATE SET'
            ' "published_name"=excluded."published_name",'
            ' "published_unit"=excluded."published_unit",'
            ' "machine_id"=excluded."machine_id",'
            ' "type"=excluded."type",'
            ' "iot_number"=excluded."iot_number"'
            ' WHERE "sigma_signals"."signal_id" IS NULL',
            (master_mac, port, name, unit, int(machine_id), type, iot_number))
        self._conn.commit()

    def mark_published(self, master_mac: str, port: str, signal_id: int,
                       published_at: str) -> None:
        self._conn.execute(
            'UPDATE sigma_signals SET "signal_id"=?, "published_at"=?'
            ' WHERE "master_mac"=? AND "port"=?',
            (int(signal_id), published_at, master_mac, port))
        self._conn.commit()
```

- [ ] **Step 6: Filter drafts out of `min_forwarded_upto`**

Change its SELECT to exclude NULL signal ids:

```python
        rows = self._conn.execute(
            'SELECT s."signal_id", COALESCE(f."forwarded_upto", 0) AS upto'
            ' FROM sigma_signals s'
            ' LEFT JOIN sigma_forward f ON f."signal_id" = s."signal_id"'
            ' WHERE s."signal_id" IS NOT NULL'
        ).fetchall()
        return min((int(r["upto"]) for r in rows), default=0)
```

- [ ] **Step 7: Run the whole registry suite**

Run: `.venv/Scripts/python.exe -m pytest tests/test_sigma_registry.py -q`
Expected: PASS (new + existing). If an existing test constructed `SigmaSignal(...)` positionally with `signal_id`, it still works — the new fields have defaults and `signal_id` kept its position.

- [ ] **Step 8: Run the forwarder + telemetry suites (regression)**

Run: `.venv/Scripts/python.exe -m pytest tests/test_forwarder.py tests/test_api_influx.py -q`
Expected: PASS — drafts are additive; published rows behave exactly as before.

- [ ] **Step 9: Commit**

```bash
git add iolink/gateway/registry.py tests/test_sigma_registry.py
git commit -m "feat(gateway): registry supports draft vs published signals"
```

---

## Task 2: Endpoint — list SIGMA machines

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_signals.py` (create)

**Interfaces:**
- Consumes: `sigma_client.SigmaClient.machines()`, `sigma_client.load_config`.
- Produces: `GET /api/sigma/machines` → `[{ "id": int, "code": str, "label": str }]`; `[]` when SIGMA is unconfigured or unreachable. The user picks a machine by its **Code** (e.g. `PET-01`); the app sends the matching `id` as `machineId` on create — association is always by the stable numeric id, never the code string.

- [ ] **Step 1: Write the failing test**

Create `tests/test_api_signals.py`:

```python
"""Port-config SIGMA signal endpoints, wired with fakes — no network, no secrets."""
import pytest
from fastapi.testclient import TestClient

from iolink.api import create_app


class FakeDriver:
    def identify_all(self):
        return []
    def set_ip(self, *a, **k):
        pass
    def blink(self, mac):
        pass


def _app(tmp_path, monkeypatch, sigma=None):
    # Default: SIGMA unconfigured, regardless of any real secrets on disk.
    monkeypatch.setattr("iolink.api.influx_client.load_config", lambda: None)
    monkeypatch.setattr("iolink.api.sigma_client.load_config",
                        lambda: (sigma or (None, None))[0])
    if sigma is not None:
        cfg, client = sigma
        monkeypatch.setattr("iolink.api.sigma_client.SigmaClient",
                            lambda c: client)
    return create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                      edge_subnet="192.168.1.0/24",
                      driver_lookup=lambda n, ip=None: FakeDriver())


def test_machines_is_empty_when_sigma_unconfigured(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))
    r = client.get("/api/sigma/machines")
    assert r.status_code == 200
    assert r.json() == []


class FakeSigma:
    def __init__(self):
        self.created = []
        self._signals = []
    def machines(self):
        return [{"id": 40, "code": "PET-01", "designation": "Pétrin L1"},
                {"id": 41, "code": "ROT-01", "designation": ""}]
    def signals(self):
        return self._signals
    def create_signal(self, payload):
        self.created.append(payload)
        return {"id": 500}


def test_machines_returns_labelled_list(tmp_path, monkeypatch):
    fake = FakeSigma()
    cfg = object()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(cfg, fake)))
    r = client.get("/api/sigma/machines")
    assert r.status_code == 200
    assert r.json() == [{"id": 40, "code": "PET-01", "label": "PET-01 — Pétrin L1"},
                        {"id": 41, "code": "ROT-01", "label": "ROT-01"}]


def test_machines_never_leaks_a_token(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    assert "token" not in client.get("/api/sigma/machines").text.lower()
```

- [ ] **Step 2: Run it and watch it fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_signals.py -q`
Expected: FAIL (404 — endpoint not defined).

- [ ] **Step 3: Add the machines endpoint**

In `iolink/api.py`, inside `create_app`, near the other telemetry routes (after `telemetry_status`). First add a client helper next to `_sigma_cfg`:

```python
    def _sigma_client():
        return sigma_client.SigmaClient(_sigma_cfg) if _sigma_cfg else None

    sig_registry = SigmaRegistry(db_path)

    def _designation(port: int) -> str:
        return f"X{port:02d}"
```

Then the route:

```python
    @app.get("/api/sigma/machines")
    def sigma_machines():
        client = _sigma_client()
        if client is None:
            return []
        try:
            machines = client.machines()
        except sigma_client.SigmaError:
            return []      # offline is a normal edge state, not an error page
        out = []
        for m in machines:
            code = m.get("code") or ""
            label = " — ".join(str(x) for x in (code, m.get("designation")) if x)
            out.append({"id": m.get("id"), "code": code,
                        "label": label or str(m.get("id"))})
        return out
```

- [ ] **Step 4: Run it and watch it pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_signals.py -q`
Expected: PASS (the 3 machines tests).

- [ ] **Step 5: Commit**

```bash
git add iolink/api.py tests/test_api_signals.py
git commit -m "feat(api): GET /api/sigma/machines for the signal machine picker"
```

---

## Task 3: Endpoints — save draft, read, publish

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_signals.py`

**Interfaces:**
- Consumes: `sig_registry.save_draft/get/mark_published`, `_sigma_client`, `_designation`.
- Produces:
  - `class SignalDraftRequest(BaseModel)` — `type, name, iotNumber, machineId, unit`.
  - `GET /api/masters/{mac}/ports/{port}/signal` → the stored signal (or `null`).
  - `POST …/signal` → saves the draft, returns it; 409 if already published.
  - `POST …/signal/publish` → dedupes on `(machineId, iotNumber, port)`, else `create_signal`, stores `signalId`. 409 if unconfigured / already published, 404 if no draft, 502 on SIGMA error.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_api_signals.py`:

```python
def _draft_body():
    return {"type": "Pression", "name": "Pression pâte",
            "iotNumber": "IOT-aa-X02", "machineId": 40, "unit": "bar"}


def test_draft_saves_and_reads_back(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), FakeSigma())))
    r = client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    assert r.status_code == 200
    got = client.get("/api/masters/aa/ports/2/signal").json()
    assert got["type"] == "Pression"
    assert got["iotNumber"] == "IOT-aa-X02"
    assert got["port"] == "X02"
    assert got["signalId"] is None


def test_publish_creates_the_signal_and_locks_it(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    r = client.post("/api/masters/aa/ports/2/signal/publish")
    assert r.status_code == 200
    assert r.json()["signalId"] == 500
    assert fake.created == [{"machineId": 40, "iotNumber": "IOT-aa-X02",
                             "port": "X02", "name": "Pression pâte",
                             "unit": "bar", "type": "Pression"}]
    # re-publish is refused
    assert client.post("/api/masters/aa/ports/2/signal/publish").status_code == 409


def test_publish_adopts_an_existing_matching_signal(tmp_path, monkeypatch):
    fake = FakeSigma()
    fake._signals = [{"id": 7, "machineId": 40, "iotNumber": "IOT-aa-X02",
                      "port": "X02"}]
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    r = client.post("/api/masters/aa/ports/2/signal/publish")
    assert r.json()["signalId"] == 7
    assert fake.created == []          # adopted, nothing created


def test_publish_without_sigma_is_refused(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch))   # unconfigured
    # a draft can still be saved offline
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    assert client.post("/api/masters/aa/ports/2/signal/publish").status_code == 409


def test_saving_a_draft_on_a_published_port_is_refused(tmp_path, monkeypatch):
    fake = FakeSigma()
    client = TestClient(_app(tmp_path, monkeypatch, sigma=(object(), fake)))
    client.post("/api/masters/aa/ports/2/signal", json=_draft_body())
    client.post("/api/masters/aa/ports/2/signal/publish")
    assert client.post("/api/masters/aa/ports/2/signal",
                       json=_draft_body()).status_code == 409
```

- [ ] **Step 2: Run them and watch them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_signals.py -q`
Expected: FAIL (endpoints not defined).

- [ ] **Step 3: Add the request model**

Next to the other `BaseModel`s near the top of `iolink/api.py`:

```python
class SignalDraftRequest(BaseModel):
    type: str
    name: str
    iotNumber: str
    machineId: int
    unit: str = ""
```

- [ ] **Step 4: Add the three routes**

In `create_app`, after `sigma_machines`:

```python
    @app.get("/api/masters/{mac}/ports/{port}/signal")
    def get_signal(mac: str, port: int):
        row = sig_registry.get(mac, _designation(port))
        if row is None:
            return None
        return {"type": row.type, "name": row.published_name,
                "iotNumber": row.iot_number, "machineId": row.machine_id,
                "unit": row.published_unit, "port": row.port,
                "signalId": row.signal_id}

    @app.post("/api/masters/{mac}/ports/{port}/signal")
    def save_signal(mac: str, port: int, body: SignalDraftRequest):
        designation = _designation(port)
        existing = sig_registry.get(mac, designation)
        if existing is not None and existing.signal_id is not None:
            raise HTTPException(status_code=409, detail="already_published")
        sig_registry.save_draft(
            mac, designation, type=body.type, name=body.name, unit=body.unit,
            iot_number=body.iotNumber, machine_id=body.machineId)
        return get_signal(mac, port)

    @app.post("/api/masters/{mac}/ports/{port}/signal/publish")
    def publish_signal(mac: str, port: int):
        from datetime import datetime, timezone
        client = _sigma_client()
        if client is None:
            raise HTTPException(status_code=409, detail="sigma_not_configured")
        designation = _designation(port)
        row = sig_registry.get(mac, designation)
        if row is None:
            raise HTTPException(status_code=404, detail="no_draft")
        if row.signal_id is not None:
            raise HTTPException(status_code=409, detail="already_published")
        try:
            signal_id = None
            for s in client.signals():          # dedupe — adopt a match
                if (s.get("machineId") == row.machine_id and
                        s.get("iotNumber") == row.iot_number and
                        s.get("port") == row.port):
                    signal_id = s.get("id"); break
            if signal_id is None:
                created = client.create_signal({
                    "machineId": row.machine_id, "iotNumber": row.iot_number,
                    "port": row.port, "name": row.published_name,
                    "unit": row.published_unit, "type": row.type})
                signal_id = created.get("id") or created.get("signalId")
        except sigma_client.SigmaError as e:
            raise HTTPException(status_code=502, detail=e.status)
        sig_registry.mark_published(mac, designation, int(signal_id),
                                    datetime.now(timezone.utc).isoformat())
        return get_signal(mac, port)
```

- [ ] **Step 5: Run them and watch them pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_signals.py -q`
Expected: PASS (all machines + draft/publish tests).

- [ ] **Step 6: Full backend suite (regression)**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: PASS — no existing test touched.

- [ ] **Step 7: Commit**

```bash
git add iolink/api.py tests/test_api_signals.py
git commit -m "feat(api): save signal drafts and publish them to SIGMA"
```

---

## Task 4: Frontend — the "Signal SIGMA" block

**Files:**
- Modify: `frontend/src/constants.js`, `frontend/src/api.js`, `frontend/src/components/PortConfigPanel.jsx`, `frontend/src/styles.css`
- Test: `frontend/src/components/PortConfigPanel.test.jsx`

**Interfaces:**
- Consumes: `api.sigmaMachines()`, `api.getSignal(mac, port)`, `api.saveSignalDraft(mac, port, body)`, `api.publishSignal(mac, port)`.
- Produces: a block, shown only for IO-Link ports, below "Mesure".

- [ ] **Step 1: Add the type list and API calls**

`frontend/src/constants.js` — append (value = string sent to SIGMA, label = French display; values are the confirmed-recognized set, refine when the canonical list lands):

```javascript
export const SIGNAL_TYPES = [
  { value: "Temperature", label: "Température" },
  { value: "Pression", label: "Pression" },
  { value: "Vitesse", label: "Vitesse" },
  { value: "Courant", label: "Courant" },
];
```

`frontend/src/api.js` — add to the `realApi` object (near `processData`):

```javascript
  sigmaMachines: () => j("/api/sigma/machines"),
  getSignal: (mac, port) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal`),
  saveSignalDraft: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal`, body),
  publishSignal: (mac, port) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal/publish`),
```

- [ ] **Step 2: Write the failing component test**

Create/extend `frontend/src/components/PortConfigPanel.test.jsx`. Mock `../api.js` so the block has data:

```javascript
import { render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import PortConfigPanel from "./PortConfigPanel.jsx";

vi.mock("../api.js", () => ({
  api: {
    identity: vi.fn(async () => ({ ok: true, body: [] })),
    sigmaMachines: vi.fn(async () => [{ id: 40, label: "PET-01 — Pétrin L1" }]),
    getSignal: vi.fn(async () => null),
    saveSignalDraft: vi.fn(async () => ({ ok: true, body: {} })),
    publishSignal: vi.fn(async () => ({ ok: true, body: { signalId: 500 } })),
  },
}));

const ioLinkPort = { port: 2, mode: "IO-Link", connected_device: "TA2105",
                     name: "", unit: "", pin2: "IO-Link" };
const caps = { can_write_mode: true, can_write_unit: true, can_read_isdu: true };

describe("Signal SIGMA block", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the block for an IO-Link port with the machine list", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    expect(await screen.findByText("Signal SIGMA")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/PET-01/)).toBeInTheDocument());
  });

  it("auto-suggests id IoT as IOT-<mac>-<designation>", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const iot = await screen.findByLabelText("id IoT");
    expect(iot.value).toBe("IOT-aa-X02");
  });
});
```

- [ ] **Step 3: Run it and watch it fail**

Run: `cd frontend && npm test -- PortConfigPanel`
Expected: FAIL (no "Signal SIGMA" text; `getByLabelText("id IoT")` not found).

- [ ] **Step 4: Add the block to `PortConfigPanel.jsx`**

At the top, extend imports:

```javascript
import { UNITS, PIN4_MODES, PIN2_MODES, SIGNAL_TYPES } from "../constants.js";
```

Add state (near the other `useState` calls):

```javascript
  const [machines, setMachines] = useState([]);
  const [sigType, setSigType] = useState(SIGNAL_TYPES[0].value);
  const [iotNumber, setIotNumber] = useState("");
  const [machineId, setMachineId] = useState("");
  const [signalId, setSignalId] = useState(null);
  const [sigBusy, setSigBusy] = useState(false);
  const [sigError, setSigError] = useState("");
```

Reset them in the existing `useEffect([port])` reset block:

```javascript
    setSigType(SIGNAL_TYPES[0].value);
    setIotNumber("");
    setMachineId("");
    setSignalId(null);
    setSigError("");
```

Load machines + any stored signal when an IO-Link port is selected (new effect, mirrors the identity effect):

```javascript
  useEffect(() => {
    let cancelled = false;
    if (!port || !isIoLink || !mac) return;
    const designation = `X${String(port.port).padStart(2, "0")}`;
    (async () => {
      const ms = await api.sigmaMachines();
      if (cancelled) return;
      setMachines(Array.isArray(ms) ? ms : []);
      const r = await api.getSignal(mac, port.port);
      if (cancelled) return;
      const sig = r && r.ok !== false ? (r.body ?? r) : null;
      if (sig) {
        setSigType(sig.type || SIGNAL_TYPES[0].value);
        setIotNumber(sig.iotNumber || `IOT-${mac}-${designation}`);
        setMachineId(sig.machineId ?? "");
        setSignalId(sig.signalId ?? null);
      } else {
        setIotNumber(`IOT-${mac}-${designation}`);
      }
    })();
    return () => { cancelled = true; };
  }, [mac, port?.port, isIoLink]);
```

Add the handlers (near `save`):

```javascript
  const published = signalId != null;

  async function saveSignal() {
    setSigBusy(true); setSigError("");
    try {
      const body = { type: sigType, name, iotNumber,
                     machineId: Number(machineId), unit: ioddUnit || unit };
      const r = await api.saveSignalDraft(mac, port.port, body);
      if (r && r.ok === false) setSigError(r.body?.detail || "erreur");
    } finally { setSigBusy(false); }
  }

  async function publishSignal() {
    if (!window.confirm(
      "Créer ce signal dans SIGMA ?\n\nCette action est définitive : " +
      "un signal SIGMA ne peut être ni renommé ni supprimé.")) return;
    setSigBusy(true); setSigError("");
    try {
      await saveSignal();
      const r = await api.publishSignal(mac, port.port);
      if (r && r.ok === false) setSigError(r.body?.detail || "échec de publication");
      else setSignalId((r.body ?? r)?.signalId ?? null);
    } finally { setSigBusy(false); }
  }
```

Render the block — insert it at the end of the `isIoLink && (...)` "Mesure" section, right after the closing of the IODD `<details>`/status notes, still inside the panel:

```javascript
      {isIoLink && (
        <div className="field signal-sigma">
          <span><Broadcast size={14} /> Signal SIGMA</span>

          {published ? (
            <p className="field-status ok">Signal #{signalId} publié — verrouillé.</p>
          ) : (
            <>
              <label className="field">
                <span>Type</span>
                <select value={sigType} onChange={(e) => setSigType(e.target.value)}>
                  {SIGNAL_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </label>

              <label className="field">
                <span>id IoT</span>
                <input type="text" value={iotNumber}
                  onChange={(e) => setIotNumber(e.target.value)} />
              </label>

              <label className="field">
                <span>Machine</span>
                <select value={machineId} onChange={(e) => setMachineId(e.target.value)}>
                  <option value="">— choisir —</option>
                  {machines.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                </select>
              </label>

              <div className="signal-readonly">
                <span>Port <strong>{`X${String(port.port).padStart(2, "0")}`}</strong></span>
                <span>Unité <strong>{ioddUnit || unit}</strong></span>
              </div>

              <div className="signal-actions">
                <button type="button" className="btn-ghost" onClick={saveSignal} disabled={sigBusy}>
                  <Save size={14} /> Enregistrer le signal
                </button>
                <button type="button" className="btn-primary" onClick={publishSignal}
                  disabled={sigBusy || !machineId || machines.length === 0}>
                  <UploadCloud size={14} /> Créer le signal SIGMA
                </button>
              </div>
              {machines.length === 0 && (
                <p className="field-note">SIGMA non connecté — brouillon enregistré localement.</p>
              )}
              {sigError && <p className="field-status danger">{sigError}</p>}
            </>
          )}
        </div>
      )}
```

Add the two new icons to the lucide import on line 2:

```javascript
import { CircleCheck, Circle, MousePointerClick, Save, RefreshCw, Radio as Broadcast, UploadCloud } from "lucide-react";
```

- [ ] **Step 5: Style the block**

Append to `frontend/src/styles.css`:

```css
.signal-sigma { border-top: 1px solid #E3EAF0; padding-top: 12px; }
.signal-sigma > span:first-child { display: flex; align-items: center; gap: 6px;
  font-weight: 600; color: #3743F6; }
.signal-readonly { display: flex; gap: 16px; font-size: 13px; color: #5A6B7B;
  margin: 8px 0; }
.signal-actions { display: flex; gap: 8px; margin-top: 8px; }
.signal-actions button { flex: 1; }
```

- [ ] **Step 6: Run the component test**

Run: `cd frontend && npm test -- PortConfigPanel`
Expected: PASS (block renders, machine list shows, id IoT auto-suggests `IOT-aa-X02`).

- [ ] **Step 7: Full frontend suite (regression)**

Run: `cd frontend && npm test`
Expected: PASS — existing panel/component tests unaffected.

- [ ] **Step 8: Build + eyeball in the demo**

Run: `cd frontend && npm run build`
Then start `python demo.py`, open an IO-Link port, confirm the block appears after Mesure, the machine dropdown is empty (demo has no SIGMA), the publish button is disabled, and the draft save works.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/constants.js frontend/src/api.js frontend/src/components/PortConfigPanel.jsx frontend/src/components/PortConfigPanel.test.jsx frontend/src/styles.css served
git commit -m "feat(ui): Signal SIGMA block on the IO-Link port panel"
```

---

## Wrap-up (after all tasks)

- [ ] Append a dated entry to `JOURNAL.md` (newest first): feature built, endpoints added, draft/publish flow, tests green.
- [ ] Leave `git push` to Hicham (`feat/remote-io-ifm-support`).

## Self-Review notes

- **Spec coverage:** data model (Task 1), 3 endpoints (Tasks 2–3), frontend block (Task 4), offline degradation (machines→`[]`, publish→409), forwarder-safety (Task 1 Step 6). All covered.
- **Spec refinement:** `SignalDraftRequest` includes `unit` (spec listed `type,name,iotNumber,machineId`). `unit` is needed to build the create payload and the registry already has the `published_unit` column; the frontend already knows it from the IODD. This is the one intentional deviation.
- **Type consistency:** `save_draft`/`mark_published`/`get`/`_row`, `_designation` → `X{port:02d}`, and the `signalId`/`machineId` JSON keys are used identically across api ↔ frontend.
