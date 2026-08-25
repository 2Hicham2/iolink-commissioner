"""Sensor identity: what is physically plugged into each IO-Link port.

Identity is cached in the ports table rather than read on every page load.
The stored copy is not only a cache — it is the baseline that makes sensor-swap
detection possible.
"""
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from iolink import isdu
from iolink.inventory import Inventory
from iolink.models import Port
from iolink.vendors.base import DriverError

logger = logging.getLogger(__name__)

# An IO-Link port with nothing plugged in. Verified on an ifm AL1590 2026-07-29:
# every iolinkdevice leaf answers `503 "No IO-Link device connected"`.
# This is an empty port, NOT a failed read — the difference matters, because an
# empty port is real information (the sensor was removed) while a failed read is
# an absence of information and must leave the baseline alone.
_NO_DEVICE = "iot_503"

# Master tree leaves, tried before ISDU: cheaper, and the only source for
# vendor/device ID, which are not in the ISDU address space at all.
#
# Leaf names are not standardised across masters. Verified on an ifm AL1590
# (IoT-Core 5.3.2) 2026-07-29: the serial leaf is `serial`, NOT `serialnumber`.
# Each field lists the candidate leaves in preference order; the first that
# answers wins, so a master using either spelling is handled.
_LEAF_FIELDS = {"vendor_id": ("vendorid",),
                "device_id": ("deviceid",),
                "product_name": ("productname",),
                "serial": ("serial", "serialnumber")}

_IDENTITY_FIELDS = ("vendor_id", "device_id", "vendor_name", "product_name",
                    "serial", "hw_rev", "fw_rev")


class IdentityError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


@dataclass
class SensorIdentity:
    vendor_id: int | None = None
    device_id: int | None = None
    vendor_name: str = ""
    product_name: str = ""
    serial: str = ""
    hw_rev: str = ""
    fw_rev: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class IdentityService:
    def __init__(self, inventory: Inventory, driver_lookup, now=_utc_now):
        self._inv = inventory
        self._lookup = driver_lookup
        self._now = now

    def _master(self, mac: str):
        m = self._inv.get(mac)
        if m is None:
            raise IdentityError("not_found")
        if not m.ip:
            raise IdentityError("no_ip")
        return m

    def cached(self, mac: str) -> list[dict]:
        self._master(mac)
        return [self._as_row(p) for p in self._inv.list_ports(mac)
                if p.serial or p.product_name]

    def refresh(self, mac: str) -> list[dict]:
        m = self._master(mac)
        drv = self._lookup(m.driver, m.ip)
        if not drv.capabilities().get("can_read_isdu"):
            raise IdentityError("isdu_unsupported")

        stored = {p.port: p for p in self._inv.list_ports(mac)}
        out = []
        for pi in drv.read_ports(m.ip):
            # Only an IO-Link port can answer. Skipping the rest is what keeps a
            # mixed master from paying six requests per port that never will.
            if pi.mode != "IO-Link":
                continue
            prev = stored.get(pi.port)
            try:
                ident = self._read_one(drv, m.ip, pi.port)
            except Exception as exc:
                # A failed read is not evidence that the sensor changed. Leave
                # the baseline alone and report the failure honestly.
                logger.warning("identity read failed on %s port %s: %s",
                               mac, pi.port, exc)
                row = (self._as_row(prev) if prev is not None
                       else self._as_row(Port(master_mac=mac, port=pi.port)))
                row["error"] = "read_failed"
                out.append(row)
                continue
            out.append(self._merge(mac, pi.port, prev, ident))
        return out

    def confirm(self, mac: str, port: int) -> dict:
        self._master(mac)
        stored = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        if stored is None:
            raise IdentityError("not_found")
        # The new identity was already written by refresh(); confirming only
        # records that a human accepted it. Name, unit and mode are untouched by
        # design — a replacement sensor measures the same thing in the same
        # place, so the measuring point (and its SIGMA signal) does not move.
        stored.identity_confirmed_at = self._now()
        self._inv.upsert_port(stored)
        return self._as_row(stored)

    def _read_one(self, drv, ip: str, port: int) -> SensorIdentity:
        ident = SensorIdentity()
        read_leaf = getattr(drv, "read_leaf", None)
        if read_leaf is not None:
            for field, leaves in _LEAF_FIELDS.items():
                for leaf in leaves:
                    try:
                        val = read_leaf(ip, port, leaf)
                    except DriverError as exc:
                        if exc.status == _NO_DEVICE:
                            return SensorIdentity()
                        raise
                    if val in (None, ""):
                        continue
                    if field in ("vendor_id", "device_id"):
                        try:
                            setattr(ident, field, int(val))
                        except (TypeError, ValueError):
                            continue
                    else:
                        setattr(ident, field, str(val))
                    break
        for index, field in isdu.STANDARD_INDICES.items():
            if getattr(ident, field):
                continue                    # a leaf already answered this one
            try:
                raw = drv.read_isdu(ip, port, index)
            except DriverError as exc:
                if exc.status == _NO_DEVICE:
                    return SensorIdentity()
                raise
            setattr(ident, field, isdu.decode_string(raw))
        return ident

    def _merge(self, mac: str, port: int, prev, ident: SensorIdentity) -> dict:
        prev_serial = prev.serial if prev is not None else ""
        swap = ""
        if prev_serial and ident.serial != prev_serial:
            swap = "removed" if not ident.serial else "replaced"

        row = prev if prev is not None else Port(master_mac=mac, port=port)
        for key, val in asdict(ident).items():
            setattr(row, key, val)
        row.identity_read_at = self._now()
        if not prev_serial:
            # First ever read: this IS the baseline, not a change to confirm.
            row.identity_confirmed_at = self._now()
        self._inv.upsert_port(row)

        out = self._as_row(row)
        out["swap"] = swap
        if swap:
            out["previous_serial"] = prev_serial
        return out

    @staticmethod
    def _as_row(p: Port) -> dict:
        row = {"port": p.port, "swap": "", "error": ""}
        row.update({f: getattr(p, f) for f in _IDENTITY_FIELDS})
        row["identity_read_at"] = p.identity_read_at
        row["identity_confirmed_at"] = p.identity_confirmed_at
        return row
