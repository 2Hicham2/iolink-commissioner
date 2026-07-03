import json
import httpx
from iolink.vendors.ifm_io import IfmIoDriver

def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))

def _base_handler(req):
    body = json.loads(req.read()); adr = body["adr"]
    if adr.endswith("/deviceinfo/productcode/getdata"):
        return httpx.Response(200, json={"code": 200, "data": {"value": "AL4042"}})
    if adr.endswith("/deviceinfo/vendor/getdata"):
        return httpx.Response(200, json={"code": 200, "data": {"value": "ifm electronic"}})
    if adr.endswith("/fieldbussetup/network/macaddress/getdata"):
        return httpx.Response(200, json={"code": 200, "data": {"value": "00:02:01:70:15:5B"}})
    if "/io/port[" in adr and "pin4/digital_input/getdata" in adr:
        n = int(adr.split("port[")[1].split("]")[0])
        if n <= 8:
            return httpx.Response(200, json={"code": 200, "data": {"value": 0}})
        return httpx.Response(200, json={"code": 404, "adr": adr})
    return httpx.Response(200, json={"code": 200, "data": {"value": 0}})

def test_identify_returns_mac_and_product():
    d = IfmIoDriver(client=make_client(_base_handler))
    info = d.identify("192.168.1.250")
    assert info["mac"] == "00:02:01:70:15:5B"
    assert info["product_code"] == "AL4042"
    assert info["port_count"] == 8

def test_probe_counts_ports():
    d = IfmIoDriver(client=make_client(_base_handler))
    assert d.probe("192.168.1.250") == 8
