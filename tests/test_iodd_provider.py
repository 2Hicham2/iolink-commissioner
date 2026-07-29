import pytest

from iolink.iodd import codec
from iolink.iodd.provider import IoddProvider, LocalProvider
from iolink.iodd.types import Datatype, DeviceDescription, Menu, Param


class FakeStore:
    def __init__(self, desc=None):
        self._desc = desc
        self.asked = []

    def get(self, vendor_id, device_id):
        self.asked.append((vendor_id, device_id))
        return self._desc


def _param(**kw):
    return Param(index=61, subindex=kw.pop("subindex", 0), name="SP1",
                 description="", access=kw.pop("access", "rw"),
                 datatype=Datatype(kind="UIntegerT",
                                   bit_length=kw.pop("bit_length", 16),
                                   bit_offset=kw.pop("bit_offset", 0),
                                   gradient=kw.pop("gradient", 0.01)),
                 unit="bar", **kw)


def _desc():
    return DeviceDescription(
        vendor_id=310, device_id=399, vendor_name="ifm",
        menus={"maintenance": [Menu(name="Paramètres", params=[_param()])]})


def test_describe_returns_none_when_the_store_has_nothing():
    assert LocalProvider(FakeStore()).describe(310, 399) is None


def test_describe_returns_the_stored_description():
    d = LocalProvider(FakeStore(_desc())).describe(310, 399)
    assert d.vendor_id == 310
    assert d.menus["maintenance"][0].params[0].name == "SP1"


def test_describe_passes_the_key_through_unchanged():
    store = FakeStore(_desc())
    LocalProvider(store).describe(310, 399)
    assert store.asked == [(310, 399)]


def test_decode_applies_the_iodd_scaling():
    assert LocalProvider(FakeStore()).decode(_param(), b"\x0b\xb8") == pytest.approx(30.0)


def test_encode_reverses_it():
    assert LocalProvider(FakeStore()).encode(_param(), 30.0) == b"\x0b\xb8"


def test_patch_touches_only_the_target_bits():
    prov = LocalProvider(FakeStore())
    hi = _param(subindex=2, bit_length=8, bit_offset=8, gradient=None)
    assert prov.patch(hi, b"\x12\x34", 0xAB) == b"\xab\x34"


def test_validation_still_applies_through_the_provider():
    """The provider is a pass-through, not a way around the codec's guards."""
    prov = LocalProvider(FakeStore())
    with pytest.raises(codec.ValidationError):
        prov.encode(_param(access="ro"), 1)


def test_provider_is_named():
    assert LocalProvider(FakeStore()).name == "local"


def test_local_provider_satisfies_the_protocol():
    """Structural check: NativeProvider must be substitutable for this one."""
    assert isinstance(LocalProvider(FakeStore()), IoddProvider)


def test_no_vendor_vocabulary_crosses_the_boundary():
    """Everything the provider returns is expressed in our own types. A
    provider backed by a master's IODD manager must translate into these, so
    no ifm concept (variable_id, IoT-Core paths) reaches the service or UI."""
    d = LocalProvider(FakeStore(_desc())).describe(310, 399)
    assert isinstance(d, DeviceDescription)
    for menu in d.menus["maintenance"]:
        assert isinstance(menu, Menu)
        for p in menu.params:
            assert isinstance(p, Param)
            assert isinstance(p.datatype, Datatype)
