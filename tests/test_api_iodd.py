import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.models import PortInfo, RawDevice

MAC = "00:02:01:00:00:01"
SAMPLES = Path(__file__).resolve().parent.parent / "docs" / "iodd-samples"

MINIMAL = b"""<?xml version="1.0"?>
<IODevice><ProfileBody>
  <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
  <DeviceFunction><UserInterface><MenuCollection>
    <Menu id="P"><VariableRef variableId="V_SP1" unitCode="1137"/></Menu>
  </MenuCollection>
  <MaintenanceRoleMenuSet><ParameterMenu menuId="P"/></MaintenanceRoleMenuSet>
  </UserInterface>
  <VariableCollection>
    <Variable id="V_SP1" index="61" accessRights="rw">
      <Datatype xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
                xsi:type="UIntegerT" bitLength="16"/>
      <Name textId="TI_SP1"/>
    </Variable>
  </VariableCollection>
  </DeviceFunction>
</ProfileBody></IODevice>"""

# A minimal package that also carries process data, for the process-data
# endpoint: a Menu referencing `V_ProcessDataInput`, whose layout is described
# by `<ProcessDataIn>` rather than declared as an ordinary Variable.
WITH_PDIN = b"""<?xml version="1.0"?>
<IODevice><ProfileBody>
  <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
  <DeviceFunction><UserInterface><MenuCollection>
    <Menu id="P"><VariableRef variableId="V_ProcessDataInput"/></Menu>
  </MenuCollection>
  <MaintenanceRoleMenuSet><ParameterMenu menuId="P"/></MaintenanceRoleMenuSet>
  </UserInterface>
  <ProcessDataCollection><ProcessData>
  <ProcessDataIn>
    <Datatype xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
              xsi:type="UIntegerT" bitLength="16"/>
    <Name textId="TI_PD"/>
  </ProcessDataIn>
  </ProcessData></ProcessDataCollection>
  <VariableCollection/>
  </DeviceFunction>
</ProfileBody></IODevice>"""


def _zip(xml=MINIMAL):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dev-IODD1.1.xml", xml)
    return buf.getvalue()


class FakeDriver:
    def __init__(self):
        self.devices = [RawDevice(mac=MAC, vendor_id=302, device_id=1026,
                                  ip="192.168.1.11")]

    def identify_all(self):
        return list(self.devices)

    def set_ip(self, mac, ip, netmask, gateway, permanent=True):
        pass

    def blink(self, mac):
        pass


class FakeVendor:
    def __init__(self):
        self.isdu = {61: b"\x0b\xb8"}
        self.pdin = b"\x04\xb0"
        self.caps = {"can_write_name": True, "can_write_unit": False,
                     "can_write_mode": True, "can_read_isdu": True,
                     "can_write_isdu": True, "can_read_pdin": True}

    def capabilities(self):
        return self.caps

    def read_ports(self, ip):
        return [PortInfo(port=1, connected_device="PN7070", mode="IO-Link")]

    def read_leaf(self, ip, port, leaf):
        return {"vendorid": 310, "deviceid": 399,
                "productname": "PN7070", "serial": "0002"}.get(leaf)

    def read_isdu(self, ip, port, index, subindex=0):
        return self.isdu.get(index, b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self.isdu[index] = raw

    def read_process_data(self, ip, port):
        return self.pdin

    def write_port_name(self, ip, port, name):
        pass

    def write_port_unit(self, ip, port, unit):
        raise NotImplementedError

    def write_port_mode(self, ip, port, mode):
        pass


@pytest.fixture
def iodd_client(tmp_path):
    vendor = FakeVendor()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda n, ip=None: vendor)
    client = TestClient(app)
    client.post("/api/scan")
    client.post(f"/api/masters/{MAC}/identity/refresh")   # gives the port its ids
    return client, vendor


# --- store endpoints ---------------------------------------------------------

def test_upload_accepts_a_valid_package(iodd_client):
    client, _ = iodd_client
    r = client.post("/api/iodd", content=_zip())
    assert r.status_code == 200
    assert r.json()["vendor_id"] == 310
    assert r.json()["replaced"] is False


def test_upload_rejects_garbage(iodd_client):
    client, _ = iodd_client
    r = client.post("/api/iodd", content=_zip(b"<nope/>"))
    assert r.status_code == 422
    assert r.json()["detail"] == "iodd_invalid"
    assert client.get("/api/iodd").json() == []


def test_upload_rejects_an_empty_body(iodd_client):
    client, _ = iodd_client
    assert client.post("/api/iodd", content=b"").status_code == 422


def test_upload_is_size_capped(iodd_client):
    """An upload endpoint without a bound is a denial-of-service waiting."""
    client, _ = iodd_client
    r = client.post("/api/iodd", content=b"x" * (5 * 1024 * 1024 + 1))
    assert r.status_code == 422
    assert r.json()["detail"] == "iodd_too_large"


def test_list_and_delete(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", content=_zip())
    assert len(client.get("/api/iodd").json()) == 1
    assert client.delete("/api/iodd/310/399").status_code == 200
    assert client.get("/api/iodd").json() == []


def test_deleting_something_absent_is_404(iodd_client):
    client, _ = iodd_client
    assert client.delete("/api/iodd/1/2").status_code == 404


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_a_real_package_uploads(iodd_client):
    client, _ = iodd_client
    path = next(p for p in SAMPLES.glob("*.zip") if "SICKAG" in p.name)
    r = client.post("/api/iodd", content=path.read_bytes())
    assert r.status_code == 200
    assert r.json()["vendor_id"] == 26


# --- parameter endpoints -----------------------------------------------------

def test_params_without_an_iodd_is_409(iodd_client):
    client, _ = iodd_client
    r = client.get(f"/api/masters/{MAC}/ports/1/params")
    assert r.status_code == 409
    assert r.json()["detail"] == "no_iodd"


def test_params_are_served_once_an_iodd_is_uploaded(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", content=_zip())
    r = client.get(f"/api/masters/{MAC}/ports/1/params")
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "local"
    assert body["roles"] == ["maintenance"]
    assert body["menus"][0]["params"][0]["value"] == 3000


def test_writing_a_parameter_returns_a_verdict(iodd_client):
    client, vendor = iodd_client
    client.post("/api/iodd", content=_zip())
    r = client.put(f"/api/masters/{MAC}/ports/1/params",
                   json={"changes": {"61:0": 1234}})
    assert r.status_code == 200
    assert r.json()[0]["verdict"] == "written"
    assert vendor.isdu[61] == (1234).to_bytes(2, "big")


def test_an_unknown_parameter_key_is_422(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", content=_zip())
    r = client.put(f"/api/masters/{MAC}/ports/1/params",
                   json={"changes": {"999:0": 1}})
    assert r.status_code == 422
    assert r.json()["detail"] == "unknown_param"


def test_a_driver_without_isdu_is_501(iodd_client):
    client, vendor = iodd_client
    client.post("/api/iodd", content=_zip())
    vendor.caps = {"can_read_isdu": False}
    r = client.get(f"/api/masters/{MAC}/ports/1/params")
    assert r.status_code == 501


def test_unknown_master_is_404(iodd_client):
    client, _ = iodd_client
    assert client.get("/api/masters/zz/ports/1/params").status_code == 404


# --- process-data endpoint ----------------------------------------------------

def test_process_data_returns_live_values(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", content=_zip(WITH_PDIN))
    r = client.get(f"/api/masters/{MAC}/ports/1/process-data")
    assert r.status_code == 200
    body = r.json()
    assert body["values"]
    assert body["values"][0]["source"] == "pdin"


def test_process_data_with_no_device_plugged_in_is_404(iodd_client):
    client, vendor = iodd_client
    client.post("/api/iodd", content=_zip(WITH_PDIN))
    vendor.pdin = b""
    r = client.get(f"/api/masters/{MAC}/ports/1/process-data")
    assert r.status_code == 404
    assert r.json()["detail"] == "no_device"


def test_process_data_on_a_master_without_pdin_support_is_501(iodd_client):
    client, vendor = iodd_client
    client.post("/api/iodd", content=_zip(WITH_PDIN))
    vendor.caps = dict(vendor.caps, can_read_pdin=False)
    r = client.get(f"/api/masters/{MAC}/ports/1/process-data")
    assert r.status_code == 501
    assert r.json()["detail"] == "pdin_unsupported"


# --- usage count -------------------------------------------------------------
#
# One IODD serves every sensor of a model, so deleting it takes the reading away
# from all of them at once. The list says how many, so the confirmation can too.

def test_the_listing_says_how_many_ports_use_each_iodd(iodd_client):
    client, _ = iodd_client
    client.post("/api/iodd", content=_zip())
    entry = client.get("/api/iodd").json()[0]
    assert entry["used_by_ports"] >= 1
    assert entry["used_by_masters"] >= 1


def test_an_iodd_no_port_resolves_to_reports_zero(iodd_client):
    """An IODD uploaded ahead of the sensor arriving is used by nothing yet;
    saying so is what makes deleting it obviously safe."""
    client, _ = iodd_client
    other = MINIMAL.replace(b'vendorId="310" deviceId="399"',
                            b'vendorId="999" deviceId="888"')
    client.post("/api/iodd", content=_zip(other))
    entry = next(e for e in client.get("/api/iodd").json()
                 if e["vendor_id"] == 999)
    assert entry["used_by_ports"] == 0
    assert entry["used_by_masters"] == 0
