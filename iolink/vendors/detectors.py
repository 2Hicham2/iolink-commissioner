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
