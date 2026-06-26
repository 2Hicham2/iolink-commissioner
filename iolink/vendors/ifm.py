import binascii
from typing import List, Optional

from iolink.models import PortInfo


class IfmDriver:
    """Thin wrapper over the ifm IoT-core JSON-RPC API."""

    def __init__(self, client=None):
        self._client = client

    def _c(self):
        if self._client is not None:
            return self._client
        import httpx
        return httpx.Client(timeout=5)

    def _req(self, ip: str, adr: str, data=None) -> dict:
        body = {"code": "request", "cid": -1, "adr": adr}
        if data is not None:
            body["data"] = data
        r = self._c().post(f"http://{ip}/", json=body)
        r.raise_for_status()
        return r.json()

    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False}

    def probe(self, ip: str) -> Optional[int]:
        try:
            return self._count(ip)
        except Exception:
            return None

    def _count(self, ip: str) -> int:
        res = self._req(ip, "/iolinkmaster/numberofports/getdata")
        return int(res["data"]["value"])

    def read_ports(self, ip: str) -> List[PortInfo]:
        n = self._count(ip)
        ports = []
        for i in range(1, n + 1):
            name = self._req(
                ip, f"/iolinkmaster/port[{i}]/iolinkdevice/productname/getdata"
            )["data"]["value"] or ""
            mode = self._req(
                ip, f"/iolinkmaster/port[{i}]/mode/getdata"
            )["data"]["value"]
            ports.append(PortInfo(port=i, connected_device=name,
                                  mode="IO-Link" if name else str(mode)))
        return ports

    def write_port_name(self, ip: str, port: int, name: str) -> None:
        hexval = binascii.hexlify(name.encode("utf-8")).decode("ascii").upper()
        self._req(
            ip,
            f"/iolinkmaster/port[{port}]/iolinkdevice/iolwriteacyclic/setdata",
            data={"index": 24, "subindex": 0, "value": hexval},
        )

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        raise NotImplementedError("ifm unit derives from IODD; not writable")
