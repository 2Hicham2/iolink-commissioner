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
        self.di = {}              # port -> bool, live DI state read via read_ports
        self.iolink = set()       # ports returned valueless (value is process data)
        self.caps = {"can_read_isdu": True, "can_read_pdin": True}

    def capabilities(self):
        return self.caps

    def read_isdu(self, ip, port, index, subindex=0):
        return b""

    def read_process_data(self, ip, port):
        if port in self.errors:
            raise DriverError(self.errors[port])
        return self.pdin.get(port, b"")

    def read_ports(self, ip):
        # IO-Link ports come back valueless (their reading is process data); a
        # DI port carries its live High/Low, the same shape a real master gives.
        ports = [PortInfo(port=p, mode="IO-Link", value="")
                 for p in sorted(self.iolink)]
        for p, on in sorted(self.di.items()):
            ports.append(PortInfo(port=p, mode="DI",
                                  value="High" if on else "Low"))
        return ports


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

    def set_di(self, port, on=True):
        self.driver.di[port] = on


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
                          clock=lambda: 1_700.0, report_interval=0.0)
    collector.collect_once("bb")
    on = influx.written_for("CH03")
    off = influx.written_for("CH04")
    assert on.value == 1.0 and on.tags["unit"] == "" and on.tags["kind"] == "digital"
    assert off.value == 0.0


def _published(reg, mac, label, sid, type):
    reg.save_draft(mac, label, type=type, name="n", unit="pcs",
                   iot_number="IOT", machine_id=66)
    reg.mark_published(mac, label, sid, "2026-01-01T00:00:00Z")


def test_a_comptage_signal_emits_a_cumulative_edge_count(tmp_path):
    """A published Comptage channel reports pieces (a running total of rising
    edges), not the raw bit — that is what turns 0/1 into a real counter."""
    from iolink.gateway.counters import CounterStore
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    _published(reg, "bb", "CH03", 87, "Comptage")
    states = {3: False}
    driver = FakeRemoteDriver(states)
    c = Collector(inv, reg, lambda n, ip=None: driver, influx, None,
                  clock=lambda: 1_700.0, report_interval=0.0,
                  counters=CounterStore(str(tmp_path / "cnt.db")))
    # A point is written only when the count CHANGES (else the fast sweep would
    # flood the forwarder). Held-High and the falling edge don't change it.
    for level in (False, True, True, False, True):
        states[3] = level
        c.collect_once("bb")
    written = [p.value for p in influx.points if p.tags["port"] == "CH03"]
    assert written == [0.0, 1.0, 2.0]            # seed 0, pulse->1, pulse->2


def test_a_comptage_multiplier_scales_the_emitted_count(tmp_path):
    """pieces-per-pulse: a rotatif that pulses once per box of 16 reports the
    raw edge count times 16, while the stored counter stays raw."""
    from iolink.gateway.counters import CounterStore
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    _published(reg, "bb", "CH03", 87, "Comptage")
    reg.set_multiplier("bb", "CH03", 16, base_raw=0, base_value=0)
    states = {3: False}
    driver = FakeRemoteDriver(states)
    c = Collector(inv, reg, lambda n, ip=None: driver, influx, None,
                  clock=lambda: 1_700.0, report_interval=0.0,
                  counters=CounterStore(str(tmp_path / "cnt.db")))
    for level in (False, True, True, False, True):
        states[3] = level
        c.collect_once("bb")
    written = [p.value for p in influx.points if p.tags["port"] == "CH03"]
    assert written == [0.0, 16.0, 32.0]          # seed 0, pulse->16, pulse->32


def test_retuning_a_multiplier_keeps_the_emitted_series_continuous(tmp_path):
    """Changing the factor on a live signal must NOT rescale history: only
    pulses AFTER the change use the new factor, so SIGMA's cumulative counter
    never jumps. Anchored at (base_raw, base_value) = (raw-so-far, value-so-far)."""
    from iolink.gateway.counters import CounterStore
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    _published(reg, "bb", "CH03", 87, "Comptage")
    cnt = CounterStore(str(tmp_path / "cnt.db"))
    states = {3: False}
    driver = FakeRemoteDriver(states)
    c = Collector(inv, reg, lambda n, ip=None: driver, influx, None,
                  clock=lambda: 1_700.0, report_interval=0.0, counters=cnt)
    # Two pulses at x1 -> emitted 1, 2.
    for level in (False, True, False, True):
        states[3] = level
        c.collect_once("bb")
    # Retune to x10 mid-stream, anchored at what's been emitted so far.
    raw = cnt.get("bb", "CH03")                   # == 2
    reg.set_multiplier("bb", "CH03", 10, base_raw=raw, base_value=2)
    # Two more pulses: continuous 12, 22 — NOT a jump to 20 then 30.
    for level in (False, True, False, True):
        states[3] = level
        c.collect_once("bb")
    written = [p.value for p in influx.points if p.tags["port"] == "CH03"]
    assert written == [0.0, 1.0, 2.0, 12.0, 22.0]


def test_a_non_comptage_digital_signal_stays_raw_0_1(tmp_path):
    from iolink.gateway.counters import CounterStore
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    _published(reg, "bb", "CH03", 87, "État")     # not Comptage
    driver = FakeRemoteDriver({3: True})
    c = Collector(inv, reg, lambda n, ip=None: driver, influx, None,
                  clock=lambda: 1_700.0, report_interval=0.0,
                  counters=CounterStore(str(tmp_path / "cnt.db")))
    c.collect_once("bb")
    assert influx.written_for("CH03").value == 1.0   # a state, not a count


def test_an_unchanged_digital_value_is_written_once_not_every_sweep(tmp_path):
    """Fast sweeps must not flood the forwarder with duplicates: a steady value
    writes one point, and a new point only appears when it changes."""
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    states = {3: True}
    c = Collector(inv, reg, lambda n, ip=None: FakeRemoteDriver(states), influx,
                  None, clock=lambda: 1_700.0, report_interval=0.0)
    c.collect_once("bb"); c.collect_once("bb"); c.collect_once("bb")   # steady High
    assert [p.value for p in influx.points if p.tags["port"] == "CH03"] == [1.0]
    states[3] = False
    c.collect_once("bb")                          # a real change -> one new point
    assert [p.value for p in influx.points if p.tags["port"] == "CH03"] == [1.0, 0.0]


def test_a_fast_counter_is_coalesced_to_the_report_cadence(tmp_path):
    """Pulses faster than report_interval must not flood the forwarder: the
    counter still catches every edge, but only the latest total is written per
    window."""
    from iolink.gateway.counters import CounterStore
    inv = Inventory(str(tmp_path / "inv.db"))
    inv.upsert(Master(mac="bb", classification="other_device", driver="ifm_io",
                      ip="10.0.0.2", port_count=16, kind="remote_io"))
    influx = FakeInflux()
    reg = SigmaRegistry(str(tmp_path / "sig.db"))
    _published(reg, "bb", "CH03", 87, "Comptage")
    states = {3: False}
    clk = [1000.0]
    cnt = CounterStore(str(tmp_path / "cnt.db"))
    c = Collector(inv, reg, lambda n, ip=None: FakeRemoteDriver(states), influx,
                  None, clock=lambda: clk[0], counters=cnt, report_interval=1.0)
    for i in range(20):                          # ~2s of toggling, 0.1s apart
        states[3] = (i % 2 == 0)
        clk[0] += 0.1
        c.collect_once("bb")
    written = [p.value for p in influx.points if p.tags["port"] == "CH03"]
    assert len(written) <= 3                      # ~2 windows -> a couple writes
    assert cnt.get("bb", "CH03") >= 5             # yet every edge was counted


def test_designation_labels_each_device_kind():
    assert designation("iolink_master", 2) == "X02"
    assert designation("remote_io", 3) == "CH03"


# --- a master's own DI ports (Pin 4 DI) --------------------------------------

def test_a_master_also_collects_its_di_ports_as_digital_points(env):
    """A master's Pin 4 DI must reach InfluxDB as a 1/0 digital point, alongside
    its analog IO-Link ports — today it is dropped (masters only collect analog)."""
    env.inv.upsert_port(Port(master_mac="aa", port=3, mode="DI"))
    env.driver.iolink = {2}                    # X02 IO-Link, valueless via read_ports
    env.set_raw(2, 300)                         # X02 analog -> 3.0 bar
    env.set_di(3, True)                         # X03 DI -> High
    env.collector.collect_once("aa")
    analog = env.influx.written_for("X02")
    digital = env.influx.written_for("X03")
    assert analog.value == 3.0 and analog.tags["kind"] == "analog"
    assert digital is not None, "master DI port was not collected"
    assert digital.value == 1.0
    assert digital.tags["kind"] == "digital" and digital.tags["unit"] == ""
    # The IO-Link port must not be double-written by the digital path.
    assert sum(1 for p in env.influx.points if p.tags["port"] == "X02") == 1


def test_a_master_di_port_carries_its_signal_id_when_published(env):
    env.inv.upsert_port(Port(master_mac="aa", port=3, mode="DI"))
    env.registry.upsert(_sig("X03", 77))
    env.set_di(3, True)
    env.collector.collect_once("aa")
    assert env.influx.written_for("X03").tags["signal_id"] == "77"


def test_a_master_di_port_reading_low_is_written_as_zero(env):
    env.inv.upsert_port(Port(master_mac="aa", port=3, mode="DI"))
    env.set_di(3, False)                        # X03 DI -> Low
    env.collector.collect_once("aa")
    assert env.influx.written_for("X03").value == 0.0
