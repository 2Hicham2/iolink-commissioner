from iolink.discovery.dcp import DcpDriver


class _FakeDcp:
    def __init__(self):
        self.calls = []

    def set_ip_address(self, mac, ip_conf, store_permanent=True):
        self.calls.append(("set_ip", mac, ip_conf, store_permanent))

    def blink(self, mac):
        self.calls.append(("blink", mac))


def _driver_with_fake():
    # bypass __init__ (it imports pnio_dcp and binds a raw socket)
    d = DcpDriver.__new__(DcpDriver)
    d._dcp = _FakeDcp()
    return d


def test_set_ip_passes_mac_string_not_device():
    d = _driver_with_fake()
    d.set_ip("aa:bb:cc:dd:ee:ff", "10.0.0.5", "255.255.0.0", "10.0.0.1")
    _, mac, ip_conf, _ = d._dcp.calls[0]
    assert mac == "aa:bb:cc:dd:ee:ff"
    assert ip_conf == ["10.0.0.5", "255.255.0.0", "10.0.0.1"]


def test_set_ip_defaults_blank_netmask_and_gateway():
    d = _driver_with_fake()
    d.set_ip("00:02:01:10:c1:a7", "192.168.1.30", "", "")
    _, _, ip_conf, _ = d._dcp.calls[0]
    assert ip_conf == ["192.168.1.30", "255.255.255.0", "0.0.0.0"]


def test_blink_passes_mac_string():
    d = _driver_with_fake()
    d.blink("aa:bb:cc:dd:ee:ff")
    assert d._dcp.calls[0] == ("blink", "aa:bb:cc:dd:ee:ff")
