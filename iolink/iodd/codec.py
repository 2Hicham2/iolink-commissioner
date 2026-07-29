"""Bytes <-> typed values for one IODD parameter.

Pure: no network, no driver, no state. This is the highest-risk unit in S3,
which is exactly why it has no dependencies and can be exhaustively tested.

Two things here are easy to get silently wrong, so both are asserted directly:
the direction `bit_offset` counts in, and the direction the gradient scales in.
A reversed gradient does not crash — it quietly mis-sets a pressure switch.
"""
import struct

from iolink.iodd.types import Param


class ValidationError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _raw_int(param: Param, whole: bytes) -> int:
    """Extract this parameter's bits from the whole index payload.

    `bit_offset` counts from the LEAST significant bit of the payload read as
    one big-endian integer.
    """
    dt = param.datatype
    total = int.from_bytes(whole, "big")
    return (total >> dt.bit_offset) & ((1 << dt.bit_length) - 1)


def _scale(param: Param, raw):
    """raw -> physical."""
    dt = param.datatype
    if dt.gradient is None and dt.offset is None:
        return raw
    return raw * (dt.gradient if dt.gradient is not None else 1.0) \
        + (dt.offset if dt.offset is not None else 0.0)


def _unscale(param: Param, value) -> int:
    """physical -> raw."""
    dt = param.datatype
    if dt.gradient is None and dt.offset is None:
        return int(round(value))
    return int(round((value - (dt.offset or 0.0))
                     / (dt.gradient if dt.gradient is not None else 1.0)))


def _to_raw(param: Param, value) -> int:
    """The integer this value is stored as, sign-encoded where needed."""
    dt = param.datatype
    if dt.kind == "BooleanT":
        return 1 if value else 0
    raw = _unscale(param, value)
    if dt.kind == "IntegerT" and raw < 0:
        raw += 1 << dt.bit_length          # two's complement
    return raw


def decode(param: Param, whole: bytes):
    dt = param.datatype
    if dt.kind == "StringT":
        return whole.decode("utf-8", "replace").rstrip("\x00").strip()
    if dt.kind == "OctetStringT":
        return whole.hex().upper()
    if dt.kind == "Float32T":
        return _scale(param, struct.unpack(">f", whole[:4].ljust(4, b"\x00"))[0])

    raw = _raw_int(param, whole)
    if dt.kind == "BooleanT":
        return bool(raw)
    if dt.kind == "IntegerT" and raw >= (1 << (dt.bit_length - 1)):
        raw -= 1 << dt.bit_length          # two's complement
    return _scale(param, raw)


def validate(param: Param, value) -> None:
    """Raise before anything reaches a device. Order matters: access first,
    because a read-only parameter's range is irrelevant."""
    if not param.writable:
        raise ValidationError("read_only")
    if param.values and value not in param.values:
        raise ValidationError("not_in_enum")
    if param.minimum is not None and value < param.minimum:
        raise ValidationError("below_minimum")
    if param.maximum is not None and value > param.maximum:
        raise ValidationError("above_maximum")


def encode(param: Param, value) -> bytes:
    """Encode a parameter that owns its whole index.

    For a parameter sharing an index with others, use `patch` — this would
    zero its neighbours.
    """
    validate(param, value)
    dt = param.datatype
    if dt.kind == "StringT":
        return str(value).encode("utf-8")
    if dt.kind == "OctetStringT":
        return bytes.fromhex(str(value))
    if dt.kind == "Float32T":
        return struct.pack(">f", float(value))

    nbytes = max(1, (dt.bit_offset + dt.bit_length + 7) // 8)
    return (_to_raw(param, value) << dt.bit_offset).to_bytes(nbytes, "big")


def patch(param: Param, whole: bytes, value) -> bytes:
    """Replace only this parameter's bits inside the whole index payload.

    This is the RecordT write path: several parameters share one index, and a
    plain write would destroy the neighbours.
    """
    validate(param, value)
    dt = param.datatype
    # A device can answer with fewer bytes than the IODD describes — an empty
    # payload from an unpopulated index, or a short read. Left-padding with
    # zeros preserves the big-endian value and gives the field somewhere to
    # land; without it this raises OverflowError instead of writing.
    needed = max(1, (dt.bit_offset + dt.bit_length + 7) // 8)
    buf = whole.rjust(needed, b"\x00") if len(whole) < needed else whole
    mask = ((1 << dt.bit_length) - 1) << dt.bit_offset
    total = int.from_bytes(buf, "big")
    total = (total & ~mask) | ((_to_raw(param, value) << dt.bit_offset) & mask)
    return total.to_bytes(len(buf), "big")
