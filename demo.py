"""Local demo runner — runs the app on any machine WITHOUT IO-Link hardware.

Uses fake discovery + fake vendor drivers seeded with sample masters/ports, so you
can click around the real UI. For real hardware use `python -m iolink` on the edge
box (set IOLINK_NIC_IP to the edge's IP on the masters' segment).

    python demo.py        # then open http://127.0.0.1:8099
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import uvicorn
from fastapi.staticfiles import StaticFiles

from iolink.api import create_app
from iolink.catalog import Catalog
from iolink.inventory import Inventory
from iolink.models import Port, PortInfo, RawDevice
from iolink.services import DiscoveryService


def _devices():
    return [
        RawDevice(mac="00:02:01:00:00:AA", vendor_id=302, device_id=1026,
                  ip="192.168.1.11", name="master-lig01-01"),
        RawDevice(mac="00:02:01:00:00:BB", vendor_id=302, device_id=1026,
                  ip="192.168.1.250", name="master-lig01-02"),
        RawDevice(mac="00:02:01:00:00:CC", vendor_id=302, device_id=1026,
                  ip="192.168.1.250", name="master-lig01-03"),
        RawDevice(mac="00:0e:8c:11:22:33", ip="192.168.1.13",
                  type_string="BNI-XYZ", name="master-lig02-01"),
    ]


class FakeDiscovery:
    def __init__(self):
        self._devices = _devices()

    def identify_all(self):
        return list(self._devices)

    def set_ip(self, mac, ip, netmask, gateway, permanent=True):
        for d in self._devices:
            if d.mac == mac:
                d.ip, d.netmask, d.gateway = ip, netmask, gateway

    def blink(self, mac):
        pass


class FakeVendor:
    _names = {1: "Température convoyeur"}

    def capabilities(self):
        return {"can_write_name": True, "can_write_unit": False}

    def read_ports(self, ip):
        devs = {1: "TA2105 température", 2: "PN7070 pression"}
        return [PortInfo(port=i, connected_device=devs.get(i, ""),
                         mode="IO-Link" if i in devs else "disabled",
                         name=FakeVendor._names.get(i, "")) for i in range(1, 9)]

    def write_port_name(self, ip, port, name):
        FakeVendor._names[port] = name

    def write_port_unit(self, ip, port, unit):
        raise NotImplementedError


def build_app():
    db = os.path.join(tempfile.gettempdir(), "iolink_demo.db")
    if os.path.exists(db):
        os.remove(db)
    vendor = FakeVendor()
    app = create_app(FakeDiscovery(), db_path=db, edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda name: vendor)

    @app.on_event("startup")
    def _seed():
        DiscoveryService(FakeDiscovery(), Catalog.load_default(), Inventory(db)).scan()
        Inventory(db).upsert_port(Port(
            master_mac="00:02:01:00:00:AA", port=1,
            connected_device="TA2105 température", mode="IO-Link",
            name="Température convoyeur", unit="°C",
            name_written=True, unit_written=False))

    app.mount("/", StaticFiles(directory=os.path.join(ROOT, "served"), html=True),
              name="web")
    return app


if __name__ == "__main__":
    uvicorn.run(build_app(), host="127.0.0.1", port=8099, log_level="warning")
