import asyncio, threading
from asyncua import Server, ua

IOLINK_NS_URI = "http://opcfoundation.org/UA/IOLink/"

class FakeIoLinkServer:
    def __init__(self, ports=2, port=48401):
        self.ip = "127.0.0.1"; self._port = port
        self.endpoint = f"opc.tcp://127.0.0.1:{port}/iolink"
        self.cert_dir = "secrets/opcua"
        self._n = ports; self._loop = None; self._thread = None; self._task = None
        self._modes = {i: 0 for i in range(1, ports + 1)}
        self._sio = {i: False for i in range(1, ports + 1)}
        self._ready = threading.Event()
        self.update_calls = []

    def set_mode(self, port, val):
        self._modes[port] = val
        if self._loop and port in self._pm:
            asyncio.run_coroutine_threadsafe(
                self._pm[port][0].write_value(ua.Variant(val, ua.VariantType.Int32)), self._loop
            ).result(timeout=5)

    def set_sio(self, port, val):
        # Write straight to the live node (like set_mode) so a fast client read
        # can't race the 0.1s poll loop.
        self._sio[port] = val
        if self._loop and port in self._pm:
            asyncio.run_coroutine_threadsafe(
                self._pm[port][1].write_value(ua.Variant(val, ua.VariantType.Boolean)), self._loop
            ).result(timeout=5)

    def get_mode(self, port):
        if self._loop and port in self._pm:
            fut = asyncio.run_coroutine_threadsafe(self._pm[port][0].read_value(), self._loop)
            return fut.result(timeout=5)
        return self._modes[port]

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start(); self._ready.wait(10)

    def _run(self):
        self._loop = asyncio.new_event_loop(); asyncio.set_event_loop(self._loop)
        self._task = self._loop.create_task(self._serve())
        try:
            self._loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        finally:
            self._loop.close()

    async def _serve(self):
        self._srv = Server(); await self._srv.init()
        self._srv.set_endpoint(self.endpoint)
        self._srv.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        idx = await self._srv.register_namespace(IOLINK_NS_URI)
        objects = self._srv.nodes.objects
        master = await objects.add_object(idx, "IOLinkMasterSet")
        ports_folder = await master.add_folder(idx, "Ports")
        enum = ["DEACTIVATED", "IOL_MANUAL", "IOL_AUTOSTART", "DI_C/Q (Pin4)", "DO_C/Q (Pin4)"]
        self._pm = {}
        for i in range(1, self._n + 1):
            pnode = await ports_folder.add_object(idx, f"port{i}")
            conf = await pnode.add_object(idx, "Configuration")
            pm = await conf.add_variable(idx, "PortMode", self._modes[i], ua.VariantType.Int32)
            await pm.add_property(idx, "EnumStrings", [ua.LocalizedText(e) for e in enum])
            await pm.set_writable()

            async def _upd(parent, i=i):
                self.update_calls.append(i)
                return []
            await conf.add_method(idx, "UpdateConfiguration", _upd, [], [])

            sio = await pnode.add_object(idx, "SIOProcessData")
            v = await sio.add_variable(idx, "Value", self._sio[i], ua.VariantType.Boolean)
            self._pm[i] = (pm, v)
        async with self._srv:
            self._ready.set()
            while True:
                for i, (pm, v) in self._pm.items():
                    self._modes[i] = await pm.read_value()
                    await v.write_value(ua.Variant(self._sio[i], ua.VariantType.Boolean))
                await asyncio.sleep(0.1)

    def stop(self):
        if self._loop and self._task:
            self._loop.call_soon_threadsafe(self._task.cancel)
        if self._thread:
            self._thread.join(timeout=5)
