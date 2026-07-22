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
