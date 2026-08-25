from iolink.catalog import Catalog
from iolink.classifier import classify
from iolink.models import RawDevice, Classification


def _cat():
    return Catalog.load_default()


def test_vendor_device_id_match_is_confirmed():
    dev = RawDevice(mac="00:02:01:00:00:01", vendor_id=302, device_id=1026)
    c = classify(dev, _cat())
    assert c.classification == Classification.CONFIRMED_MASTER
    assert c.brand == "ifm" and c.port_count == 8 and c.driver == "ifm"


def test_dcp_family_string_classifies_al1590():
    # DCP reports the product via pnio_dcp's `family`, e.g. "ifm IO-Link Master
    # AL1590" (NOT a bare model). The catalog must match on that full string and
    # route the new master to the self-describing AutoDriver.
    dev = RawDevice(mac="00:02:01:10:c1:a7",
                    type_string="ifm IO-Link Master AL1590")
    c = classify(dev, _cat())
    assert c.model == "AL1590" and c.driver == "auto"
    assert c.classification == Classification.LIKELY_MASTER


def test_dcp_family_string_classifies_existing_ifm_master():
    # Regression: the DCP family string must also match the existing anchored-
    # pattern models (previously "^AL132" only matched a bare "AL1320").
    dev = RawDevice(mac="00:02:01:aa:bb:cc",
                    type_string="ifm IO-Link Master AL1320")
    c = classify(dev, _cat())
    assert c.model == "AL1320" and c.port_count == 4


def test_oui_only_match_is_likely():
    dev = RawDevice(mac="00:0e:8c:11:22:33", type_string="weird")
    c = classify(dev, _cat())
    assert c.classification == Classification.LIKELY_MASTER
    assert c.brand == "Balluff"


def test_type_string_match_is_likely():
    dev = RawDevice(mac="ff:ff:ff:00:00:01", type_string="AL1350")
    c = classify(dev, _cat())
    assert c.classification == Classification.LIKELY_MASTER
    assert c.brand == "ifm"


def test_no_match_is_unknown():
    dev = RawDevice(mac="ff:ff:ff:00:00:02", type_string="nope")
    c = classify(dev, _cat())
    assert c.classification == Classification.UNKNOWN
    assert c.brand is None


def test_type_string_beats_oui_for_port_count():
    # ifm OUI is shared by AL1320 (4 ports) and AL1350 (8 ports); the type
    # string must pick the exact model so the right port count is used.
    dev = RawDevice(mac="00:02:01:11:22:33", type_string="AL1350")
    c = classify(dev, _cat())
    assert c.model == "AL1350" and c.port_count == 8


def test_known_port_counts_present():
    cat = _cat()
    counts = {}
    for ts in ("AL1320", "AL1350", "BNI0006", "TBEN-L16"):
        e = cat.match_type_string(ts)
        counts[ts] = e.port_count if e else None
    assert counts == {"AL1320": 4, "AL1350": 8, "BNI0006": 6, "TBEN-L16": 16}


def test_al4042_classifies_as_remote_io():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:70:15:5b", type_string="AL4042",
                    vendor_id=None, device_id=None)
    c = classify(dev, cat)
    assert c.brand == "ifm" and c.driver == "auto" and c.kind == "remote_io"
    assert c.port_count == 8


def test_interface_role_iot_from_iot_port_family():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:10:c1:aa", ip="169.254.9.9",
                    type_string="ifm electronic gmbh IO-Link Master AL1590 IoT Port",
                    source="dcp")
    assert classify(dev, cat).interface_role == "iot"

def test_interface_role_fieldbus_from_plain_master_family():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:10:c1:a7", ip="169.254.9.9",
                    type_string="ifm electronic gmbh IO-Link Master AL1590",
                    source="dcp")
    assert classify(dev, cat).interface_role == "fieldbus"

def test_interface_role_single_for_add_by_ip():
    from iolink.catalog import Catalog
    from iolink.classifier import classify
    from iolink.models import RawDevice
    cat = Catalog.load_default()
    dev = RawDevice(mac="00:02:01:70:15:5b", ip="192.168.1.250",
                    type_string="AL4042", source="add_by_ip")
    assert classify(dev, cat).interface_role == "single"
