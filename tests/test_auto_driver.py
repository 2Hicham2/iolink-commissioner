import json, pathlib
from iolink.vendors.auto import AutoDriver

FIX = pathlib.Path(__file__).parent / "fixtures"

def _tree(name):
    return json.loads((FIX / name).read_text())

def _fake_request(mapping):
    # mapping: adr -> response dict. Raises for unknown adr.
    def req(ip, adr, data=None, **kw):
        if adr == "gettree":
            return mapping["gettree"]
        raise KeyError(adr)
    return req

def test_probe_returns_port_count_for_master():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al1350.json")}))
    assert d.probe("1.2.3.4") == 2

def test_capabilities_derived_from_bound_ip():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al1350.json")}))
    assert d.capabilities()["can_write_mode"] is True

def test_probe_returns_none_when_no_detector_matches():
    empty = {"data": {"identifier": "x", "type": "device", "subs": []}}
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": empty}))
    assert d.probe("1.2.3.4") is None
