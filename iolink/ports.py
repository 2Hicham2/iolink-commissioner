import logging
from dataclasses import asdict

from iolink.inventory import Inventory
from iolink.models import Port
from iolink.vendors.base import DriverError

logger = logging.getLogger(__name__)


class PortError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class PortService:
    def __init__(self, inventory: Inventory, driver_lookup):
        self._inv = inventory
        self._lookup = driver_lookup

    def _master(self, mac: str):
        m = self._inv.get(mac)
        if m is None:
            raise PortError("not_found")
        if not m.ip:
            raise PortError("no_ip")
        return m

    def read_ports(self, mac: str) -> dict:
        m = self._master(mac)
        driver = self._lookup(m.driver, m.ip)
        try:
            live = driver.read_ports(m.ip)
        except DriverError as exc:
            reason = ("unreachable" if exc.status.startswith("unreachable")
                      else "no_selfdescribing_interface")
            # The caller only sees the coarse reason, so keep the driver's real
            # status here — otherwise a genuine fault on a master that DOES
            # speak IoT-Core is indistinguishable from a fieldbus-only master.
            logger.warning("ports unavailable for %s (driver=%s): %s",
                           mac, m.driver, exc.status)
            return {"driver": m.driver, "capabilities": {},
                    "configurable": False, "reason": reason, "ports": []}
        stored = {p.port: p for p in self._inv.list_ports(mac)}
        ports = []
        for pi in live:
            s = stored.get(pi.port)
            p = Port(master_mac=mac, port=pi.port,
                     connected_device=pi.connected_device, mode=pi.mode,
                     name=s.name if s else pi.name,
                     unit=s.unit if s else pi.unit,
                     name_written=s.name_written if s else False,
                     unit_written=s.unit_written if s else False,
                     value=pi.value, invert=pi.invert, debounce_ms=pi.debounce_ms,
                     hold_time_ms=pi.hold_time_ms, hold_level=pi.hold_level,
                     pin=pi.pin, phys_port=pi.phys_port,
                     # Identity is cached, not live: a port read must not
                     # silently wipe the baseline that swap detection needs.
                     vendor_id=s.vendor_id if s else None,
                     device_id=s.device_id if s else None,
                     vendor_name=s.vendor_name if s else "",
                     product_name=s.product_name if s else "",
                     serial=s.serial if s else "",
                     hw_rev=s.hw_rev if s else "",
                     fw_rev=s.fw_rev if s else "",
                     identity_read_at=s.identity_read_at if s else "",
                     identity_confirmed_at=s.identity_confirmed_at if s else "")
            self._inv.upsert_port(p)
            ports.append(asdict(p))
        return {"driver": m.driver, "capabilities": driver.capabilities(),
                "configurable": True, "ports": ports}

    def set_port(self, mac: str, port: int, name: str, unit: str,
                 mode: str = "", settings: dict | None = None) -> dict:
        m = self._master(mac)
        driver = self._lookup(m.driver, m.ip)
        caps = driver.capabilities()
        settings = settings or {}

        if caps.get("kind") == "remote_io":
            if settings:
                driver.write_channel(m.ip, port, settings)
            driver.write_port_name(m.ip, port, name)  # app-label no-op on device
            live = {p.port: p for p in driver.read_ports(m.ip)}
            got = live.get(port)
            if got is None:
                raise PortError("verify_failed")
            for key, val in settings.items():
                if val is not None and getattr(got, key, None) != val:
                    raise PortError("verify_failed")
            existing = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
            self._inv.upsert_port(Port(
                master_mac=mac, port=port, pin=got.pin, phys_port=got.phys_port,
                value=got.value, invert=got.invert, debounce_ms=got.debounce_ms,
                hold_time_ms=got.hold_time_ms, hold_level=got.hold_level,
                name=name, name_written=True,
                connected_device=existing.connected_device if existing else ""))
            return {"ok": True, "kind": "remote_io"}

        # --- IO-Link master path ---
        name_written = bool(driver.write_port_name(m.ip, port, name))
        unit_written = False
        if unit and caps.get("can_write_unit"):
            driver.write_port_unit(m.ip, port, unit)
            unit_written = True
        mode_written = False
        if mode and caps.get("can_write_mode"):
            driver.write_port_mode(m.ip, port, mode)
            mode_written = True
        live = {p.port: p for p in driver.read_ports(m.ip)}
        got = live.get(port)
        if got is None:
            raise PortError("verify_failed")
        # Only drivers whose read_ports echoes the port name back can verify it.
        # Gate on name_written too: a soft-failed write (e.g. empty port -> 503)
        # keeps the app-side label and must not raise.
        if name_written and caps.get("name_readback") and got.name != name:
            raise PortError("verify_failed")
        existing = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        self._inv.upsert_port(Port(
            master_mac=mac, port=port,
            connected_device=existing.connected_device if existing else "",
            mode=mode or (existing.mode if existing else ""),
            name=name, unit=unit, name_written=name_written, unit_written=unit_written))
        return {"ok": True, "name_written": name_written,
                "unit_written": unit_written, "mode_written": mode_written}
