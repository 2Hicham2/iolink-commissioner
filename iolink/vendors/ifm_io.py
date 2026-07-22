import time
from typing import List, Optional

from iolink.models import PortInfo
from iolink.vendors.base import iot_request, DriverError

_MAX_PORTS = 16


class IfmIoDriver:
    """ifm Remote-I/O (digital-input) module over the IoT-Core JSON API.
    Channels are pins pin4 and pin2 on each physical M12 port."""

    def __init__(self, client=None):
        self._client = client

    def _req(self, ip: str, adr: str, data=None) -> dict:
        return iot_request(ip, adr, data=data, client=self._client)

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

    def read_ports(self, ip: str) -> List[PortInfo]:
        n = self._port_count(ip)
        out = []
        for phys in range(1, n + 1):
            for pin in self._PINS:
                di = self._get(ip, phys, pin, "digital_input")
                inv = self._get(ip, phys, pin, "invert")
                deb = self._get(ip, phys, pin, "debounce_time")
                ht = self._get(ip, phys, pin, "hold_time")
                hl = self._get(ip, phys, pin, "hold_level")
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
        base = "/fieldbussetup/network"
        self._req(ip, f"{base}/ipaddress/setdata", data={"newvalue": new_ip})
        self._req(ip, f"{base}/subnetmask/setdata", data={"newvalue": netmask})
        if gateway:
            self._req(ip, f"{base}/ipdefaultgateway/setdata",
                      data={"newvalue": gateway})
        self._req(ip, f"{base}/setblock")

    def blink(self, ip: str, pulses: int = 6, interval: float = 0.5) -> None:
        # ifm IoT-Core "signal" service flashes the module status LED. One call
        # is too brief to notice, so fire a short burst for a visible locate.
        for i in range(max(1, pulses)):
            self._req(ip, "/firmware/signal")
            if i < pulses - 1:
                time.sleep(interval)
