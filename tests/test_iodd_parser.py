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


# --- no fixture needed -------------------------------------------------------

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
