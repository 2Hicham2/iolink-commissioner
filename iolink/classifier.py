from iolink.catalog import Catalog
from iolink.models import RawDevice, ClassifiedDevice, Classification


def _interface_role(dev: RawDevice) -> str:
    ts = (dev.type_string or "").rstrip()
    if ts.endswith("IoT Port"):
        return "iot"                 # the self-describing config interface
    if dev.source == "add_by_ip":
        return "single"              # added over its only (IoT-Core) interface
    return "fieldbus"                # a DCP interface with no self-describing IP API


def classify(dev: RawDevice, catalog: Catalog) -> ClassifiedDevice:
    role = _interface_role(dev)
    entry = catalog.match_vendor_device(dev.vendor_id, dev.device_id)
    if entry:
        cls = Classification.CONFIRMED_MASTER if entry.is_master else Classification.OTHER_DEVICE
        return _from_entry(dev, entry, cls, "high", role)

    entry = catalog.match_type_string(dev.type_string) or catalog.match_oui(dev.oui)
    if entry:
        cls = Classification.LIKELY_MASTER if entry.is_master else Classification.OTHER_DEVICE
        return _from_entry(dev, entry, cls, "medium", role)

    return ClassifiedDevice(raw=dev, classification=Classification.UNKNOWN,
                            confidence="none", interface_role=role)


def _from_entry(dev, entry, classification, confidence, interface_role) -> ClassifiedDevice:
    return ClassifiedDevice(
        raw=dev,
        classification=classification,
        confidence=confidence,
        brand=entry.brand,
        model=entry.model,
        port_count=entry.port_count,
        driver=entry.driver,
        kind=entry.kind,
        interface_role=interface_role,
    )
