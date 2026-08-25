import pytest

from iolink import isdu


def test_standard_indices_cover_the_identity_block():
    assert isdu.STANDARD_INDICES[0x10] == "vendor_name"
    assert isdu.STANDARD_INDICES[0x12] == "product_name"
    assert isdu.STANDARD_INDICES[0x15] == "serial"
    assert isdu.STANDARD_INDICES[0x16] == "hw_rev"
    assert isdu.STANDARD_INDICES[0x17] == "fw_rev"
    assert isdu.SYSTEM_COMMAND == 2


def test_decode_string_strips_trailing_nuls_and_spaces():
    assert isdu.decode_string(b"PN7070\x00\x00") == "PN7070"
    assert isdu.decode_string(b"ifm     ") == "ifm"
    assert isdu.decode_string(b"") == ""


def test_decode_string_survives_undecodable_bytes():
    # A garbage read must not crash a whole port scan.
    assert isdu.decode_string(b"\xff\xfe") == ""


def test_encode_decode_string_round_trip():
    assert isdu.decode_string(isdu.encode_string("Cuve 3")) == "Cuve 3"


def test_decode_uint_is_big_endian_any_width():
    assert isdu.decode_uint(b"\x01\x36") == 310
    assert isdu.decode_uint(b"\x00\x00\x2a") == 42
    assert isdu.decode_uint(b"") is None


def test_hex_round_trip_is_uppercase():
    assert isdu.bytes_to_hex(b"\x0b\xb8") == "0BB8"
    assert isdu.hex_to_bytes("0bb8") == b"\x0b\xb8"
    assert isdu.hex_to_bytes("") == b""


def test_hex_to_bytes_rejects_garbage():
    with pytest.raises(ValueError):
        isdu.hex_to_bytes("ZZ")
