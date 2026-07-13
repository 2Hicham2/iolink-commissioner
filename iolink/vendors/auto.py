from iolink.vendors.base import DriverError, iot_request
from iolink.vendors.detectors import detect_iolink_master, detect_remote_io

_DETECTORS = [detect_iolink_master, detect_remote_io]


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
