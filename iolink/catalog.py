import json
import re
from pathlib import Path
from typing import List, Optional

from iolink.models import CatalogEntry

_DATA = Path(__file__).parent / "data" / "catalog.json"


class Catalog:
    def __init__(self, entries: List[CatalogEntry]):
        self._entries = entries

    @classmethod
    def load_default(cls) -> "Catalog":
        raw = json.loads(_DATA.read_text(encoding="utf-8"))
        return cls([CatalogEntry(**row) for row in raw])

    def add(self, entry: CatalogEntry) -> None:
        self._entries.append(entry)

    def match_vendor_device(self, vendor_id, device_id) -> Optional[CatalogEntry]:
        if vendor_id is None or device_id is None:
            return None
        for e in self._entries:
            if e.vendor_id == vendor_id and e.device_id == device_id:
                return e
        return None

    def match_oui(self, oui: str) -> Optional[CatalogEntry]:
        oui = oui.lower()
        for e in self._entries:
            if e.oui and e.oui.lower() == oui:
                return e
        return None

    def match_type_string(self, type_string: str) -> Optional[CatalogEntry]:
        for e in self._entries:
            if e.type_pattern and re.search(e.type_pattern, type_string):
                return e
        return None
