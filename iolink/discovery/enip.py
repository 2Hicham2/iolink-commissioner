"""EtherNet/IP List Identity discovery.

PROFINET devices answer DCP; EtherNet/IP devices (e.g. the ifm AL4042
remote-IO module) answer a "List Identity" UDP broadcast on port 44818
instead. Every EtherNet/IP node replies with its identity object: vendor,
product code, serial and product name — no prior configuration needed.

Spec: CIP Encapsulation, command 0x0063 (ListIdentity). The reply carries
one CPF item of type 0x000C with the identity payload.
"""
import socket
import struct

ENIP_PORT = 44818
_CMD_LIST_IDENTITY = 0x0063
_ITEM_IDENTITY = 0x000C

# 24-byte encapsulation header: command, length, session, status,
# sender context (8 bytes), options — everything zero except the command.
_REQUEST = struct.pack("<HHII8sI", _CMD_LIST_IDENTITY, 0, 0, 0, b"\x00" * 8, 0)


def parse_reply(data: bytes) -> dict | None:
    """Parse one List Identity reply datagram into an identity dict.
    Returns None for anything malformed or not a ListIdentity reply."""
    if len(data) < 26:
        return None
    cmd, length = struct.unpack_from("<HH", data, 0)
    if cmd != _CMD_LIST_IDENTITY or len(data) < 24 + length:
        return None
    (item_count,) = struct.unpack_from("<H", data, 24)
    if item_count < 1:
        return None
    item_type, item_len = struct.unpack_from("<HH", data, 26)
    if item_type != _ITEM_IDENTITY or len(data) < 30 + item_len:
        return None
    body = data[30:30 + item_len]
    # protocol version (2 LE) + sockaddr (16, BIG-endian) + vendor/devtype/
    # product code (2 LE each) + revision (2) + status (2) + serial (4 LE)
    # + product name (1 length + ASCII) + state (1)
    if len(body) < 33:
        return None
    # body: version(2 LE) | sockaddr BE: family(2) port(2) addr(4) zero(8)
    sin_addr = struct.unpack_from(">I", body, 6)[0]
    vendor_id, device_type, product_code = struct.unpack_from("<HHH", body, 18)
    (serial,) = struct.unpack_from("<I", body, 28)
    name_len = body[32]
    if len(body) < 33 + name_len:
        return None
    product_name = body[33:33 + name_len].decode("ascii", errors="replace")
    return {
        "ip": socket.inet_ntoa(struct.pack(">I", sin_addr)),
        "vendor_id": vendor_id,
        "device_type": device_type,
        "product_code": product_code,
        "serial": serial,
        "product_name": product_name,
    }


def list_identity(nic_ip: str, timeout: float = 2.0) -> list[dict]:
    """Broadcast List Identity from the given NIC and collect replies.
    Returns one identity dict per responding device (deduped by source IP,
    which is authoritative — the sockaddr inside the payload can be stale)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind((nic_ip, 0))
        sock.settimeout(0.3)
        sock.sendto(_REQUEST, ("255.255.255.255", ENIP_PORT))
        found: dict[str, dict] = {}
        deadline = _now() + timeout
        while _now() < deadline:
            try:
                data, (src_ip, _) = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            ident = parse_reply(data)
            if ident is not None and src_ip not in found:
                ident["ip"] = src_ip
                found[src_ip] = ident
        return list(found.values())
    finally:
        sock.close()


def _now() -> float:
    import time
    return time.monotonic()
