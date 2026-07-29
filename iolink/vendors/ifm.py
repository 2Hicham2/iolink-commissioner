from typing import List, Optional

from iolink import isdu
from iolink.models import PortInfo

# ifm IoT-core port mode numeric values
_MODE_TO_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}
_INT_TO_MODE = {v: k for k, v in _MODE_TO_INT.items()}


class IfmDriver:
    """Thin wrapper over the ifm IoT-core JSON-RPC API."""

    def __init__(self, client=None):
        self._client = client

    def _req(self, ip: str, adr: str, data=None) -> dict:
        from iolink.vendors.base import iot_request
        return iot_request(ip, adr, data=data, client=self._client)

    def capabilities(self) -> dict:
        return {"can_write_name": True, "can_write_unit": False, "can_write_mode": True,
                "name_readback": True, "can_read_isdu": True, "can_write_isdu": True,
                "can_read_pdin": True}

    def read_isdu(self, ip: str, port: int, index: int, subindex: int = 0) -> bytes:
        res = self._req(
            ip, f"/iolinkmaster/port[{port}]/iolinkdevice/iolreadacyclic/getdata",
            data={"index": index, "subindex": subindex})
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def read_process_data(self, ip, port) -> bytes:
        """The port's cyclic input data. Empty bytes when nothing is plugged in."""
        from iolink.vendors.base import DriverError
        try:
            res = self._req(ip, f"/iolinkmaster/port[{port}]/iolinkdevice/pdin/getdata")
        except DriverError as exc:
            if exc.status == "iot_503":
                return b""             # no IO-Link device connected on this port
            raise
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def write_isdu(self, ip: str, port: int, index: int, subindex: int,
                   raw: bytes) -> None:
        self._req(
            ip, f"/iolinkmaster/port[{port}]/iolinkdevice/iolwriteacyclic/setdata",
            data={"index": index, "subindex": subindex,
                  "value": isdu.bytes_to_hex(raw)})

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
            tag = isdu.decode_string(
                self.read_isdu(ip, i, isdu.APPLICATION_SPECIFIC_TAG))
            try:
                mode_label = _INT_TO_MODE.get(int(mode), str(mode))
            except (TypeError, ValueError):
                mode_label = str(mode)
            ports.append(PortInfo(port=i, connected_device=name_dev,
                                  mode=mode_label, name=tag))
        return ports

    def write_port_name(self, ip: str, port: int, name: str) -> bool:
        self.write_isdu(ip, port, isdu.APPLICATION_SPECIFIC_TAG, 0,
                        isdu.encode_string(name))
        return True

    def write_port_unit(self, ip: str, port: int, unit: str) -> None:
        raise NotImplementedError("ifm unit derives from IODD; not writable")

    def write_port_mode(self, ip: str, port: int, mode: str) -> None:
        value = _MODE_TO_INT.get(mode)
        if value is None:
            raise ValueError(f"unknown port mode: {mode}")
        self._req(ip, f"/iolinkmaster/port[{port}]/mode/setdata",
                  data={"value": value})
