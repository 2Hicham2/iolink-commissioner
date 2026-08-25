"""The boundary between "where a device description came from" and everything
that uses one.

ParamService, the API and the UI are written once against this protocol, so a
provider backed by a master's own IODD manager can be added later without
touching any of them. The types crossing this boundary are always ours
(DeviceDescription, Param) — that is what stops a vendor's vocabulary from
becoming the architecture.
"""
from typing import Protocol, runtime_checkable

from iolink.iodd import codec
from iolink.iodd.types import DeviceDescription, Param


# runtime_checkable so a provider can be checked for substitutability in tests.
# It verifies the members exist, not their signatures — enough to catch a
# provider that forgot `patch`, which is the mistake worth catching early.
@runtime_checkable
class IoddProvider(Protocol):
    name: str

    def describe(self, vendor_id: int, device_id: int) -> DeviceDescription | None:
        """Menus, parameters and datatypes for a device.

        Returns None when this provider has no IODD for it — a miss, not an
        error, so the caller can try another provider.
        """

    def decode(self, param: Param, raw: bytes): ...

    def encode(self, param: Param, value) -> bytes: ...

    def patch(self, param: Param, whole: bytes, value) -> bytes: ...


class LocalProvider:
    """Our own stack: an uploaded IODD, our parser, our codec.

    Always available and works on any master, which is why it is the default
    and why it was built before the vendor-native one.
    """

    name = "local"

    def __init__(self, store):
        self._store = store

    def describe(self, vendor_id: int, device_id: int):
        return self._store.get(vendor_id, device_id)

    def decode(self, param: Param, raw: bytes):
        return codec.decode(param, raw)

    def encode(self, param: Param, value) -> bytes:
        return codec.encode(param, value)

    def patch(self, param: Param, whole: bytes, value) -> bytes:
        return codec.patch(param, whole, value)
