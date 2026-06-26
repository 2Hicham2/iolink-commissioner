from iolink.vendors.registry import get_driver
from iolink.vendors.ifm import IfmDriver
from iolink.vendors.generic import GenericDriver


def test_ifm_lookup():
    assert isinstance(get_driver("ifm"), IfmDriver)


def test_unknown_falls_back_to_generic():
    assert isinstance(get_driver("nope"), GenericDriver)
    assert isinstance(get_driver(""), GenericDriver)
    assert isinstance(get_driver(None), GenericDriver)
