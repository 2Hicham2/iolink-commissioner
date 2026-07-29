import pytest
from fastapi.testclient import TestClient

from iolink.api import create_app
from iolink.models import PortInfo, RawDevice

MAC = "00:02:01:00:00:01"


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
        self.isdu = {(1, 0x15): b"000224", (1, 0x12): b"PN7070"}
        self.isdu_reads = []
        self.caps = {"can_write_name": True, "can_write_unit": False,
                     "can_write_mode": True, "can_read_isdu": True,
                     "can_write_isdu": True}

    def capabilities(self):
        return self.caps

    def read_ports(self, ip):
        return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link"),
                PortInfo(port=2, connected_device="", mode="DI")]

    def read_isdu(self, ip, port, index, subindex=0):
        self.isdu_reads.append((port, index))
        return self.isdu.get((port, index), b"")

    def write_port_name(self, ip, port, name):
        pass

    def write_port_unit(self, ip, port, unit):
        raise NotImplementedError

    def write_port_mode(self, ip, port, mode):
        pass


@pytest.fixture
def identity_client(tmp_path):
    vendor = FakeVendor()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda n, ip=None: vendor)
    client = TestClient(app)
    client.post("/api/scan")
    return client, vendor


def test_refresh_returns_identity_rows(identity_client):
    client, _ = identity_client
    r = client.post(f"/api/masters/{MAC}/identity/refresh")
    assert r.status_code == 200
    rows = r.json()
    assert [row["port"] for row in rows] == [1]      # the DI port is skipped
    assert rows[0]["serial"] == "000224"
    assert rows[0]["product_name"] == "PN7070"


def test_refresh_maps_unsupported_driver_to_501(identity_client):
    client, vendor = identity_client
    vendor.caps = {"can_read_isdu": False}
    r = client.post(f"/api/masters/{MAC}/identity/refresh")
    assert r.status_code == 501
    assert r.json()["detail"] == "isdu_unsupported"


def test_unknown_master_is_404(identity_client):
    client, _ = identity_client
    assert client.post("/api/masters/zz/identity/refresh").status_code == 404


def test_confirm_returns_the_updated_row(identity_client):
    client, vendor = identity_client
    client.post(f"/api/masters/{MAC}/identity/refresh")
    vendor.isdu[(1, 0x15)] = b"000891"
    flagged = client.post(f"/api/masters/{MAC}/identity/refresh").json()[0]
    assert flagged["swap"] == "replaced"

    r = client.post(f"/api/masters/{MAC}/ports/1/identity/confirm")
    assert r.status_code == 200
    assert r.json()["serial"] == "000891"
    assert r.json()["identity_confirmed_at"]


def test_cached_get_does_not_touch_the_device(identity_client):
    client, vendor = identity_client
    client.post(f"/api/masters/{MAC}/identity/refresh")
    before = len(vendor.isdu_reads)
    r = client.get(f"/api/masters/{MAC}/identity")
    assert r.status_code == 200
    assert len(vendor.isdu_reads) == before
    assert r.json()[0]["serial"] == "000224"


def test_reading_ports_does_not_wipe_cached_identity(identity_client):
    """A port read builds Port rows from live data; identity must survive it."""
    client, _ = identity_client
    client.post(f"/api/masters/{MAC}/identity/refresh")
    client.get(f"/api/masters/{MAC}/ports")
    assert client.get(f"/api/masters/{MAC}/identity").json()[0]["serial"] == "000224"
