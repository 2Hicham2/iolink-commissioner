from iolink.ipvalidation import validate_ip


def test_valid_free_in_subnet():
    r = validate_ip("192.168.1.12", edge_subnet="192.168.1.0/24", used=["192.168.1.5"])
    assert r.ok and r.status == "free"


def test_bad_format():
    r = validate_ip("999.1.1.1", edge_subnet="192.168.1.0/24", used=[])
    assert not r.ok and r.status == "invalid"


def test_already_used():
    r = validate_ip("192.168.1.5", edge_subnet="192.168.1.0/24", used=["192.168.1.5"])
    assert not r.ok and r.status == "used"


def test_outside_subnet_is_warning_not_block():
    r = validate_ip("10.0.0.4", edge_subnet="192.168.1.0/24", used=[])
    assert r.ok and r.status == "out_of_subnet"
