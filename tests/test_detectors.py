import json, pathlib
from iolink.vendors.detectors import flatten_tree, _count_indexed
from iolink.vendors.profile import DeviceProfile

FIX = pathlib.Path(__file__).parent / "fixtures"

def _load(name):
    return json.loads((FIX / name).read_text())

def test_flatten_tree_strips_root_and_returns_leaf_services():
    paths = flatten_tree(_load("tree_al1350.json"))
    assert "iolinkmaster/numberofports/getdata" in paths
    assert "iolinkmaster/port[1]/mode/setdata" in paths
    assert "iolinkmaster/port[1]/iolinkdevice/productname/getdata" in paths
    # structure nodes are NOT leaves
    assert "iolinkmaster" not in paths
    assert "iolinkmaster/port[1]/mode" not in paths

def test_count_indexed_counts_distinct_ports():
    paths = flatten_tree(_load("tree_al1350.json"))
    assert _count_indexed(paths, "iolinkmaster/port[") == 2

def test_device_profile_is_frozen():
    p = DeviceProfile(kind="remote_io", port_count=2, capabilities={})
    assert p.kind == "remote_io" and p.port_count == 2
    import dataclasses
    try:
        p.port_count = 3
        assert False, "should be frozen"
    except dataclasses.FrozenInstanceError:
        pass

def test_detect_iolink_master_from_al1350_tree():
    from iolink.vendors.detectors import detect_iolink_master
    p = detect_iolink_master(_load("tree_al1350.json"))
    assert p is not None
    assert p.kind == "iolink_master"
    assert p.port_count == 2
    assert p.capabilities["can_write_mode"] is True
    assert p.capabilities["can_write_name"] is True
    assert p.capabilities["can_write_unit"] is False
    assert p.mode_path == "iolinkmaster/port[{i}]/mode"
    assert p.productname_path == "iolinkmaster/port[{i}]/iolinkdevice/productname"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"

def test_detect_iolink_master_returns_none_for_remote_io():
    from iolink.vendors.detectors import detect_iolink_master
    assert detect_iolink_master(_load("tree_al4042.json")) is None

def test_detect_remote_io_from_al4042_tree():
    from iolink.vendors.detectors import detect_remote_io
    p = detect_remote_io(_load("tree_al4042.json"))
    assert p is not None
    assert p.kind == "remote_io"
    assert p.port_count == 2
    assert p.capabilities["kind"] == "remote_io"
    assert p.capabilities["can_write_invert"] is True

def test_detect_remote_io_returns_none_for_master():
    from iolink.vendors.detectors import detect_remote_io
    assert detect_remote_io(_load("tree_al1350.json")) is None

def test_detect_master_appspecifictag_name_write_al1590():
    from iolink.vendors.detectors import detect_iolink_master
    p = detect_iolink_master(_load("tree_al1590.json"))
    assert p is not None
    assert p.kind == "iolink_master"
    assert p.port_count == 8
    assert p.capabilities["can_write_name"] is True
    assert p.name_write_kind == "appspecifictag"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag"

def test_detect_master_iolwriteacyclic_name_write_al1350():
    from iolink.vendors.detectors import detect_iolink_master
    p = detect_iolink_master(_load("tree_al1350.json"))
    assert p.name_write_kind == "iolwriteacyclic"
    assert p.name_write_path == "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
