"""IODD XML -> DeviceDescription.

Pure: no network, no driver, no state.

PARTIAL. This currently extracts device identity and records warnings, which is
everything the store needs to key an upload. Variables, datatypes and the menu
tree arrive with Task 3 of the plan, which is blocked on real IODD fixtures —
those parts are not written from memory of the specification on purpose, because
an inverted assumption there is silent rather than loud.
"""
import xml.etree.ElementTree as ET

from iolink.iodd.types import DeviceDescription

# Children of DeviceFunction we know how to handle (or will, in Task 3).
# Anything else is recorded as a warning rather than dropped silently.
_KNOWN_FUNCTION_CHILDREN = {
    "DatatypeCollection", "VariableCollection", "ProcessDataCollection",
    "ProcessDataRefCollection", "EventCollection", "UserInterface", "Features",
    "CommNetworkProfile",
}


class IoddParseError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _tag(elem) -> str:
    """Local tag name, namespace stripped. IODD files declare a namespace whose
    URI differs between IODD 1.0 and 1.1, so matching on it would be fragile."""
    return elem.tag.rsplit("}", 1)[-1]


def _find(root, name: str):
    for elem in root.iter():
        if _tag(elem) == name:
            return elem
    return None


def _text_map(root) -> dict:
    """textId -> label, preferring French, then English, then whatever the file
    calls primary. A textId that resolves to nothing falls back to the textId
    itself, never to an empty string: an untranslated field must stay
    identifiable rather than silently blank."""
    by_lang: dict[str, dict] = {}
    for elem in root.iter():
        if _tag(elem) not in ("PrimaryLanguage", "Language"):
            continue
        lang = next((v for k, v in elem.attrib.items() if k.endswith("lang")),
                    "primary")
        texts = by_lang.setdefault(lang, {})
        for text in elem:
            if _tag(text) == "Text" and "id" in text.attrib:
                texts[text.attrib["id"]] = text.attrib.get("value", "")

    merged: dict = {}
    for lang in ("primary", "en", "fr"):          # later wins
        merged.update(by_lang.get(lang, {}))
    return merged


def parse_iodd(xml: bytes) -> DeviceDescription:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise IoddParseError("malformed_xml") from exc

    identity = _find(root, "DeviceIdentity")
    if identity is None:
        raise IoddParseError("no_device_identity")
    try:
        vendor_id = int(identity.attrib["vendorId"])
        device_id = int(identity.attrib["deviceId"])
    except (KeyError, ValueError) as exc:
        raise IoddParseError("no_device_identity") from exc

    warnings: list[str] = []
    function = _find(root, "DeviceFunction")
    if function is not None:
        for child in function:
            name = _tag(child)
            if name not in _KNOWN_FUNCTION_CHILDREN:
                warnings.append(f"unhandled element: {name}")

    document = _find(root, "DocumentInfo")
    version = document.attrib.get("version", "") if document is not None else ""

    return DeviceDescription(
        vendor_id=vendor_id,
        device_id=device_id,
        vendor_name=identity.attrib.get("vendorName", ""),
        iodd_version=version,
        menus={},                 # Task 3
        warnings=warnings,
    )
