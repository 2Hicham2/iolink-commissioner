"""EtherNet/IP List Identity parsing, IoT-Core sweep, and the extra_scans
wiring of /api/scan (DCP + candidate-IP pipeline)."""
import inspect
import struct

from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.discovery.enip import parse_reply, _REQUEST, _CMD_LIST_IDENTITY
from iolink.discovery.sweep import sweep_http, OPCUA_PORT
from iolink.discovery import sweep as sweep_mod
from iolink.models import RawDevice


# ---------- enip: request + reply parsing ----------

def _identity_reply(ip="192.168.1.250", vendor=803, product_code=1234,
                    serial=0x0102A0B0, name=b"AL4042"):
    ip_n = struct.unpack(">I", bytes(int(o) for o in ip.split(".")))[0]
    body = struct.pack("<H", 1)                       # protocol version
    body += struct.pack(">HHI8s", 2, 44818, ip_n, b"\x00" * 8)   # sockaddr (BE)
    body += struct.pack("<HHH", vendor, 12, product_code)         # vendor/type/code
    body += bytes([1, 1])                             # revision
    body += struct.pack("<HI", 0, serial)             # status + serial
    body += bytes([len(name)]) + name                 # product name
    body += bytes([3])                                # state
    item = struct.pack("<HH", 0x000C, len(body)) + body
    data = struct.pack("<H", 1) + item                # item count + item
    hdr = struct.pack("<HHII8sI", _CMD_LIST_IDENTITY, len(data), 0, 0,
                      b"\x00" * 8, 0)
    return hdr + data


def test_request_is_24_byte_list_identity():
    assert len(_REQUEST) == 24
    assert struct.unpack_from("<H", _REQUEST, 0)[0] == 0x0063


def test_parse_reply_extracts_identity():
    d = parse_reply(_identity_reply())
    assert d["ip"] == "192.168.1.250"
    assert d["vendor_id"] == 803
    assert d["product_code"] == 1234
    assert d["product_name"] == "AL4042"


def test_parse_reply_rejects_garbage():
    assert parse_reply(b"") is None
    assert parse_reply(b"\x00" * 30) is None
    assert parse_reply(_identity_reply()[:20]) is None


# ---------- sweep ----------

def test_sweep_rejects_bad_cidr():
    assert sweep_http("not-a-subnet") == []


def test_sweep_skips_own_ip():
    # /30 has 2 hosts; skipping both leaves nothing to probe.
    assert sweep_http("127.0.0.9/30", skip_ips={"127.0.0.9", "127.0.0.10"}) == []


def test_sweep_opcua_default_port_is_4843():
    assert OPCUA_PORT == 4843
    assert inspect.signature(sweep_mod.sweep_opcua).parameters["port"].default == 4843


# ---------- /api/scan extra_scans wiring ----------

class FakeDcp:
    def identify_all(self):
        return [RawDevice(mac="00:02:01:00:00:01", vendor_id=302,
                          device_id=1026, ip="192.168.1.10")]


class FakeIdentifyDriver:
    """Identifies exactly one candidate IP as an AL4042 remote-IO module."""
    def identify(self, ip):
        if ip != "192.168.1.250":
            raise OSError("unreachable")
        return {"mac": "00:02:01:70:15:5B", "type_string": "AL4042",
                "port_count": 8}


def test_scan_runs_extra_scans_and_adds_identified(tmp_path):
    app = create_app(FakeDcp(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     extra_scans=[lambda: ["192.168.1.250", "192.168.1.99"]],
                     add_drivers=[FakeIdentifyDriver()])
    client = TestClient(app)
    res = client.post("/api/scan").json()
    assert res["masters"] == 1          # DCP result untouched
    assert res["ip_probed"] == 2
    assert res["ip_added"] == 1         # .250 identified, .99 skipped
    macs = {m["mac"] for m in client.get("/api/masters").json()}
    assert macs == {"00:02:01:00:00:01", "00:02:01:70:15:5B"}


def test_scan_survives_broken_extra_scan(tmp_path):
    def boom():
        raise RuntimeError("nic down")
    app = create_app(FakeDcp(), db_path=str(tmp_path / "t2.db"),
                     edge_subnet="192.168.1.0/24",
                     extra_scans=[boom], add_drivers=[FakeIdentifyDriver()])
    res = TestClient(app).post("/api/scan").json()
    assert res["masters"] == 1
    assert res["ip_probed"] == 0 and res["ip_added"] == 0


class FakeOpcuaDriver:
    """Self-describing driver: not in the catalog, but identify() carries
    its own 'driver'/'kind' hints so AddByIpService can classify it anyway."""
    def identify(self, ip):
        return {"mac": f"opcua:{ip}", "product_code": "", "vendor": "ACME",
                "type_string": "Generic IO-Link Master", "port_count": 8,
                "driver": "opcua", "kind": "iolink_master"}


def test_scan_stores_self_describing_driver_hint_when_catalog_unknown(tmp_path):
    app = create_app(FakeDcp(), db_path=str(tmp_path / "t3.db"),
                     edge_subnet="192.168.1.0/24",
                     extra_scans=[lambda: ["10.0.0.5"]],
                     add_drivers=[FakeOpcuaDriver()])
    client = TestClient(app)
    res = client.post("/api/scan").json()
    assert res["ip_added"] == 1
    masters = client.get("/api/masters").json()
    m = next(m for m in masters if m["mac"] == "opcua:10.0.0.5")
    assert m["driver"] == "opcua"
    assert m["port_count"] == 8
