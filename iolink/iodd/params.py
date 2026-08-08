"""Reading and writing a sensor's IODD-described parameters.

Two rules shape everything here:

* An index is read ONCE and every parameter sharing it is decoded from that
  one payload. Several parameters live in one index, and reading per-parameter
  would be both wasteful and wrong — two reads can return two different
  payloads, so the fields would not agree with each other.
* A write to a shared index re-reads immediately before patching. The value
  loaded when the form opened may be stale, and a plain write would carry the
  stale neighbours back to the device.
"""
import logging
from datetime import datetime, timezone

from iolink.iodd import codec
from iolink.iodd.types import Menu, Param
from iolink.iodd.units import UnitTable
from iolink.inventory import Inventory
from iolink.vendors.base import DriverError

logger = logging.getLogger(__name__)

_PDIN = "pdin"


class ParamError(Exception):
    def __init__(self, status: str, detail: str = ""):
        super().__init__(status)
        self.status = status
        self.detail = detail


def _walk(menus: list) -> list:
    """Every Param in a menu tree, depth first."""
    out: list = []
    for menu in menus:
        out.extend(menu.params)
        out.extend(_walk(menu.submenus))
    return out


def _condition_indices(menus: list) -> set:
    out: set = set()
    for menu in menus:
        if menu.condition:
            out.add(menu.condition[0])
        out |= _condition_indices(menu.submenus)
    return out


def _applicable(menus: list, payloads: dict) -> list:
    """Drop menus whose condition does not match the device's current setting.

    A device ships one menu variant per unit — the PN7070 has three, for bar,
    psi and MPa — gated on its unit-selection parameter. Showing all of them
    renders every parameter three times, which is worse than useless: the user
    cannot tell which one their sensor is actually in.

    A condition whose variable could not be read is kept rather than dropped.
    Hiding a parameter because of a failed read would be a silent omission.

    An EMPTY payload counts as unread, not as zero. `int.from_bytes(b"", "big")`
    is 0, which is a legal setting on every device we have seen — so treating it
    as a value silently picks whichever variant happens to be gated on 0 and
    presents it as fact. That is how the demo ended up displaying MPa.
    """
    kept = []
    for menu in menus:
        if menu.condition:
            index, expected = menu.condition
            raw = payloads.get(index)
            if raw and int.from_bytes(raw, "big") != expected:
                continue
        kept.append(Menu(name=menu.name, params=menu.params,
                         submenus=_applicable(menu.submenus, payloads),
                         condition=menu.condition))
    return kept


def _same(a, b) -> bool:
    """Did the device store what we asked for? Floats come back through a
    gradient, so an exact comparison would report a false `differs`."""
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            return False
    return a == b


class ParamService:
    def __init__(self, inventory: Inventory, driver_lookup, providers: list,
                 units: UnitTable | None = None):
        self._inv = inventory
        self._lookup = driver_lookup
        self._providers = providers
        self._units = units or UnitTable()
        # (mac, port) -> {index: payload} for the variables that gate menu
        # variants. Polling process data must not re-read these every second:
        # a unit selection only changes when somebody changes it, and re-reading
        # it per poll would triple the acyclic traffic for no new information.
        self._conditions: dict = {}

    def describe(self, vendor_id, device_id):
        """The IODD device description for a vendor/device, or None. The IO-Link
        event watcher uses it to turn event codes into human text."""
        if vendor_id is None or device_id is None:
            return None
        for provider in self._providers:
            desc = provider.describe(vendor_id, device_id)
            if desc is not None:
                return desc
        return None

    # --- resolution ---------------------------------------------------------

    def _context(self, mac: str, port: int):
        master = self._inv.get(mac)
        if master is None:
            raise ParamError("not_found")
        if not master.ip:
            raise ParamError("no_ip")

        stored = {p.port: p for p in self._inv.list_ports(mac)}.get(port)
        if stored is None:
            raise ParamError("not_found")
        if stored.vendor_id is None or stored.device_id is None:
            # Identity is what resolves an IODD. Without it there is nothing to
            # look up, and saying so is more useful than "no IODD".
            raise ParamError("no_identity")

        driver = self._lookup(master.driver, master.ip)
        if not driver.capabilities().get("can_read_isdu"):
            raise ParamError("isdu_unsupported")

        for provider in self._providers:
            desc = provider.describe(stored.vendor_id, stored.device_id)
            if desc is not None:
                return master, driver, provider, desc
        raise ParamError("no_iodd")

    def _serialise(self, param: Param, value) -> dict:
        return {"key": param.key, "name": param.name,
                "description": param.description, "access": param.access,
                "value": value,
                # `unit` is the raw IODD code; `unit_symbol` is the display
                # form, empty when no unit table is installed. The UI shows the
                # symbol and nothing else — "30 1137" reads as a number times a
                # number, which is worse than "30" with no unit at all.
                "unit": param.unit,
                "unit_symbol": self._units.symbol(param.unit),
                "minimum": param.minimum, "maximum": param.maximum,
                "values": {str(k): v for k, v in param.values.items()},
                "kind": param.datatype.kind,
                # Lets the UI tell a live reading apart from a setting without
                # re-deriving it from the key format.
                "source": param.source,
                "display_format": param.datatype.display_format}

    @staticmethod
    def _role(desc, role: str) -> str:
        if role in desc.menus:
            return role
        if "maintenance" in desc.menus:
            return "maintenance"
        return sorted(desc.menus)[0]

    def _read_pdin(self, master, driver, port: int) -> tuple:
        """(payload, error). An empty payload means nothing is plugged in.

        A device whose process data is genuinely zero bytes long would read the
        same way, but such a device has nothing to display either, so the two
        cases call for the same message.
        """
        try:
            raw = driver.read_process_data(master.ip, port)
        except NotImplementedError:
            return b"", "pdin_unsupported"
        except DriverError as exc:
            logger.warning("process data read failed on %s port %s: %s",
                           master.mac, port, exc.status)
            return b"", exc.status
        return (raw, "") if raw else (b"", "no_device")

    def _condition_payloads(self, mac: str, port: int, master, driver,
                            menus: list) -> dict:
        """The gating variables' payloads, read once and remembered."""
        wanted = _condition_indices(menus)
        if not wanted:
            return {}
        cached = self._conditions.get((mac, port), {})
        if wanted <= set(cached):
            return cached

        payloads = dict(cached)
        for index in sorted(wanted - set(cached)):
            try:
                payloads[index] = driver.read_isdu(master.ip, port, index, 0)
            except DriverError as exc:
                # Not cached: an unreadable condition keeps its menu visible,
                # and the next poll should get another chance at it.
                logger.warning("condition read failed on %s port %s index %s: %s",
                               mac, port, index, exc.status)
        self._conditions[(mac, port)] = payloads
        return payloads

    def _row(self, provider, param: Param, payloads: dict, failed: dict,
             pdin: bytes, pdin_error: str) -> dict:
        if param.source == _PDIN:
            payload, error = pdin, pdin_error
        elif param.index in failed:
            payload, error = b"", failed[param.index]
        else:
            payload, error = payloads[param.index], ""

        if error:
            row = self._serialise(param, None)
            row["error"] = error
            return row
        try:
            row = self._serialise(param, provider.decode(param, payload))
            row["error"] = ""
        except Exception as exc:
            logger.warning("decode failed for %s: %s", param.key, exc)
            row = self._serialise(param, None)
            row["error"] = "decode_failed"
        return row

    # --- read ---------------------------------------------------------------

    def read(self, mac: str, port: int, role: str = "maintenance") -> dict:
        master, driver, provider, desc = self._context(mac, port)

        roles = sorted(desc.menus)
        role = self._role(desc, role)

        menus = desc.menus[role]
        payloads: dict[int, bytes] = {}
        failed: dict[int, str] = {}

        params = _walk(menus)
        pdin, pdin_error = (b"", "")
        if any(p.source == _PDIN for p in params):
            pdin, pdin_error = self._read_pdin(master, driver, port)

        # Process data has no ISDU index; asking for one would read index -1.
        wanted = [p.index for p in params if p.source != _PDIN]
        # Condition variables are read too, even when no menu displays them:
        # they decide which menu variants apply at all.
        wanted += sorted(_condition_indices(menus))
        for index in wanted:
            if index in payloads or index in failed:
                continue
            try:
                payloads[index] = driver.read_isdu(master.ip, port, index, 0)
            except DriverError as exc:
                # One unreadable index must not lose the whole form.
                logger.warning("param read failed on %s port %s index %s: %s",
                               mac, port, index, exc.status)
                failed[index] = exc.status

        self._conditions[(mac, port)] = {
            i: p for i, p in payloads.items() if i in _condition_indices(menus)}
        menus = _applicable(menus, payloads)

        def build(menu: Menu) -> dict:
            return {"name": menu.name,
                    "params": [self._row(provider, param, payloads, failed,
                                         pdin, pdin_error)
                               for param in menu.params],
                    "submenus": [build(sub) for sub in menu.submenus]}

        return {"provider": provider.name, "role": role, "roles": roles,
                "product_name": desc.product_name,
                # Lets the UI say "no unit table installed" rather than leaving
                # the user to wonder why every value is unitless.
                "units_loaded": self._units.loaded,
                "menus": [build(menu) for menu in menus]}

    def read_process_data(self, mac: str, port: int,
                          role: str = "maintenance") -> dict:
        """The sensor's live reading, decoded. Built to be called repeatedly.

        Costs one request per call in the steady state: the menu-gating
        variables are read once and cached, so only the process data itself is
        fetched each time.
        """
        master, driver, provider, desc = self._context(mac, port)
        if not driver.capabilities().get("can_read_pdin"):
            raise ParamError("pdin_unsupported")

        role = self._role(desc, role)
        menus = desc.menus[role]
        payloads = self._condition_payloads(mac, port, master, driver, menus)

        pdin, error = self._read_pdin(master, driver, port)
        if error:
            raise ParamError(error)

        values = [self._row(provider, param, {}, {}, pdin, "")
                  for param in _walk(_applicable(menus, payloads))
                  if param.source == _PDIN]
        return {"role": role, "values": values,
                "units_loaded": self._units.loaded,
                "read_at": datetime.now(timezone.utc).isoformat()}

    # --- write --------------------------------------------------------------

    def write(self, mac: str, port: int, changes: dict) -> list:
        master, driver, provider, desc = self._context(mac, port)

        by_key = {}
        for role_menus in desc.menus.values():
            for param in _walk(role_menus):
                by_key.setdefault(param.key, param)

        targets = {}
        for key, value in changes.items():
            param = by_key.get(key)
            if param is None:
                raise ParamError("unknown_param", key)
            if param.source == _PDIN:
                # A measurement is not a setting. The IODD declares process data
                # rw on some devices; writing it here would go nowhere useful.
                raise ParamError("param_read_only", key)
            targets[key] = (param, value)

        # Validate EVERYTHING before touching the device. One bad field means
        # no hardware is written at all, rather than a half-applied form.
        for key, (param, value) in targets.items():
            try:
                codec.validate(param, value)
            except codec.ValidationError as exc:
                status = ("param_read_only" if exc.reason == "read_only"
                          else "param_out_of_range")
                raise ParamError(status, key)

        # A write may change the very variable that gates which menu variant
        # applies — the unit selection is the usual one — so the cached
        # conditions are no longer trustworthy.
        self._conditions.pop((mac, port), None)

        by_index: dict[int, list] = {}
        for key, (param, value) in targets.items():
            by_index.setdefault(param.index, []).append((param, value))

        results = []
        for index, items in by_index.items():
            try:
                # Re-read NOW. The payload loaded when the form opened may be
                # stale, and patching onto it would write stale neighbours back.
                current = driver.read_isdu(master.ip, port, index, 0)
                patched = current
                for param, value in items:
                    patched = provider.patch(param, patched, value)
                driver.write_isdu(master.ip, port, index, 0, patched)
            except DriverError as exc:
                for param, _ in items:
                    results.append({"key": param.key, "name": param.name,
                                    "verdict": "refused", "detail": exc.status})
                continue

            try:
                readback = driver.read_isdu(master.ip, port, index, 0)
            except DriverError:
                for param, _ in items:
                    results.append({"key": param.key, "name": param.name,
                                    "verdict": "unreadable", "detail": ""})
                continue

            for param, _ in items:
                # Compare against what we intended at raw level, not against the
                # typed input: the device may legitimately round through the
                # gradient, and that is not a difference worth reporting.
                intended = provider.decode(param, patched)
                got = provider.decode(param, readback)
                results.append({
                    "key": param.key, "name": param.name,
                    "verdict": "written" if _same(got, intended) else "differs",
                    "value": got, "detail": ""})
        return results
