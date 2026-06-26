from typing import List, Protocol

from iolink.models import RawDevice


class DiscoveryDriver(Protocol):
    def identify_all(self) -> List[RawDevice]:
        ...

    def set_ip(self, mac: str, ip: str, netmask: str, gateway: str,
               permanent: bool = True) -> None:
        ...

    def blink(self, mac: str) -> None:
        ...
