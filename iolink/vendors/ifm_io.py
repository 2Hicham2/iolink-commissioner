import time
from typing import List, Optional

from iolink.models import PortInfo
from iolink.vendors.base import iot_request, DriverError, address_write, ADDR_WRITE

_MAX_PORTS = 16


class IfmIoDriver:
    """ifm Remote-I/O (digital-input) module over the IoT-Core JSON API.
    Channels are pins pin4 and pin2 on each physical M12 port."""

    def __init__(self, client=None):
        self._client = client

    def _req(self, ip: str, adr: str, data=None, **kw) -> dict:
        return iot_request(ip, adr, data=data, client=self._client, **kw)

    def capabilities(self) -> dict:
        return {"kind": "remote_io", "can_write_name": True,
                "can_write_unit": False, "can_write_mode": False,
                "can_write_invert": True, "can_write_debounce": True,
                "can_write_hold": True, "can_write_ip": True,
                "name_readback": False}

    def _port_count(self, ip: str) -> int:
        n = 0
        for i in range(1, 9):
            try:
                self._req(ip, f"/io/port[{i}]/pin4/digital_input/getdata")
            except DriverError:
                break
            n = i
        return n

    def probe(self, ip: str) -> Optional[int]:
        try:
            n = self._port_count(ip)
            return n or None
        except Exception:
            return None

    def identify(self, ip: str) -> dict:
        product = self._req(ip, "/deviceinfo/productcode/getdata")["data"]["value"]
        vendor = self._req(ip, "/deviceinfo/vendor/getdata")["data"]["value"]
        return {"mac": self._mac(ip), "product_code": product, "vendor": vendor,
                "type_string": product, "port_count": self._port_count(ip)}

    def _mac(self, ip: str) -> str:
        # Prefer the IoT bridge (br0) MAC — the interface we actually reached —
        # over the fieldbus MAC, and normalize case, so an add-by-IP entry keys
        # to the SAME MAC as DCP discovery instead of duplicating the row.
        for path in ("/network/br0/macaddress/getdata",
                     "/fieldbussetup/network/macaddress/getdata"):
            try:
                v = self._req(ip, path)["data"]["value"]
                if v:
                    return v.lower()
            except DriverError:
                continue
        return ""

    _PINS = ("pin4", "pin2")

    @staticmethod
    def _channel(phys: int, pin: str) -> int:
        return (phys - 1) * 2 + (1 if pin == "pin4" else 2)

    @staticmethod
    def _phys_pin(channel: int):
        phys = (channel - 1) // 2 + 1
        pin = "pin4" if (channel - 1) % 2 == 0 else "pin2"
        return phys, pin

    def _get(self, ip, phys, pin, leaf):
        return self._req(ip, f"/io/port[{phys}]/{pin}/{leaf}/getdata")["data"]["value"]

    # The five per-channel leaves a full read needs. Read together in one
    # getdatamulti request rather than one round-trip each.
    _LEAVES = ("digital_input", "invert", "debounce_time", "hold_time", "hold_level")

    def _get_multi(self, ip: str, addrs) -> dict:
        """Fetch many datapoints in ONE `getdatamulti` request → {addr: value}.
        Only datapoints the device answered 200 for are returned; addresses it
        omits (a physical port the module doesn't have) are simply absent, so a
        caller can probe an over-range and read off which ports exist.

        This replaces one HTTP round-trip per leaf (~80 for a full 16-channel
        read, ~14 s on the wire, done every collect sweep) with a single request
        the AL4042 answers in ~0.5 s — which also stops the collector saturating
        the module's small HTTP server, the reason the config page read as
        'unreachable'."""
        res = self._req(ip, "/getdatamulti", data={"datatosend": list(addrs)})
        data = res.get("data") or {}
        return {a: item.get("data") for a, item in data.items()
                if isinstance(item, dict) and item.get("code") == 200}

    def read_ports(self, ip: str) -> List[PortInfo]:
        # One batch over every possible physical port; the device answers only
        # the ports it actually has, so no separate (sequential) port count is
        # needed on the hot read path — a port exists iff its input came back.
        max_phys = _MAX_PORTS // 2
        addrs = [f"/io/port[{phys}]/{pin}/{leaf}"
                 for phys in range(1, max_phys + 1)
                 for pin in self._PINS
                 for leaf in self._LEAVES]
        vals = self._get_multi(ip, addrs)
        out = []
        for phys in range(1, max_phys + 1):
            if f"/io/port[{phys}]/pin4/digital_input" not in vals:
                continue                     # a port the module doesn't have
            for pin in self._PINS:
                base = f"/io/port[{phys}]/{pin}"
                di = vals.get(f"{base}/digital_input", 0)
                inv = vals.get(f"{base}/invert", 0)
                deb = vals.get(f"{base}/debounce_time", 0)
                ht = vals.get(f"{base}/hold_time", 0)
                hl = vals.get(f"{base}/hold_level", 0)
                out.append(PortInfo(
                    port=self._channel(phys, pin), phys_port=phys, pin=pin,
                    value="High" if int(di) == 1 else "Low",
                    invert=bool(int(inv)), debounce_ms=int(deb),
                    hold_time_ms=int(ht),
                    hold_level="high" if int(hl) == 1 else "low"))
        return out

    _SETTABLE = {"invert": "invert", "debounce_ms": "debounce_time",
                 "hold_time_ms": "hold_time", "hold_level": "hold_level"}

    def _set(self, ip, phys, pin, leaf, value):
        self._req(ip, f"/io/port[{phys}]/{pin}/{leaf}/setdata",
                  data={"newvalue": value})

    def write_channel(self, ip: str, channel: int, settings: dict) -> None:
        phys, pin = self._phys_pin(channel)
        for key, leaf in self._SETTABLE.items():
            if key not in settings or settings[key] is None:
                continue
            v = settings[key]
            if key == "invert":
                v = 1 if v else 0
            elif key == "hold_level":
                v = 1 if str(v).lower() == "high" else 0
            else:
                v = int(v)
            self._set(ip, phys, pin, leaf, v)

    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        # DI channels have no per-channel device tag; name is stored app-side.
        return False

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        raise NotImplementedError("remote_io channels have no engineering unit")

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        raise NotImplementedError("remote_io ports have no IO-Link mode")

    def set_ip(self, ip: str, new_ip: str, netmask: str = "255.255.255.0",
               gateway: str = "", permanent: bool = True) -> None:
        # fieldbussetup/network is a BLOCK parameter. Writing its leaves one at a
        # time is rejected (IoT-Core 400), and so is a partial block — the device
        # requires all four fields in a single setblock. Any field the caller
        # omits is filled from the device's current value so the write can't
        # silently clear it. dhcp is forced to 0 (static): we are assigning a
        # fixed address, and leaving it on DHCP would undo that at next boot.
        base = "/fieldbussetup/network"
        block = {"datatoset": {
            "ipaddress": new_ip,
            "subnetmask": netmask,
            "ipdefaultgateway": gateway or self._current(ip, "ipdefaultgateway"),
            "dhcp": 0,
        }}
        address_write(lambda: self._req(ip, f"{base}/setblock", data=block, **ADDR_WRITE))

    def _current(self, ip: str, leaf: str) -> str:
        """Current value of a fieldbus network leaf, for filling a block write."""
        try:
            return self._req(ip, f"/fieldbussetup/network/{leaf}/getdata")["data"]["value"] or "0.0.0.0"
        except DriverError:
            return "0.0.0.0"

    def is_reachable(self, ip: str) -> bool:
        """Cheap liveness check for polling after an address change. Deliberately
        short and non-retrying: the caller polls, so a slow failure here would
        multiply into minutes."""
        try:
            self._req(ip, "/deviceinfo/productcode/getdata", timeout=2, retries=0)
            return True
        except DriverError:
            return False

    def reboot(self, ip: str) -> None:
        """Restart the device. The fieldbus network block is only *stored* by a
        setblock and applied at boot, so the restart is what actually moves the
        device. The reply is lost by definition — the device is going down."""
        address_write(lambda: self._req(ip, "/firmware/reboot", **ADDR_WRITE))

    def blink(self, ip: str, pulses: int = 6, interval: float = 0.5) -> None:
        # ifm IoT-Core "signal" service flashes the module status LED. One call
        # is too brief to notice, so fire a short burst for a visible locate.
        for i in range(max(1, pulses)):
            self._req(ip, "/firmware/signal")
            if i < pulses - 1:
                time.sleep(interval)
