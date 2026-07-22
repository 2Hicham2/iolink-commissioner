from iolink.vendors.base import DriverError

# companion-spec PortMode enum text (prefix match) -> our label
def mode_from_enum_text(text: str) -> str:
    t = (text or "").upper()
    if t.startswith("DEACTIV"):
        return "Disabled"
    if t.startswith("IOL"):
        return "IO-Link"
    if t.startswith("DI"):
        return "DI"
    if t.startswith("DO"):
        return "DO"
    return text  # unknown: surface raw, like AutoDriver

# our label -> preferred enum text prefix (write direction)
_WRITE_PREF = {"Disabled": ("DEACTIV",), "IO-Link": ("IOL_AUTOSTART", "IOL"),
               "DI": ("DI",), "DO": ("DO",)}

def std_index_for_mode(mode: str, enum_texts: list[str]) -> int:
    ups = [e.upper() for e in enum_texts]
    for pref in _WRITE_PREF.get(mode, ()):  # try each preference in order
        for i, e in enumerate(ups):
            if e.startswith(pref.upper()):
                return i
    raise DriverError("bad_mode")
