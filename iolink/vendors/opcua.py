import asyncio
import re
import socket

from iolink.models import PortInfo
from iolink.vendors.base import DriverError
from iolink.vendors.opcua_conn import load_opcua_config, opcua_session
from iolink.vendors.opcua_cert import ensure_client_cert
from iolink.vendors.opcua_model import mode_from_enum_text, std_index_for_mode

IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"
IFM_NS_URI = "http://ifm.com/IoTCore/"

# ifm IoT-Core port mode integers (used by the ns=5 mode/setdata method)
_IFM_MODE_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}


def _is_port_node_name(name: str) -> bool:
    """True for a per-port BrowseName like 'port1' or 'port[8]', False for
    the 'Ports' container folder or anything else. Handles both the
    bracketed form used by real masters (port[8]) and the plain form."""
    return re.match(r"(?i)^port\[?\d+\]?$", name or "") is not None


class OpcUaDriver:
    """Configures IO-Link master ports over the standardized OPC UA
    IO-Link companion spec. Same VendorDriver contract as AutoDriver."""

    def __init__(self, ip=None, config_path="secrets/opcua/opcua_config.json",
                 cert_dir="secrets/opcua", _endpoint=None, _insecure=False):
        self._ip = ip
        self._config_path = config_path
        self._cert_dir = cert_dir
        self._endpoint = _endpoint      # test override
        self._insecure = _insecure      # test override: NoSecurity + anonymous

    def capabilities(self) -> dict:
        return {"can_write_mode": True, "can_write_name": False,
                "can_write_unit": False, "name_readback": False}

    # ---- sync driver surface (wraps async ops) ----
    def probe(self, ip: str):
        try:
            return asyncio.run(self._probe(ip))
        except DriverError:
            return None

    def read_ports(self, ip: str):
        return asyncio.run(self._read_ports(ip))

    def write_port_mode(self, ip, port, mode):
        return asyncio.run(self._write_port_mode(ip, port, mode))

    def write_port_name(self, ip, port, name) -> bool:
        return False  # standardized model has no clean per-port name write

    def write_port_unit(self, ip, port, unit):
        raise DriverError("unit_not_writable")

    def identify(self, ip: str) -> dict:
        return asyncio.run(self._identify(ip))

    # ---- async internals ----
    async def _config(self, ip):
        cfg = load_opcua_config(self._config_path, ip)
        if self._insecure:
            cfg = dict(cfg); cfg["_insecure"] = True
            if self._endpoint:
                cfg["_endpoint"] = self._endpoint
            return cfg
        host = socket.gethostname()
        app_uri = f"urn:{host}:sigma-commissioner"
        cert, key = await ensure_client_cert(self._cert_dir, app_uri, host)
        cfg = dict(cfg); cfg.update({"cert": cert, "key": key, "app_uri": app_uri})
        return cfg

    async def _connect(self, ip, cfg):
        # test path: plain client, no security, anonymous
        if cfg.get("_insecure"):
            from asyncua import Client
            client = Client(cfg.get("_endpoint") or f"opc.tcp://{ip}:4843", timeout=10)
            await client.connect()
            return client, True
        return None, False

    async def _find_master(self, client):
        ns = await client.get_namespace_index(IOLINK_NS_URI)
        # Search for the 'IOLinkMasterSet' object. It is normally a direct child
        # of Objects, so check every child at each level BEFORE descending
        # (true breadth-first) — this avoids recursing into large vendor
        # subtrees (the ifm device tree has 600+ nodes) when the target sits
        # right at the top.
        async def find_master(node, depth=0):
            if depth > 4:
                return None
            children = await node.get_children()
            for ch in children:
                bn = await ch.read_browse_name()
                if bn.NamespaceIndex == ns and bn.Name == "IOLinkMasterSet":
                    return ch
            for ch in children:
                found = await find_master(ch, depth + 1)
                if found:
                    return found
            return None
        master = await find_master(client.nodes.objects)
        if master is None:
            raise DriverError("no_iolink_model")
        # collect port nodes anywhere under master
        ports = []
        async def collect(node, depth=0):
            if depth > 3:
                return
            for ch in await node.get_children():
                bn = await ch.read_browse_name()
                if _is_port_node_name(bn.Name) and (await ch.get_children()):
                    ports.append((bn.Name, ch))
                else:
                    await collect(ch, depth + 1)
        await collect(master)
        # order by trailing number in the browse name
        def portnum(name):
            digits = "".join(c for c in name if c.isdigit())
            return int(digits) if digits else 0
        ports.sort(key=lambda t: portnum(t[0]))
        return master, [p for _, p in ports]

    async def _child_by_path(self, node, *names):
        cur = node
        for nm in names:
            nxt = None
            for ch in await cur.get_children():
                if (await ch.read_browse_name()).Name == nm:
                    nxt = ch; break
            if nxt is None:
                return None
            cur = nxt
        return cur

    async def _read_one_port(self, client, i, pnode):
        pm = await self._child_by_path(pnode, "Configuration", "PortMode")
        mode = ""
        if pm is not None:
            raw = await pm.read_value()
            enum_prop = await self._child_by_path(pm, "EnumStrings")
            if enum_prop is not None:
                texts = [lt.Text for lt in await enum_prop.read_value()]
                mode = mode_from_enum_text(texts[raw]) if 0 <= raw < len(texts) else str(raw)
            else:
                mode = str(raw)
        value = ""
        if mode in ("DI", "DO"):
            sio = await self._child_by_path(pnode, "SIOProcessData", "Value")
            if sio is not None:
                v = await sio.read_value()
                value = "High" if v in (True, 1, "1") else "Low"
        return PortInfo(port=i, connected_device="", mode=mode, value=value)

    async def _probe(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        if not insec:
            async with opcua_session(ip, cfg) as client:
                _, ports = await self._find_master(client)
                return len(ports)
        try:
            _, ports = await self._find_master(client)
            return len(ports)
        finally:
            await client.disconnect()

    async def _identify(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        ctx = None
        if not insec:
            ctx = opcua_session(ip, cfg); client = await ctx.__aenter__()
        try:
            master, ports = await self._find_master(client)
            # product/vendor/mac from the standard DeviceSet or Server info if present
            name_node = await self._child_by_path(client.nodes.objects, "Server", "ServerStatus", "BuildInfo")
            product = ""
            try:
                bi = await name_node.read_value(); product = getattr(bi, "ProductName", "") or ""
            except Exception:
                product = ""
            # The standardized IO-Link OPC UA model doesn't always expose a
            # MAC address; synthesize a stable, unique key from the IP so the
            # device stays keyable in inventory storage (which primary-keys
            # masters on mac).
            return {"mac": f"opcua:{ip}", "product_code": product, "vendor": "",
                    "type_string": product, "port_count": len(ports),
                    "driver": "opcua", "kind": "iolink_master"}
        finally:
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            elif insec:
                await client.disconnect()

    async def _read_ports(self, ip):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        if not insec:
            async with opcua_session(ip, cfg) as client:
                _, ports = await self._find_master(client)
                return [await self._read_one_port(client, i + 1, pn)
                        for i, pn in enumerate(ports)]
        try:
            _, ports = await self._find_master(client)
            return [await self._read_one_port(client, i + 1, pn)
                    for i, pn in enumerate(ports)]
        finally:
            await client.disconnect()

    async def _write_port_mode(self, ip, port, mode):
        cfg = await self._config(ip)
        client, insec = await self._connect(ip, cfg)
        ctx = None
        if not insec:
            ctx = opcua_session(ip, cfg); client = await ctx.__aenter__()
        try:
            _, ports = await self._find_master(client)
            if not (1 <= port <= len(ports)):
                raise DriverError("bad_port")
            # Hybrid write: prefer the ifm IoT-Core setdata method — validated
            # live on the AL1590. The standardized Configuration/PortMode node
            # is read-only there, and its UpdateConfiguration method needs
            # config values the ifm firmware won't expose (BadNotImplemented on
            # read). So use the standardized path only for non-ifm masters.
            ifm_idx = await self._ifm_namespace(client)
            if ifm_idx is not None:
                await self._ifm_set_mode(client, ifm_idx, port, mode)
            else:
                await self._std_set_mode(client, ports[port - 1], mode)
        finally:
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            elif insec:
                await client.disconnect()

    async def _ifm_namespace(self, client):
        """Return the ifm IoT-Core namespace index, or None if absent."""
        try:
            return await client.get_namespace_index(IFM_NS_URI)
        except Exception:  # noqa: BLE001 - ValueError when the URI isn't registered
            return None

    async def _ifm_set_mode(self, client, ifm_idx, port, mode):
        """Set the port mode via the ifm IoT-Core `mode/setdata` method, which
        takes the ifm JSON payload string `{"value": <int>}` (0=Disabled,
        1=DI, 2=DO, 3=IO-Link). Validated live on the AL1590."""
        ival = _IFM_MODE_INT.get(mode)
        if ival is None:
            raise DriverError("bad_mode")
        root = None
        for ch in await client.nodes.objects.get_children():
            if ch.nodeid.NamespaceIndex == ifm_idx:
                root = ch
                break
        if root is None:
            raise DriverError("no_ifm_model")
        modenode = await self._child_by_path(root, "iolinkmaster", f"port[{port}]", "mode")
        setd = await self._child_by_path(modenode, "setdata") if modenode else None
        if setd is None:
            raise DriverError("mode_not_writable")
        from asyncua import ua
        await modenode.call_method(
            setd, ua.Variant('{"value":%d}' % ival, ua.VariantType.String))

    async def _std_set_mode(self, client, pnode, mode):
        """Standardized companion-spec write: set Configuration/PortMode then
        invoke UpdateConfiguration. Used for non-ifm masters; not yet validated
        on real standardized-only hardware (no such device available)."""
        pm = await self._child_by_path(pnode, "Configuration", "PortMode")
        if pm is None:
            raise DriverError("mode_not_writable")
        enum_prop = await self._child_by_path(pm, "EnumStrings")
        texts = [lt.Text for lt in await enum_prop.read_value()] if enum_prop else []
        from asyncua import ua
        await pm.write_value(ua.Variant(std_index_for_mode(mode, texts), ua.VariantType.Int32))
        upd = await self._child_by_path(pnode, "Configuration", "UpdateConfiguration")
        if upd is not None:
            parent = await upd.get_parent()
            await parent.call_method(upd)
