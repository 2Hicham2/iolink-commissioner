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
