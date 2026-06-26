from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Classification(str, Enum):
    CONFIRMED_MASTER = "confirmed_master"
    LIKELY_MASTER = "likely_master"
    OTHER_DEVICE = "other_device"
    UNKNOWN = "unknown"


@dataclass
class RawDevice:
    mac: str
    ip: str = ""
    netmask: str = ""
    gateway: str = ""
    name: str = ""
    type_string: str = ""
    vendor_id: Optional[int] = None
    device_id: Optional[int] = None
    source: str = "dcp"

    @property
    def oui(self) -> str:
        return ":".join(self.mac.lower().split(":")[:3])


@dataclass
class CatalogEntry:
    brand: str
    model: str
    is_master: bool
    port_count: int
    driver: str
    vendor_id: Optional[int] = None
    device_id: Optional[int] = None
    oui: Optional[str] = None
    type_pattern: Optional[str] = None
    mgmt_endpoint: Optional[str] = None
    source: str = "bundled"


@dataclass
class ClassifiedDevice:
    raw: RawDevice
    classification: Classification
    confidence: str
    brand: Optional[str] = None
    model: Optional[str] = None
    port_count: Optional[int] = None
    driver: Optional[str] = None


@dataclass
class Master:
    mac: str
    classification: str
    brand: Optional[str] = None
    model: Optional[str] = None
    driver: Optional[str] = None
    ip: str = ""
    netmask: str = ""
    gateway: str = ""
    name: str = ""
    port_count: int = 0
    line: str = ""
    machine: str = ""
    online: bool = True
    last_seen: str = ""


@dataclass
class PortInfo:
    port: int
    connected_device: str = ""
    mode: str = ""
    name: str = ""
    unit: str = ""


@dataclass
class Port:
    master_mac: str
    port: int
    connected_device: str = ""
    mode: str = ""
    name: str = ""
    unit: str = ""
    name_written: bool = False
    unit_written: bool = False
