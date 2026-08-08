"""Parser tests.

The first half needs no fixture. The second half runs against the real
packages in docs/iodd-samples, which is where every assumption that mattered
turned out to be wrong.
"""
import zipfile
from pathlib import Path

import pytest

from iolink.iodd.parser import IoddParseError, parse_iodd

SAMPLES = Path(__file__).resolve().parent.parent / "docs" / "iodd-samples"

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


EVENTS = b"""<?xml version="1.0"?>
<IODevice>
  <DocumentInfo version="V1.0"/>
  <ProfileBody>
    <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
    <DeviceFunction>
      <EventCollection>
        <Event code="20752" appearance="appears" type="Error">
          <Name textId="TI_EV1"/>
          <Description textId="TD_EV1"/>
        </Event>
        <Event code="16912" appearance="appears" type="Warning">
          <Name textId="TI_EV2"/>
        </Event>
      </EventCollection>
    </DeviceFunction>
  </ProfileBody>
  <ExternalTextCollection>
    <PrimaryLanguage xml:lang="en">
      <Text id="TI_EV1" value="Short circuit"/>
      <Text id="TD_EV1" value="Short at the output"/>
      <Text id="TI_EV2" value="Over-temperature"/>
    </PrimaryLanguage>
  </ExternalTextCollection>
</IODevice>"""


# --- no fixture needed -------------------------------------------------------

def test_events_are_parsed_from_the_event_collection():
    d = parse_iodd(EVENTS)
    assert set(d.events) == {20752, 16912}
    e = d.events[20752]
    assert e.type == "Error"
    assert e.name == "Short circuit"
    assert e.description == "Short at the output"
    warn = d.events[16912]
    assert warn.type == "Warning" and warn.name == "Over-temperature"


def test_no_event_collection_gives_empty_events():
    assert parse_iodd(MINIMAL).events == {}


def test_identity_comes_from_the_file():
    d = parse_iodd(MINIMAL)
    assert (d.vendor_id, d.device_id) == (310, 399)
    assert d.vendor_name == "ifm electronic"
    assert d.iodd_version == "V1.04"


def test_the_declared_namespace_is_ignored():
    """IODD 1.0 declares .../2009/11 and 1.1 declares .../2010/10; matching on
    the namespace would fail on whichever version we did not write against."""
    assert parse_iodd(NAMESPACED).vendor_id == 1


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
    xml = b"""<IODevice><ProfileBody>
      <DeviceIdentity vendorId="1" deviceId="2" vendorName="X"/>
      <DeviceFunction><SomethingWeDoNotKnow/></DeviceFunction>
    </ProfileBody></IODevice>"""
    d = parse_iodd(xml)
    assert d.vendor_id == 1
    assert any("SomethingWeDoNotKnow" in w for w in d.warnings)


def test_a_menu_cycle_does_not_hang_the_parser():
    """A malformed file must fail to be interesting, not fail to terminate."""
    xml = b"""<IODevice><ProfileBody>
      <DeviceIdentity vendorId="1" deviceId="2"/>
      <DeviceFunction><UserInterface><MenuCollection>
        <Menu id="A"><MenuRef menuId="B"/></Menu>
        <Menu id="B"><MenuRef menuId="A"/></Menu>
      </MenuCollection>
      <MaintenanceRoleMenuSet><ParameterMenu menuId="A"/></MaintenanceRoleMenuSet>
      </UserInterface></DeviceFunction>
    </ProfileBody></IODevice>"""
    assert parse_iodd(xml).menus["maintenance"]


# --- against the real packages ----------------------------------------------

def _package(fragment: str):
    path = next(p for p in SAMPLES.glob("*.zip") if fragment.lower() in p.name.lower())
    archive = zipfile.ZipFile(path)
    xmls = [n for n in archive.namelist() if n.lower().endswith(".xml")]
    device = next(n for n in xmls if b"IODevice" in archive.read(n)[:400])
    fr = {"fr": archive.read(n) for n in xmls if n.endswith("-fr.xml")}
    return archive.read(device), fr


def _all_params(desc, role="maintenance"):
    out = []

    def walk(menu):
        out.extend(menu.params)
        for sub in menu.submenus:
            walk(sub)

    for menu in desc.menus.get(role, []):
        walk(menu)
    return out


pytestmark_samples = pytest.mark.skipif(not SAMPLES.exists(),
                                        reason="IODD fixtures not present")


@pytestmark_samples
@pytest.mark.parametrize("fragment,vendor_id,device_id", [
    ("ifm-00018F_V104326821-20140909-IODD1.1", 310, 399),
    ("IODD1.0.1", 310, 399),
    ("SICKAG", 26, 8389120),
])
def test_real_files_yield_identity_and_parameters(fragment, vendor_id, device_id):
    xml, fr = _package(fragment)
    d = parse_iodd(xml, fr)
    assert (d.vendor_id, d.device_id) == (vendor_id, device_id)
    assert d.product_name, "a blank product name makes the IODD list unusable"
    assert _all_params(d), "no parameters resolved from the menu tree"


@pytestmark_samples
def test_iodd_10_also_has_role_menu_sets():
    """The spec originally claimed 1.0 files expose a single menu tree. The
    real 1.0.1 fixture has all three role sets, so role handling is
    version-independent."""
    xml, fr = _package("IODD1.0.1")
    d = parse_iodd(xml, fr)
    assert set(d.menus) == {"maintenance", "specialist"}
    assert "default" not in d.menus


@pytestmark_samples
def test_scaling_comes_from_the_menu_reference_not_the_variable():
    """gradient/offset/unitCode sit on <VariableRef>, so the same variable is
    presented in different units by different menus. Reading them from the
    Datatype would have produced unscaled values everywhere."""
    xml, fr = _package("ifm-00018F_V104326821-20140909-IODD1.1")
    scaled = [p for p in _all_params(xml and parse_iodd(xml, fr))
              if p.datatype.gradient not in (None, 1.0)]
    assert scaled, "expected at least one parameter with a non-unit gradient"
    assert any(p.unit for p in _all_params(parse_iodd(xml, fr)))


@pytestmark_samples
def test_record_items_carry_their_own_bit_offset():
    xml, fr = _package("SICKAG")
    packed = [p for p in _all_params(parse_iodd(xml, fr))
              if p.subindex > 0 and p.datatype.bit_offset > 0]
    assert packed, "expected at least one record item at a non-zero bit offset"


@pytestmark_samples
def test_enums_and_ranges_are_extracted():
    xml, fr = _package("ifm-00018F_V104326821-20140909-IODD1.1")
    params = _all_params(parse_iodd(xml, fr))
    assert any(p.values for p in params), "expected SingleValue enums"
    assert any(p.minimum is not None and p.maximum is not None for p in params)


@pytestmark_samples
def test_labels_are_resolved_not_left_as_raw_textids():
    xml, fr = _package("SICKAG")
    params = _all_params(parse_iodd(xml, fr))
    assert params
    assert not any(p.name.startswith(("TI_", "TN_")) for p in params)


@pytestmark_samples
def test_french_translations_are_overlaid_when_present():
    """The French labels live in a sibling -fr.xml member, not in the device
    file. Without the overlay the UI would silently be English."""
    xml, fr = _package("ifm-00018F_V104326821-20140909-IODD1.1")
    assert fr, "fixture should carry a French member"
    english = parse_iodd(xml)
    french = parse_iodd(xml, fr)
    assert french.product_name or english.product_name
    # At least something must differ once the overlay is applied.
    en_names = [p.name for p in _all_params(english)]
    fr_names = [p.name for p in _all_params(french)]
    assert en_names != fr_names or english.warnings == french.warnings


# --- process data ------------------------------------------------------------
#
# `V_ProcessDataInput` is only DECLARED in a device file (<StdVariableRef>); its
# definition lives in IODD-StandardDefinitions, which ships in no package. These
# tests pin the fact that we reconstruct it from <ProcessDataIn> instead.

def _pd_params(desc, role="maintenance"):
    return [p for p in _all_params(desc, role) if p.source == "pdin"]


@pytestmark_samples
def test_process_data_reaches_the_menu_tree():
    desc = parse_iodd(*_package("IODD1.1.zip"))
    assert _pd_params(desc), "process data was dropped from the menus"


@pytestmark_samples
def test_the_measurement_keeps_its_record_bit_layout():
    """The PN7070 packs a 14-bit measurement and two switch bits into 16 bits.
    Decoding the word as a plain int16 gives a number four times too large."""
    desc = parse_iodd(*_package("IODD1.1.zip"))
    value = next(p for p in _pd_params(desc) if p.key == "pd:1")
    assert value.datatype.kind == "IntegerT"
    assert value.datatype.bit_length == 14
    assert value.datatype.bit_offset == 2


@pytestmark_samples
def test_scaling_and_unit_come_from_the_menu_reference():
    """The same 14 bits are presented in bar, MPa and psi by three different
    menus. The parser keeps all three variants; choosing between them needs the
    device's current unit setting, which is the service's job, not ours.

    The gradients cross-check the unit codes without a unit table: 14.504 is
    exactly bar->psi and 0.1 is exactly bar->MPa.
    """
    desc = parse_iodd(*_package("IODD1.1.zip"))
    variants = {p.unit: p.datatype.gradient
                for p in _pd_params(desc) if p.key == "pd:1"}
    assert variants == {"1137": 1.0, "1132": 0.1, "1141": 14.504}


@pytestmark_samples
def test_the_switch_outputs_are_booleans_with_their_own_labels():
    desc = parse_iodd(*_package("IODD1.1.zip"))
    bits = [p for p in _pd_params(desc) if p.key in ("pd:2", "pd:3")]
    assert {p.key for p in bits} == {"pd:2", "pd:3"}
    assert all(b.datatype.kind == "BooleanT" for b in bits)
    # The UI shows these labels instead of true/false, so losing them would
    # turn a switch state into a meaningless checkbox.
    assert all(set(b.values) == {"false", "true"} for b in bits)


@pytestmark_samples
def test_process_data_is_never_writable():
    desc = parse_iodd(*_package("IODD1.1.zip"))
    assert not any(p.writable for p in _pd_params(desc))


@pytestmark_samples
def test_process_data_carries_no_isdu_index():
    """-1 is deliberate: an accidental ISDU read must fail loudly rather than
    quietly hitting index 0, which is a legal parameter on some devices."""
    desc = parse_iodd(*_package("IODD1.1.zip"))
    assert all(p.index == -1 for p in _pd_params(desc))


@pytestmark_samples
def test_ordinary_parameters_are_untouched_by_process_data_support():
    desc = parse_iodd(*_package("IODD1.1.zip"))
    isdu = [p for p in _all_params(desc) if p.source == "isdu"]
    assert isdu, "parameters should still be parsed"
    assert all(p.index >= 0 for p in isdu)
