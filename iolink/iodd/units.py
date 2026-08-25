"""IO-Link unit codes -> display symbols.

An IODD carries `unitCode="1137"`, not "bar". The code-to-symbol table is
standard and ships in `IODD-StandardDefinitions*.xml`, which is NOT included in
device packages — none of the three sample packages contains one.

**The table is never guessed.** Labelling a pressure as a temperature is a
silent failure that would survive every test and mis-set real equipment, so an
unknown code resolves to "" and the UI shows the value without a unit rather
than with a wrong one.

To populate it, drop `IODD-StandardDefinitions1.1.xml` (from IODDfinder or the
IO-Link consortium's specification package) into the IODD data directory, or
pass a path to `load_units`.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

# Codes DERIVED, not assumed. The PN7070 presents the same 14 bits through three
# menu variants whose gradients are relative to the stored raw value:
#
#     unitCode 1137  gradient 1        <- the raw value itself
#     unitCode 1132  gradient 0.1      <- 1 bar = 0.1 MPa exactly
#     unitCode 1141  gradient 14.504   <- 1 bar = 14.5038 psi
#
# Those two conversion factors identify MPa and psi uniquely, which fixes the
# third as bar. The arithmetic forces the mapping; nothing here is a guess, and
# nothing may be added to this table that cannot be derived the same way.
#
# It stays deliberately tiny. `loaded` still reports False without a real
# StandardDefinitions document, because three codes is not a unit table.
_DERIVED = {1137: "bar", 1132: "MPa", 1141: "psi"}


def _tag(elem) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def load_units(path) -> dict:
    """Parse a StandardDefinitions document into {code: symbol}.

    Returns an empty mapping rather than raising when the file is absent or
    unreadable: a missing unit table degrades the display, it does not break
    parameterisation.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return {}
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return {}

    out: dict[int, str] = {}
    for elem in root.iter():
        if _tag(elem) != "UnitName":
            continue
        code = elem.attrib.get("code")
        symbol = elem.attrib.get("abbr") or elem.attrib.get("symbol") or ""
        if code and symbol:
            try:
                out[int(code)] = symbol
            except ValueError:
                continue
    return out


class UnitTable:
    """Resolves unit codes, with an explicit empty state.

    `loaded` is exposed so callers can tell "no table installed" apart from
    "code not in the table" — the first is fixable by downloading a file, the
    second means the IODD used something non-standard.
    """

    def __init__(self, mapping: dict | None = None):
        self._map = dict(mapping or {})

    @property
    def loaded(self) -> bool:
        return bool(self._map)

    @classmethod
    def from_dir(cls, directory) -> "UnitTable":
        """Load the first StandardDefinitions document found in a directory."""
        try:
            candidates = sorted(Path(directory).glob("*StandardDefinitions*.xml"))
        except OSError:
            return cls()
        for path in candidates:
            mapping = load_units(path)
            if mapping:
                return cls(mapping)
        return cls()

    def symbol(self, code) -> str:
        """The display symbol for a unit code, or "" when unknown.

        An installed table wins; the derived handful covers the pressure codes
        when none is installed. Never falls back to the raw code: "30 1137"
        reads as a number times a number, which is worse than "30" with no unit
        at all.
        """
        if code in (None, ""):
            return ""
        try:
            number = int(code)
        except (TypeError, ValueError):
            return str(code) if not str(code).isdigit() else ""
        return self._map.get(number) or _DERIVED.get(number, "")
