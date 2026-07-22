from iolink.vendors.opcua_model import mode_from_enum_text, std_index_for_mode

ENUM = ["DEACTIVATED", "IOL_MANUAL", "IOL_AUTOSTART", "DI_C/Q (Pin4)", "DO_C/Q (Pin4)"]

def test_mode_from_enum_text():
    assert mode_from_enum_text("DEACTIVATED") == "Disabled"
    assert mode_from_enum_text("IOL_MANUAL") == "IO-Link"
    assert mode_from_enum_text("IOL_AUTOSTART") == "IO-Link"
    assert mode_from_enum_text("DI_C/Q (Pin4)") == "DI"
    assert mode_from_enum_text("DO_C/Q (Pin4)") == "DO"
    assert mode_from_enum_text("SOMETHING_ELSE") == "SOMETHING_ELSE"

def test_std_index_for_mode():
    assert std_index_for_mode("Disabled", ENUM) == 0
    assert std_index_for_mode("IO-Link", ENUM) == 2   # prefer IOL_AUTOSTART
    assert std_index_for_mode("DI", ENUM) == 3
    assert std_index_for_mode("DO", ENUM) == 4
