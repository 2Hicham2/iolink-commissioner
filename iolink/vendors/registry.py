from iolink.vendors.auto import AutoDriver
from iolink.vendors.generic import GenericDriver
from iolink.vendors.ifm import IfmDriver
from iolink.vendors.ifm_io import IfmIoDriver
from iolink.vendors.opcua import OpcUaDriver


def get_driver(name, ip=None):
    if name == "ifm":
        return IfmDriver()
    if name == "ifm_io":
        return IfmIoDriver()
    if name == "auto":
        return AutoDriver(ip=ip)
    if name == "opcua":
        return OpcUaDriver(ip=ip)
    return GenericDriver()
