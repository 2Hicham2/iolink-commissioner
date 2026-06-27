from typing import List, Optional, Protocol

from iolink.models import PortInfo


class VendorDriver(Protocol):
    def capabilities(self) -> dict:
        ...

    def probe(self, ip: str) -> Optional[int]:
        ...

    def read_ports(self, ip: str) -> List[PortInfo]:
        ...

    def write_port_name(self, ip: str, port: int, name: str) -> None:
        ...

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        ...

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        ...
