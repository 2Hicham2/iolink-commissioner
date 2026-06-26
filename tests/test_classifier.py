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
