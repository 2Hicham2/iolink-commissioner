"""Expert-mode acyclic parameter access.

Every guard here is server-side on purpose: a check that only exists in the
frontend is not a guard, and this endpoint writes to live equipment.
"""
from iolink import isdu
from iolink.inventory import Inventory


class IsduError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class IsduService:
    def __init__(self, inventory: Inventory, driver_lookup):
        self._inv = inventory
        self._lookup = driver_lookup

    def _driver(self, mac: str, need_write: bool):
        m = self._inv.get(mac)
        if m is None:
            raise IsduError("not_found")
        if not m.ip:
            raise IsduError("no_ip")
        drv = self._lookup(m.driver, m.ip)
        cap = "can_write_isdu" if need_write else "can_read_isdu"
        if not drv.capabilities().get(cap):
            raise IsduError("isdu_unsupported")
        return m, drv

    def read(self, mac: str, port: int, index: int, subindex: int = 0) -> dict:
        m, drv = self._driver(mac, need_write=False)
        raw = drv.read_isdu(m.ip, port, index, subindex)
        return {"index": index, "subindex": subindex,
                "value": isdu.bytes_to_hex(raw),
                "text": isdu.decode_string(raw),
                "uint": isdu.decode_uint(raw)}

    def write(self, mac: str, port: int, index: int, subindex: int,
              value_hex: str, confirm_hex: str) -> dict:
        # Order matters: reject on cheap, local grounds before touching a device.
        if index == isdu.SYSTEM_COMMAND:
            # Writing here can factory-reset a running sensor. Blocked until a
            # concrete use case justifies unblocking it.
            raise IsduError("isdu_index_forbidden")
        if value_hex.strip().upper() != confirm_hex.strip().upper():
            raise IsduError("isdu_confirm_mismatch")
        try:
            raw = isdu.hex_to_bytes(value_hex.strip())
        except ValueError:
            raise IsduError("isdu_bad_hex")

        m, drv = self._driver(mac, need_write=True)
        drv.write_isdu(m.ip, port, index, subindex, raw)

        # A 200 on the write proves the master accepted the frame, not that the
        # sensor stored the value. Only a read-back does.
        try:
            back = drv.read_isdu(m.ip, port, index, subindex)
            readback = isdu.bytes_to_hex(back)
            status = "ok" if readback == isdu.bytes_to_hex(raw) else "differs"
        except Exception:
            readback, status = None, "unsupported"
        return {"index": index, "subindex": subindex,
                "written": isdu.bytes_to_hex(raw),
                "readback": readback, "readback_status": status}
