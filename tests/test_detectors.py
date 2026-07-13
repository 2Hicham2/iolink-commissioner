import json, pathlib
from iolink.vendors.detectors import flatten_tree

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
