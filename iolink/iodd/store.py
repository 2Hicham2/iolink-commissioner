"""Uploaded IODD packages, keyed by the device identity inside the file.

Deliberately not keyed by the uploaded filename: a mislabelled upload would
otherwise resolve for the wrong sensor and write to the wrong indices.
"""
import io
import os
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone

from iolink.iodd.parser import IoddParseError, parse_iodd


class IoddStoreError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


def _device_xml(zip_bytes: bytes) -> bytes:
    """The device description out of an IODD package.

    Selection is by ROOT ELEMENT, not by filename. A real package ships the
    device file alongside one translation file per language, and every one of
    them carries "IODD1.1" in its name — picking by name would eventually
    return `...-de.xml` and parse a translation as if it were the device.
    The device file is the one whose root is <IODevice>; translations are
    <ExternalTextDocument>.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise IoddStoreError("iodd_invalid") from exc

    xmls = [n for n in archive.namelist() if n.lower().endswith(".xml")]
    if not xmls:
        raise IoddStoreError("iodd_invalid")

    fallback = None
    for name in xmls:
        data = archive.read(name)
        if fallback is None:
            fallback = data
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            continue
        if root.tag.rsplit("}", 1)[-1] == "IODevice":
            return data
    return fallback


def _translations(zip_bytes: bytes) -> dict:
    """Language code -> that language's translation member.

    Only French is collected: it is the app's UI language, and pulling every
    language would parse eight documents to display one.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        return {}
    out = {}
    for name in archive.namelist():
        stem = name[:-4].lower() if name.lower().endswith(".xml") else ""
        if stem.endswith("-fr"):
            out["fr"] = archive.read(name)
    return out


class IoddStore:
    def __init__(self, data_dir: str, db_path: str):
        self._dir = data_dir
        os.makedirs(self._dir, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            'CREATE TABLE IF NOT EXISTS iodds ('
            '"vendor_id" INTEGER, "device_id" INTEGER, "product_name" TEXT, '
            '"iodd_version" TEXT, "uploaded_at" TEXT, "path" TEXT, '
            'PRIMARY KEY ("vendor_id", "device_id"))')
        self._conn.commit()
        self._cache: dict = {}

    def add(self, zip_bytes: bytes) -> dict:
        xml = _device_xml(zip_bytes)
        try:
            desc = parse_iodd(xml, _translations(zip_bytes))
        except IoddParseError as exc:
            # Nothing is written on rejection: an unparseable IODD must never
            # enter the store, or every later lookup inherits the problem.
            raise IoddStoreError("iodd_invalid") from exc

        key = (desc.vendor_id, desc.device_id)
        replaced = self.get(*key) is not None
        # Keep the WHOLE package, not just the device XML: translations ship as
        # sibling members (`...-fr.xml`), so storing only the device file would
        # discard every language but the primary one.
        path = os.path.join(self._dir, f"{desc.vendor_id}-{desc.device_id}.zip")
        with open(path, "wb") as fh:
            fh.write(zip_bytes)
        self._conn.execute(
            'INSERT INTO iodds ("vendor_id","device_id","product_name",'
            '"iodd_version","uploaded_at","path") VALUES (?,?,?,?,?,?) '
            'ON CONFLICT("vendor_id","device_id") DO UPDATE SET '
            '"product_name"=excluded."product_name", '
            '"iodd_version"=excluded."iodd_version", '
            '"uploaded_at"=excluded."uploaded_at", "path"=excluded."path"',
            (desc.vendor_id, desc.device_id, desc.product_name or desc.vendor_name,
             desc.iodd_version, datetime.now(timezone.utc).isoformat(), path))
        self._conn.commit()
        self._cache.pop(key, None)
        return {"vendor_id": desc.vendor_id, "device_id": desc.device_id,
                "product_name": desc.product_name or desc.vendor_name,
                "iodd_version": desc.iodd_version, "replaced": replaced,
                "warnings": desc.warnings}

    def get(self, vendor_id: int, device_id: int):
        key = (vendor_id, device_id)
        if key in self._cache:
            return self._cache[key]
        row = self._conn.execute(
            'SELECT "path" FROM iodds WHERE "vendor_id"=? AND "device_id"=?',
            key).fetchone()
        if row is None:
            return None
        try:
            with open(row["path"], "rb") as fh:
                raw = fh.read()
            desc = parse_iodd(_device_xml(raw), _translations(raw))
        except (OSError, IoddParseError, IoddStoreError):
            return None          # row without a readable package: treat as absent
        self._cache[key] = desc
        return desc

    def list(self) -> list[dict]:
        rows = self._conn.execute(
            'SELECT "vendor_id","device_id","product_name","iodd_version",'
            '"uploaded_at" FROM iodds ORDER BY "vendor_id","device_id"').fetchall()
        return [dict(r) for r in rows]

    def delete(self, vendor_id: int, device_id: int) -> bool:
        key = (vendor_id, device_id)
        row = self._conn.execute(
            'SELECT "path" FROM iodds WHERE "vendor_id"=? AND "device_id"=?',
            key).fetchone()
        if row is None:
            return False
        self._conn.execute(
            'DELETE FROM iodds WHERE "vendor_id"=? AND "device_id"=?', key)
        self._conn.commit()
        self._cache.pop(key, None)
        try:
            os.remove(row["path"])
        except OSError:
            pass                 # the row is gone; a stray file is not a failure
        return True
