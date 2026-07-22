"""IoT-Core subnet sweep.

Devices that answer neither PROFINET DCP nor EtherNet/IP List Identity
(e.g. the ifm AL4042: Modbus TCP + IoT-Core HTTP only) can still be
auto-discovered by probing the segment for an open HTTP port and letting
the add-by-IP pipeline identify whatever answers.

The sweep itself is only a fast TCP-connect filter — identification and
classification stay in AddByIpService, which already knows how to talk
IoT-Core and reject non-devices.
"""
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor

HTTP_PORT = 80
OPCUA_PORT = 4843


def _port_open(ip: str, port: int, timeout: float) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def sweep_http(subnet_cidr: str, skip_ips: set[str] | None = None,
               port: int = HTTP_PORT, connect_timeout: float = 0.3,
               max_workers: int = 64) -> list[str]:
    """Return every host IP in the subnet with the given TCP port open,
    excluding skip_ips (e.g. the edge's own NIC). /24 completes in ~2 s."""
    skip = skip_ips or set()
    try:
        net = ipaddress.ip_network(subnet_cidr, strict=False)
    except ValueError:
        return []
    hosts = [str(h) for h in net.hosts() if str(h) not in skip]
    if not hosts:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        hits = ex.map(lambda ip: ip if _port_open(ip, port, connect_timeout) else None,
                      hosts)
    return [ip for ip in hits if ip]


def sweep_opcua(subnet_cidr: str, skip_ips: set[str] | None = None,
                port: int = OPCUA_PORT, connect_timeout: float = 0.3,
                max_workers: int = 64) -> list[str]:
    """Same TCP-connect sweep as sweep_http, targeting the OPC UA port
    (4843) so standardized IO-Link masters are discoverable too."""
    return sweep_http(subnet_cidr, skip_ips=skip_ips, port=port,
                      connect_timeout=connect_timeout, max_workers=max_workers)
