import pytest

from iolink.iodd import codec
from iolink.iodd.types import Datatype, Param


def _p(**kw):
    dt = Datatype(kind=kw.pop("kind", "UIntegerT"),
                  bit_length=kw.pop("bit_length", 16),
                  bit_offset=kw.pop("bit_offset", 0),
                  gradient=kw.pop("gradient", None),
                  offset=kw.pop("offset", None))
    return Param(index=kw.pop("index", 61), subindex=kw.pop("subindex", 0),
                 name=kw.pop("name", "SP1"), description="",
                 access=kw.pop("access", "rw"), datatype=dt,
                 unit=kw.pop("unit", "bar"), **kw)


def test_uinteger_is_big_endian():
    assert codec.decode(_p(), b"\x0b\xb8") == 3000


def test_integer_is_signed():
    assert codec.decode(_p(kind="IntegerT"), b"\xff\xff") == -1


def test_integer_round_trips_a_negative_value():
    p = _p(kind="IntegerT")
    assert codec.decode(p, codec.encode(p, -1234)) == -1234


def test_boolean():
    assert codec.decode(_p(kind="BooleanT", bit_length=1), b"\x01") is True
    assert codec.decode(_p(kind="BooleanT", bit_length=1), b"\x00") is False


def test_boolean_encodes_without_going_through_the_scaler():
    """Regression: a conditional-expression precedence bug made every truthy
    value encode as 1, silently turning 3000 into 1 on integer parameters."""
    assert codec.encode(_p(kind="BooleanT", bit_length=1), True) == b"\x01"
    assert codec.encode(_p(), 3000) == b"\x0b\xb8"


def test_string_strips_padding():
    assert codec.decode(_p(kind="StringT", bit_length=64), b"Cuve 3\x00\x00") == "Cuve 3"


def test_gradient_and_offset_scale_the_raw_value():
    # 3000 raw, gradient 0.01 -> 30.00 bar
    assert codec.decode(_p(gradient=0.01), b"\x0b\xb8") == pytest.approx(30.0)


def test_encode_reverses_the_scaling():
    assert codec.encode(_p(gradient=0.01), 30.0) == b"\x0b\xb8"


def test_scaling_round_trips():
    p = _p(gradient=0.01, offset=-5.0)
    assert codec.decode(p, codec.encode(p, 12.34)) == pytest.approx(12.34)


def test_bit_offset_selects_the_right_field():
    """A RecordT packs several values into one index. bit_offset counts from
    the LEAST significant bit of the whole payload."""
    whole = b"\x12\x34"                      # 0x1234
    lo = _p(bit_length=8, bit_offset=0)
    hi = _p(bit_length=8, bit_offset=8)
    assert codec.decode(lo, whole) == 0x34
    assert codec.decode(hi, whole) == 0x12


def test_patch_replaces_only_the_target_bits():
    whole = b"\x12\x34"
    hi = _p(bit_length=8, bit_offset=8)
    assert codec.patch(hi, whole, 0xAB) == b"\xab\x34"


def test_patch_leaves_neighbours_untouched_for_unaligned_fields():
    whole = b"\xff\xff"
    mid = _p(bit_length=4, bit_offset=4)
    assert codec.patch(mid, whole, 0) == b"\xff\x0f"


def test_patch_preserves_the_payload_length():
    """The patched result is written back whole; a shorter buffer would
    truncate the record."""
    whole = b"\x00\x00\x00\x00"
    p = _p(bit_length=8, bit_offset=0)
    assert len(codec.patch(p, whole, 1)) == 4


def test_patch_pads_a_payload_shorter_than_the_field():
    """A device can answer with fewer bytes than the IODD describes — an empty
    payload from an unpopulated index, or a short read. That must write, not
    raise OverflowError."""
    p = _p(bit_length=16, bit_offset=0, gradient=None)
    assert codec.patch(p, b"", 3000) == b"\x0b\xb8"
    assert codec.patch(p, b"\x01", 3000) == b"\x0b\xb8"


def test_patch_does_not_shrink_a_longer_payload():
    p = _p(bit_length=8, bit_offset=0, gradient=None)
    assert len(codec.patch(p, b"\x00\x00\x00\x00", 1)) == 4


def test_encode_rejects_a_value_outside_the_range():
    p = _p(minimum=0.0, maximum=10.0, gradient=0.01)
    with pytest.raises(codec.ValidationError):
        codec.encode(p, 99.0)


def test_encode_rejects_a_value_outside_the_enum():
    p = _p(values={0: "NPN", 1: "PNP"})
    with pytest.raises(codec.ValidationError):
        codec.encode(p, 7)


def test_encode_refuses_a_read_only_parameter():
    p = _p(access="ro")
    with pytest.raises(codec.ValidationError) as exc:
        codec.encode(p, 1)
    assert exc.value.reason == "read_only"


def test_patch_is_validated_too():
    """patch must not be a way around validation."""
    p = _p(access="ro", bit_length=8, bit_offset=0)
    with pytest.raises(codec.ValidationError):
        codec.patch(p, b"\x00\x00", 1)


def test_param_key_is_index_colon_subindex():
    assert _p(index=61, subindex=2).key == "61:2"
