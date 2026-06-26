from typing import Iterable, List

from iolink.models import RawDevice


def aggregate(driver_results: Iterable[List[RawDevice]]) -> List[RawDevice]:
    merged: dict[str, RawDevice] = {}
    for result in driver_results:
        for dev in result:
            key = dev.mac.lower()
            if key not in merged:
                merged[key] = dev
                continue
            existing = merged[key]
            for f in ("ip", "netmask", "gateway", "name", "type_string"):
                if not getattr(existing, f) and getattr(dev, f):
                    setattr(existing, f, getattr(dev, f))
            for f in ("vendor_id", "device_id"):
                if getattr(existing, f) is None and getattr(dev, f) is not None:
                    setattr(existing, f, getattr(dev, f))
    return list(merged.values())
