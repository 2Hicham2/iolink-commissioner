"""IODD XML -> DeviceDescription.

Pure: no network, no driver, no state.

Two things about real IODD files drive this design, both verified against the
fixtures in docs/iodd-samples rather than taken from the specification:

1. Scaling belongs to the MENU REFERENCE, not the variable. `gradient`,
   `offset`, `unitCode` and `displayFormat` sit on `<VariableRef>`, so the same
   variable is presented in bar, psi or MPa depending on which menu references
   it. The device always stores raw.
2. Labels are indirect and multilingual. Every name is a `textId`, resolved
   from the device file's ExternalTextCollection and overlaid with the sibling
   translation members (`...-fr.xml`).
"""
import xml.etree.ElementTree as ET

from iolink.iodd.types import (Datatype, DeviceDescription, IoddEvent, Menu,
                               Param)

_XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"

# Children of DeviceFunction we know how to handle. Anything else is recorded
# as a warning rather than dropped silently.
_KNOWN_FUNCTION_CHILDREN = {
    "DatatypeCollection", "VariableCollection", "ProcessDataCollection",
    "ProcessDataRefCollection", "EventCollection", "UserInterface", "Features",
    "CommNetworkProfile", "ErrorTypeCollection",
}

# Role menu sets -> the role name we expose. Observer is deliberately omitted:
# it is a read-only operator view and this is a commissioning tool.
_ROLE_SETS = {"MaintenanceRoleMenuSet": "maintenance",
              "SpecialistRoleMenuSet": "specialist"}

_ROLE_MENUS = ("IdentificationMenu", "ParameterMenu",
               "ObservationMenu", "DiagnosisMenu")


class IoddParseError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _tag(elem) -> str:
    """Local tag name, namespace stripped. IODD 1.0 declares .../2009/11 and
    1.1 declares .../2010/10, so matching on the namespace would make the
    parser fail on whichever version it was not written against."""
    return elem.tag.rsplit("}", 1)[-1]


def _find(root, name: str):
    for elem in root.iter():
        if _tag(elem) == name:
            return elem
    return None


def _texts(root) -> dict:
    """textId -> label from one document's Language blocks."""
    out: dict[str, dict] = {}
    for elem in root.iter():
        if _tag(elem) not in ("PrimaryLanguage", "Language"):
            continue
        lang = next((v for k, v in elem.attrib.items() if k.endswith("lang")),
                    "primary")
        bucket = out.setdefault(lang, {})
        for text in elem:
            if _tag(text) == "Text" and "id" in text.attrib:
                bucket[text.attrib["id"]] = text.attrib.get("value", "")
    return out


def _build_text_map(root, translations: dict | None) -> dict:
    """Merge the device file's languages with the sibling translation files.

    Preference is French, then English, then whatever the file calls primary.
    A textId that resolves to nothing falls back to the textId itself rather
    than to an empty string, so an untranslated field stays identifiable
    instead of silently blank.
    """
    by_lang = _texts(root)
    for lang, xml in (translations or {}).items():
        try:
            extra = _texts(ET.fromstring(xml))
        except ET.ParseError:
            continue
        for found_lang, texts in extra.items():
            by_lang.setdefault(found_lang if found_lang != "primary" else lang,
                               {}).update(texts)

    merged: dict = {}
    for lang in ("primary", "en", "fr"):          # later wins
        merged.update(by_lang.get(lang, {}))
    return merged


def _label(texts: dict, text_id: str | None) -> str:
    if not text_id:
        return ""
    return texts.get(text_id) or text_id


def _simple_datatype(elem) -> Datatype | None:
    """A Datatype/SimpleDatatype element -> our Datatype. `kind` comes from the
    namespaced xsi:type attribute, not from the tag name."""
    kind = elem.attrib.get(_XSI_TYPE, "")
    if not kind:
        return None
    try:
        bits = int(elem.attrib.get("bitLength", 0))
    except ValueError:
        bits = 0
    if kind == "BooleanT" and not bits:
        bits = 1
    return Datatype(kind=kind, bit_length=bits)


def _collect_datatypes(root) -> dict:
    out: dict[str, Datatype] = {}
    collection = _find(root, "DatatypeCollection")
    if collection is None:
        return out
    for elem in collection:
        if _tag(elem) != "Datatype":
            continue
        dt = _simple_datatype(elem)
        if dt is not None and "id" in elem.attrib:
            out[elem.attrib["id"]] = dt
    return out


def _constraints(elem, texts: dict) -> tuple:
    """(minimum, maximum, values) from a Variable or RecordItem element."""
    minimum = maximum = None
    values: dict = {}
    for child in elem.iter():
        name = _tag(child)
        if name == "ValueRange":
            try:
                minimum = float(child.attrib.get("lowerValue"))
                maximum = float(child.attrib.get("upperValue"))
            except (TypeError, ValueError):
                pass
        elif name == "SingleValue" and "value" in child.attrib:
            label_elem = next((c for c in child if _tag(c) == "Name"), None)
            raw = child.attrib["value"]
            try:
                key = int(raw)
            except ValueError:
                key = raw
            values[key] = _label(
                texts, label_elem.attrib.get("textId") if label_elem is not None
                else None)
    return minimum, maximum, values


def _record_items(elem, texts: dict) -> dict:
    """subindex -> item description, for every RecordItem under `elem`.

    Shared by ordinary variables and by process data: a RecordT is a RecordT
    whichever collection it was declared in.
    """
    items: dict = {}
    for rec in elem.iter():
        if _tag(rec) != "RecordItem":
            continue
        try:
            subindex = int(rec.attrib.get("subindex"))
            offset = int(rec.attrib.get("bitOffset", 0))
        except (TypeError, ValueError):
            continue
        simple = next((c for c in rec if _tag(c) == "SimpleDatatype"), None)
        item_dt = _simple_datatype(simple) if simple is not None else None
        if item_dt is None:
            continue
        rec_name = next((c for c in rec if _tag(c) == "Name"), None)
        r_min, r_max, r_values = _constraints(rec, texts)
        items[subindex] = {
            "datatype": Datatype(kind=item_dt.kind,
                                 bit_length=item_dt.bit_length,
                                 bit_offset=offset),
            "name": _label(texts, rec_name.attrib.get("textId")
                           if rec_name is not None else None),
            "minimum": r_min, "maximum": r_max, "values": r_values,
        }
    return items


def _process_data_variable(root, datatypes: dict, texts: dict):
    """The pseudo-variable the menus reference as `V_ProcessDataInput`.

    Menus address process data through ordinary VariableRef/RecordItemRef
    elements pointing at `V_ProcessDataInput`, but that id is only DECLARED in
    the device file (`<StdVariableRef>`); its definition lives in
    IODD-StandardDefinitions, which ships in no device package. Without this
    the references resolve to nothing and every process value is silently
    dropped from the tree.

    We do not need that external file: `<ProcessDataIn>` already describes the
    layout completely. `index` is -1 because process data has no ISDU index —
    a real index must never be inferred from it.
    """
    pdin = _find(root, "ProcessDataIn")
    if pdin is None:
        return None

    dt = None
    for child in pdin:
        if _tag(child) == "Datatype":
            dt = _simple_datatype(child)
        elif _tag(child) == "DatatypeRef":
            dt = datatypes.get(child.attrib.get("datatypeId"))

    items = _record_items(pdin, texts)
    if not items:
        # A scalar process value: one item at subindex 0, which is how a
        # VariableRef (rather than a RecordItemRef) addresses it.
        if dt is None:
            return None
        items = {0: {"datatype": dt, "name": "",
                     "minimum": None, "maximum": None, "values": {}}}

    name_elem = next((c for c in pdin if _tag(c) == "Name"), None)
    return {
        "index": -1,
        "source": "pdin",
        "access": "ro",
        "datatype": dt,
        "name": _label(texts, name_elem.attrib.get("textId")
                       if name_elem is not None else None),
        "minimum": None, "maximum": None, "values": {},
        "items": items,
    }


def _collect_events(root, texts: dict) -> dict:
    """code(int) -> IoddEvent, from the EventCollection. The `code` attribute is
    decimal in the spec; a hex spelling is tolerated so a non-conforming file
    still decodes rather than dropping the event."""
    out: dict = {}
    collection = _find(root, "EventCollection")
    if collection is None:
        return out
    for ev in collection:
        if _tag(ev) != "Event" or "code" not in ev.attrib:
            continue
        raw = ev.attrib["code"]
        try:
            code = int(raw)
        except ValueError:
            try:
                code = int(raw, 16)
            except ValueError:
                continue
        name_elem = next((c for c in ev if _tag(c) == "Name"), None)
        desc_elem = next((c for c in ev if _tag(c) == "Description"), None)
        out[code] = IoddEvent(
            code=code, type=ev.attrib.get("type", ""),
            name=_label(texts, name_elem.attrib.get("textId")
                        if name_elem is not None else None),
            description=_label(texts, desc_elem.attrib.get("textId")
                               if desc_elem is not None else None))
    return out


def _collect_variables(root, datatypes: dict, texts: dict) -> dict:
    """variableId -> everything needed to build a Param, minus the menu-supplied
    scaling and unit."""
    out: dict = {}
    collection = _find(root, "VariableCollection")
    if collection is None:
        return out
    for var in collection:
        if _tag(var) != "Variable" or "id" not in var.attrib:
            continue
        try:
            index = int(var.attrib.get("index"))
        except (TypeError, ValueError):
            continue

        dt = None
        for child in var:
            if _tag(child) == "Datatype":
                dt = _simple_datatype(child)
            elif _tag(child) == "DatatypeRef":
                dt = datatypes.get(child.attrib.get("datatypeId"))
        name_elem = next((c for c in var if _tag(c) == "Name"), None)
        minimum, maximum, values = _constraints(var, texts)

        out[var.attrib["id"]] = {
            "index": index,
            "source": "isdu",
            "access": var.attrib.get("accessRights", "rw"),
            "datatype": dt,
            "name": _label(texts, name_elem.attrib.get("textId")
                           if name_elem is not None else None),
            "minimum": minimum, "maximum": maximum, "values": values,
            "items": _record_items(var, texts),
        }
    return out


def _scaled(base: Datatype, ref) -> Datatype:
    """Apply the menu reference's presentation to a variable's datatype.

    This is the correction the real files forced: gradient/offset live on
    <VariableRef>, so one variable can be shown in bar in one menu and psi in
    another. The stored value never changes; only its presentation does.
    """
    def _num(key):
        try:
            return float(ref.attrib[key])
        except (KeyError, TypeError, ValueError):
            return None

    return Datatype(kind=base.kind, bit_length=base.bit_length,
                    bit_offset=base.bit_offset,
                    gradient=_num("gradient"), offset=_num("offset"),
                    display_format=ref.attrib.get("displayFormat", ""))


def _param_from_ref(ref, variables: dict, texts: dict) -> Param | None:
    var = variables.get(ref.attrib.get("variableId"))
    if var is None:
        return None
    unit = ref.attrib.get("unitCode", "")
    source = var.get("source", "isdu")

    if _tag(ref) == "RecordItemRef":
        try:
            subindex = int(ref.attrib.get("subindex"))
        except (TypeError, ValueError):
            return None
        item = var["items"].get(subindex)
        if item is None:
            return None
        return Param(index=var["index"], subindex=subindex,
                     name=item["name"] or var["name"], description="",
                     access=var["access"],
                     datatype=_scaled(item["datatype"], ref), unit=unit,
                     minimum=item["minimum"], maximum=item["maximum"],
                     values=dict(item["values"]), source=source)

    if source == "pdin":
        # A scalar process value, parked at subindex 0 by _process_data_variable.
        item = var["items"].get(0)
        if item is None:
            return None
        return Param(index=var["index"], subindex=0,
                     name=var["name"] or item["name"], description="",
                     access=var["access"],
                     datatype=_scaled(item["datatype"], ref), unit=unit,
                     minimum=item["minimum"], maximum=item["maximum"],
                     values=dict(item["values"]), source=source)

    if var["datatype"] is None:
        return None
    return Param(index=var["index"], subindex=0, name=var["name"],
                 description="", access=var["access"],
                 datatype=_scaled(var["datatype"], ref), unit=unit,
                 minimum=var["minimum"], maximum=var["maximum"],
                 values=dict(var["values"]), source=source)


def _condition(ref, variables: dict):
    """A MenuRef's <Condition variableId=... value=...> as (index, raw value).

    Devices ship one menu variant per unit and gate them on a setting
    variable. Ignoring these renders every parameter once per variant, which
    is what the PN7070 does three times over.
    """
    cond = next((c for c in ref if _tag(c) == "Condition"), None)
    if cond is None:
        return None
    var = variables.get(cond.attrib.get("variableId"))
    if var is None or var.get("source") == "pdin":
        # A condition is resolved by an ISDU read. Process data has no index to
        # read, so a menu gated on it could never be evaluated — treating it as
        # unconditional shows the menu rather than losing it.
        return None
    try:
        return (var["index"], int(cond.attrib["value"]))
    except (KeyError, TypeError, ValueError):
        return None


def _build_menu(menu_elem, menus: dict, variables: dict, texts: dict,
                seen: frozenset, condition=None) -> Menu:
    name_elem = next((c for c in menu_elem if _tag(c) == "Name"), None)
    params: list = []
    submenus: list = []
    for child in menu_elem:
        kind = _tag(child)
        if kind in ("VariableRef", "RecordItemRef"):
            param = _param_from_ref(child, variables, texts)
            if param is not None:
                params.append(param)
        elif kind == "MenuRef":
            ref_id = child.attrib.get("menuId")
            # A malformed file could reference a menu cycle; the seen set keeps
            # a bad IODD from hanging the app rather than merely failing.
            if ref_id in menus and ref_id not in seen:
                submenus.append(_build_menu(
                    menus[ref_id], menus, variables, texts, seen | {ref_id},
                    condition=_condition(child, variables)))
    return Menu(name=_label(texts, name_elem.attrib.get("textId")
                            if name_elem is not None else None),
                params=params, submenus=submenus, condition=condition)


def parse_iodd(xml: bytes, translations: dict | None = None) -> DeviceDescription:
    """Parse a device XML. `translations` maps a language code to the bytes of
    that language's sibling member (e.g. {"fr": <...-fr.xml bytes>})."""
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
            if _tag(child) not in _KNOWN_FUNCTION_CHILDREN:
                warnings.append(f"unhandled element: {_tag(child)}")

    texts = _build_text_map(root, translations)
    datatypes = _collect_datatypes(root)
    events = _collect_events(root, texts)
    variables = _collect_variables(root, datatypes, texts)
    process_data = _process_data_variable(root, datatypes, texts)
    if process_data is not None:
        variables["V_ProcessDataInput"] = process_data

    menus_by_id = {e.attrib["id"]: e for e in root.iter()
                   if _tag(e) == "Menu" and "id" in e.attrib}

    roles: dict = {}
    for elem in root.iter():
        role = _ROLE_SETS.get(_tag(elem))
        if role is None:
            continue
        built: list = []
        for child in elem:
            if _tag(child) not in _ROLE_MENUS:
                continue
            target = menus_by_id.get(child.attrib.get("menuId"))
            if target is None:
                continue
            built.append(_build_menu(target, menus_by_id, variables, texts,
                                     frozenset({child.attrib["menuId"]})))
        if built:
            roles[role] = built

    if not roles and menus_by_id:
        # A file with menus but no role sets still deserves a usable view.
        warnings.append("no role menu sets; exposing a single menu tree")
        roles["default"] = [_build_menu(e, menus_by_id, variables, texts,
                                        frozenset({i}))
                            for i, e in menus_by_id.items()]

    # DeviceVariant carries a Name textId plus a plain productId attribute.
    # The textId is translated; productId is the catalogue code and is the
    # better fallback, since a blank product name makes the IODD list unusable.
    product = _find(root, "DeviceVariant")
    product_name = ""
    if product is not None:
        pname = next((c for c in product if _tag(c) == "Name"), None)
        if pname is not None:
            product_name = _label(texts, pname.attrib.get("textId"))
        if not product_name:
            product_name = product.attrib.get("productId", "")

    document = _find(root, "DocumentInfo")
    version = document.attrib.get("version", "") if document is not None else ""

    return DeviceDescription(
        vendor_id=vendor_id, device_id=device_id,
        vendor_name=identity.attrib.get("vendorName", ""),
        product_name=product_name, iodd_version=version,
        menus=roles, events=events, warnings=warnings)
