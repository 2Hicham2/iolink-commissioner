from typing import List, Optional, Protocol

from iolink.models import PortInfo


class VendorDriver(Protocol):
    def capabilities(self) -> dict:
        ...

    def probe(self, ip: str) -> Optional[int]:
        ...

    def read_ports(self, ip: str) -> List[PortInfo]:
        ...

    def write_port_name(self, ip: str, port: int, name: str) -> None:
        ...

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        ...

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        ...


class DriverError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


def iot_request(ip: str, adr: str, data=None, client=None, timeout: int = 10,
                retries: int = 2) -> dict:
    """POST one ifm IoT-Core JSON-RPC request. Raises DriverError on an
    explicit non-200 JSON code (mocks without a code field are treated as ok)
    and on transport failures (timeout, unreachable device). Transport errors
    are retried (setdata is idempotent, so a dropped packet is safe to resend)."""
    import time as _time

    import httpx

    body = {"code": "request", "cid": -1, "adr": adr}
    if data is not None:
        body["data"] = data

    def _do(c):
        r = c.post(f"http://{ip}/", json=body)
        r.raise_for_status()
        return r.json()

    for attempt in range(retries + 1):
        try:
            if client is not None:
                res = _do(client)
            else:
                with httpx.Client(timeout=timeout) as c:
                    res = _do(c)
            break
        except httpx.HTTPError as exc:
            if attempt == retries:
                raise DriverError(f"unreachable_{type(exc).__name__.lower()}") from exc
            _time.sleep(0.3 * (attempt + 1))
    code = res.get("code")
    if code is not None and code != 200:
        raise DriverError(f"iot_{code}")
    return res
