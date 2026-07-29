from dataclasses import dataclass, field


@dataclass(frozen=True)
class DeviceProfile:
    """What a detector emits: how to address ONE device, derived from its tree."""
    kind: str                                  # "iolink_master" | "remote_io"
    port_count: int
    capabilities: dict = field(default_factory=dict)
    mode_path: str | None = None               # "iolinkmaster/port[{i}]/mode"
    productname_path: str | None = None        # "iolinkmaster/port[{i}]/iolinkdevice/productname"
    name_write_path: str | None = None         # "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    name_write_kind: str | None = None         # "appspecifictag" | "iolwriteacyclic" | None
    isdu_read_path: str | None = None          # "iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
    isdu_write_path: str | None = None         # "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    pdin_path: str | None = None               # "iolinkmaster/port[{i}]/iolinkdevice/pdin"
