import httpx

from iolink.vendors.generic import GenericDriver


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_capabilities():
    d = GenericDriver()
    assert d.capabilities() == {"can_write_name": True, "can_write_unit": False,
                                "can_write_mode": True, "name_readback": True}


def test_read_ports():
    def handler(req):
        assert req.url.path == "/iolink/ports"
        return httpx.Response(200, json=[
            {"port": 1, "device": "TA2105", "mode": "IO-Link", "tag": "Conveyor"},
            {"port": 2, "device": "", "mode": "disabled"},
        ])
    d = GenericDriver(client=make_client(handler))
    ports = d.read_ports("192.168.1.11")
    assert len(ports) == 2
    assert ports[0].port == 1 and ports[0].connected_device == "TA2105"
    assert ports[0].mode == "IO-Link"
    assert ports[0].name == "Conveyor"


def test_write_port_name():
    seen = {}
    def handler(req):
        seen["path"] = req.url.path
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"ok": True})
    d = GenericDriver(client=make_client(handler))
    d.write_port_name("192.168.1.11", 2, "Conveyor temp")
    assert seen["path"] == "/iolink/ports/2/tag"
    assert "Conveyor temp" in seen["body"]


def test_write_port_unit_not_supported():
    d = GenericDriver()
    try:
        d.write_port_unit("192.168.1.11", 2, "°C")
        assert False, "expected NotImplementedError"
    except NotImplementedError:
        pass


def test_write_port_mode():
    seen = {}
    def handler(req):
        seen["path"] = req.url.path
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"ok": True})
    d = GenericDriver(client=make_client(handler))
    d.write_port_mode("192.168.1.11", 3, "DI")
    assert seen["path"] == "/iolink/ports/3/mode"
    assert "DI" in seen["body"]
