from typing import List

from iolink.models import RawDevice


class DcpDriver:
    """Thin wrapper over pnio_dcp. The send_ip is the edge NIC's own IP."""

    def __init__(self, send_ip: str):
        from pnio_dcp import DCP
        self._dcp = DCP(send_ip)

    def identify_all(self) -> List[RawDevice]:
        out: List[RawDevice] = []
        for d in self._dcp.identify_all():
            out.append(RawDevice(
                mac=d.MAC,
                ip=getattr(d, "IP", "") or "",
                netmask=getattr(d, "Netmask", "") or "",
                gateway=getattr(d, "Gateway", "") or "",
                name=getattr(d, "name_of_station", "") or "",
                type_string=getattr(d, "family", "") or "",
                source="dcp",
            ))
        return out

    def set_ip(self, mac, ip, netmask, gateway, permanent=True) -> None:
        device = next(d for d in self._dcp.identify_all() if d.MAC == mac)
        self._dcp.set_ip_address(device, [ip, netmask, gateway], store_permanent=permanent)

    def blink(self, mac) -> None:
        device = next(d for d in self._dcp.identify_all() if d.MAC == mac)
        self._dcp.blink(device)
