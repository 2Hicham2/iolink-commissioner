from iolink.vendors.base import DriverError, iot_request
from iolink.vendors.detectors import detect_iolink_master, detect_remote_io
from iolink.models import PortInfo

_DETECTORS = [detect_iolink_master, detect_remote_io]

_MODE_INT_TO_LABEL = {0: "Disabled", 1: "DI", 2: "DO", 3: "IO-Link"}


class AutoDriver:
    """Self-describing IoT-Core driver. Introspects `gettree`, caches a
    DeviceProfile per IP, and drives reads/writes from discovered endpoints."""

    def __init__(self, ip: str | None = None, request=iot_request):
        self._ip = ip
        self._request = request
        self._cache: dict = {}

    def _profile(self, ip: str):
        if ip in self._cache:
            return self._cache[ip]
        tree = self._request(ip, "gettree")
        prof = None
        for detect in _DETECTORS:
            prof = detect(tree)
            if prof is not None:
                break
        self._cache[ip] = prof
        return prof

    def probe(self, ip: str):
        try:
            prof = self._profile(ip)
        except Exception:
            return None
        return prof.port_count if prof else None

    def capabilities(self) -> dict:
        prof = self._profile(self._ip) if self._ip else None
        return dict(prof.capabilities) if prof else {}

    def _get(self, ip, path):
        try:
            return (self._request(ip, path + "/getdata").get("data") or {}).get("value")
        except DriverError as exc:
            if exc.status.startswith("unreachable"):
                raise                 # device is down — don't mask as "absent"
            return None               # device answered, but this path/code isn't available
        except KeyError:
            return None               # test-fake convention for an unknown path

    def read_ports(self, ip: str):
        prof = self._profile(ip)
        if prof is None:
            raise DriverError("unrecognized")
        if prof.kind == "iolink_master":
            return self._read_master(ip, prof)
        return self._read_remote_io(ip, prof)

    def _read_master(self, ip, prof):
        out = []
        for i in range(1, prof.port_count + 1):
            dev = (self._get(ip, prof.productname_path.format(i=i)) or "") if prof.productname_path else ""
            raw = self._get(ip, prof.mode_path.format(i=i)) if prof.mode_path else None
            try:
                mode = _MODE_INT_TO_LABEL.get(int(raw), str(raw))
            except (TypeError, ValueError):
                mode = str(raw)
            out.append(PortInfo(port=i, connected_device=dev or "", mode=mode))
        return out

    def _read_remote_io(self, ip, prof):
        out = []
        ch = 0
        for phys in range(1, prof.port_count + 1):
            for pin in ("pin4", "pin2"):
                base = f"io/port[{phys}]/{pin}"
                val = self._get(ip, f"{base}/digital_input")
                if val is None:
                    continue                       # this pin not present on this port
                ch += 1
                inv = self._get(ip, f"{base}/invert")
                out.append(PortInfo(
                    port=ch, phys_port=phys, pin=pin,
                    value="High" if val in (True, 1, "1", "High") else "Low",
                    invert=bool(inv) if inv is not None else None))
        return out
