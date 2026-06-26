from iolink.vendors.generic import GenericDriver
from iolink.vendors.ifm import IfmDriver


def get_driver(name):
    if name == "ifm":
        return IfmDriver()
    return GenericDriver()
