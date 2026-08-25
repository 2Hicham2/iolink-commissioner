import json

import httpx
import pytest

from iolink.vendors.base import DriverError
from iolink.vendors.ifm import IfmDriver


def make_driver(responses=None):
    """Driver over a MockTransport that records every request and replays
    canned responses keyed by adr."""
    responses = responses or {}
    calls = []

    def handler(req):
        body = json.loads(req.read())
        calls.append({"adr": body["adr"], "data": body.get("data")})
        return httpx.Response(200, json=responses.get(
            body["adr"], {"data": {"value": ""}}))

    return IfmDriver(client=httpx.Client(transport=httpx.MockTransport(handler))), calls


def test_read_isdu_sends_index_and_returns_bytes():
    drv, calls = make_driver({
        "/iolinkmaster/port[3]/iolinkdevice/iolreadacyclic/getdata":
            {"data": {"value": "0BB8"}}})
    assert drv.read_isdu("10.0.0.1", 3, 0x15, 0) == b"\x0b\xb8"
    assert calls[0]["data"] == {"index": 0x15, "subindex": 0}


def test_read_isdu_returns_empty_bytes_for_an_empty_value():
    drv, _ = make_driver()
    assert drv.read_isdu("10.0.0.1", 1, 0x10) == b""


def test_read_isdu_returns_empty_bytes_for_a_garbage_value():
    drv, _ = make_driver({
        "/iolinkmaster/port[1]/iolinkdevice/iolreadacyclic/getdata":
            {"data": {"value": "NOTHEX"}}})
    assert drv.read_isdu("10.0.0.1", 1, 0x10) == b""


def test_write_isdu_sends_uppercase_hex():
    drv, calls = make_driver()
    drv.write_isdu("10.0.0.1", 2, 24, 0, b"\x0b\xb8")
    assert calls[0]["adr"].endswith("iolwriteacyclic/setdata")
    assert calls[0]["data"] == {"index": 24, "subindex": 0, "value": "0BB8"}


def test_write_port_name_goes_through_write_isdu():
    """Index 24 must stop being hardcoded in two places."""
    drv, calls = make_driver()
    drv.write_port_name("10.0.0.1", 1, "Cuve 3")
    assert calls[0]["data"]["index"] == 24
    assert calls[0]["data"]["value"] == "437576652033"


def test_capabilities_report_isdu_support():
    drv, _ = make_driver()
    caps = drv.capabilities()
    assert caps["can_read_isdu"] is True
    assert caps["can_write_isdu"] is True


def test_read_process_data_returns_bytes():
    drv, calls = make_driver({
        "/iolinkmaster/port[3]/iolinkdevice/pdin/getdata":
            {"data": {"value": "0BB8"}}})
    assert drv.read_process_data("10.0.0.1", 3) == b"\x0b\xb8"
    assert calls[0]["adr"] == "/iolinkmaster/port[3]/iolinkdevice/pdin/getdata"


def test_read_process_data_returns_empty_bytes_for_an_empty_port():
    def handler(req):
        return httpx.Response(200, json={"code": 503})

    drv = IfmDriver(client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert drv.read_process_data("10.0.0.1", 1) == b""


def test_read_process_data_raises_for_other_errors():
    def handler(req):
        return httpx.Response(200, json={"code": 400})

    drv = IfmDriver(client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(DriverError):
        drv.read_process_data("10.0.0.1", 1)
