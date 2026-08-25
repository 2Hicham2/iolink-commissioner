import json

import httpx
import pytest

from iolink.vendors.base import DriverError
from iolink.vendors.ifm import IfmDriver


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_capabilities():
    assert IfmDriver().capabilities() == {"can_write_name": True, "can_write_unit": False,
                                          "can_write_mode": True, "name_readback": True,
                                          "can_read_isdu": True, "can_write_isdu": True,
                                          "can_read_pdin": True}


def test_read_ports_queries_each_port():
    def handler(req):
        body = json.loads(req.read())
        adr = body["adr"]
        if adr.endswith("/iolinkmaster/numberofports/getdata"):
            return httpx.Response(200, json={"data": {"value": 2}})
        if "port[1]" in adr and "productname" in adr:
            return httpx.Response(200, json={"data": {"value": "TA2105"}})
        if "port[2]" in adr and "productname" in adr:
            return httpx.Response(200, json={"data": {"value": ""}})
        if "pdin" in adr or "mode" in adr:
            return httpx.Response(200, json={"data": {"value": 1}})
        if "port[1]" in adr and "iolreadacyclic" in adr:
            return httpx.Response(200, json={"data": {"value": "436F6E76"}})
        if "iolreadacyclic" in adr:
            return httpx.Response(200, json={"data": {"value": ""}})
        return httpx.Response(200, json={"data": {"value": ""}})
    d = IfmDriver(client=make_client(handler))
    ports = d.read_ports("192.168.1.11")
    assert [p.port for p in ports] == [1, 2]
    assert ports[0].connected_device == "TA2105"
    assert ports[0].name == "Conv"


def test_write_port_name_uses_iolwriteacyclic_index_24():
    seen = {}
    def handler(req):
        body = json.loads(req.read())
        seen["adr"] = body["adr"]
        seen["data"] = body.get("data")
        return httpx.Response(200, json={"data": {}})
    d = IfmDriver(client=make_client(handler))
    d.write_port_name("192.168.1.11", 2, "Conveyor temp")
    assert "port[2]" in seen["adr"] and "iolwriteacyclic" in seen["adr"]
    assert seen["data"]["index"] == 24


def test_write_port_mode_setdata():
    seen = {}
    def handler(req):
        body = json.loads(req.read())
        seen["adr"] = body["adr"]
        seen["data"] = body.get("data")
        return httpx.Response(200, json={"data": {}})
    d = IfmDriver(client=make_client(handler))
    d.write_port_mode("192.168.1.11", 2, "IO-Link")
    assert "port[2]" in seen["adr"] and seen["adr"].endswith("/mode/setdata")
    assert seen["data"]["value"] == 3


def test_probe_returns_none_on_404_not_keyerror():
    def handler(req):
        return httpx.Response(200, json={"cid": -1, "adr": "x", "code": 404})
    d = IfmDriver(client=make_client(handler))
    assert d.probe("192.168.1.11") is None


def test_req_raises_driver_error_on_non_200_code():
    def handler(req):
        return httpx.Response(200, json={"code": 404, "adr": "x"})
    d = IfmDriver(client=make_client(handler))
    with pytest.raises(DriverError):
        d._req("192.168.1.11", "/iolinkmaster/numberofports/getdata")
