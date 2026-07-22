import asyncio
import re
import socket

from iolink.models import PortInfo
from iolink.vendors.base import DriverError
from iolink.vendors.opcua_conn import load_opcua_config, opcua_session
from iolink.vendors.opcua_cert import ensure_client_cert
from iolink.vendors.opcua_model import mode_from_enum_text, std_index_for_mode

IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"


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
        # breadth-first search for an object named 'IOLinkMasterSet' in that ns,
        # then its per-port nodes (children whose BrowseName starts with 'port')
        async def find_master(node, depth=0):
            if depth > 4:
                return None
            for ch in await node.get_children():
                bn = await ch.read_browse_name()
                if bn.NamespaceIndex == ns and bn.Name == "IOLinkMasterSet":
                    return ch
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
            pnode = ports[port - 1]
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
        finally:
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            elif insec:
                await client.disconnect()
