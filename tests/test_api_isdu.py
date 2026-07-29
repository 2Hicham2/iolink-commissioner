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
        self.isdu = {}
        self.writes = []
        self.caps = {"can_write_name": True, "can_write_unit": False,
                     "can_write_mode": True, "can_read_isdu": True,
                     "can_write_isdu": True}

    def capabilities(self):
        return self.caps

    def read_ports(self, ip):
        return [PortInfo(port=1, connected_device="TA2105", mode="IO-Link")]

    def read_isdu(self, ip, port, index, subindex=0):
        return self.isdu.get((port, index), b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self.writes.append((port, index, raw))
        self.isdu[(port, index)] = raw

    def write_port_name(self, ip, port, name):
        pass

    def write_port_unit(self, ip, port, unit):
        raise NotImplementedError

    def write_port_mode(self, ip, port, mode):
        pass


@pytest.fixture
def isdu_client(tmp_path):
    vendor = FakeVendor()
    app = create_app(FakeDriver(), db_path=str(tmp_path / "t.db"),
                     edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda n, ip=None: vendor)
    client = TestClient(app)
    client.post("/api/scan")
    return client, vendor


def test_read_returns_hex_and_decoded_text(isdu_client):
    client, vendor = isdu_client
    vendor.isdu[(1, 0x12)] = b"PN7070"
    r = client.post(f"/api/masters/{MAC}/ports/1/isdu",
                    json={"index": 18, "subindex": 0})
    assert r.status_code == 200
    assert r.json()["value"] == "504E37303730"
    assert r.json()["text"] == "PN7070"


def test_write_requires_a_matching_confirm(isdu_client):
    client, vendor = isdu_client
    r = client.put(f"/api/masters/{MAC}/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "0BB8", "confirm": "0BB9"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_confirm_mismatch"
    assert vendor.writes == []


def test_write_reads_back_and_returns_what_the_device_holds(isdu_client):
    client, _ = isdu_client
    r = client.put(f"/api/masters/{MAC}/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "0BB8", "confirm": "0BB8"})
    assert r.status_code == 200
    assert r.json()["readback"] == "0BB8"
    assert r.json()["readback_status"] == "ok"


def test_readback_reports_a_device_that_stored_something_else(isdu_client):
    client, vendor = isdu_client

    def stubborn(ip, port, index, subindex, raw):
        vendor.isdu[(port, index)] = b"\x00\x01"      # device coerced the value

    vendor.write_isdu = stubborn
    r = client.put(f"/api/masters/{MAC}/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "0BB8", "confirm": "0BB8"})
    assert r.status_code == 200
    assert r.json()["readback_status"] == "differs"


def test_system_command_write_is_refused_by_the_server(isdu_client):
    client, vendor = isdu_client
    r = client.put(f"/api/masters/{MAC}/ports/1/isdu",
                   json={"index": 2, "subindex": 0,
                         "value": "80", "confirm": "80"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_index_forbidden"
    assert vendor.writes == []            # nothing reached the device


def test_system_command_read_is_allowed(isdu_client):
    client, _ = isdu_client
    assert client.post(f"/api/masters/{MAC}/ports/1/isdu",
                       json={"index": 2, "subindex": 0}).status_code == 200


def test_bad_hex_is_rejected_before_the_device(isdu_client):
    client, vendor = isdu_client
    r = client.put(f"/api/masters/{MAC}/ports/1/isdu",
                   json={"index": 24, "subindex": 0,
                         "value": "ZZ", "confirm": "ZZ"})
    assert r.status_code == 422
    assert r.json()["detail"] == "isdu_bad_hex"
    assert vendor.writes == []


def test_unsupported_driver_is_501(isdu_client):
    client, vendor = isdu_client
    vendor.caps = {"can_read_isdu": False, "can_write_isdu": False}
    r = client.post(f"/api/masters/{MAC}/ports/1/isdu",
                    json={"index": 18, "subindex": 0})
    assert r.status_code == 501
    assert r.json()["detail"] == "isdu_unsupported"


def test_unknown_master_is_404(isdu_client):
    client, _ = isdu_client
    r = client.post("/api/masters/zz/ports/1/isdu",
                    json={"index": 18, "subindex": 0})
    assert r.status_code == 404
