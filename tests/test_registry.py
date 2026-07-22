from iolink.vendors.registry import get_driver
from iolink.vendors.opcua import OpcUaDriver


def test_registry_returns_opcua_driver():
    d = get_driver("opcua", ip="1.2.3.4")
    assert isinstance(d, OpcUaDriver)
