"""Device reachability (liveness) checks.

A device is considered online if a TCP connection to any of its common
management ports succeeds. Brand-agnostic — covers ifm (80/502), Wellauto
(502/102/2250), and EtherNet/IP-style masters (44818).
"""
import socket
from concurrent.futures import ThreadPoolExecutor

DEFAULT_PORTS = (80, 502, 102, 44818, 2250)


def probe_online(ip: str, ports=DEFAULT_PORTS, timeout: float = 1.0) -> bool:
    """True if a TCP connect to any of `ports` on `ip` succeeds within `timeout`."""
    def _open(port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            try:
                return s.connect_ex((ip, port)) == 0
            except OSError:
                return False

    with ThreadPoolExecutor(max_workers=max(1, len(ports))) as ex:
        return any(ex.map(_open, ports))


def refresh_liveness(inventory, probe=probe_online) -> None:
    """Re-probe every master with a known IP and persist its `online` state.

    `probe` is injectable for testing (defaults to a real TCP probe). Probing
    runs concurrently; inventory writes happen serially on this thread.
    """
    masters = [m for m in inventory.list_masters() if m.ip]
    if not masters:
        return
    with ThreadPoolExecutor(max_workers=min(8, len(masters))) as ex:
        results = list(ex.map(lambda m: (m, bool(probe(m.ip))), masters))
    for m, online in results:
        if m.online != online:
            m.online = online
            inventory.upsert(m)
