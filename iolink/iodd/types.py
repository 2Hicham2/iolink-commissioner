"""The vocabulary S3 is written in.

These types are OURS. A provider backed by a master's own IODD manager
translates into them; no vendor concept (ifm's variable_id, IoT-Core paths,
ifm JSON shapes) may appear outside iolink/iodd/native.py.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Datatype:
    kind: str                    # UIntegerT | IntegerT | BooleanT | Float32T
                                 # | StringT | OctetStringT | RecordT | ArrayT
    bit_length: int
    bit_offset: int = 0          # from the LSB of the whole index payload
    gradient: float | None = None
    offset: float | None = None
    display_format: str = ""     # e.g. "Dec.2"


@dataclass(frozen=True)
class Param:
    index: int
    subindex: int
    name: str
    description: str
    access: str                  # "ro" | "wo" | "rw"
    datatype: Datatype
    unit: str = ""
    minimum: float | None = None
    maximum: float | None = None
    values: dict = field(default_factory=dict)   # raw -> label, for enums
    # Where the bytes come from. "isdu" is an acyclic read of `index`; "pdin" is
    # the port's cyclic process data, which has no ISDU index at all.
    source: str = "isdu"

    @property
    def writable(self) -> bool:
        # Process data is a measurement. An IODD may still declare it rw — the
        # PN7070 does — but offering to write it would be a lie.
        if self.source == "pdin":
            return False
        return self.access in ("rw", "wo")

    @property
    def key(self) -> str:
        """The write key and the UI's stable identifier.

        Process data cannot use `index:subindex`: it has no index, and the 0 it
        would default to is a legal ISDU index that a real parameter may occupy.
        """
        if self.source == "pdin":
            return f"pd:{self.subindex}"
        return f"{self.index}:{self.subindex}"


@dataclass(frozen=True)
class Menu:
    name: str
    params: list = field(default_factory=list)    # list[Param]
    submenus: list = field(default_factory=list)  # list[Menu]
    # (index, expected_raw_value) when the IODD gates this menu on another
    # parameter. A device typically ships one menu variant per unit — bar, psi,
    # MPa — and only the one matching the sensor's current unit setting applies.
    condition: tuple | None = None


@dataclass(frozen=True)
class IoddEvent:
    """One entry of the IODD EventCollection — what a device event *means*.

    An IO-Link sensor reports faults as events (code + qualifier) over the
    protocol; the IODD is what turns a bare code into human text and a class.
    """
    code: int
    type: str = ""               # "Error" | "Warning" | "Notification"
    name: str = ""
    description: str = ""


@dataclass(frozen=True)
class DeviceDescription:
    vendor_id: int
    device_id: int
    vendor_name: str = ""
    product_name: str = ""
    iodd_version: str = ""
    menus: dict = field(default_factory=dict)     # role -> list[Menu]
    events: dict = field(default_factory=dict)    # code(int) -> IoddEvent
    warnings: list = field(default_factory=list)
