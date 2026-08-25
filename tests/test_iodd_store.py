import io
import zipfile
from pathlib import Path

import pytest

from iolink.iodd.store import IoddStore, IoddStoreError

SAMPLES = Path(__file__).resolve().parent.parent / "docs" / "iodd-samples"

MINIMAL = b"""<?xml version="1.0"?>
<IODevice><ProfileBody>
  <DeviceIdentity vendorId="310" deviceId="399" vendorName="ifm"/>
  <DeviceFunction/>
</ProfileBody></IODevice>"""


def _zip(xml=MINIMAL, name="dev-IODD1.1.xml", extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, xml)
        for n, data in (extra or {}).items():
            z.writestr(n, data)
    return buf.getvalue()


def _store(tmp_path):
    return IoddStore(str(tmp_path / "iodd"), str(tmp_path / "t.db"))


def test_add_keys_by_the_files_own_identity(tmp_path):
    s = _store(tmp_path)
    res = s.add(_zip())
    assert (res["vendor_id"], res["device_id"]) == (310, 399)
    assert s.get(310, 399) is not None


def test_key_ignores_the_filename(tmp_path):
    """The key must come from DeviceIdentity, never from the uploaded name:
    a mislabelled upload would otherwise resolve for the wrong sensor."""
    s = _store(tmp_path)
    res = s.add(_zip(name="totally-misleading-999.xml"))
    assert (res["vendor_id"], res["device_id"]) == (310, 399)


def test_the_iodd_member_is_preferred_over_other_xml(tmp_path):
    s = _store(tmp_path)
    res = s.add(_zip(extra={"IODD-StandardDefinitions1.1.xml": b"<Other/>"}))
    assert res["device_id"] == 399


def test_unparseable_upload_is_rejected_and_writes_nothing(tmp_path):
    s = _store(tmp_path)
    with pytest.raises(IoddStoreError) as exc:
        s.add(_zip(xml=b"<nope/>"))
    assert exc.value.status == "iodd_invalid"
    assert s.list() == []


def test_malformed_xml_is_rejected(tmp_path):
    s = _store(tmp_path)
    with pytest.raises(IoddStoreError):
        s.add(_zip(xml=b"<unclosed>"))


def test_a_zip_without_xml_is_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", b"hello")
    with pytest.raises(IoddStoreError):
        _store(tmp_path).add(buf.getvalue())


def test_a_file_that_is_not_a_zip_is_rejected(tmp_path):
    with pytest.raises(IoddStoreError):
        _store(tmp_path).add(b"this is not a zip at all")


def test_reupload_replaces_and_says_so(tmp_path):
    s = _store(tmp_path)
    first = s.add(_zip())
    second = s.add(_zip())
    assert first["replaced"] is False
    assert second["replaced"] is True
    assert len(s.list()) == 1


def test_delete_removes_it(tmp_path):
    s = _store(tmp_path)
    s.add(_zip())
    assert s.delete(310, 399) is True
    assert s.get(310, 399) is None
    assert s.delete(310, 399) is False


def test_get_misses_cleanly(tmp_path):
    assert _store(tmp_path).get(1, 2) is None


def test_list_reports_what_was_stored(tmp_path):
    s = _store(tmp_path)
    s.add(_zip())
    row = s.list()[0]
    assert row["vendor_id"] == 310
    assert row["uploaded_at"]


def test_the_store_survives_a_restart(tmp_path):
    """A new process must find what an earlier one stored."""
    _store(tmp_path).add(_zip())
    assert _store(tmp_path).get(310, 399) is not None


# --- against the real packages in docs/iodd-samples ---------------------------

def _sample(fragment: str) -> bytes:
    path = next(p for p in SAMPLES.glob("*.zip") if fragment.lower() in p.name.lower())
    return path.read_bytes()


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
@pytest.mark.parametrize("fragment,vendor_id", [
    ("IODD1.1.zip", 310),          # ifm PN7070, IO-Link 1.1
    ("IODD1.0.1.zip", 310),        # the same device, IO-Link 1.0
    ("SICKAG", 26),                # a different vendor entirely
])
def test_real_packages_are_accepted(tmp_path, fragment, vendor_id):
    s = _store(tmp_path)
    res = s.add(_sample(fragment))
    assert res["vendor_id"] == vendor_id
    assert s.get(res["vendor_id"], res["device_id"]) is not None


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_the_device_file_is_chosen_over_the_translation_files(tmp_path):
    """A real ifm package ships nine XML members — the device file plus one
    per language — and EVERY one has "IODD1.1" in its name. Selecting by
    filename would eventually parse `...-de.xml`, whose root is
    ExternalTextDocument, as if it were the device.
    """
    s = _store(tmp_path)
    res = s.add(_sample("ifm-00018F_V104326821-20140909-IODD1.1.zip"))
    assert (res["vendor_id"], res["device_id"]) == (310, 399)


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_the_whole_package_is_kept_so_translations_survive(tmp_path):
    """Storing only the device XML would discard every language file, and the
    French labels the UI needs live in `...-fr.xml`."""
    s = _store(tmp_path)
    s.add(_sample("ifm-00018F_V104326821-20140909-IODD1.1.zip"))
    stored = list((tmp_path / "iodd").iterdir())
    assert len(stored) == 1
    members = zipfile.ZipFile(stored[0]).namelist()
    assert any(n.endswith("-fr.xml") for n in members)


@pytest.mark.skipif(not SAMPLES.exists(), reason="IODD fixtures not present")
def test_a_utf8_bom_does_not_break_parsing(tmp_path):
    """Every real IODD observed starts with a BOM."""
    assert _sample("SICKAG")[:2] == b"PK"      # it is a zip
    s = _store(tmp_path)
    assert s.add(_sample("SICKAG"))["vendor_id"] == 26
