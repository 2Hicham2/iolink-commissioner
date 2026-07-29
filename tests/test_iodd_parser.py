"""Fixture-independent parser tests.

The menu/variable/datatype tests live in Task 3 of the plan and need real IODD
files in docs/iodd-samples/. What is asserted here is everything that can be
verified without one.
"""
import pytest

from iolink.iodd.parser import IoddParseError, parse_iodd

MINIMAL = b"""<?xml version="1.0"?>
<IODevice>
  <DocumentInfo version="V1.04"/>
  <ProfileBody>
    <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm electronic"/>
    <DeviceFunction/>
  </ProfileBody>
</IODevice>"""

NAMESPACED = b"""<?xml version="1.0"?>
<IODevice xmlns="http://www.io-link.com/IODD/2010/10">
  <ProfileBody>
    <DeviceIdentity vendorId="1" deviceId="2" vendorName="X"/>
    <DeviceFunction/>
  </ProfileBody>
</IODevice>"""


def test_identity_comes_from_the_file():
    d = parse_iodd(MINIMAL)
    assert (d.vendor_id, d.device_id) == (310, 399)
    assert d.vendor_name == "ifm electronic"
    assert d.iodd_version == "V1.04"


def test_the_declared_namespace_is_ignored():
    """IODD 1.0 and 1.1 declare different namespace URIs; matching on them
    would make the parser fail on whichever version it was not written for."""
    d = parse_iodd(NAMESPACED)
    assert (d.vendor_id, d.device_id) == (1, 2)


def test_malformed_xml_raises():
    with pytest.raises(IoddParseError) as exc:
        parse_iodd(b"<unclosed>")
    assert exc.value.reason == "malformed_xml"


def test_xml_without_device_identity_raises():
    with pytest.raises(IoddParseError) as exc:
        parse_iodd(b"<not-an-iodd/>")
    assert exc.value.reason == "no_device_identity"


def test_non_numeric_ids_raise_rather_than_storing_garbage():
    xml = b"""<IODevice><ProfileBody>
      <DeviceIdentity vendorId="abc" deviceId="2"/></ProfileBody></IODevice>"""
    with pytest.raises(IoddParseError):
        parse_iodd(xml)


def test_unknown_elements_are_warned_not_fatal():
    """An IODD with one element we do not handle must still yield a usable
    description — refusing the whole file would be a worse outcome."""
    xml = b"""<IODevice><ProfileBody>
      <DeviceIdentity vendorId="1" deviceId="2" vendorName="X"/>
      <DeviceFunction><SomethingWeDoNotKnow/></DeviceFunction>
    </ProfileBody></IODevice>"""
    d = parse_iodd(xml)
    assert d.vendor_id == 1
    assert any("SomethingWeDoNotKnow" in w for w in d.warnings)


def test_known_elements_produce_no_warnings():
    xml = b"""<IODevice><ProfileBody>
      <DeviceIdentity vendorId="1" deviceId="2"/>
      <DeviceFunction><VariableCollection/><UserInterface/></DeviceFunction>
    </ProfileBody></IODevice>"""
    assert parse_iodd(xml).warnings == []
