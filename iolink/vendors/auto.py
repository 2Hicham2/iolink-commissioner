import time

from iolink import isdu
from iolink.vendors.base import DriverError, iot_request, address_write, ADDR_WRITE
from iolink.vendors.detectors import detect_iolink_master, detect_remote_io
from iolink.models import PortInfo

_DETECTORS = [detect_iolink_master, detect_remote_io]

_MODE_INT_TO_LABEL = {0: "Disabled", 1: "DI", 2: "DO", 3: "IO-Link"}
_MODE_LABEL_TO_INT = {"Disabled": 0, "DI": 1, "DO": 2, "IO-Link": 3}


class AutoDriver:
    """Self-describing IoT-Core driver. Introspects `gettree`, caches a
    DeviceProfile per IP, and drives reads/writes from discovered endpoints."""

    def __init__(self, ip: str | None = None, request=iot_request):
        self._ip = ip
        self._request = request
        self._cache: dict = {}

    def _profile(self, ip: str):
        if ip in self._cache:
            return self._cache[ip]
        tree = self._req(ip, "gettree")
        prof = None
        for detect in _DETECTORS:
            prof = detect(tree)
            if prof is not None:
                break
        self._cache[ip] = prof
        return prof

    def probe(self, ip: str):
        try:
            prof = self._profile(ip)
        except Exception:
            return None
        return prof.port_count if prof else None

    def capabilities(self) -> dict:
        prof = self._profile(self._ip) if self._ip else None
        if prof is None:
            return {}
        caps = dict(prof.capabilities)
        # The master read does not echo the port name back, so a verify-by-
        # readback isn't possible here. A future detector could still override.
        caps.setdefault("name_readback", False)
        return caps

    def _req(self, ip, adr, data=None, **kw):
        """Send one IoT-Core request with a leading-slash adr, matching the
        addressing the proven ifm/ifm_io drivers use on real hardware."""
        if not adr.startswith("/"):
            adr = "/" + adr
        return self._request(ip, adr, data=data, **kw)

    def _get(self, ip, path):
        try:
            return (self._req(ip, path + "/getdata").get("data") or {}).get("value")
        except DriverError as exc:
            if exc.status.startswith("unreachable"):
                raise                 # device is down — don't mask as "absent"
            return None               # device answered, but this path/code isn't available
        except KeyError:
            return None               # test-fake convention for an unknown path

    def read_isdu(self, ip: str, port: int, index: int, subindex: int = 0) -> bytes:
        prof = self._profile(ip)
        if prof is None or not prof.isdu_read_path:
            raise NotImplementedError("isdu_unsupported")
        res = self._req(ip, prof.isdu_read_path.format(i=port) + "/getdata",
                        data={"index": index, "subindex": subindex})
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def write_isdu(self, ip: str, port: int, index: int, subindex: int,
                   raw: bytes) -> None:
        prof = self._profile(ip)
        if prof is None or not prof.isdu_write_path:
            raise NotImplementedError("isdu_unsupported")
        self._req(ip, prof.isdu_write_path.format(i=port) + "/setdata",
                  data={"index": index, "subindex": subindex,
                        "value": isdu.bytes_to_hex(raw)})

    def read_process_data(self, ip: str, port: int) -> bytes:
        prof = self._profile(ip)
        if prof is None or not prof.pdin_path:
            raise NotImplementedError("pdin_unsupported")
        try:
            res = self._req(ip, prof.pdin_path.format(i=port) + "/getdata")
        except DriverError as exc:
            if exc.status == "iot_503":
                return b""             # no IO-Link device connected on this port
            raise
        hexv = (res.get("data") or {}).get("value") or ""
        try:
            return isdu.hex_to_bytes(hexv)
        except ValueError:
            return b""

    def read_ports(self, ip: str):
        prof = self._profile(ip)
        if prof is None:
            raise DriverError("unrecognized")
        if prof.kind == "iolink_master":
            return self._read_master(ip, prof)
        return self._read_remote_io(ip, prof)

    def _read_master(self, ip, prof):
        out = []
        for i in range(1, prof.port_count + 1):
            dev = (self._get(ip, prof.productname_path.format(i=i)) or "") if prof.productname_path else ""
            raw = self._get(ip, prof.mode_path.format(i=i)) if prof.mode_path else None
            try:
                mode = _MODE_INT_TO_LABEL.get(int(raw), str(raw))
            except (TypeError, ValueError):
                mode = str(raw)
            value = ""
            if mode in ("DI", "DO") and prof.mode_path:
                # Live pin state of a digital port: masters expose it as
                # iqin (input ports) or iqout (output ports) next to `mode`.
                base = prof.mode_path.format(i=i).rsplit("/", 1)[0]
                raw_v = self._get(ip, f"{base}/iqin")
                if raw_v is None:
                    raw_v = self._get(ip, f"{base}/iqout")
                if raw_v is not None:
                    value = "High" if raw_v in (1, True, "1") else "Low"
            out.append(PortInfo(port=i, connected_device=dev or "", mode=mode,
                                value=value))
        return out

    _RIO_LEAVES = ("digital_input", "invert", "debounce_time", "hold_time", "hold_level")

    def _get_multi(self, ip, addrs) -> dict:
        """One IoT-Core `getdatamulti` request → {addr: value}. Only datapoints
        the device answered 200 for are returned; addresses it omits (a pin the
        module doesn't have) are simply absent. This replaces one HTTP round-trip
        per leaf (~80 for a full 16-channel read, ~14 s, done every collect
        sweep) with a single request the module answers in ~0.3 s — which also
        stops the collector saturating its HTTP server (the reason the config
        page read as 'unreachable')."""
        res = self._req(ip, "getdatamulti", data={"datatosend": list(addrs)})
        data = res.get("data") or {}
        return {a: item.get("data") for a, item in data.items()
                if isinstance(item, dict) and item.get("code") == 200}

    def _read_remote_io(self, ip, prof):
        addrs = [f"/io/port[{phys}]/{pin}/{leaf}"
                 for phys in range(1, prof.port_count + 1)
                 for pin in ("pin4", "pin2")
                 for leaf in self._RIO_LEAVES]
        vals = self._get_multi(ip, addrs)
        out = []
        ch = 0
        for phys in range(1, prof.port_count + 1):
            for pin in ("pin4", "pin2"):
                base = f"/io/port[{phys}]/{pin}"
                val = vals.get(f"{base}/digital_input")
                if val is None:
                    continue                       # this pin not present on this port
                ch += 1
                inv = vals.get(f"{base}/invert")
                deb = vals.get(f"{base}/debounce_time")
                ht = vals.get(f"{base}/hold_time")
                hl = vals.get(f"{base}/hold_level")
                out.append(PortInfo(
                    port=ch, phys_port=phys, pin=pin,
                    value="High" if val in (True, 1, "1", "High") else "Low",
                    invert=bool(int(inv)) if inv is not None else None,
                    debounce_ms=int(deb) if deb is not None else None,
                    hold_time_ms=int(ht) if ht is not None else None,
                    hold_level=("high" if int(hl) == 1 else "low") if hl is not None else None))
        return out

    def write_port_mode(self, ip, port, mode):
        prof = self._profile(ip)
        if not prof or not prof.mode_path:
            raise DriverError("mode_not_writable")
        value = _MODE_LABEL_TO_INT.get(mode)
        if value is None:
            raise DriverError("bad_mode")
        self._req(ip, prof.mode_path.format(i=port) + "/setdata", data={"value": value})

    def write_port_name(self, ip, port, name) -> bool:
        """Write the port name to the device. Returns True on a real device
        write, False when there is nothing to write on the device (remote-IO
        app label, or no name-write path) or the port is empty (IoT-Core 503).
        Never raises for a 503 — an empty/non-IO-Link port is a soft failure."""
        prof = self._profile(ip)
        if not prof or prof.kind != "iolink_master" or not prof.name_write_path:
            return False   # remote-IO / no device-side name → app label only
        adr = prof.name_write_path.format(i=port) + "/setdata"
        try:
            if prof.name_write_kind == "appspecifictag":
                self._req(ip, adr, data={"value": name})
            else:  # iolwriteacyclic (index 24, hex)
                import binascii
                hexval = binascii.hexlify(name.encode("utf-8")).decode("ascii").upper()
                self._req(ip, adr, data={"index": 24, "subindex": 0, "value": hexval})
        except DriverError as exc:
            if "503" in exc.status:
                return False   # no IO-Link device connected on this port
            raise
        return True

    def write_port_unit(self, ip, port, unit):
        raise DriverError("unit_not_writable")

    _SETTABLE = {"invert": "invert", "debounce_ms": "debounce_time",
                 "hold_time_ms": "hold_time", "hold_level": "hold_level"}

    def _channel_base(self, channel):
        # channels are laid out (pin4, pin2) per physical port, matching read order
        phys = (channel - 1) // 2 + 1
        pin = "pin4" if (channel - 1) % 2 == 0 else "pin2"
        return f"io/port[{phys}]/{pin}"

    def write_channel(self, ip, port, settings: dict):
        prof = self._profile(ip)
        if not prof or prof.kind != "remote_io":
            raise DriverError("not_remote_io")
        base = self._channel_base(port)
        for key, leaf in self._SETTABLE.items():
            if key not in (settings or {}) or settings[key] is None:
                continue
            v = settings[key]
            if key == "invert":
                v = 1 if v else 0
            elif key == "hold_level":
                v = 1 if str(v).lower() == "high" else 0
            else:
                v = int(v)
            self._req(ip, f"{base}/{leaf}/setdata", data={"newvalue": v})

    def is_reachable(self, ip: str) -> bool:
        """Cheap liveness check for polling after an address change. Deliberately
        short and non-retrying: the caller polls, so a slow failure here would
        multiply into minutes."""
        try:
            self._req(ip, "deviceinfo/productcode/getdata", timeout=2, retries=0)
            return True
        except DriverError:
            return False

    def reboot(self, ip: str) -> None:
        """Restart the device. Some interfaces (the ifm fieldbus network) only
        store a new address and apply it at boot, so a restart is what actually
        moves the device. The reply is lost by definition — the device is already
        going down — so a transport failure here is success."""
        address_write(lambda: self._req(ip, "firmware/reboot", **ADDR_WRITE))

    def blink(self, ip: str, pulses: int = 6, interval: float = 0.5) -> None:
        """Flash the module status LED via the IoT-Core 'signal' service.
        One call is too brief to notice, so fire a short burst."""
        for i in range(max(1, pulses)):
            self._req(ip, "firmware/signal")
            if i < pulses - 1:
                time.sleep(interval)

    def identify(self, ip: str) -> dict:
        product = self._get(ip, "deviceinfo/productcode")
        vendor = self._get(ip, "deviceinfo/vendor")
        # Prefer the MAC of the interface we actually reached (the IoT bridge
        # br0 on a multiprotocol master) over the fieldbus MAC, and normalize
        # case, so an add-by-IP entry keys to the SAME MAC as DCP discovery
        # instead of creating a duplicate row.
        mac = self._get(ip, "network/br0/macaddress") or \
            self._get(ip, "fieldbussetup/network/macaddress")
        if mac:
            mac = mac.lower()
        try:
            prof = self._profile(ip)
        except Exception:
            prof = None
        return {"mac": mac, "product_code": product, "vendor": vendor,
                "type_string": product,
                "port_count": prof.port_count if prof else None}

    def set_ip(self, ip: str, new_ip: str, netmask: str = "255.255.255.0",
               gateway: str = "", permanent: bool = True) -> None:
        # A multiprotocol master's IoT interface has its OWN IP under
        # network/br0 (separate from the fieldbus IP at fieldbussetup/network).
        # Prefer br0 when present so we reconfigure the interface we're actually
        # connected to, not the fieldbus port.
        if self._has_br0(ip):
            self._set_ip_br0(ip, new_ip, netmask, gateway)
            return
        # fieldbussetup/network is a BLOCK parameter: writing its leaves one at a
        # time is rejected (IoT-Core 400), and so is a partial block — all four
        # fields must go in a single setblock. Missing fields are filled from the
        # device's current values, and dhcp is forced to 0 (static) so the static
        # address we just assigned survives a reboot.
        base = "fieldbussetup/network"
        block = {"datatoset": {
            "ipaddress": new_ip,
            "subnetmask": netmask,
            "ipdefaultgateway": gateway or self._get(ip, f"{base}/ipdefaultgateway") or "0.0.0.0",
            "dhcp": 0,
        }}
        address_write(lambda: self._req(ip, f"{base}/setblock", data=block, **ADDR_WRITE))

    def _has_br0(self, ip: str) -> bool:
        """True if the device exposes an IoT-interface network at network/br0.

        Only a definitive answer from the device ("no such path") means False. If
        the device is unreachable the error propagates rather than being read as
        "no br0" — silently falling through to the fieldbus path would reconfigure
        the wrong interface.
        """
        try:
            self._req(ip, "network/br0/ipv4/mode/getdata", timeout=5, retries=1)
            return True
        except DriverError as exc:
            if exc.status.startswith("unreachable"):
                raise
            return False

    def _set_ip_br0(self, ip: str, new_ip: str, netmask: str, gateway: str) -> None:
        """Set the IoT interface's static IP via network/br0. The address block is
        written first (while still in the current mode, so a failure changes
        nothing), then the interface is switched to Static (mode 1).

        Each call tolerates a lost response: if the interface was already static
        the address write moves the device immediately and the later calls answer
        from an address that no longer exists. Mode is already correct in that
        case, and IpService verifies at the new address either way.
        """
        base = "network/br0/ipv4"
        address_write(lambda: self._req(
            ip, f"{base}/address0/setblock",
            data={"datatoset": {"address": new_ip, "subnetmask": netmask}}, **ADDR_WRITE))
        if gateway:
            address_write(lambda: self._req(
                ip, f"{base}/gateway/setdata", data={"newvalue": gateway}, **ADDR_WRITE))
        address_write(lambda: self._req(
            ip, f"{base}/mode/setdata", data={"newvalue": 1}, **ADDR_WRITE))  # 1 = Static
