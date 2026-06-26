import ipaddress
from dataclasses import dataclass
from typing import List


@dataclass
class IpCheck:
    ok: bool
    status: str  # free | invalid | used | out_of_subnet


def validate_ip(ip: str, edge_subnet: str, used: List[str]) -> IpCheck:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return IpCheck(False, "invalid")
    if ip in used:
        return IpCheck(False, "used")
    if addr not in ipaddress.ip_network(edge_subnet, strict=False):
        return IpCheck(True, "out_of_subnet")
    return IpCheck(True, "free")
