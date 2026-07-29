from iolink.iodd.units import UnitTable, load_units

STANDARD = b"""<?xml version="1.0"?>
<IODD xmlns="http://www.io-link.com/IODD/2010/10">
  <StdVariableCollection/>
  <UnitCollection>
    <UnitName code="1137" abbr="bar"/>
    <UnitName code="1141" abbr="psi"/>
    <UnitName code="1001" abbr="&#176;C"/>
    <UnitName code="9999"/>
  </UnitCollection>
</IODD>"""


def _table(tmp_path):
    path = tmp_path / "IODD-StandardDefinitions1.1.xml"
    path.write_bytes(STANDARD)
    return path


def test_loads_codes_to_symbols(tmp_path):
    units = load_units(_table(tmp_path))
    assert units[1137] == "bar"
    assert units[1141] == "psi"


def test_entries_without_a_symbol_are_skipped(tmp_path):
    assert 9999 not in load_units(_table(tmp_path))


def test_a_missing_file_is_empty_not_an_error(tmp_path):
    assert load_units(tmp_path / "nope.xml") == {}


def test_a_malformed_file_is_empty_not_an_error(tmp_path):
    path = tmp_path / "IODD-StandardDefinitions1.1.xml"
    path.write_bytes(b"<unclosed>")
    assert load_units(path) == {}


def test_from_dir_finds_the_document(tmp_path):
    _table(tmp_path)
    table = UnitTable.from_dir(tmp_path)
    assert table.loaded
    assert table.symbol("1137") == "bar"
    assert table.symbol(1141) == "psi"


def test_from_dir_on_an_empty_directory_is_not_loaded(tmp_path):
    table = UnitTable.from_dir(tmp_path)
    assert table.loaded is False
    assert table.symbol("1137") == ""


def test_an_unknown_code_never_falls_back_to_the_raw_number(tmp_path):
    """"30 1137" reads as a number times a number, which is worse than "30"
    with no unit at all. And a guessed symbol could label a pressure as a
    temperature — a silent failure that would survive every test."""
    table = UnitTable.from_dir(tmp_path)
    assert table.symbol("1137") == ""
    _table(tmp_path)
    loaded = UnitTable.from_dir(tmp_path)
    assert loaded.symbol("4242") == ""


def test_blank_and_none_codes_are_blank():
    table = UnitTable({1137: "bar"})
    assert table.symbol(None) == ""
    assert table.symbol("") == ""


def test_a_non_numeric_unit_is_passed_through():
    """Some IODDs put a literal symbol where a code is expected."""
    assert UnitTable({}).symbol("bar") == "bar"
