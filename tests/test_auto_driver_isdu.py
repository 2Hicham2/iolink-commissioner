import pytest

from iolink.vendors.auto import AutoDriver
from iolink.vendors.base import DriverError
from iolink.vendors.detectors import detect_iolink_master

_MASTER_PATHS = [
    "iolinkmaster/numberofports/getdata",
    "iolinkmaster/port[1]/mode/setdata",
    "iolinkmaster/port[1]/iolinkdevice/productname/getdata",
    "iolinkmaster/port[1]/iolinkdevice/iolreadacyclic/getdata",
    "iolinkmaster/port[1]/iolinkdevice/iolwriteacyclic/setdata",
    "iolinkmaster/port[1]/iolinkdevice/pdin/getdata",
]


def _tree(paths):
    """Build a gettree response in the real shape: nested `identifier`/`subs`
    nodes that flatten_tree walks down to leaves."""
    root = {"identifier": "", "subs": []}
    for path in paths:
        node = root
        for part in path.split("/"):
            child = next((s for s in node["subs"] if s["identifier"] == part), None)
            if child is None:
                child = {"identifier": part, "subs": []}
                node["subs"].append(child)
            node = child
    return {"data": root}


def _requester(paths, value="0BB8"):
    calls = []

    def request(ip, adr, data=None, **kw):
        calls.append({"adr": adr, "data": data})
        if adr.endswith("gettree"):
            return _tree(paths)
        return {"data": {"value": value}}

    return request, calls


def test_detector_records_isdu_paths():
    prof = detect_iolink_master(_tree(_MASTER_PATHS))
    assert prof.isdu_read_path == "iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
    assert prof.isdu_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    assert prof.capabilities["can_read_isdu"] is True
    assert prof.capabilities["can_write_isdu"] is True
    assert prof.pdin_path == "iolinkmaster/port[{i}]/iolinkdevice/pdin"
    assert prof.capabilities["can_read_pdin"] is True


def test_detector_reports_no_isdu_when_the_tree_lacks_it():
    prof = detect_iolink_master(_tree(["iolinkmaster/port[1]/mode/setdata"]))
    assert prof.isdu_read_path is None
    assert prof.isdu_write_path is None
    assert prof.capabilities["can_read_isdu"] is False
    assert prof.capabilities["can_write_isdu"] is False
    assert prof.pdin_path is None
    assert prof.capabilities["can_read_pdin"] is False


def test_remote_io_never_claims_isdu():
    from iolink.vendors.detectors import detect_remote_io
    prof = detect_remote_io(_tree(["io/port[1]/pin4/digital_input/getdata"]))
    assert prof.capabilities["can_read_isdu"] is False
    assert prof.capabilities["can_write_isdu"] is False
    assert prof.capabilities["can_read_pdin"] is False
    assert prof.pdin_path is None


def test_auto_driver_reads_isdu_through_the_profile_path():
    request, calls = _requester(_MASTER_PATHS)
    drv = AutoDriver(request=request)
    assert drv.read_isdu("10.0.0.1", 1, 0x15) == b"\x0b\xb8"
    assert calls[-1]["adr"] == \
        "/iolinkmaster/port[1]/iolinkdevice/iolreadacyclic/getdata"
    assert calls[-1]["data"] == {"index": 0x15, "subindex": 0}


def test_auto_driver_writes_isdu_through_the_profile_path():
    request, calls = _requester(_MASTER_PATHS)
    drv = AutoDriver(request=request)
    drv.write_isdu("10.0.0.1", 2, 24, 0, b"\x0b\xb8")
    assert calls[-1]["adr"] == \
        "/iolinkmaster/port[2]/iolinkdevice/iolwriteacyclic/setdata"
    assert calls[-1]["data"] == {"index": 24, "subindex": 0, "value": "0BB8"}


def test_auto_driver_refuses_isdu_when_unsupported():
    request, _ = _requester(["iolinkmaster/port[1]/mode/setdata"])
    drv = AutoDriver(request=request)
    with pytest.raises(NotImplementedError):
        drv.read_isdu("10.0.0.1", 1, 0x15)


def test_auto_driver_reads_process_data_through_the_profile_path():
    request, calls = _requester(_MASTER_PATHS)
    drv = AutoDriver(request=request)
    assert drv.read_process_data("10.0.0.1", 1) == b"\x0b\xb8"
    assert calls[-1]["adr"] == \
        "/iolinkmaster/port[1]/iolinkdevice/pdin/getdata"


def test_auto_driver_process_data_returns_empty_bytes_for_an_empty_port():
    def request(ip, adr, data=None, **kw):
        if adr.endswith("gettree"):
            return _tree(_MASTER_PATHS)
        raise DriverError("iot_503")

    drv = AutoDriver(request=request)
    assert drv.read_process_data("10.0.0.1", 1) == b""


def test_auto_driver_process_data_raises_for_other_errors():
    def request(ip, adr, data=None, **kw):
        if adr.endswith("gettree"):
            return _tree(_MASTER_PATHS)
        raise DriverError("iot_400")

    drv = AutoDriver(request=request)
    with pytest.raises(DriverError):
        drv.read_process_data("10.0.0.1", 1)


def test_auto_driver_refuses_process_data_when_unsupported():
    request, _ = _requester(["iolinkmaster/port[1]/mode/setdata"])
    drv = AutoDriver(request=request)
    with pytest.raises(NotImplementedError):
        drv.read_process_data("10.0.0.1", 1)
