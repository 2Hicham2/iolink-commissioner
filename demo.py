"""Local demo runner — runs the app on any machine WITHOUT IO-Link hardware.

Uses fake discovery + fake vendor drivers seeded with sample masters/ports, so you
can click around the real UI. For real hardware use `python -m iolink` on the edge
box (set IOLINK_NIC_IP to the edge's IP on the masters' segment).

    python demo.py        # then open http://127.0.0.1:8099
"""
import math
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import uvicorn
from fastapi.staticfiles import StaticFiles

from iolink.api import create_app
from iolink.catalog import Catalog
from iolink.inventory import Inventory
from iolink.models import IoLinkEvent, Master, Port, PortInfo, RawDevice
from iolink.services import DiscoveryService


# ip -> number of IO-Link ports the fake master exposes (4 / 6 / 8 / 16)
PORTS_BY_IP = {
    "192.168.1.11": 4,
    "192.168.1.12": 6,
    "192.168.1.13": 8,
    "192.168.1.14": 16,
}


def _devices():
    return [
        RawDevice(mac="00:02:01:00:00:AA", type_string="AL1320",
                  ip="192.168.1.11", name="master-lig01-01"),   # ifm, 4 ports
        RawDevice(mac="00:0e:8c:00:00:BB", type_string="BNI0006",
                  ip="192.168.1.12", name="master-lig01-02"),   # Balluff, 6 ports
        RawDevice(mac="00:02:01:00:00:CC", vendor_id=302, device_id=1026,
                  type_string="AL1350", ip="192.168.1.13", name="master-lig02-01"),  # ifm, 8 ports
        RawDevice(mac="00:07:46:00:00:DD", type_string="TBEN-L16",
                  ip="192.168.1.14", name="master-lig02-02"),   # Turck, 16 ports
    ]


# The fake remote-IO module. DCP-style discovery (scan) only adds masters —
# real modules arrive via the IoT-Core sweep path — so the demo seeds it
# straight into the inventory. driver_lookup routes its IP to FakeRemoteIo.
MODULE_MAC = "00:02:01:70:15:5b"
MODULE_IP = "192.168.1.20"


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


# Identity of the fake sensors, per port. Mirrors what a real master reports
# through its iolinkdevice leaves, so the demo exercises the identity UI.
DEMO_SENSORS = {
    1: {"vendorid": 310, "deviceid": 1074, "productname": "TA2105",
        "serialnumber": "000224320402"},
    # deviceid 399 is the REAL ifm PN7070, so the sample IODD in
    # docs/iodd-samples resolves for this port and the parameter form has
    # genuine menus to render instead of an invented one.
    2: {"vendorid": 310, "deviceid": 399, "productname": "PN7070",
        "serialnumber": "000891447120"},
}


class FakeVendor:
    def __init__(self):
        self._names = {}
        self._modes = {}
        # Acyclic parameter store, keyed (port, index). Seeded with the standard
        # identity indices a real device answers.
        self._isdu = {}
        for port, info in DEMO_SENSORS.items():
            self._isdu[(port, 0x10)] = b"ifm electronic"
            self._isdu[(port, 0x12)] = info["productname"].encode()
            self._isdu[(port, 0x15)] = info["serialnumber"].encode()
            self._isdu[(port, 0x16)] = b"AA"
            self._isdu[(port, 0x17)] = b"1.4.0"
        # The PN7070 gates every menu on index 551, its unit selection: 0 MPa,
        # 1 bar, 2 psi. Leaving it unset shows all three variants at once, which
        # is what the IODD condition handling exists to prevent.
        self._isdu[(2, 551)] = b"\x01"

    def capabilities(self):
        return {"can_write_name": True, "can_write_unit": False,
                "can_write_mode": True, "can_read_isdu": True,
                "can_write_isdu": True, "can_read_pdin": True}

    def read_leaf(self, ip, port, leaf):
        info = DEMO_SENSORS.get(port)
        if info is None:
            return None
        if leaf == "serialnumber":
            # Served from the mutable ISDU store so writing index 21 in the
            # expert panel simulates swapping the physical sensor.
            return self._isdu.get((port, 0x15), b"").decode() or None
        return info.get(leaf)

    def read_isdu(self, ip, port, index, subindex=0):
        return self._isdu.get((port, index), b"")

    def write_isdu(self, ip, port, index, subindex, raw):
        self._isdu[(port, index)] = raw

    def read_ports(self, ip):
        n = PORTS_BY_IP.get(ip, 8)
        devs = {1: "TA2105 température", 2: "PN7070 pression"}
        ports = []
        for i in range(1, n + 1):
            mode = self._modes.get((ip, i),
                                   "IO-Link" if i in devs else "Disabled")
            # A DI port shows a live, slowly toggling High/Low so the digital
            # collection path has something visibly changing to forward — the
            # counterpart to the analog pressure sweep. Phase-shifted per port
            # so several DI ports don't switch in lockstep.
            value = ""
            if mode == "DI":
                value = "High" if int(time.monotonic() / 3 + i) % 2 == 0 else "Low"
            ports.append(PortInfo(
                port=i, connected_device=devs.get(i, ""), mode=mode,
                name=self._names.get((ip, i), ""), value=value))
        return ports

    def read_events(self, ip, port):
        # The PN7070 (port 2) raises an over-temperature event that toggles ~every
        # 4 s, so the IO-Link event -> SIGMA alert path (appear -> raise a real
        # alert, disappear -> re-arm) is visible quickly. Other ports: no events.
        if port != 2:
            return []
        if int(time.monotonic() / 4) % 2 == 0:
            return [IoLinkEvent(code=0x4000, type="Error")]
        return []

    def write_port_mode(self, ip, port, mode):
        self._modes[(ip, port)] = mode

    def write_port_name(self, ip, port, name):
        self._names[(ip, port)] = name

    def write_port_unit(self, ip, port, unit):
        raise NotImplementedError

    def read_process_data(self, ip, port):
        # Only port 2 has an IODD (the real PN7070); every other port,
        # including port 1's TA2105, has nothing to decode process data with.
        if port != 2:
            return b""
        # Sweep smoothly over the sensor's declared 0..420 range so the UI
        # visibly updates, instead of jittering randomly like a flaky reading.
        t = time.monotonic()
        measurement = int(210 + 210 * math.sin(t / 5))
        out1 = 1 if measurement > 300 else 0
        out2 = 1 if measurement > 380 else 0
        bits = (out2 << 1) | out1
        # The PN7070 packs a 14-bit measurement above 2 status bits (OUT2 then
        # OUT1) into one 16-bit process data word.
        word = (measurement << 2) | bits
        return word.to_bytes(2, "big")


class FakeRemoteIo:
    """A fake ifm AL4042 remote-IO module: 16 DI channels (pin4/pin2 on each of
    8 physical ports). A few read High on a slow, phase-shifted toggle so the
    collector has live values to forward, and channel settings/names round-trip."""

    def __init__(self):
        self._names = {}        # channel -> name
        self._settings = {}     # channel -> {invert, debounce_ms, hold_time_ms, hold_level}

    def capabilities(self):
        return {"kind": "remote_io", "can_write_name": True,
                "can_write_unit": False, "can_write_mode": False,
                "can_write_invert": True, "can_write_debounce": True,
                "can_write_hold": True, "can_write_ip": True,
                "name_readback": False}

    def read_ports(self, ip):
        out = []
        ch = 0
        for phys in range(1, 9):
            for pin in ("pin4", "pin2"):
                ch += 1
                s = self._settings.get(ch, {})
                value = "High" if int(time.monotonic() / 4 + ch) % 3 == 0 else "Low"
                out.append(PortInfo(
                    port=ch, phys_port=phys, pin=pin, value=value,
                    name=self._names.get(ch, ""),
                    invert=bool(s.get("invert", False)),
                    debounce_ms=int(s.get("debounce_ms", 0)),
                    hold_time_ms=int(s.get("hold_time_ms", 0)),
                    hold_level=s.get("hold_level", "low")))
        return out

    def write_channel(self, ip, channel, settings):
        self._settings.setdefault(channel, {}).update(
            {k: v for k, v in (settings or {}).items() if v is not None})

    def write_port_name(self, ip, port, name):
        self._names[port] = name
        return False   # a remote-IO channel name is an app label, not device-written

    def read_events(self, ip, port):
        return []

    def probe(self, ip):
        return 8

    def identify(self, ip):
        return {"mac": "00:02:01:70:15:5b", "product_code": "AL4042",
                "vendor": "ifm electronic", "type_string": "AL4042", "port_count": 8}


def build_app():
    db = os.path.join(tempfile.gettempdir(), "iolink_demo.db")
    if os.path.exists(db):
        os.remove(db)
    vendor = FakeVendor()
    rio = FakeRemoteIo()
    app = create_app(FakeDiscovery(), db_path=db, edge_subnet="192.168.1.0/24",
                     driver_lookup=lambda name, ip=None: rio if ip == MODULE_IP else vendor)

    @app.on_event("startup")
    def _seed():
        DiscoveryService(FakeDiscovery(), Catalog.load_default(), Inventory(db)).scan()
        # Seed the remote-IO module directly (scan is master-only).
        Inventory(db).upsert(Master(
            mac=MODULE_MAC, classification="confirmed_master", brand="ifm",
            model="AL4042", driver="auto", ip=MODULE_IP, name="module-lig01-01",
            port_count=8, kind="remote_io"))
        Inventory(db).upsert_port(Port(
            master_mac="00:02:01:00:00:AA", port=1,
            connected_device="TA2105 température", mode="IO-Link",
            name="Température convoyeur", unit="°C",
            name_written=True, unit_written=False))

    @app.middleware("http")
    async def _no_cache_html(request, call_next):
        # Keep index.html fresh so a rebuild is always picked up; the hashed
        # JS/CSS assets stay cacheable. Mirrors serve_local.py.
        resp = await call_next(request)
        if resp.headers.get("content-type", "").startswith("text/html"):
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp

    app.mount("/", StaticFiles(directory=os.path.join(ROOT, "served"), html=True),
              name="web")
    return app


if __name__ == "__main__":
    uvicorn.run(build_app(), host="127.0.0.1", port=8099, log_level="warning")
