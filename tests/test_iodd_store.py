import io
import zipfile

import pytest

from iolink.iodd.store import IoddStore, IoddStoreError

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
