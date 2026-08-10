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
    assert info["mac"] == "00:02:01:70:15:5b"   # normalized to lowercase
    assert info["product_code"] == "AL4042"
    assert info["port_count"] == 8

def test_probe_counts_ports():
    d = IfmIoDriver(client=make_client(_base_handler))
    assert d.probe("192.168.1.250") == 8

def _multi_handler(req, di_high=("port[1]/pin4",), debounce=3):
    """Answer a getdatamulti batch (and fall back to _base_handler for the
    port-count probes). digital_input is 1 for any address containing one of
    di_high, else 0; debounce_time is `debounce`; other leaves 0."""
    body = json.loads(req.read()); adr = body["adr"]
    if adr == "/getdatamulti":
        out = {}
        for a in body["data"]["datatosend"]:
            if a.endswith("/digital_input"):
                v = 1 if any(h in a for h in di_high) else 0
            elif a.endswith("/debounce_time"):
                v = debounce
            else:
                v = 0
            out[a] = {"code": 200, "data": v}
        return httpx.Response(200, json={"code": 200, "adr": adr, "data": out})
    return _base_handler(req)


def test_read_ports_builds_16_channels_with_live_value():
    d = IfmIoDriver(client=make_client(_multi_handler))
    ports = d.read_ports("192.168.1.250")
    assert [p.port for p in ports] == list(range(1, 17))
    assert ports[0].pin == "pin4" and ports[0].phys_port == 1
    assert ports[0].value == "High"
    assert ports[1].pin == "pin2" and ports[1].value == "Low"
    assert ports[0].debounce_ms == 3


def test_read_ports_uses_a_single_getdatamulti_batch():
    """The full channel read must be ONE getdatamulti request, not ~80 sequential
    getdata calls — that is what makes a read ~20 ms instead of ~14 s and stops
    the module being saturated (and its config page timing out)."""
    multi = {"n": 0}

    def handler(req):
        body = json.loads(req.read())
        if body["adr"] == "/getdatamulti":
            multi["n"] += 1
        return _multi_handler(req, di_high=("port[2]/pin4",), debounce=5)

    d = IfmIoDriver(client=make_client(handler))
    ports = d.read_ports("192.168.1.250")
    assert multi["n"] == 1                              # ONE batch, not 80 calls
    ch3 = next(p for p in ports if p.port == 3)        # port2/pin4
    assert ch3.value == "High" and ch3.phys_port == 2 and ch3.pin == "pin4"
    assert next(p for p in ports if p.port == 1).value == "Low"
    assert ch3.debounce_ms == 5

def test_write_channel_invert_sets_correct_path():
    seen = []
    def handler(req):
        body = json.loads(req.read()); adr = body["adr"]
        if adr.endswith("/setdata"):
            seen.append((adr, body.get("data")))
            return httpx.Response(200, json={"code": 200, "data": {}})
        if adr.endswith("/invert/getdata"):
            return httpx.Response(200, json={"code": 200, "data": {"value": 1}})
        return _base_handler(req)
    d = IfmIoDriver(client=make_client(handler))
    # channel 3 = port2/pin4
    d.write_channel("192.168.1.250", 3, {"invert": True})
    adr, data = seen[0]
    assert "/io/port[2]/pin4/invert/setdata" in adr
    assert data == {"newvalue": 1}

def _network_handler(seen, gateway="192.168.1.1"):
    """Mimics the real AL4042: fieldbussetup/network leaves reject an individual
    setdata with 400, only a complete setblock is accepted."""
    def handler(req):
        body = json.loads(req.read()); adr = body["adr"]
        seen.append((adr, body.get("data")))
        if adr.endswith("/ipdefaultgateway/getdata"):
            return httpx.Response(200, json={"code": 200, "data": {"value": gateway}})
        if "/fieldbussetup/network/" in adr and adr.endswith("/setdata"):
            return httpx.Response(200, json={"code": 400, "adr": adr})
        return httpx.Response(200, json={"code": 200, "data": {}})
    return handler


def test_set_ip_writes_one_complete_block():
    # The device rejects per-leaf setdata AND partial blocks (both 400), so the
    # driver must send ipaddress+subnetmask+gateway+dhcp in a single setblock.
    seen = []
    d = IfmIoDriver(client=make_client(_network_handler(seen)))
    d.set_ip("192.168.1.250", "192.168.1.60", "255.255.255.0", "192.168.1.1")
    writes = [(a, data) for a, data in seen if a.endswith("/setdata")]
    assert writes == [], f"must not write network leaves individually: {writes}"
    blocks = [data for a, data in seen if a.endswith("/network/setblock")]
    assert len(blocks) == 1
    assert blocks[0] == {"datatoset": {
        "ipaddress": "192.168.1.60", "subnetmask": "255.255.255.0",
        "ipdefaultgateway": "192.168.1.1", "dhcp": 0}}


def test_set_ip_survives_lost_response_and_does_not_retry():
    # The device applies the new address instantly, so its reply comes from an
    # address that no longer exists. That dropped response must count as success
    # (IpService verifies at the new IP) and must NOT be retried — retrying only
    # multiplies the wait on a write that already worked.
    from iolink.vendors.base import DriverError as DE
    calls = {"n": 0}

    def handler(req):
        body = json.loads(req.read())
        if body["adr"].endswith("/setblock"):
            calls["n"] += 1
            raise httpx.ReadTimeout("device moved to the new address")
        return httpx.Response(200, json={"code": 200, "data": {"value": "192.168.1.1"}})

    d = IfmIoDriver(client=make_client(handler))
    d.set_ip("192.168.1.250", "192.168.1.60", "255.255.255.0", "192.168.1.1")
    assert calls["n"] == 1, f"address write must not retry, sent {calls['n']}x"


def test_set_ip_still_raises_when_device_refuses():
    # A dropped response is tolerated; an explicit refusal is not — that means
    # the device answered and said no, and the user must be told.
    import pytest
    from iolink.vendors.base import DriverError as DE

    def handler(req):
        body = json.loads(req.read())
        if body["adr"].endswith("/setblock"):
            return httpx.Response(200, json={"code": 400, "adr": body["adr"]})
        return httpx.Response(200, json={"code": 200, "data": {"value": "192.168.1.1"}})

    d = IfmIoDriver(client=make_client(handler))
    with pytest.raises(DE) as e:
        d.set_ip("192.168.1.250", "192.168.1.60", "255.255.255.0", "192.168.1.1")
    assert e.value.status == "iot_400"


def test_set_ip_fills_omitted_gateway_from_device():
    # An empty gateway field must not clear the device's gateway — a partial
    # block is refused, so the current value is read back and sent along.
    seen = []
    d = IfmIoDriver(client=make_client(_network_handler(seen, gateway="10.0.0.254")))
    d.set_ip("192.168.1.250", "192.168.1.60", "255.255.255.0", "")
    block = [data for a, data in seen if a.endswith("/network/setblock")][0]
    assert block["datatoset"]["ipdefaultgateway"] == "10.0.0.254"
    assert block["datatoset"]["dhcp"] == 0


def test_blink_calls_signal_service():
    seen = []
    def handler(req):
        import json as _j
        seen.append(_j.loads(req.read())["adr"])
        return httpx.Response(200, json={"code": 200, "data": {}})
    d = IfmIoDriver(client=make_client(handler))
    d.blink("192.168.1.250", pulses=3, interval=0)
    assert seen == ["/firmware/signal"] * 3


def test_network_error_becomes_driver_error():
    # A device that times out (or is unplugged) must surface as DriverError,
    # not crash the API with a raw httpx exception (-> 500).
    import pytest
    from iolink.vendors.base import iot_request, DriverError

    def handler(req):
        raise httpx.ReadTimeout("timed out")
    with pytest.raises(DriverError) as e:
        iot_request("192.168.1.250", "/io/x/getdata", client=make_client(handler))
    assert e.value.status.startswith("unreachable")


def test_transient_network_error_is_retried():
    # One dropped packet must not fail the operation: iot_request retries.
    from iolink.vendors.base import iot_request
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(200, json={"code": 200, "data": {"value": "AL4042"}})
    res = iot_request("192.168.1.250", "/deviceinfo/productcode/getdata",
                      client=make_client(handler))
    assert res["data"]["value"] == "AL4042"
    assert calls["n"] == 2
