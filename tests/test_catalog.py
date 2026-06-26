from iolink.catalog import Catalog


def test_match_by_vendor_device_id():
    cat = Catalog.load_default()
    e = cat.match_vendor_device(302, 1026)
    assert e is not None and e.model == "AL1350"


def test_match_by_oui():
    cat = Catalog.load_default()
    e = cat.match_oui("00:0e:8c")
    assert e is not None and e.brand == "Balluff"


def test_match_by_type_pattern():
    cat = Catalog.load_default()
    e = cat.match_type_string("AL1350")
    assert e is not None and e.brand == "ifm"


def test_no_match_returns_none():
    cat = Catalog.load_default()
    assert cat.match_vendor_device(999, 999) is None
    assert cat.match_oui("ff:ff:ff") is None


def test_add_learned_entry_is_findable():
    cat = Catalog.load_default()
    from iolink.models import CatalogEntry
    cat.add(CatalogEntry(brand="X", model="Y", is_master=True,
                         port_count=4, driver="autre", oui="aa:bb:cc",
                         source="learned"))
    assert cat.match_oui("aa:bb:cc").model == "Y"
