"""Collector tests.

The analog path runs through a REAL ParamService so the collector's reuse of the
IODD decode is exercised, not stubbed: a raw 300 with gradient 0.01 must reach
InfluxDB as 3.0 bar. The driver, provider and influx client are fakes; no
network, no hardware, no real InfluxDB.
"""
import pytest

from iolink.gateway.collector import Collector, designation
from iolink.gateway.registry import SigmaRegistry, SigmaSignal
from iolink.iodd import codec
from iolink.iodd.params import ParamService
from iolink.iodd.types import Datatype, DeviceDescription, Menu, Param
from iolink.inventory import Inventory
from iolink.models import Master, Port, PortInfo
from iolink.vendors.base import DriverError


def _pd_desc():
    """A pressure reading (gradient 0.01, unit code 1137 = bar) plus one switch
    bit, so the collector must pick the numeric measurement over the boolean."""
    pressure = Param(index=-1, subindex=1, name="Pression", description="",
                     access="ro", source="pdin", unit="1137",
                     datatype=Datatype(kind="IntegerT", bit_length=16,
                                       bit_offset=0, gradient=0.01, offset=0.0,
                                       display_format="Dec.2"))
    switch = Param(index=-1, subindex=2, name="OUT1", description="", access="ro",
                   source="pdin", values={"false": "off", "true": "on"},
                   datatype=Datatype(kind="BooleanT", bit_length=1, bit_offset=16))
    return DeviceDescription(vendor_id=310, device_id=399, product_name="PN7070",
                             menus={"maintenance": [Menu(name="Mesure",
                                    params=[pressure, switch])]})


class FakeProvider:
    name = "local"

    def __init__(self, desc):
        self._desc = desc

    def describe(self, vendor_id, device_id):
        return self._desc

    def decode(self, param, raw):
        return codec.decode(param, raw)


class FakeDriver:
    def __init__(self):
        self.pdin = {}            # port -> raw bytes
        self.errors = {}          # port -> status to raise
        self.caps = {"can_read_isdu": True, "can_read_pdin": True}

    def capabilities(self):
        return self.caps

    def read_isdu(self, ip, port, index, subindex=0):
        return b""

    def read_process_data(self, ip, port):
        if port in self.errors:
            raise DriverError(self.errors[port])
        return self.pdin.get(port, b"")


class FakeInflux:
    def __init__(self):
        self.points = []

    def write(self, points):
        self.points.extend(points)

    def written_for(self, label):
        return next((p for p in self.points if p.tags["port"] == label), None)


class Env:
    def __init__(self, tmp_path):
        self.influx = FakeInflux()
        self.driver = FakeDriver()
        self.clock_value = 1_700.0
        inv = Inventory(str(tmp_path / "inv.db"))
        inv.upsert(Master(mac="aa", classification="confirmed_master",
                          driver="ifm", ip="10.0.0.1", port_count=8,
                          kind="iolink_master"))
        inv.upsert_port(Port(master_mac="aa", port=2, mode="IO-Link",
                             vendor_id=310, device_id=399))
        self.inv = inv
        self.registry = SigmaRegistry(str(tmp_path / "sig.db"))
        params = ParamService(inv, lambda n, ip=None: self.driver,
                              [FakeProvider(_pd_desc())])
        self.collector = Collector(inv, self.registry,
                                   lambda n, ip=None: self.driver, self.influx,
                                   params, clock=lambda: self.clock_value)

    # helpers the tests drive
    def set_raw(self, port, raw_int):
        self.driver.pdin[port] = int(raw_int).to_bytes(2, "big")

    def raise_503(self, port):
        self.driver.pdin[port] = b""          # empty pdin -> no_device

    def raise_error(self, port):
        self.driver.errors[port] = "iot_timeout"


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def _sig(port, signal_id):
    return SigmaSignal(master_mac="aa", port=port, signal_id=signal_id,
                       published_name="temp", published_unit="bar",
                       machine_id=7, published_at="2026-07-31T00:00:00Z")


# --- analog ------------------------------------------------------------------

def test_an_analog_port_is_written_with_its_decoded_value_and_unit(env):
    env.set_raw(2, 300)                        # gradient 0.01 -> 3.0 bar
    n = env.collector.collect_once("aa")
    pt = env.influx.written_for("X02")
    assert pt.value == 3.0                      # decoded, not the raw 300
    assert pt.tags["unit"] == "bar"
    assert pt.tags["kind"] == "analog"
    assert n == 1


def test_the_switch_bit_is_not_mistaken_for_the_measurement(env):
    env.set_raw(2, 300)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").value == 3.0


def test_a_published_port_carries_its_signal_id(env):
    env.registry.upsert(_sig("X02", 42))
    env.set_raw(2, 300)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").tags["signal_id"] == "42"


def test_an_unpublished_port_has_an_empty_signal_id(env):
    env.set_raw(2, 300)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").tags["signal_id"] == ""


def test_an_empty_port_is_skipped_not_written_as_zero(env):
    env.raise_503(2)
    assert env.collector.collect_once("aa") == 0
    assert env.influx.written_for("X02") is None


def test_the_app_sets_the_timestamp(env):
    env.clock_value = 1_700.0
    env.set_raw(2, 300)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02").time_ns == 1_700_000_000_000


def test_one_bad_port_does_not_stop_the_sweep(env):
    env.inv.upsert_port(Port(master_mac="aa", port=5, mode="IO-Link",
                             vendor_id=310, device_id=399))
    env.raise_error(2)
    env.set_raw(5, 100)                         # 1.0 bar
    env.collector.collect_once("aa")
    assert env.influx.written_for("X02") is None
    assert env.influx.written_for("X05").value == 1.0


def test_a_non_iolink_port_is_ignored(env):
    env.inv.upsert_port(Port(master_mac="aa", port=3, mode="Disabled"))
    env.set_raw(3, 300)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X03") is None


# --- digital -----------------------------------------------------------------

class FakeRemoteDriver:
    def __init__(self, states):
        self._states = states

    def read_ports(self, ip):
        return [PortInfo(port=ch, connected_device="", mode="DI",
                         value="High" if on else "Low")
                for ch, on in self._states.items()]


def test_a_digital_channel_is_written_as_one_or_zero_without_a_unit(tmp_path):
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    driver = FakeRemoteDriver({3: True, 4: False})
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    collector = Collector(inv, reg, lambda n, ip=None: driver, influx, None,
                          clock=lambda: 1_700.0)
    collector.collect_once("bb")
    on = influx.written_for("CH03")
    off = influx.written_for("CH04")
    assert on.value == 1.0 and on.tags["unit"] == "" and on.tags["kind"] == "digital"
    assert off.value == 0.0


def test_designation_labels_each_device_kind():
    assert designation("iolink_master", 2) == "X02"
    assert designation("remote_io", 3) == "CH03"
