def flatten_tree(resp: dict) -> set[str]:
    """Leaf service/data paths from an ifm IoT-Core `gettree` response, with the
    device-root identifier stripped. e.g. 'iolinkmaster/port[1]/mode/setdata'."""
    root = resp.get("data", resp)
    paths: set[str] = set()

    def walk(node: dict, prefix: str) -> None:
        ident = node.get("identifier", "")
        here = f"{prefix}/{ident}" if prefix else ident
        subs = node.get("subs") or []
        if not subs:                      # leaf → a service/data endpoint
            if here:
                paths.add(here)
            return
        for child in subs:
            walk(child, here)

    for child in root.get("subs", []) or []:
        walk(child, "")
    return paths


import re


def _count_indexed(paths: set[str], prefix: str) -> int:
    """Count distinct port[N] indices among paths beginning with `prefix`."""
    seen: set[int] = set()
    pat = re.compile(re.escape(prefix) + r"(\d+)\]")
    for p in paths:
        m = pat.match(p)
        if m:
            seen.add(int(m.group(1)))
    return len(seen)


from iolink.vendors.profile import DeviceProfile


def detect_iolink_master(tree: dict) -> DeviceProfile | None:
    paths = flatten_tree(tree)
    ports = _count_indexed(paths, "iolinkmaster/port[")
    if ports == 0:
        return None
    can_mode = any(re.match(r"iolinkmaster/port\[\d+\]/mode/setdata", p) for p in paths)
    has_appspecifictag = any(
        re.search(r"iolinkmaster/port\[\d+\]/iolinkdevice/applicationspecifictag/setdata", p)
        for p in paths)
    has_iolwrite = any("iolwriteacyclic/setdata" in p for p in paths)
    # Prefer applicationspecifictag (plain string, simpler) when both exist.
    if has_appspecifictag:
        name_write_kind = "appspecifictag"
        name_write_path = "iolinkmaster/port[{i}]/iolinkdevice/applicationspecifictag"
    elif has_iolwrite:
        name_write_kind = "iolwriteacyclic"
        name_write_path = "iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
    else:
        name_write_kind = None
        name_write_path = None
    # Acyclic parameter access. Read and write are detected separately: a master
    # may expose one without the other, and claiming both would turn a missing
    # endpoint into a runtime failure instead of a hidden button.
    can_read_isdu = any("iolreadacyclic/getdata" in p for p in paths)
    can_write_isdu = has_iolwrite
    can_read_pdin = any("iolinkdevice/pdin/getdata" in p for p in paths)
    return DeviceProfile(
        kind="iolink_master",
        port_count=ports,
        capabilities={"can_write_mode": can_mode,
                      "can_write_name": name_write_kind is not None,
                      "can_write_unit": False,
                      "can_read_isdu": can_read_isdu,
                      "can_write_isdu": can_write_isdu,
                      "can_read_pdin": can_read_pdin},
        mode_path="iolinkmaster/port[{i}]/mode" if can_mode else None,
        productname_path="iolinkmaster/port[{i}]/iolinkdevice/productname",
        name_write_path=name_write_path,
        name_write_kind=name_write_kind,
        isdu_read_path=("iolinkmaster/port[{i}]/iolinkdevice/iolreadacyclic"
                        if can_read_isdu else None),
        isdu_write_path=("iolinkmaster/port[{i}]/iolinkdevice/iolwriteacyclic"
                         if can_write_isdu else None),
        pdin_path=("iolinkmaster/port[{i}]/iolinkdevice/pdin"
                   if can_read_pdin else None),
    )


def detect_remote_io(tree: dict) -> DeviceProfile | None:
    paths = flatten_tree(tree)
    ports = _count_indexed(paths, "io/port[")
    if ports == 0:
        return None
    can_invert = any(re.search(r"io/port\[\d+\]/pin[24]/invert/setdata", p) for p in paths)
    can_ip = any("fieldbussetup/network/ipaddress/setdata" in p for p in paths)
    return DeviceProfile(
        kind="remote_io",
        port_count=ports,
        capabilities={"kind": "remote_io", "can_write_name": True,
                      "can_write_unit": False, "can_write_mode": False,
                      "can_write_invert": can_invert,
                      "can_write_debounce": True, "can_write_hold": True,
                      "can_write_ip": can_ip,
                      # A remote-IO module has no IO-Link device behind a port,
                      # so there is no acyclic channel to speak to.
                      "can_read_isdu": False, "can_write_isdu": False,
                      "can_read_pdin": False},
        pdin_path=None,
    )
