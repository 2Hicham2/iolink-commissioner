from iolink.vendors.registry import get_driver
from iolink.vendors.ifm import IfmDriver
from iolink.vendors.generic import GenericDriver


def test_ifm_lookup():
    assert isinstance(get_driver("ifm"), IfmDriver)


def test_unknown_falls_back_to_generic():
    assert isinstance(get_driver("nope"), GenericDriver)
    assert isinstance(get_driver(""), GenericDriver)
    assert isinstance(get_driver(None), GenericDriver)


def test_registry_returns_ifm_io_driver():
    from iolink.vendors.registry import get_driver
    from iolink.vendors.ifm_io import IfmIoDriver
    assert isinstance(get_driver("ifm_io"), IfmIoDriver)


def test_get_driver_auto_returns_bound_autodriver():
    from iolink.vendors.registry import get_driver
    from iolink.vendors.auto import AutoDriver
    d = get_driver("auto", ip="192.168.1.9")
    assert isinstance(d, AutoDriver)
    assert d._ip == "192.168.1.9"


def test_get_driver_ip_is_optional_for_existing():
    from iolink.vendors.registry import get_driver
    assert get_driver("ifm") is not None      # still works without ip
