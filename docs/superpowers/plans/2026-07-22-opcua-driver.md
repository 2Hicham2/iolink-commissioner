# OPC UA Driver Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an `OpcUaDriver` that configures IO-Link master ports over the standardized OPC UA IO-Link companion spec, so the app works with any master whose IoT interface speaks OPC UA.

**Architecture:** New `iolink/vendors/opcua.py` implementing the existing `VendorDriver` contract (produces the same `PortInfo`/capabilities as `AutoDriver`), so the frontend, `PortService`, and API are unchanged. asyncua is async; each sync driver method wraps an async op in `asyncio.run(...)` (connect-per-operation). Security: self-signed client cert + per-device auth (anonymous | username/password) from a git-ignored config.

**Tech Stack:** Python, asyncua 2.0.1, existing FastAPI/SQLite backend. Spec: `docs/superpowers/specs/2026-07-22-opcua-driver-design.md`. Live captures: `docs/superpowers/specs/2026-07-22-opcua-al1590-readings.json`.

## Global Constraints

- Target the **standardized** IO-Link companion spec (namespace URI `http://opcfoundation.org/UA/IOLink/`), resolve namespace **index at runtime by URI** — never hardcode `ns=3`.
- Resolve the `PortMode` enum from `EnumStrings` at runtime; do not hardcode numeric values in read logic. Known AL1590 enum: `0=DEACTIVATED, 1=IOL_MANUAL, 2=IOL_AUTOSTART, 3=DI, 4=DO`.
- Internal mode labels are exactly `"Disabled" | "IO-Link" | "DI" | "DO"` (match `AutoDriver`).
- Secrets (client cert/key, credentials config) live in git-ignored paths and are NEVER committed, logged, or printed.
- `DriverError(status)` is the only exception type raised out of driver methods; reuse existing `unreachable_*` convention.
- New dependency: add `asyncua` to `requirements.txt`.
- Live test hardware: AL1590 IoT interface at `169.254.9.9:4843`, anonymous currently enabled, client cert already generated in the scratchpad (regenerate into `secrets/opcua/` per Task 3).

---

### Task 1: OPC UA connection helper (security + auth + session)

**Files:**
- Create: `iolink/vendors/opcua_conn.py`
- Test: `tests/test_opcua_conn.py`

**Interfaces:**
- Produces: `async def opcua_session(ip, config) -> AsyncContextManager[Client]` — yields a connected, secured, activated asyncua `Client`. `config` is a dict: `{"auth": "anonymous"|"userpass", "username": str, "password": str, "security": "Basic256Sha256/SignAndEncrypt", "cert": path, "key": path, "app_uri": str, "port": int}`.
- Produces: `def load_opcua_config(path, ip) -> dict` — returns the per-IP config merged over defaults `{"auth":"anonymous","security":"Basic256Sha256/SignAndEncrypt","port":4843}`; missing file/entry → defaults.
- Consumes: nothing from other tasks.

- [ ] **Step 1: Write the failing test for config loading**

```python
# tests/test_opcua_conn.py
import json
from iolink.vendors.opcua_conn import load_opcua_config

def test_load_config_defaults_when_missing(tmp_path):
    cfg = load_opcua_config(str(tmp_path / "nope.json"), "1.2.3.4")
    assert cfg["auth"] == "anonymous"
    assert cfg["port"] == 4843
    assert cfg["security"] == "Basic256Sha256/SignAndEncrypt"

def test_load_config_merges_per_ip(tmp_path):
    p = tmp_path / "opcua_config.json"
    p.write_text(json.dumps({"9.9.9.9": {"auth": "userpass", "username": "u", "password": "p"}}))
    cfg = load_opcua_config(str(p), "9.9.9.9")
    assert cfg["auth"] == "userpass" and cfg["username"] == "u" and cfg["password"] == "p"
    assert cfg["port"] == 4843  # default still filled
    # unknown ip falls back to defaults
    assert load_opcua_config(str(p), "8.8.8.8")["auth"] == "anonymous"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_opcua_conn.py -v`
Expected: FAIL — `ModuleNotFoundError: iolink.vendors.opcua_conn`

- [ ] **Step 3: Implement config loading + session helper**

```python
# iolink/vendors/opcua_conn.py
import json
from contextlib import asynccontextmanager

from iolink.vendors.base import DriverError

_DEFAULTS = {"auth": "anonymous", "security": "Basic256Sha256/SignAndEncrypt", "port": 4843}


def load_opcua_config(path: str, ip: str) -> dict:
    cfg = dict(_DEFAULTS)
    try:
        with open(path, encoding="utf-8") as f:
            allc = json.load(f)
    except (OSError, ValueError):
        allc = {}
    entry = allc.get(ip) or {}
    cfg.update({k: v for k, v in entry.items() if v is not None})
    return cfg


@asynccontextmanager
async def opcua_session(ip: str, config: dict):
    from asyncua import Client, ua
    from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
    policy_name = config.get("security", "Basic256Sha256/SignAndEncrypt").split("/")[0]
    if policy_name != "Basic256Sha256":
        raise DriverError(f"opcua_policy_unsupported_{policy_name}")
    port = config.get("port", 4843)
    client = Client(f"opc.tcp://{ip}:{port}", timeout=config.get("timeout", 12))
    if config.get("app_uri"):
        client.application_uri = config["app_uri"]
    await client.set_security(
        SecurityPolicyBasic256Sha256, config["cert"], config["key"],
        mode=ua.MessageSecurityMode.SignAndEncrypt)
    if config.get("auth") == "userpass":
        client.set_user(config.get("username", ""))
        client.set_password(config.get("password", ""))
    try:
        await client.connect()
    except Exception as exc:  # noqa: BLE001 - translate to DriverError taxonomy
        name = type(exc).__name__
        if "BadIdentityToken" in name or "BadUserAccessDenied" in name:
            raise DriverError("opcua_auth_failed") from exc
        if "BadSecurityChecksFailed" in name or "BadCertificate" in name:
            raise DriverError("opcua_cert_untrusted") from exc
        raise DriverError(f"unreachable_{name.lower()}") from exc
    try:
        yield client
    finally:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001 - disconnect best-effort
            pass
```

- [ ] **Step 4: Run the config tests to verify they pass**

Run: `python -m pytest tests/test_opcua_conn.py -v`
Expected: PASS (2 tests). The `opcua_session` helper is exercised live in later tasks and by the fake-server test in Task 4.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/opcua_conn.py tests/test_opcua_conn.py
git commit -m "feat(opcua): connection helper (security + per-device auth config)"
```

---

### Task 2: Namespace + PortMode enum resolution helpers

**Files:**
- Create: `iolink/vendors/opcua_model.py`
- Test: `tests/test_opcua_model.py`

**Interfaces:**
- Produces: `MODE_TO_STD` and `STD_TO_MODE` mapping tables and `def mode_from_enum_text(text: str) -> str` / `def std_index_for_mode(mode: str, enum_texts: list[str]) -> int`.
- Consumes: nothing.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_opcua_model.py
from iolink.vendors.opcua_model import mode_from_enum_text, std_index_for_mode

ENUM = ["DEACTIVATED", "IOL_MANUAL", "IOL_AUTOSTART", "DI_C/Q (Pin4)", "DO_C/Q (Pin4)"]

def test_mode_from_enum_text():
    assert mode_from_enum_text("DEACTIVATED") == "Disabled"
    assert mode_from_enum_text("IOL_MANUAL") == "IO-Link"
    assert mode_from_enum_text("IOL_AUTOSTART") == "IO-Link"
    assert mode_from_enum_text("DI_C/Q (Pin4)") == "DI"
    assert mode_from_enum_text("DO_C/Q (Pin4)") == "DO"
    assert mode_from_enum_text("SOMETHING_ELSE") == "SOMETHING_ELSE"

def test_std_index_for_mode():
    assert std_index_for_mode("Disabled", ENUM) == 0
    assert std_index_for_mode("IO-Link", ENUM) == 2   # prefer IOL_AUTOSTART
    assert std_index_for_mode("DI", ENUM) == 3
    assert std_index_for_mode("DO", ENUM) == 4
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_opcua_model.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement the mapping helpers**

```python
# iolink/vendors/opcua_model.py
from iolink.vendors.base import DriverError

# companion-spec PortMode enum text (prefix match) -> our label
def mode_from_enum_text(text: str) -> str:
    t = (text or "").upper()
    if t.startswith("DEACTIV"):
        return "Disabled"
    if t.startswith("IOL"):
        return "IO-Link"
    if t.startswith("DI"):
        return "DI"
    if t.startswith("DO"):
        return "DO"
    return text  # unknown: surface raw, like AutoDriver

# our label -> preferred enum text prefix (write direction)
_WRITE_PREF = {"Disabled": ("DEACTIV",), "IO-Link": ("IOL_AUTOSTART", "IOL"),
               "DI": ("DI",), "DO": ("DO",)}

def std_index_for_mode(mode: str, enum_texts: list[str]) -> int:
    ups = [e.upper() for e in enum_texts]
    for pref in _WRITE_PREF.get(mode, ()):  # try each preference in order
        for i, e in enumerate(ups):
            if e.startswith(pref.upper()):
                return i
    raise DriverError("bad_mode")
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_opcua_model.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/opcua_model.py tests/test_opcua_model.py
git commit -m "feat(opcua): PortMode enum <-> internal label mapping"
```

---

### Task 3: Client certificate provisioning

**Files:**
- Create: `iolink/vendors/opcua_cert.py`
- Modify: `.gitignore` (add `secrets/`)
- Test: `tests/test_opcua_cert.py`

**Interfaces:**
- Produces: `async def ensure_client_cert(cert_dir: str, app_uri: str, host: str) -> tuple[str, str]` — returns `(cert_path, key_path)`, generating a self-signed cert on first call, reusing it afterward.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_opcua_cert.py
import asyncio
from pathlib import Path
from iolink.vendors.opcua_cert import ensure_client_cert

def test_ensure_client_cert_creates_and_reuses(tmp_path):
    d = str(tmp_path / "opcua")
    cert, key = asyncio.run(ensure_client_cert(d, "urn:test:sigma", "testhost"))
    assert Path(cert).exists() and Path(key).exists()
    mtime = Path(cert).stat().st_mtime
    cert2, key2 = asyncio.run(ensure_client_cert(d, "urn:test:sigma", "testhost"))
    assert cert2 == cert and Path(cert).stat().st_mtime == mtime  # reused, not regenerated
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_opcua_cert.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement cert provisioning + gitignore**

```python
# iolink/vendors/opcua_cert.py
import os


async def ensure_client_cert(cert_dir: str, app_uri: str, host: str) -> tuple[str, str]:
    os.makedirs(cert_dir, exist_ok=True)
    cert = os.path.join(cert_dir, "client_cert.der")
    key = os.path.join(cert_dir, "client_key.pem")
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    from pathlib import Path
    from asyncua.crypto.cert_gen import setup_self_signed_certificate
    from cryptography.x509.oid import ExtendedKeyUsageOID
    await setup_self_signed_certificate(
        Path(key), Path(cert), app_uri, host,
        [ExtendedKeyUsageOID.CLIENT_AUTH],
        {"countryName": "MA", "organizationName": "SIGMA"})
    return cert, key
```

Add to `.gitignore`:
```
secrets/
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_opcua_cert.py -v`
Expected: PASS (1 test).

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/opcua_cert.py tests/test_opcua_cert.py .gitignore
git commit -m "feat(opcua): self-signed client cert provisioning (git-ignored secrets)"
```

---

### Task 4: OpcUaDriver — probe + read_ports (against a fake OPC UA server)

**Files:**
- Create: `iolink/vendors/opcua.py`
- Test: `tests/test_opcua_driver.py` (with an in-process asyncua fake server fixture)

**Interfaces:**
- Consumes: `opcua_session`, `load_opcua_config` (Task 1); `mode_from_enum_text` (Task 2); `ensure_client_cert` (Task 3).
- Produces: `class OpcUaDriver` with `__init__(self, ip=None, config_path="secrets/opcua/opcua_config.json", cert_dir="secrets/opcua")`, and methods `probe(ip) -> int | None`, `read_ports(ip) -> list[PortInfo]`, `capabilities() -> dict`.
- Produces: `IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"` and helper `async def _find_master(client)` returning the `IOLinkMasterSet` master node + ordered port nodes.

**Interface note — fake server:** the fake server exposes, under a node in namespace `IOLINK_NS_URI`, a `Ports` folder with children `port1`, `port2`, each having `Configuration/PortMode` (Int32 with `EnumStrings` property) and `SIOProcessData/Value` (Boolean). This is a *minimal* stand-in — Task 6 proves the real browse path against the AL1590.

- [ ] **Step 1: Write the failing test with a fake OPC UA server**

```python
# tests/test_opcua_driver.py
import asyncio
import pytest
from iolink.vendors.opcua import OpcUaDriver
from tests.opcua_fakeserver import FakeIoLinkServer  # Step 3 helper

@pytest.fixture()
def fake_server():
    srv = FakeIoLinkServer(ports=2)
    srv.start()          # starts asyncua server in a background loop, no security
    yield srv
    srv.stop()

def _driver(srv):
    # config forces anonymous + no security to match the fake server
    return OpcUaDriver(ip=srv.ip, config_path="nonexistent.json", cert_dir=srv.cert_dir,
                       _endpoint=srv.endpoint, _insecure=True)

def test_probe_returns_port_count(fake_server):
    assert _driver(fake_server).probe(fake_server.ip) == 2

def test_read_ports_maps_mode_and_value(fake_server):
    fake_server.set_mode(1, 3)   # DI
    fake_server.set_sio(1, True) # High
    fake_server.set_mode(2, 2)   # IOL_AUTOSTART
    ports = _driver(fake_server).read_ports(fake_server.ip)
    assert [p.port for p in ports] == [1, 2]
    assert ports[0].mode == "DI" and ports[0].value == "High"
    assert ports[1].mode == "IO-Link"

def test_capabilities(fake_server):
    caps = _driver(fake_server).capabilities()
    assert caps == {"can_write_mode": True, "can_write_name": False,
                    "can_write_unit": False, "name_readback": False}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_opcua_driver.py -v`
Expected: FAIL — `ModuleNotFoundError` for `iolink.vendors.opcua` and `tests.opcua_fakeserver`.

- [ ] **Step 3: Write the fake server helper and the driver (probe + read_ports)**

```python
# tests/opcua_fakeserver.py
import asyncio, threading
from asyncua import Server, ua

IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"

class FakeIoLinkServer:
    def __init__(self, ports=2, port=48401):
        self.ip = "127.0.0.1"; self._port = port
        self.endpoint = f"opc.tcp://127.0.0.1:{port}/iolink"
        self.cert_dir = "secrets/opcua"
        self._n = ports; self._loop = None; self._thread = None
        self._modes = {i: 0 for i in range(1, ports + 1)}
        self._sio = {i: False for i in range(1, ports + 1)}
        self._ready = threading.Event()

    def set_mode(self, port, val): self._modes[port] = val
    def set_sio(self, port, val): self._sio[port] = val

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start(); self._ready.wait(10)

    def _run(self):
        self._loop = asyncio.new_event_loop(); asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._serve())

    async def _serve(self):
        self._srv = Server(); await self._srv.init()
        self._srv.set_endpoint(self.endpoint)
        self._srv.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        idx = await self._srv.register_namespace(IOLINK_NS_URI)
        objects = self._srv.nodes.objects
        master = await objects.add_object(idx, "IOLinkMasterSet")
        ports_folder = await master.add_folder(idx, "Ports")
        enum = ["DEACTIVATED", "IOL_MANUAL", "IOL_AUTOSTART", "DI_C/Q (Pin4)", "DO_C/Q (Pin4)"]
        self._pm = {}
        for i in range(1, self._n + 1):
            pnode = await ports_folder.add_object(idx, f"port{i}")
            conf = await pnode.add_object(idx, "Configuration")
            pm = await conf.add_variable(idx, "PortMode", self._modes[i], ua.VariantType.Int32)
            await pm.add_property(idx, "EnumStrings", [ua.LocalizedText(e) for e in enum])
            await pm.set_writable()
            sio = await pnode.add_object(idx, "SIOProcessData")
            v = await sio.add_variable(idx, "Value", self._sio[i], ua.VariantType.Boolean)
            self._pm[i] = (pm, v)
        async with self._srv:
            self._ready.set()
            while True:
                for i, (pm, v) in self._pm.items():
                    await pm.write_value(ua.Variant(self._modes[i], ua.VariantType.Int32))
                    await v.write_value(ua.Variant(self._sio[i], ua.VariantType.Boolean))
                await asyncio.sleep(0.1)

    def stop(self):
        if self._loop: self._loop.call_soon_threadsafe(self._loop.stop)
```

```python
# iolink/vendors/opcua.py
import asyncio
import socket

from iolink.models import PortInfo
from iolink.vendors.base import DriverError
from iolink.vendors.opcua_conn import load_opcua_config, opcua_session
from iolink.vendors.opcua_cert import ensure_client_cert
from iolink.vendors.opcua_model import mode_from_enum_text, std_index_for_mode

IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"


class OpcUaDriver:
    """Configures IO-Link master ports over the standardized OPC UA
    IO-Link companion spec. Same VendorDriver contract as AutoDriver."""

    def __init__(self, ip=None, config_path="secrets/opcua/opcua_config.json",
                 cert_dir="secrets/opcua", _endpoint=None, _insecure=False):
        self._ip = ip
        self._config_path = config_path
        self._cert_dir = cert_dir
        self._endpoint = _endpoint      # test override
        self._insecure = _insecure      # test override: NoSecurity + anonymous

    def capabilities(self) -> dict:
        return {"can_write_mode": True, "can_write_name": False,
                "can_write_unit": False, "name_readback": False}

    # ---- sync driver surface (wraps async ops) ----
    def probe(self, ip: str):
        try:
            return asyncio.run(self._probe(ip))
        except DriverError:
            return None

    def read_ports(self, ip: str):
        return asyncio.run(self._read_ports(ip))

    # ---- async internals ----
    async def _config(self, ip):
        cfg = load_opcua_config(self._config_path, ip)
        if self._insecure:
            cfg = dict(cfg); cfg["_insecure"] = True
            if self._endpoint:
                cfg["_endpoint"] = self._endpoint
            return cfg
        host = socket.gethostname()
        app_uri = f"urn:{host}:sigma-commissioner"
        cert, key = await ensure_client_cert(self._cert_dir, app_uri, host)
        cfg = dict(cfg); cfg.update({"cert": cert, "key": key, "app_uri": app_uri})
        return cfg

    async def _connect(self, ip, cfg):
        # test path: plain client, no security, anonymous
        if cfg.get("_insecure"):
            from asyncua import Client
            client = Client(cfg.get("_endpoint") or f"opc.tcp://{ip}:4843", timeout=10)
            await client.connect()
            return client, True
        return None, False

    async def _find_master(self, client):
        ns = await client.get_namespace_index(IOLINK_NS_URI)
        # breadth-first search for an object named 'IOLinkMasterSet' in that ns,
        # then its per-port nodes (children whose BrowseName starts with 'port')
        async def find_master(node, depth=0):
            if depth > 4:
                return None
            for ch in await node.get_children():
                bn = await ch.read_browse_name()
                if bn.NamespaceIndex == ns and bn.Name == "IOLinkMasterSet":
                    return ch
                found = await find_master(ch, depth + 1)
                if found:
                    return found
            return None
        master = await find_master(client.nodes.objects)
        if master is None:
            raise DriverError("no_iolink_model")
        # collect port nodes anywhere under master
        ports = []
        async def collect(node, depth=0):
            if depth > 3:
                return
            for ch in await node.get_children():
                bn = await ch.read_browse_name()
                if bn.Name.lower().startswith("port") and (await ch.get_children()):
                    ports.append((bn.Name, ch))
                else:
                    await collect(ch, depth + 1)
        await collect(master)
        # order by trailing number in the browse name
        def portnum(name):
            digits = "".join(c for c in name if c.isdigit())
            return int(digits) if digits else 0
        ports.sort(key=lambda t: portnum(t[0]))
        return master, [p for _, p in ports]

    async def _child_by_path(self, node, *names):
        cur = node
        for nm in names:
            nxt = None
            for ch in await cur.get_children():
                if (await ch.read_browse_name()).Name == nm:
                    nxt = ch; break
            if nxt is None:
                return None
            cur = nxt
        return cur

    async def _read_one_port(self, client, i, pnode):
        pm = await self._child_by_path(pnode, "Configuration", "PortMode")
        mode = ""
        if pm is not None:
            raw = await pm.read_value()
            enum_prop = await self._child_by_path(pm, "EnumStrings")
            if enum_prop is not None:
                texts = [lt.Text for lt in await enum_prop.read_value()]
                mode = mode_from_enum_text(texts[raw]) if 0 <= raw < len(texts) else str(raw)
            else:
                mode = str(raw)
        value = ""
        if mode in ("DI", "DO"):
            sio = await self._child_by_path(pnode, "SIOProcessData", "Value")
            if sio is not None:
                v = await sio.read_value()
                value = "High" if v in (True, 1, "1") else "Low"
        return PortInfo(port=i, connected_device="", mode=mode, value=value)

    async def _probe(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        if not insec:
            async with opcua_session(ip, cfg) as client:
                _, ports = await self._find_master(client)
                return len(ports)
        try:
            _, ports = await self._find_master(client)
            return len(ports)
        finally:
            await client.disconnect()

    async def _read_ports(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        if not insec:
            async with opcua_session(ip, cfg) as client:
                _, ports = await self._find_master(client)
                return [await self._read_one_port(client, i + 1, pn)
                        for i, pn in enumerate(ports)]
        try:
            _, ports = await self._find_master(client)
            return [await self._read_one_port(client, i + 1, pn)
                    for i, pn in enumerate(ports)]
        finally:
            await client.disconnect()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_opcua_driver.py -v`
Expected: PASS (4 tests: probe, read mode+value, capabilities). If the fake-server startup is flaky, increase the `_ready.wait` timeout — do not weaken assertions.

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/opcua.py tests/test_opcua_driver.py tests/opcua_fakeserver.py
git commit -m "feat(opcua): OpcUaDriver probe + read_ports (fake-server tested)"
```

---

### Task 5: OpcUaDriver — write_port_mode (+ UpdateConfiguration) and no-op writes

**Files:**
- Modify: `iolink/vendors/opcua.py`
- Modify: `tests/opcua_fakeserver.py` (add an `UpdateConfiguration` method + record calls)
- Modify: `tests/test_opcua_driver.py`

**Interfaces:**
- Produces: `OpcUaDriver.write_port_mode(ip, port, mode)`, `write_port_name(ip, port, name) -> bool` (always False), `write_port_unit(ip, port, unit)` (raises `DriverError("unit_not_writable")`).

- [ ] **Step 1: Write the failing test**

Add to `tests/test_opcua_driver.py`:
```python
def test_write_port_mode_sets_and_applies(fake_server):
    d = _driver(fake_server)
    d.write_port_mode(fake_server.ip, 1, "DO")
    assert fake_server.get_mode(1) == 4                 # DO index
    assert fake_server.update_calls[-1] == 1            # UpdateConfiguration called for port 1

def test_write_port_name_is_noop_false(fake_server):
    assert _driver(fake_server).write_port_name(fake_server.ip, 1, "x") is False

def test_write_port_unit_raises(fake_server):
    import pytest
    from iolink.vendors.base import DriverError
    with pytest.raises(DriverError):
        _driver(fake_server).write_port_unit(fake_server.ip, 1, "bar")
```

Add to `tests/opcua_fakeserver.py` (in `_serve`, per port, after PortMode): create an `UpdateConfiguration` method that records the port, and a `get_mode` accessor + `update_calls` list:
```python
# in __init__:
self.update_calls = []
# add accessor:
def get_mode(self, port): return self._modes[port]
# in _serve, per port i, after adding pm:
async def _upd(parent, i=i):
    self.update_calls.append(i)
    return []
await conf.add_method(idx, "UpdateConfiguration", _upd, [], [])
# and make PortMode write update self._modes: add a datachange or poll —
# simplest: in the poll loop, read pm back into self._modes[i]:
#   self._modes[i] = (await pm.read_value())
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_opcua_driver.py -k "write" -v`
Expected: FAIL — `write_port_mode`/`write_port_unit` not defined.

- [ ] **Step 3: Implement the write methods**

Add to `iolink/vendors/opcua.py` (`OpcUaDriver`):
```python
    def write_port_mode(self, ip, port, mode):
        return asyncio.run(self._write_port_mode(ip, port, mode))

    def write_port_name(self, ip, port, name) -> bool:
        return False  # standardized model has no clean per-port name write

    def write_port_unit(self, ip, port, unit):
        raise DriverError("unit_not_writable")

    async def _write_port_mode(self, ip, port, mode):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        ctx = None
        if not insec:
            ctx = opcua_session(ip, cfg); client = await ctx.__aenter__()
        try:
            _, ports = await self._find_master(client)
            if not (1 <= port <= len(ports)):
                raise DriverError("bad_port")
            pnode = ports[port - 1]
            pm = await self._child_by_path(pnode, "Configuration", "PortMode")
            if pm is None:
                raise DriverError("mode_not_writable")
            enum_prop = await self._child_by_path(pm, "EnumStrings")
            texts = [lt.Text for lt in await enum_prop.read_value()] if enum_prop else []
            from asyncua import ua
            await pm.write_value(ua.Variant(std_index_for_mode(mode, texts), ua.VariantType.Int32))
            upd = await self._child_by_path(pnode, "Configuration", "UpdateConfiguration")
            if upd is not None:
                parent = await upd.get_parent()
                await parent.call_method(upd)
        finally:
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            elif insec:
                await client.disconnect()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_opcua_driver.py -v`
Expected: PASS (all Task 4 + Task 5 tests).

- [ ] **Step 5: Commit**

```bash
git add iolink/vendors/opcua.py tests/opcua_fakeserver.py tests/test_opcua_driver.py
git commit -m "feat(opcua): write_port_mode via PortMode + UpdateConfiguration"
```

---

### Task 6: Live validation on the AL1590

**Files:**
- Create: `scripts/smoke_opcua_al1590.py`

**Interfaces:**
- Consumes: `OpcUaDriver`. This is a manual smoke script (not a pytest test) run against real hardware at `169.254.9.9:4843` (anonymous enabled).

- [ ] **Step 1: Write the smoke script**

```python
# scripts/smoke_opcua_al1590.py
"""Live OPC UA smoke test against the ifm AL1590 IoT interface.
Requires: anonymous enabled on the master's OPC UA settings, and a client
cert in secrets/opcua/ (auto-generated on first run)."""
import json, os
os.environ.setdefault("PYTHONUTF8", "1")
from iolink.vendors.opcua import OpcUaDriver

IP = "169.254.9.9"

def main():
    # write a config that uses real security + anonymous for this IP
    os.makedirs("secrets/opcua", exist_ok=True)
    cfgp = "secrets/opcua/opcua_config.json"
    json.dump({IP: {"auth": "anonymous", "security": "Basic256Sha256/SignAndEncrypt", "port": 4843}},
              open(cfgp, "w"))
    d = OpcUaDriver(ip=IP, config_path=cfgp)
    print("probe ->", d.probe(IP))
    for p in d.read_ports(IP):
        print(f"  port {p.port}: mode={p.mode!r} value={p.value!r}")
    print("set port 8 -> DI"); d.write_port_mode(IP, 8, "DI")
    after = [p for p in d.read_ports(IP) if p.port == 8][0]
    print("  readback port 8 mode =", after.mode)

if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run the smoke script against the AL1590**

Run: `python scripts/smoke_opcua_al1590.py`
Expected: `probe -> 8`; 8 ports printed with real modes; port 8 readback `DI`. If it prints `opcua_cert_untrusted`, trust the client cert in the master's OPC UA settings and re-run. If `opcua_auth_failed`, anonymous is off — enable it (or add username/password to the config).

- [ ] **Step 3: Cycle modes live to confirm write+apply**

Run (ad hoc): set port 8 to `IO-Link`, then `Disabled`, then back to `DI`, reading back each time. Confirm each readback matches. This mirrors how the REST path was validated.

- [ ] **Step 4: Commit the smoke script and record results in the journal**

```bash
git add scripts/smoke_opcua_al1590.py
git commit -m "test(opcua): live smoke script for the AL1590 IoT interface"
```

Append a dated entry to `JOURNAL.md` with the live results (probe count, a sample port read, the mode round-trip).

---

### Task 7: Wire OpcUaDriver into the registry, discovery, and identify pipeline

**Files:**
- Modify: `iolink/vendors/registry.py`
- Modify: `iolink/discovery/sweep.py` (add 4843 to probe ports)
- Modify: `serve_local.py` (add OpcUaDriver to add-by-IP drivers / extra scans)
- Test: `tests/test_registry.py` (create or extend)

**Interfaces:**
- Consumes: `OpcUaDriver` (Task 4–5).
- Produces: `get_driver("opcua", ip)` returns an `OpcUaDriver`; sweep probes 4843.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_registry.py
from iolink.vendors.registry import get_driver
from iolink.vendors.opcua import OpcUaDriver

def test_registry_returns_opcua_driver():
    d = get_driver("opcua", ip="1.2.3.4")
    assert isinstance(d, OpcUaDriver)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_registry.py -v`
Expected: FAIL — registry returns `GenericDriver` for unknown name.

- [ ] **Step 3: Implement the wiring**

In `iolink/vendors/registry.py`:
```python
from iolink.vendors.opcua import OpcUaDriver
# ... inside get_driver, before the final return:
    if name == "opcua":
        return OpcUaDriver(ip=ip)
```

In `iolink/discovery/sweep.py`, extend the default probe so OPC UA endpoints are discoverable. Keep the existing HTTP sweep and add an OPC UA TCP probe helper:
```python
OPCUA_PORT = 4843

def sweep_opcua(subnet_cidr, skip_ips=None, port=OPCUA_PORT, connect_timeout=0.3, max_workers=64):
    # identical structure to sweep_http, different port
    return sweep_http(subnet_cidr, skip_ips=skip_ips, port=port,
                      connect_timeout=connect_timeout, max_workers=max_workers)
```

In `serve_local.py`, add OPC UA candidates to `extra_scans` and `OpcUaDriver` to the add-by-IP driver list passed to `create_app(add_drivers=[...])`. (Note: `OpcUaDriver.identify` is added in Step 4 below; wire it here.)

- [ ] **Step 4: Add `identify` to OpcUaDriver for the add-by-IP pipeline**

In `iolink/vendors/opcua.py`, add:
```python
    def identify(self, ip: str) -> dict:
        return asyncio.run(self._identify(ip))

    async def _identify(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        ctx = None
        if not insec:
            ctx = opcua_session(ip, cfg); client = await ctx.__aenter__()
        try:
            master, ports = await self._find_master(client)
            # product/vendor/mac from the standard DeviceSet or Server info if present
            name_node = await self._child_by_path(client.nodes.objects, "Server", "ServerStatus", "BuildInfo")
            product = ""
            try:
                bi = await name_node.read_value(); product = getattr(bi, "ProductName", "") or ""
            except Exception:
                product = ""
            return {"mac": "", "product_code": product, "vendor": "",
                    "type_string": product, "port_count": len(ports)}
        finally:
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            elif insec:
                await client.disconnect()
```

Note: `AddByIpService` currently requires a usable `mac`. If `mac` comes back empty from OPC UA, the master should still be storable — verify `AddByIpService.add` tolerates an empty mac or derive a synthetic key (e.g. `opcua:{ip}`). If it does not tolerate it, that is a one-line follow-up in `services.py`; flag it to the orchestrator rather than guessing.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_registry.py tests/test_extra_scans.py -v`
Expected: PASS. Then run the full suite: `python -m pytest tests -q` (expect all green).

- [ ] **Step 6: Commit**

```bash
git add iolink/vendors/registry.py iolink/vendors/opcua.py iolink/discovery/sweep.py serve_local.py tests/test_registry.py
git commit -m "feat(opcua): wire driver into registry + discovery sweep + identify"
```

---

### Task 8: requirements + full-suite green + journal

**Files:**
- Modify: `requirements.txt`
- Modify: `JOURNAL.md`

- [ ] **Step 1: Add asyncua to requirements**

Add `asyncua>=2.0.1` to `requirements.txt`.

- [ ] **Step 2: Run the full test suite**

Run: `python -m pytest tests -q`
Expected: all green (existing 146 + new OPC UA tests).

- [ ] **Step 3: Update the journal**

Append a dated `JOURNAL.md` entry: OpcUaDriver added (standardized companion spec), what was validated live on the AL1590, deferred port-naming, and the dropped IODD/GSDML/PROFINET items.

- [ ] **Step 4: Commit**

```bash
git add requirements.txt JOURNAL.md
git commit -m "chore(opcua): add asyncua dependency; journal + full suite green"
```

---

## Self-Review

- **Spec coverage:** standardized companion spec ✅ (Task 4 `_find_master`, Task 2 enum); mode read/write ✅ (Task 4/5); live DI/DO state ✅ (Task 4 `_read_one_port`); security cert+auth ✅ (Task 1/3); discovery integration ✅ (Task 7); fake-server + live tests ✅ (Task 4–6); `can_write_name=False` deferral ✅ (Task 5). Dropped items are documented, not built.
- **Placeholder scan:** none — every code step is complete.
- **Type consistency:** `OpcUaDriver` methods match the `VendorDriver` contract and `AutoDriver` signatures (`probe`, `read_ports`, `write_port_mode`, `write_port_name -> bool`, `write_port_unit`, `capabilities`, `identify`); `PortInfo` fields match `models.py`; internal mode labels match `AutoDriver`.
- **Known risk flagged:** `AddByIpService` empty-mac tolerance (Task 7 Step 4) is called out for the orchestrator rather than assumed.
