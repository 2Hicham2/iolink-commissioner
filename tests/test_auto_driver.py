import json, pathlib
from iolink.vendors.auto import AutoDriver
from iolink.models import PortInfo
from iolink.vendors.base import DriverError

FIX = pathlib.Path(__file__).parent / "fixtures"

def _tree(name):
    return json.loads((FIX / name).read_text())

def _fake_request(mapping):
    # mapping: adr -> response dict. Raises for unknown adr.
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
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

def _fake_request_master():
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr.endswith("/mode/getdata"):
            return {"data": {"value": 3}}          # 3 = IO-Link
        if adr.endswith("/productname/getdata"):
            return {"data": {"value": "TA2105"}}
        raise KeyError(adr)
    return req

def test_read_ports_master_shape():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_master())
    ports = d.read_ports("1.2.3.4")
    assert [p.port for p in ports] == [1, 2]
    assert ports[0].connected_device == "TA2105"
    assert ports[0].mode == "IO-Link"

def _fake_request_remote():
    tree = _tree("tree_al4042.json")

    def path_exists_in_tree(adr):
        """Check if adr path exists in the tree structure."""
        # Remove "/getdata" suffix
        if adr.endswith("/getdata"):
            path = adr[:-len("/getdata")]
        else:
            path = adr

        parts = path.split("/")
        node = tree.get("data", {})
        for part in parts:
            subs = node.get("subs", [])
            found = False
            for sub in subs:
                if sub.get("identifier") == part:
                    node = sub
                    found = True
                    break
            if not found:
                return False
        return True

    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr == "getdatamulti":
            # The real device answers a batch: present datapoints come back with
            # code 200; addresses it doesn't have (an absent pin) are omitted.
            out = {}
            for a in (data or {}).get("datatosend", []):
                p = a.lstrip("/")
                if path_exists_in_tree(p):
                    leaf = p.rsplit("/", 1)[1]
                    out[a] = {"code": 200,
                              "data": True if leaf == "digital_input" else 0}
            return {"code": 200, "data": out}
        raise KeyError(adr)
    return req

def test_read_ports_remote_io_channels():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_remote())
    ports = d.read_ports("1.2.3.4")
    # port[1] has pin4 + pin2 (2 channels), port[2] has pin4 only (1) -> 3 channels
    assert len(ports) == 3
    assert {p.pin for p in ports} <= {"pin4", "pin2"}

def test_read_ports_remote_io_uses_one_getdatamulti_batch():
    """The whole remote-IO read must be ONE getdatamulti request, not ~80
    sequential getdata calls — otherwise a full read is ~14 s and saturates the
    module's HTTP server, timing out its config page."""
    calls = {"multi": 0}
    inner = _fake_request_remote()

    def req(ip, adr, data=None, **kw):
        if adr.lstrip("/") == "getdatamulti":
            calls["multi"] += 1
        return inner(ip, adr, data=data, **kw)

    d = AutoDriver(ip="1.2.3.4", request=req)
    ports = d.read_ports("1.2.3.4")
    assert calls["multi"] == 1                      # one batch, not per-leaf
    assert len(ports) == 3

def _fake_request_remote_realerr():
    tree = _tree("tree_al4042.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr == "getdatamulti":
            # A real device simply omits an absent pin from the batch (no error).
            out = {}
            for a in (data or {}).get("datatosend", []):
                if "port[2]/pin2" in a:
                    continue                        # absent pin -> omitted
                leaf = a.rsplit("/", 1)[1]
                out[a] = {"code": 200,
                          "data": True if leaf == "digital_input" else 0}
            return {"code": 200, "data": out}
        raise DriverError("iot_404")
    return req

def test_read_ports_remote_io_skips_absent_pin_omitted_from_batch():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_remote_realerr())
    ports = d.read_ports("1.2.3.4")
    # port[1] pin4+pin2, port[2] pin4 only (pin2 omitted from batch) = 3 channels
    assert len(ports) == 3

def test_get_propagates_unreachable_drivererror():
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return _tree("tree_al4042.json")
        raise DriverError("unreachable_connecttimeout")
    d = AutoDriver(ip="1.2.3.4", request=req)
    import pytest
    with pytest.raises(DriverError):
        d.read_ports("1.2.3.4")

def test_write_port_mode_uses_discovered_path():
    calls = []
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        calls.append((adr, data))
        return {"data": {}}
    d = AutoDriver(ip="1.2.3.4", request=req)
    d.write_port_mode("1.2.3.4", 2, "IO-Link")
    assert ("iolinkmaster/port[2]/mode/setdata", {"value": 3}) in calls

def test_write_channel_invert_remote_io():
    calls = []
    tree = _tree("tree_al4042.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        calls.append((adr, data))
        return {"data": {}}
    d = AutoDriver(ip="1.2.3.4", request=req)
    d.write_channel("1.2.3.4", 1, {"invert": True})   # channel 1 = port[1]/pin4
    assert ("io/port[1]/pin4/invert/setdata", {"newvalue": 1}) in calls

def test_write_channel_maps_leaf_names_and_coerces():
    calls = []
    tree = _tree("tree_al4042.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        calls.append((adr, data))
        return {"data": {}}
    d = AutoDriver(ip="1.2.3.4", request=req)
    d.write_channel("1.2.3.4", 1, {"debounce_ms": 5, "hold_level": "high"})
    assert ("io/port[1]/pin4/debounce_time/setdata", {"newvalue": 5}) in calls
    assert ("io/port[1]/pin4/hold_level/setdata", {"newvalue": 1}) in calls

def _fake_request_al1590(record):
    tree = _tree("tree_al1590.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr.endswith("/applicationspecifictag/setdata"):
            record.append((adr, data))
            return {"code": 200}
        raise KeyError(adr)
    return req

def test_write_port_name_appspecifictag_posts_plain_value():
    rec = []
    d = AutoDriver(ip="1.2.3.4", request=_fake_request_al1590(rec))
    ok = d.write_port_name("1.2.3.4", 8, "Conveyor")
    assert ok is True
    adr, data = rec[0]
    assert adr == "iolinkmaster/port[8]/iolinkdevice/applicationspecifictag/setdata"
    assert data == {"value": "Conveyor"}

def test_write_port_name_soft_fails_on_503():
    tree = _tree("tree_al1590.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        raise DriverError("iot_503")
    d = AutoDriver(ip="1.2.3.4", request=req)
    assert d.write_port_name("1.2.3.4", 8, "Conveyor") is False   # no raise

def test_write_port_name_iolwriteacyclic_still_hex():
    rec = []
    tree = _tree("tree_al1350.json")
    def req(ip, adr, data=None, **kw):
        adr = adr.lstrip("/")
        if adr == "gettree":
            return tree
        if adr.endswith("/iolwriteacyclic/setdata"):
            rec.append((adr, data)); return {"code": 200}
        raise KeyError(adr)
    d = AutoDriver(ip="1.2.3.4", request=req)
    ok = d.write_port_name("1.2.3.4", 1, "AB")
    assert ok is True
    adr, data = rec[0]
    assert data["index"] == 24 and data["value"] == "4142"   # "AB" hex

def test_write_port_name_returns_false_for_remote_io():
    d = AutoDriver(ip="1.2.3.4", request=_fake_request({"gettree": _tree("tree_al4042.json")}))
    assert d.write_port_name("1.2.3.4", 1, "x") is False
