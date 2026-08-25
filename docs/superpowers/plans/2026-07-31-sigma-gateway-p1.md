# SIGMA Gateway P1 — Implementation Plan

> **For agentic workers:** implement task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Spec:** `docs/superpowers/specs/2026-07-28-sigma-edge-gateway-design.md` (§5, §6).

**Goal:** Publish a master's port configuration to SIGMA as machine-signals, and
remember the `signalId` SIGMA returns.

**Architecture:** New `iolink/gateway/` package. Nothing in discovery, the vendor
drivers, the classifier or port config is touched. `sigma_client` speaks HTTP and
knows nothing about IO-Link; `registry` owns the SQLite state; `publisher` owns
the mapping, dedupe and drift rules and knows nothing about HTTP framing.

**Tech Stack:** Python 3.11 + FastAPI + httpx + SQLite; React/Vite + vitest.

## Global Constraints

- **A SIGMA signal is immutable** (spec §2.3): create-only, no PUT/PATCH/DELETE.
  Every design choice below follows from this. An accidental publish is permanent.
- **Publishing is never automatic** (§6.2) — only an explicit user action.
- **FACTORY-AGNOSTIC**: no customer's machine, line or article may appear in the
  codebase. The machine list is fetched from SIGMA at runtime.
- **Never guess a unit** (§9): an unmapped unit blocks publication with a clear
  message. Same rule as `iolink/iodd/units.py`.
- **Secrets:** `secrets/sigma.json` is git-ignored and never committed. Never
  print a credential to a log, an error message, or an API response.
- Absent secrets file → the SIGMA feature is inert and says so; commissioning
  keeps working exactly as today.
- Run `python -m pytest` and `npm test` (in `frontend/`) before each commit.
- Currently green: **366 backend / 2 skipped, 47 frontend**.

## Decisions this plan locks in

Both are **permanent once the first signal is published** (§2.3) and neither can
be confirmed until Hicham supplies SIGMA credentials.

1. **`port` string = the app's own designation** — `X01`…`X08` for IO-Link ports,
   `CH01`…`CH16` for remote-IO channels (§6.5b). SIGMA's example is `"A1"`, so
   this is our convention, not SIGMA's requirement. It lives in ONE function,
   `publisher.port_designation()`, so it is a one-line change *before* the first
   publish and unchangeable after.
2. **`type` is always sent, default `"telemetry"`** (§5). Believed to be the cause
   of the "Autre" mislabelling; unproven until a real signal is inspected.

---

### Task 1: `sigma_client` — HTTP to SIGMA

**Files:**
- Create: `iolink/gateway/__init__.py`, `iolink/gateway/sigma_client.py`
- Test: `tests/test_sigma_client.py`

**Interfaces:**
- Produces:
  - `SigmaConfig(base_url: str, username: str, password: str, site: str = "")`
  - `load_config(path="secrets/sigma.json") -> SigmaConfig | None` — `None` when
    absent or unreadable; never raises.
  - `SigmaError(Exception)` with `.status: str` and `.detail: str`
  - `class SigmaClient(config, transport=None)` with
    `login()`, `machines() -> list[dict]`, `signals() -> list[dict]`,
    `create_signal(payload: dict) -> dict`, `send_value(payload: dict) -> dict`
- `transport` is the httpx test seam, exactly as the vendor-driver tests use it.

Implementation notes:
- One `httpx.Client` per SigmaClient, `timeout=10`.
- Token cached in memory. On **401**: re-login once, retry the request once, then
  raise `SigmaError("auth_failed")`. Never loop.
- Status mapping: 401 -> `auth_failed`, 4xx -> `rejected`, 5xx -> `sigma_error`,
  transport failure -> `unreachable`.
- **`SigmaError.detail` must never contain the password.** Build it from the
  response body and status line only.

- [ ] **Step 1: Write the failing tests**

```python
import httpx
import pytest

from iolink.gateway.sigma_client import (SigmaClient, SigmaConfig, SigmaError,
                                         load_config)

CFG = SigmaConfig(base_url="https://sigma.example", username="u", password="p")


def _client(handler):
    return SigmaClient(CFG, transport=httpx.MockTransport(handler))


def test_login_sends_credentials_and_keeps_the_token():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"token": "jwt-1"})

    c = _client(handler)
    c.login()
    assert seen == ["/api/login"]
    assert c.token == "jwt-1"


def test_calls_carry_the_bearer_token():
    auth = []

    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(200, json={"token": "jwt-1"})
        auth.append(request.headers.get("authorization"))
        return httpx.Response(200, json=[])

    _client(handler).machines()
    assert auth == ["Bearer jwt-1"]


def test_a_401_refreshes_the_token_once_and_retries():
    """Token lifetime is undocumented, so expiry is detected, not predicted."""
    calls = {"login": 0, "machines": 0}

    def handler(request):
        if request.url.path == "/api/login":
            calls["login"] += 1
            return httpx.Response(200, json={"token": f"jwt-{calls['login']}"})
        calls["machines"] += 1
        if calls["machines"] == 1:
            return httpx.Response(401, json={"message": "expired"})
        return httpx.Response(200, json=[{"id": 7}])

    assert _client(handler).machines() == [{"id": 7}]
    assert calls == {"login": 2, "machines": 2}


def test_a_second_401_gives_up_rather_than_looping():
    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(200, json={"token": "jwt"})
        return httpx.Response(401, json={})

    with pytest.raises(SigmaError) as exc:
        _client(handler).machines()
    assert exc.value.status == "auth_failed"


def test_an_unreachable_sigma_is_reported_as_such():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(SigmaError) as exc:
        _client(handler).machines()
    assert exc.value.status == "unreachable"


def test_the_password_never_reaches_an_error_message():
    """The detail is surfaced in the UI and written to logs."""
    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(500, text="boom p")
        return httpx.Response(200, json=[])

    with pytest.raises(SigmaError) as exc:
        _client(handler).machines()
    assert CFG.password not in exc.value.detail
    assert CFG.password not in str(exc.value)


def test_create_signal_returns_the_new_signal():
    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(200, json={"token": "j"})
        assert request.url.path == "/api/production/machine-signals"
        return httpx.Response(200, json={"signalId": 42})

    assert _client(handler).create_signal({"name": "x"})["signalId"] == 42


def test_a_missing_config_file_is_not_an_error(tmp_path):
    """No secrets file means the feature is inert, not broken."""
    assert load_config(tmp_path / "nope.json") is None


def test_a_malformed_config_file_is_not_an_error(tmp_path):
    path = tmp_path / "sigma.json"
    path.write_text("{ not json")
    assert load_config(path) is None


def test_a_config_missing_a_field_is_rejected(tmp_path):
    path = tmp_path / "sigma.json"
    path.write_text('{"base_url": "https://x", "username": "u"}')
    assert load_config(path) is None
```

- [ ] **Step 2: Run and watch them fail** — `python -m pytest tests/test_sigma_client.py -v`
- [ ] **Step 3: Implement** `iolink/gateway/__init__.py` (empty) and `sigma_client.py`
- [ ] **Step 4: Full suite green** — `python -m pytest`
- [ ] **Step 5: Commit** — `feat(gateway): SIGMA HTTP client`

---

### Task 2: `registry` — local published state

**Files:**
- Create: `iolink/gateway/registry.py`
- Test: `tests/test_sigma_registry.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `@dataclass SigmaSignal(master_mac, port, signal_id, published_name, published_unit, machine_id, published_at)`
  - `class SigmaRegistry(path)` with `set_machine(mac, machine_id)`,
    `machine_for(mac) -> int | None`, `upsert(SigmaSignal)`,
    `list_for(mac) -> list[SigmaSignal]`, `get(mac, port) -> SigmaSignal | None`

Implementation notes:
- Two tables, created with the project's existing `CREATE TABLE IF NOT EXISTS`
  + `PRAGMA table_info` auto-migration pattern (see `iolink/inventory.py:14-49`).
  `sigma_signals` primary key `(master_mac, port)`; `sigma_machines` primary key
  `master_mac`.
- `sqlite3.connect(path, check_same_thread=False)`, `row_factory = sqlite3.Row`.

- [ ] **Step 1: Write the failing tests**

```python
from iolink.gateway.registry import SigmaRegistry, SigmaSignal


def _sig(**kw):
    base = dict(master_mac="aa", port="X02", signal_id=42,
                published_name="temp_four", published_unit="C",
                machine_id=7, published_at="2026-07-31T00:00:00Z")
    base.update(kw)
    return SigmaSignal(**base)


def test_a_published_signal_survives_a_reopen(tmp_path):
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).upsert(_sig())
    got = SigmaRegistry(db).get("aa", "X02")
    assert got.signal_id == 42
    assert got.published_name == "temp_four"


def test_republishing_a_port_updates_rather_than_duplicates(tmp_path):
    db = str(tmp_path / "t.db")
    reg = SigmaRegistry(db)
    reg.upsert(_sig())
    reg.upsert(_sig(published_name="renamed"))
    rows = reg.list_for("aa")
    assert len(rows) == 1
    assert rows[0].published_name == "renamed"


def test_the_chosen_machine_is_remembered_per_master(tmp_path):
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).set_machine("aa", 7)
    assert SigmaRegistry(db).machine_for("aa") == 7


def test_an_unset_machine_is_none_not_zero(tmp_path):
    """0 is a plausible machineId; None is the only honest 'not chosen'."""
    assert SigmaRegistry(str(tmp_path / "t.db")).machine_for("aa") is None


def test_ports_of_other_masters_are_not_returned(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    reg.upsert(_sig())
    reg.upsert(_sig(master_mac="bb", port="X01"))
    assert [s.port for s in reg.list_for("aa")] == ["X02"]
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(gateway): remember what SIGMA holds`

---

### Task 3: `publisher` — mapping, publishable rules, dedupe, drift

**Files:**
- Create: `iolink/gateway/publisher.py`
- Test: `tests/test_sigma_publisher.py`

**Interfaces:**
- Consumes: `SigmaClient` (Task 1), `SigmaRegistry` (Task 2), `Inventory`.
- Produces:
  - `port_designation(port: int, kind: str) -> str` — `"X02"` / `"CH03"`
  - `map_unit(unit: str) -> str | None` — `None` when unmapped
  - `class Publisher(inventory, registry, client_factory)` with
    `preview(mac) -> list[dict]` and `publish(mac) -> list[dict]`
  - Row shape: `{port, designation, name, unit, sigma_unit, publishable,
    reason, signal_id, published_name, drift}`

Implementation notes — each rule is from the spec and must not be softened:

- **Publishable** (§6.5b) requires ALL of: a non-empty port name, a unit that
  maps, the master has a chosen `machineId`, and the port has a device. Anything
  else is listed with `publishable: False` and a `reason` — `no_name`,
  `unit_unmapped`, `no_machine`, `no_device` — so the user sees WHY a port never
  reached SIGMA instead of wondering.
- **Dedupe** (§6.3): before creating anything, `client.signals()` and match on
  `(machineId, iotNumber, port)`. Match -> adopt its `signalId`, create nothing.
  This keeps publish idempotent and survives a lost local database.
- **Drift** (§6.4): when the local name differs from `published_name`, set
  `drift` to both values. **Never create a second signal for a port that already
  has one** — SIGMA cannot delete the first.
- `iotNumber` = the master's app name, else its MAC (§6.1).
- `map_unit` is an explicit table. **Unmapped returns `None` and blocks that
  port** — it never invents a spelling.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from iolink.gateway.publisher import Publisher, map_unit, port_designation


def test_designations_are_stable_and_padded():
    """Half the dedupe key, and unchangeable once published."""
    assert port_designation(2, "iolink_master") == "X02"
    assert port_designation(12, "iolink_master") == "X12"
    assert port_designation(3, "remote_io") == "CH03"


def test_known_units_map_to_sigmas_spelling():
    assert map_unit("°C") == "C"
    assert map_unit("bar") == "bar"


def test_an_unknown_unit_maps_to_nothing_rather_than_a_guess():
    """A wrong unit in SIGMA can never be corrected (spec 2.3)."""
    assert map_unit("furlongs") is None
    assert map_unit("") is None


def test_a_port_without_a_name_is_not_publishable(publisher):
    row = publisher.preview_row(port=1)
    assert row["publishable"] is False
    assert row["reason"] == "no_name"


def test_a_port_with_an_unmapped_unit_is_not_publishable(publisher):
    row = publisher.preview_row(port=2, name="x", unit="furlongs")
    assert row["publishable"] is False
    assert row["reason"] == "unit_unmapped"


def test_nothing_is_publishable_until_a_machine_is_chosen(publisher_no_machine):
    rows = publisher_no_machine.preview("aa")
    assert all(r["reason"] == "no_machine" for r in rows)


def test_publishing_creates_a_signal_and_stores_its_id(publisher):
    out = publisher.publish("aa")
    assert out[0]["signal_id"] == 42
    assert publisher.registry.get("aa", "X02").signal_id == 42


def test_publishing_always_sends_a_type(publisher):
    """Signals created without a type are believed to be the cause of the
    'Autre' mislabelling in the SIGMA UI."""
    publisher.publish("aa")
    assert publisher.client.created[0]["type"] == "telemetry"


def test_an_existing_sigma_signal_is_adopted_not_duplicated(publisher_existing):
    """SIGMA cannot delete a duplicate, so this must never create one."""
    out = publisher_existing.publish("aa")
    assert publisher_existing.client.created == []
    assert out[0]["signal_id"] == 99


def test_republishing_creates_nothing_the_second_time(publisher):
    publisher.publish("aa")
    publisher.client.created.clear()
    publisher.publish("aa")
    assert publisher.client.created == []


def test_a_locally_renamed_port_reports_drift(publisher):
    publisher.publish("aa")
    publisher.rename("aa", 2, "nouveau_nom")
    row = publisher.preview("aa")[0]
    assert row["drift"] == {"local": "nouveau_nom", "published": "temp_four"}


def test_drift_never_creates_a_second_signal(publisher):
    publisher.publish("aa")
    publisher.rename("aa", 2, "nouveau_nom")
    publisher.client.created.clear()
    publisher.publish("aa")
    assert publisher.client.created == []
```

- [ ] **Step 2: Run and watch them fail** (write the fixtures alongside; a fake
      client recording `created` and returning canned `signals()`)
- [ ] **Step 3: Implement**
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(gateway): publish port config as SIGMA signals`

---

### Task 4: API surface (§6.7)

**Files:**
- Modify: `iolink/api.py`
- Test: `tests/test_api_sigma.py`

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/sigma/status` | configured? authenticated? last error |
| `GET` | `/api/sigma/machines` | proxied machine list for the picker |
| `POST` | `/api/masters/{mac}/sigma/machine` | store the chosen `machineId` |
| `POST` | `/api/masters/{mac}/sigma/publish` | publish this master's publishable ports |
| `GET` | `/api/masters/{mac}/sigma/signals` | published state + drift per port |

- [ ] **Step 1: Write the failing tests**

```python
def test_status_without_a_config_file_is_not_an_error(client):
    """No credentials means the feature is inert, not broken."""
    r = client.get("/api/sigma/status")
    assert r.status_code == 200
    assert r.json()["configured"] is False


def test_the_machine_list_is_proxied(sigma_client):
    assert sigma_client.get("/api/sigma/machines").json() == [{"id": 7}]


def test_machines_without_config_is_409_not_500(client):
    assert client.get("/api/sigma/machines").status_code == 409


def test_publishing_returns_a_row_per_port(sigma_client):
    r = sigma_client.post("/api/masters/00:02:01:00:00:AA/sigma/publish")
    assert r.status_code == 200
    assert any(row["signal_id"] for row in r.json())


def test_an_unreachable_sigma_is_502_with_its_status(sigma_offline):
    r = sigma_offline.post("/api/masters/00:02:01:00:00:AA/sigma/publish")
    assert r.status_code == 502
    assert r.json()["detail"] == "unreachable"


def test_no_credential_ever_appears_in_a_response(sigma_client):
    body = sigma_client.get("/api/sigma/status").text
    assert "password" not in body
```

- [ ] **Step 2: Run and watch them fail**
- [ ] **Step 3: Implement.** Status map: `unreachable`/`sigma_error` -> 502,
      `auth_failed` -> 502 (it is the edge's problem, not the caller's),
      `rejected` -> 422, no config -> 409.
- [ ] **Step 4: Full suite green**
- [ ] **Step 5: Commit** — `feat(api): SIGMA publish endpoints`

---

### Task 5: The publish view

**Files:**
- Create: `frontend/src/components/SigmaPanel.jsx`, `SigmaPanel.test.jsx`
- Modify: `frontend/src/components/PortConfigView.jsx` (or wherever the master
  header lives — find it), `frontend/src/api.js`, `frontend/src/mockApi.js`,
  `frontend/src/styles.css`

Requirements — the irreversibility (§2.3) drives all of them:

- Renders **nothing** when `/api/sigma/status` says `configured: false`. No
  credentials means the section does not exist.
- A **machine picker** populated from `/api/sigma/machines`, stored per master.
- A table of every port with its designation, name, unit and state:
  **publishable** / **published** (with its `signalId`) / **excluded** with the
  reason in plain French (`no_name` -> "Aucun nom", `unit_unmapped` -> "Unité non
  reconnue par SIGMA", `no_machine` -> "Choisissez d'abord une machine SIGMA",
  `no_device` -> "Aucun appareil").
- **Publier vers SIGMA** is a deliberate two-step confirm naming HOW MANY ports
  will be created, and stating plainly: **"Un signal SIGMA ne peut être ni
  renommé ni supprimé."** Same standard as the IODD delete confirmation.
- **Drift** shown per port with both names, and explicitly labelled as not
  fixable from this app.
- Never disable the whole view on one port's error.

- [ ] **Step 1: Write the failing tests** — inert without config; excluded reasons
      render; the confirm names the count; drift shows both names; publish is not
      called until confirmed.
- [ ] **Step 2: Run and watch them fail** — `npm test`
- [ ] **Step 3: Implement**
- [ ] **Step 4: `npm test` green, `npm run build`**
- [ ] **Step 5: Commit** — `feat(web): SIGMA publish view`

---

### Task 6: Live validation — BLOCKED, do not skip silently

**Requires `secrets/sigma.json`, which Hicham must create himself.** Do not ask
for credentials in chat and do not invent them.

- [ ] **Step 1:** Confirm `GET /api/production/machines` returns the real list.
- [ ] **Step 2:** Publish ONE port. Inspect the created signal in the SIGMA UI.
- [ ] **Step 3:** Answer spec §13.3 — does `type: "telemetry"` fix the
      "Autre"/"signal" mislabelling? Record the answer either way.
- [ ] **Step 4:** Answer §13.1 — does a duplicate `(machineId, iotNumber, port)`
      get rejected or create a second row? Test deliberately.
- [ ] **Step 5:** Confirm the `port` designation convention (§6.5b) reads sensibly
      in the SIGMA UI **before** publishing more than one signal. This is the last
      moment it can be changed.
- [ ] **Step 6:** Append a dated entry to `JOURNAL.md`, newest first, recording
      the answers to §13.1 and §13.3 — they are the open questions the spec named.
- [ ] **Step 7: Commit** — `docs: journal SIGMA P1 live validation`
