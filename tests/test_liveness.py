import socket

from iolink.liveness import probe_online, refresh_liveness
from iolink.inventory import Inventory
from iolink.models import Master


def _listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    return s, s.getsockname()[1]


def test_probe_online_true_when_a_port_is_open():
    s, port = _listener()
    try:
        assert probe_online("127.0.0.1", ports=(port,), timeout=0.5) is True
    finally:
        s.close()


def test_probe_online_false_when_no_port_open():
    # 127.0.0.1:1 is virtually always closed -> fast refusal
    assert probe_online("127.0.0.1", ports=(1,), timeout=0.4) is False


def test_refresh_liveness_updates_and_persists_online(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="a", classification="likely_master", ip="1.1.1.1", online=True))
    inv.upsert(Master(mac="b", classification="likely_master", ip="2.2.2.2", online=True))
    reachable = {"1.1.1.1"}
    refresh_liveness(inv, probe=lambda ip: ip in reachable)
    assert inv.get("a").online is True
    assert inv.get("b").online is False


def test_refresh_liveness_skips_masters_without_ip(tmp_path):
    inv = Inventory(str(tmp_path / "t.db"))
    inv.upsert(Master(mac="c", classification="likely_master", ip="", online=True))
    refresh_liveness(inv, probe=lambda ip: False)
    assert inv.get("c").online is True  # untouched (no ip to probe)
