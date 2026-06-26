from datetime import datetime, timezone
from typing import List

from iolink.catalog import Catalog
from iolink.classifier import classify
from iolink.discovery.aggregator import aggregate
from iolink.discovery.base import DiscoveryDriver
from iolink.inventory import Inventory
from iolink.ipvalidation import validate_ip
from iolink.models import Classification, Master


class IpWriteError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


_MASTER_KINDS = (Classification.CONFIRMED_MASTER, Classification.LIKELY_MASTER)


class DiscoveryService:
    def __init__(self, driver: DiscoveryDriver, catalog: Catalog, inventory: Inventory):
        self._driver = driver
        self._catalog = catalog
        self._inv = inventory

    def scan(self) -> dict:
        raw = aggregate([self._driver.identify_all()])
        masters = others = 0
        now = datetime.now(timezone.utc).isoformat()
        for dev in raw:
            c = classify(dev, self._catalog)
            if c.classification in _MASTER_KINDS:
                masters += 1
                self._inv.upsert(Master(
                    mac=dev.mac, classification=c.classification.value,
                    brand=c.brand, model=c.model, driver=c.driver,
                    ip=dev.ip, netmask=dev.netmask, gateway=dev.gateway,
                    name=dev.name, port_count=c.port_count or 0,
                    online=True, last_seen=now,
                ))
            else:
                others += 1
        return {"masters": masters, "others": others}


class IpService:
    def __init__(self, driver: DiscoveryDriver, inventory: Inventory, edge_subnet: str):
        self._driver = driver
        self._inv = inventory
        self._subnet = edge_subnet

    def set_ip(self, mac: str, ip: str, netmask: str, gateway: str,
               permanent: bool = True) -> None:
        check = validate_ip(ip, self._subnet, self._inv.used_ips(exclude_mac=mac))
        if not check.ok:
            raise IpWriteError(check.status)
        self._driver.set_ip(mac, ip, netmask, gateway, permanent)
        if not any(d.mac == mac and d.ip == ip for d in self._driver.identify_all()):
            raise IpWriteError("verify_failed")
        m = self._inv.get(mac)
        if m:
            m.ip, m.netmask, m.gateway = ip, netmask, gateway
            self._inv.upsert(m)

    def blink(self, mac: str) -> None:
        self._driver.blink(mac)
