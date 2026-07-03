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
                "can_write_hold": True, "can_write_ip": True}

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
        mac = self._req(ip, "/fieldbussetup/network/macaddress/getdata")["data"]["value"]
        return {"mac": mac, "product_code": product, "vendor": vendor,
                "type_string": product, "port_count": self._port_count(ip)}
