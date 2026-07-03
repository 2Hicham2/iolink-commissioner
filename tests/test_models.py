from iolink.models import Master, CatalogEntry, ClassifiedDevice, PortInfo, Port, RawDevice, Classification

def test_master_defaults_to_iolink_master_kind():
    m = Master(mac="aa", classification="confirmed_master")
    assert m.kind == "iolink_master"

def test_catalog_entry_has_kind():
    e = CatalogEntry(brand="ifm", model="AL4042", is_master=False,
                     port_count=8, driver="ifm_io", kind="remote_io")
    assert e.kind == "remote_io"

def test_portinfo_di_fields_default_none():
    p = PortInfo(port=1)
    assert p.value == "" and p.invert is None and p.pin == "" and p.phys_port is None

def test_classified_device_carries_kind():
    c = ClassifiedDevice(raw=RawDevice(mac="aa"),
                         classification=Classification.LIKELY_MASTER,
                         confidence="medium", kind="remote_io")
    assert c.kind == "remote_io"
