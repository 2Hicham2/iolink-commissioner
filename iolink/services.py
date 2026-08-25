import threading
import time
from datetime import datetime, timezone
from typing import List

from iolink.catalog import Catalog
from iolink.classifier import classify
from iolink.discovery.aggregator import aggregate
from iolink.discovery.base import DiscoveryDriver
from iolink.inventory import Inventory
from iolink.ipvalidation import validate_ip
from iolink.models import Classification, Master, RawDevice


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
                    interface_role=c.interface_role,
                    online=True, last_seen=now,
                ))
            else:
                others += 1
        return {"masters": masters, "others": others}


class IpService:
    def __init__(self, driver: DiscoveryDriver, inventory: Inventory, edge_subnet: str,
                 io_driver_lookup=None, blink_seconds: float = 60.0, blink_runner=None,
                 sleep=time.sleep):
        self._driver = driver
        self._inv = inventory
        self._subnet = edge_subnet
        self._io_lookup = io_driver_lookup
        self._blink_seconds = blink_seconds
        # Injectable so the post-write settle poll costs nothing in tests.
        self._sleep = sleep
        # How the repeated-flash loop is executed. Defaults to a daemon thread
        # so the HTTP request returns immediately; injectable (run inline) for tests.
        self._blink_runner = blink_runner or (
            lambda fn: threading.Thread(target=fn, name="blink", daemon=True).start())

    def _reachable(self, drv, ip: str, tries: int = 3, delay: float = 2.0) -> bool:
        """Is the device answering at `ip`? Polled, because a device that just
        restarted needs a few seconds of network stack before it replies.

        Prefers the driver's cheap `is_reachable` probe. `identify` is the
        fallback for drivers that predate it, but it carries the full retry
        budget, so it is only ever called once.
        """
        probe = getattr(drv, "is_reachable", None)
        for attempt in range(tries):
            try:
                if probe is not None:
                    if probe(ip):
                        return True
                else:
                    drv.identify(ip)
                    return True
            except Exception:
                pass
            if probe is None:
                return False      # identify already spent its own retries
            if attempt < tries - 1:
                self._sleep(delay)
        return False

    def reboot(self, mac: str) -> None:
        """Restart a device so a stored network block takes effect."""
        m = self._inv.get(mac)
        if m is None or self._io_lookup is None:
            raise IpWriteError("not_found")
        self._io_lookup(m.driver).reboot(m.ip)

    def set_ip(self, mac: str, ip: str, netmask: str, gateway: str,
               permanent: bool = True, restart: bool = False) -> None:
        check = validate_ip(ip, self._subnet, self._inv.used_ips(exclude_mac=mac))
        if not check.ok:
            raise IpWriteError(check.status)
        m = self._inv.get(mac)
        # DCP IP-set only works on a fieldbus/PROFINET interface. Devices
        # reachable over an IoT interface (remote-IO modules, and multiprotocol
        # masters' IoT port) must be reconfigured over IoT-Core via their vendor
        # driver — DCP would just time out on them.
        use_iot = (m is not None and self._io_lookup is not None
                   and (m.kind == "remote_io"
                        or m.interface_role in ("iot", "single")))
        if use_iot:
            drv = self._io_lookup(m.driver)
            old_ip = m.ip
            drv.set_ip(old_ip, ip, netmask, gateway, permanent)
            if restart:
                # The caller asked us to apply the address now. Rebooting is the
                # only way to move a device whose interface merely stores it.
                try:
                    drv.reboot(old_ip)
                except Exception:
                    pass          # already unreachable == already going down
            # A device that was told to restart needs a long settle window; one
            # that was not either applies the address at once or never will.
            if not self._reachable(drv, ip, tries=12 if restart else 3):
                # The new address never appeared. If the device is still serving
                # the OLD one, the write was accepted but only staged — this
                # interface applies its network block at boot. That is a
                # different outcome from a failed write and must not be reported
                # as one: the user needs to restart, not retry.
                if self._reachable(drv, old_ip, tries=1):
                    raise IpWriteError("pending_restart")
                raise IpWriteError("verify_failed")
        else:
            self._driver.set_ip(mac, ip, netmask, gateway, permanent)
            if not any(d.mac == mac and d.ip == ip
                       for d in self._driver.identify_all()):
                raise IpWriteError("verify_failed")
        if m:
            m.ip, m.netmask, m.gateway = ip, netmask, gateway
            self._inv.upsert(m)

    def blink(self, mac: str) -> None:
        """Flash the master's LED for ~`blink_seconds` so an operator can
        locate the box, then stop. Repeats the driver's short flash on a
        background thread and returns immediately."""
        m = self._inv.get(mac)
        if m and m.kind == "remote_io" and self._io_lookup is not None:
            drv = self._io_lookup(m.driver)
            flash = lambda: drv.blink(m.ip)
        else:
            flash = lambda: self._driver.blink(mac)

        seconds = self._blink_seconds

        def _run():
            end = time.monotonic() + seconds
            while True:
                try:
                    flash()
                except Exception:
                    return
                if time.monotonic() >= end:
                    return
                time.sleep(0.5)

        self._blink_runner(_run)


class AddByIpError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class AddByIpService:
    """Identify a device by IP over its management API and store it,
    for devices that don't answer DCP (remote-IO modules, some masters)."""

    def __init__(self, catalog: Catalog, inventory: Inventory, drivers: list):
        self._catalog = catalog
        self._inv = inventory
        self._drivers = drivers

    def add(self, ip: str) -> Master:
        info = None
        for drv in self._drivers:
            try:
                info = drv.identify(ip)
                break
            except Exception:
                continue
        if info is None:
            raise AddByIpError("unreachable")

        dev = RawDevice(mac=info["mac"], ip=ip,
                        type_string=info.get("type_string", ""),
                        source="add_by_ip")
        c = classify(dev, self._catalog)
        now = datetime.now(timezone.utc).isoformat()
        if c.classification == Classification.UNKNOWN:
            # Self-describing driver fallback: if identify() names its own
            # driver (e.g. an OPC-UA-only master not in the catalog), trust it.
            hint_driver = info.get("driver")
            if not hint_driver:
                raise AddByIpError("unrecognized")
            m = Master(mac=dev.mac, classification=Classification.LIKELY_MASTER.value,
                       brand=info.get("vendor", ""), model=info.get("type_string", ""),
                       driver=hint_driver, kind=info.get("kind", "iolink_master"),
                       interface_role="single",
                       ip=ip, port_count=info.get("port_count") or 0,
                       online=True, last_seen=now)
            self._inv.upsert(m)
            return m
        m = Master(mac=dev.mac, classification=c.classification.value,
                   brand=c.brand, model=c.model, driver=c.driver,
                   kind=c.kind, interface_role=c.interface_role,
                   ip=ip, port_count=c.port_count or 0,
                   online=True, last_seen=now)
        self._inv.upsert(m)
        return m
