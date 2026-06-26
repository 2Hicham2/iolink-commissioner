from typing import List, Optional

from iolink.models import PortInfo


class GenericDriver:
    """Best-effort driver for standard-ish IO-Link master REST.
    Writes the IO-Link Application-Specific Tag as the port name."""

    def __init__(self, client=None):
        self._client = client

    def _c(self):
        if self._client is not None:
            return self._client
        import httpx
        return httpx.Client(timeout=5)

    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False}

    def probe(self, ip: str) -> Optional[int]:
        try:
            return len(self.read_ports(ip))
        except Exception:
            return None

    def read_ports(self, ip: str) -> List[PortInfo]:
        r = self._c().get(f"http://{ip}/iolink/ports")
        r.raise_for_status()
        out = []
        for row in r.json():
            out.append(PortInfo(
                port=int(row.get("port")),
                connected_device=row.get("device", "") or "",
                mode=row.get("mode", "") or "",
            ))
        return out

    def write_port_name(self, ip: str, port: int, name: str) -> None:
        r = self._c().put(f"http://{ip}/iolink/ports/{port}/tag",
                          json={"tag": name})
        r.raise_for_status()

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        raise NotImplementedError("generic driver cannot write unit")
