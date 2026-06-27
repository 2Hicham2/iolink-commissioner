import binascii
from typing import List, Optional

from iolink.models import PortInfo

# ifm IoT-core port mode numeric values
_MODE_TO_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}
_INT_TO_MODE = {v: k for k, v in _MODE_TO_INT.items()}


class IfmDriver:
    """Thin wrapper over the ifm IoT-core JSON-RPC API."""

    def __init__(self, client=None):
        self._client = client

    def _req(self, ip: str, adr: str, data=None) -> dict:
        body = {"code": "request", "cid": -1, "adr": adr}
        if data is not None:
            body["data"] = data
        if self._client is not None:
            r = self._client.post(f"http://{ip}/", json=body)
            r.raise_for_status()
            return r.json()
        import httpx
        with httpx.Client(timeout=5) as c:
            r = c.post(f"http://{ip}/", json=body)
            r.raise_for_status()
            return r.json()

    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False, "can_write_mode": True}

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
            name_dev = self._req(
                ip, f"/iolinkmaster/port[{i}]/iolinkdevice/productname/getdata"
            )["data"]["value"] or ""
            mode = self._req(
                ip, f"/iolinkmaster/port[{i}]/mode/getdata"
            )["data"]["value"]
            tag_res = self._req(
                ip, f"/iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic/getdata",
                data={"index": 24, "subindex": 0},
            )
            hexv = (tag_res.get("data") or {}).get("value") or ""
            try:
                tag = bytes.fromhex(hexv).decode("utf-8") if hexv else ""
            except ValueError:
                tag = ""
            try:
                mode_label = _INT_TO_MODE.get(int(mode), str(mode))
            except (TypeError, ValueError):
                mode_label = str(mode)
            ports.append(PortInfo(port=i, connected_device=name_dev,
                                  mode=mode_label, name=tag))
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

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        value = _MODE_TO_INT.get(mode)
        if value is None:
            raise ValueError(f"unknown port mode: {mode}")
        self._req(ip, f"/iolinkmaster/port[{port}]/mode/setdata",
                  data={"value": value})
