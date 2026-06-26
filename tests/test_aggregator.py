from iolink.models import RawDevice
from iolink.discovery.aggregator import aggregate


def test_dedupes_by_mac_keeping_richest():
    a = RawDevice(mac="AA:BB:CC:00:00:01", ip="192.168.1.5", source="dcp")
    b = RawDevice(mac="AA:BB:CC:00:00:01", ip="", source="mdns", name="sensor")
    out = aggregate([[a], [b]])
    assert len(out) == 1
    assert out[0].ip == "192.168.1.5"
    assert out[0].name == "sensor"


def test_mac_is_case_insensitive():
    a = RawDevice(mac="AA:BB:CC:00:00:01")
    b = RawDevice(mac="aa:bb:cc:00:00:01")
    assert len(aggregate([[a], [b]])) == 1


def test_distinct_macs_preserved():
    a = RawDevice(mac="AA:BB:CC:00:00:01")
    b = RawDevice(mac="AA:BB:CC:00:00:02")
    assert len(aggregate([[a], [b]])) == 2
