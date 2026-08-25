from typing import List, Optional

from iolink.models import PortInfo


class GenericDriver:
    """Best-effort driver for standard-ish IO-Link master REST.
    Writes the IO-Link Application-Specific Tag as the port name."""

    def __init__(self, client=None):
        self._client = client

    def _do(self, method, url, **kw):
        if self._client is not None:
            r = getattr(self._client, method)(url, **kw)
            r.raise_for_status()
            return r
        import httpx
        with httpx.Client(timeout=5) as c:
            r = getattr(c, method)(url, **kw)
            r.raise_for_status()
            return r

    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False, "can_write_mode": True,
                "name_readback": True}

    def probe(self, ip: str) -> Optional[int]:
        try:
            return len(self.read_ports(ip))
        except Exception:
            return None

    def read_ports(self, ip: str) -> List[PortInfo]:
        r = self._do("get", f"http://{ip}/iolink/ports")
        out = []
        for row in r.json():
            out.append(PortInfo(
                port=int(row.get("port")),
                connected_device=row.get("device", "") or "",
                mode=row.get("mode", "") or "",
                name=row.get("tag", "") or "",
            ))
        return out

    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        self._do("put", f"http://{ip}/iolink/ports/{port}/tag", json={"tag": name})
        return True

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        raise NotImplementedError("generic driver cannot write unit")

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        self._do("put", f"http://{ip}/iolink/ports/{port}/mode", json={"mode": mode})
