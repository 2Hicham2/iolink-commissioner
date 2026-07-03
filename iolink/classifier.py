from iolink.catalog import Catalog
from iolink.models import RawDevice, ClassifiedDevice, Classification


def classify(dev: RawDevice, catalog: Catalog) -> ClassifiedDevice:
    entry = catalog.match_vendor_device(dev.vendor_id, dev.device_id)
    if entry:
        if entry.is_master:
            return _from_entry(dev, entry, Classification.CONFIRMED_MASTER, "high")
        return _from_entry(dev, entry, Classification.OTHER_DEVICE, "high")

    entry = catalog.match_type_string(dev.type_string) or catalog.match_oui(dev.oui)
    if entry:
        if entry.is_master:
            return _from_entry(dev, entry, Classification.LIKELY_MASTER, "medium")
        return _from_entry(dev, entry, Classification.OTHER_DEVICE, "medium")

    return ClassifiedDevice(raw=dev, classification=Classification.UNKNOWN,
                            confidence="none")


def _from_entry(dev, entry, classification, confidence) -> ClassifiedDevice:
    return ClassifiedDevice(
        raw=dev,
        classification=classification,
        confidence=confidence,
        brand=entry.brand,
        model=entry.model,
        port_count=entry.port_count,
        driver=entry.driver,
        kind=entry.kind,
    )
