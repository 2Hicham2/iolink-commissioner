import asyncio
import pytest
from iolink.vendors.opcua import OpcUaDriver, _is_port_node_name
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

def test_identify_synthesizes_mac_and_port_count(fake_server):
    info = _driver(fake_server).identify(fake_server.ip)
    assert set(["mac", "product_code", "vendor", "type_string", "port_count"]).issubset(info)
    assert info["mac"] == f"opcua:{fake_server.ip}"
    assert info["port_count"] == 2

def test_capabilities(fake_server):
    caps = _driver(fake_server).capabilities()
    assert caps == {"can_write_mode": True, "can_write_name": False,
                    "can_write_unit": False, "name_readback": False}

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

@pytest.fixture()
def ifm_fake_server():
    srv = FakeIoLinkServer(ports=2, port=48402, ifm=True)
    srv.start()
    yield srv
    srv.stop()

def test_write_port_mode_routes_through_ifm_setdata(ifm_fake_server):
    d = _driver(ifm_fake_server)
    d.write_port_mode(ifm_fake_server.ip, 1, "DO")
    assert ifm_fake_server.ifm_setdata_calls[-1] == (1, '{"value":2}')  # ifm DO=2
    ports = d.read_ports(ifm_fake_server.ip)
    assert ports[0].mode == "DO"

def test_is_port_node_name_matches_bracketed_and_plain():
    assert _is_port_node_name("port1") is True
    assert _is_port_node_name("port[8]") is True     # real ifm AL1590 form
    assert _is_port_node_name("PORT[3]") is True
    assert _is_port_node_name("Ports") is False       # container folder
    assert _is_port_node_name("ports") is False
    assert _is_port_node_name("portfolio") is False
    assert _is_port_node_name("") is False
