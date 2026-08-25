"""IO-Link standard parameter indices and their encodings.

Pure: no network, no driver, no state. Indices 0x10-0x18 are fixed by the
IO-Link Interface Specification for every vendor, which is what makes the
identity block brand-agnostic.

NOTE: VendorID and DeviceID are deliberately absent. They live in Direct
Parameter Page 1 (bytes 0x07-0x0B), not in the ISDU address space, and are
not readable through the acyclic channel on every master. They are obtained
from the master's own tree leaves instead — see iolink/identity.py.
"""

# Write-only. Can factory-reset a running sensor; refused by the API.
SYSTEM_COMMAND = 2

# index -> the SensorIdentity field it populates
STANDARD_INDICES = {
    0x10: "vendor_name",
    0x12: "product_name",
    0x15: "serial",
    0x16: "hw_rev",
    0x17: "fw_rev",
}

# Index 24 is the application-specific tag. It is NOT part of the identity
# block: the app already surfaces it as the port name (see ifm.py
# write_port_name), and a second field holding the same value could disagree.
APPLICATION_SPECIFIC_TAG = 24


def decode_string(raw: bytes) -> str:
    """Decode an IO-Link StringT. Devices pad with NULs or spaces, and a
    garbage read must degrade to "" rather than break a whole port scan."""
    try:
        return raw.decode("utf-8").rstrip("\x00").strip()
    except UnicodeDecodeError:
        return ""


def encode_string(text: str) -> bytes:
    return text.encode("utf-8")


def decode_uint(raw: bytes) -> int | None:
    """Decode an unsigned big-endian integer of any byte width."""
    if not raw:
        return None
    return int.from_bytes(raw, "big")


def bytes_to_hex(b: bytes) -> str:
    return b.hex().upper()


def hex_to_bytes(s: str) -> bytes:
    """Raises ValueError on non-hex input, so a bad expert-mode payload is
    rejected before it reaches a device."""
    return bytes.fromhex(s)
