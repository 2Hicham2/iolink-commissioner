from dataclasses import asdict

from iolink.inventory import Inventory
from iolink.models import Port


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
        driver = self._lookup(m.driver)
        stored = {p.port: p for p in self._inv.list_ports(mac)}
        live = driver.read_ports(m.ip)
        ports = []
        for pi in live:
            s = stored.get(pi.port)
            p = Port(master_mac=mac, port=pi.port,
                     connected_device=pi.connected_device, mode=pi.mode,
                     name=s.name if s else pi.name,
                     unit=s.unit if s else pi.unit,
                     name_written=s.name_written if s else False,
                     unit_written=s.unit_written if s else False)
            self._inv.upsert_port(p)
            ports.append(asdict(p))
        return {"driver": m.driver, "capabilities": driver.capabilities(),
                "ports": ports}

    def set_port(self, mac: str, port: int, name: str, unit: str,
                 mode: str = "") -> dict:
        m = self._master(mac)
        driver = self._lookup(m.driver)
        caps = driver.capabilities()
        driver.write_port_name(m.ip, port, name)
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
        if got is None or got.name != name:
            raise PortError("verify_failed")
        existing = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        self._inv.upsert_port(Port(
            master_mac=mac, port=port,
            connected_device=existing.connected_device if existing else "",
            mode=mode or (existing.mode if existing else ""),
            name=name, unit=unit, name_written=True, unit_written=unit_written))
        return {"ok": True, "unit_written": unit_written, "mode_written": mode_written}
