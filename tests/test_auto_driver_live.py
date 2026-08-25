import socket
import pytest
from iolink.vendors.auto import AutoDriver

IP = "192.168.1.250"

def _reachable(ip, port=80, timeout=1.0):
    try:
        with socket.create_connection((ip, port), timeout):
            return True
    except OSError:
        return False

pytestmark = pytest.mark.skipif(not _reachable(IP), reason="AL4042 not reachable")

@pytest.mark.hardware
def test_autodriver_introspects_real_al4042():
    d = AutoDriver(ip=IP)
    assert d.probe(IP) == 8                      # 8 physical ports
    caps = d.capabilities()
    assert caps.get("kind") == "remote_io"

@pytest.mark.hardware
def test_autodriver_reads_real_channels():
    d = AutoDriver(ip=IP)
    ports = d.read_ports(IP)
    assert len(ports) >= 8                        # >=1 channel per port
    assert all(p.value in ("High", "Low") for p in ports)
