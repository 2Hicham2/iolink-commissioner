import os
import threading
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from iolink.catalog import Catalog
from iolink.identity import IdentityError, IdentityService
from iolink.inventory import Inventory
from iolink.iodd.params import ParamError, ParamService
from iolink.iodd.provider import LocalProvider
from iolink.iodd.store import IoddStore, IoddStoreError
from iolink.iodd.units import UnitTable
from iolink.isdu_service import IsduError, IsduService
from iolink.gateway import influx_client, sigma_client
from iolink.gateway.alarms import AlarmRegistry
from iolink.gateway.counters import CounterStore
from iolink.gateway.event_alarms import EventAlarmRegistry
from iolink.gateway.registry import SigmaRegistry
from iolink.gateway.telemetry import TelemetryService
from iolink.ports import PortService, PortError
from iolink.services import (AddByIpError, AddByIpService, DiscoveryService,
                             IpService, IpWriteError)
from iolink.liveness import probe_online, refresh_liveness
from iolink.vendors.base import DriverError
from iolink.vendors.ifm_io import IfmIoDriver
from iolink.vendors.registry import get_driver


class IpRequest(BaseModel):
    ip: str
    netmask: str = "255.255.255.0"
    gateway: str = ""
    permanent: bool = True
    # Restart the device so a stored address is applied. Off by default: a
    # restart drops the device's I/O, which is not something to do to a running
    # machine without being asked.
    restart: bool = False


class AddByIpRequest(BaseModel):
    ip: str


class PortRequest(BaseModel):
    name: str = ""
    unit: str = ""
    mode: str = ""
    settings: dict | None = None


class SignalDraftRequest(BaseModel):
    type: str
    name: str
    iotNumber: str
    machineId: int
    unit: str = ""
    multiplier: float = 1.0


class MultiplierRequest(BaseModel):
    multiplier: float


class AlarmRequest(BaseModel):
    machineId: int
    message: str
    severity: str
    type: str


class EventAlarmRequest(BaseModel):
    machineId: int
    type: str = "maintenance"
    enabled: bool = True


class IsduReadRequest(BaseModel):
    index: int
    subindex: int = 0


class IsduWriteRequest(BaseModel):
    index: int
    subindex: int = 0
    value: str
    # Must repeat `value` exactly. This is what makes the frontend's
    # confirmation dialog meaningful rather than decorative.
    confirm: str


class ParamWriteRequest(BaseModel):
    # {"index:subindex": value}. Values are typed as the IODD describes them,
    # so this is deliberately untyped here and validated against the IODD.
    changes: dict


class LocationRequest(BaseModel):
    line: str = ""
    machine: str = ""


class NameRequest(BaseModel):
    name: str = ""


class PortCountRequest(BaseModel):
    port_count: int


class ManualSetupRequest(BaseModel):
    baseUrl: str
    username: str
    password: str
    site: str = ""


class PairRequest(BaseModel):
    baseUrl: str
    code: str
    agentName: str = ""


def create_app(driver, db_path: str, edge_subnet: str, driver_lookup=get_driver,
               liveness_probe=probe_online, blink_seconds: float = 60.0,
               blink_runner=None, extra_scans=None, add_drivers=None,
               report_interval: float = 0.5,
               forward_concurrency: int = 4) -> FastAPI:
    """extra_scans: optional list of callables, each returning candidate IPs
    (str) of devices that don't answer DCP — e.g. an EtherNet/IP List
    Identity broadcast or an IoT-Core subnet sweep. Candidates are pushed
    through the add-by-IP pipeline during /api/scan; anything that can't be
    identified is skipped silently."""
    app = FastAPI(title="IO-Link commissioner")
    inv = Inventory(db_path)
    catalog = Catalog.load_default()
    discovery = DiscoveryService(driver, catalog, inv)
    ip_svc = IpService(driver, inv, edge_subnet, io_driver_lookup=driver_lookup,
                       blink_seconds=blink_seconds, blink_runner=blink_runner)
    port_svc = PortService(inv, driver_lookup)
    identity_svc = IdentityService(inv, driver_lookup)
    isdu_svc = IsduService(inv, driver_lookup)
    iodd_dir = os.path.join(
        os.path.dirname(os.path.abspath(db_path)) or ".", "iodd")
    iodd_store = IoddStore(iodd_dir, db_path)
    # Unit symbols come from a StandardDefinitions document dropped into the
    # IODD directory. Absent one, values render without a unit rather than with
    # a guessed one.
    param_svc = ParamService(inv, driver_lookup, [LocalProvider(iodd_store)],
                             units=UnitTable.from_dir(iodd_dir))
    add_svc = AddByIpService(catalog, inv,
                             drivers=add_drivers if add_drivers is not None
                             else [IfmIoDriver()])
    extra_scans = extra_scans or []

    # Telemetry (InfluxDB + SIGMA forwarding). Both configs are optional: an
    # absent secrets file leaves that half inert, and commissioning is
    # unaffected. Built here so it shares the inventory and driver lookup.
    _influx_cfg = influx_client.load_config()
    # SIGMA config is HELD, not copied: a box can be paired while running, and
    # both consumers below (telemetry's forwarder and the _sigma_client()
    # closure) must see the new credentials without a restart.
    _sigma = {"cfg": sigma_client.load_config()}
    alarm_registry = AlarmRegistry(db_path)
    event_registry = EventAlarmRegistry(db_path)
    # One CounterStore handle, shared by the collector (bumps it) and the
    # multiplier endpoint (reads the current raw count to rebaseline).
    counter_store = CounterStore(db_path)
    telemetry = TelemetryService(
        inv, SigmaRegistry(db_path), driver_lookup, param_svc,
        influx=influx_client.InfluxClient(_influx_cfg) if _influx_cfg else None,
        sigma=(sigma_client.SigmaClient(_sigma["cfg"]) if _sigma["cfg"]
               else None),
        alarm_registry=alarm_registry, event_registry=event_registry,
        counter_store=counter_store,
        # Latency knobs (per-deployment via create_app args): coalesce per port
        # and forward N signals to SIGMA in parallel. Defaults 0.5s / 4 are safe
        # at the current signal count; SIGMA's one-value-per-request is the ceiling.
        report_interval=report_interval,
        forward_concurrency=forward_concurrency)

    # Signal definition (draft + publish to SIGMA). Its own registry handle on
    # the same DB, and a fresh SIGMA client per request — both optional-config.
    sig_registry = SigmaRegistry(db_path)

    def _sigma_client():
        cfg = _sigma["cfg"]
        return sigma_client.SigmaClient(cfg) if cfg else None

    # Two concurrent /api/setup/* requests could otherwise interleave their
    # verify -> save -> apply sequences (e.g. one's save landing between the
    # other's verify and apply). One lock serialises setup end to end.
    _setup_lock = threading.Lock()

    def _has_published_signals() -> bool:
        """True if any master has a signal with a SIGMA-issued signal_id.

        Guards re-pointing at a different SIGMA server (see _apply_sigma):
        signal_id/open_alert_id are identifiers issued by a SPECIFIC SIGMA
        server, so they become stale — and dangerous to keep posting against —
        the moment base_url changes underneath them.
        """
        return any(s.signal_id is not None
                   for m in inv.list_masters()
                   for s in sig_registry.list_for(m.mac))

    def _refuse_dangerous_repoint(cfg) -> None:
        """Refuse (409) re-pointing this box at a DIFFERENT SIGMA server while
        published signals exist: their signal_id/open_alert_id belong to the
        OLD server and would silently become meaningless (forwarding posts
        against someone else's IDs; SIGMA answers 409 to any attempt to
        re-publish). Re-submitting the SAME base_url — a credential rotation —
        is unaffected."""
        current = _sigma["cfg"]
        if (current is not None and current.base_url != cfg.base_url
                and _has_published_signals()):
            raise HTTPException(status_code=409,
                                detail="different_server_has_published_signals")

    def _apply_sigma(cfg) -> None:
        """Make new credentials live everywhere at once: the holder feeds the
        per-request clients, configure_sigma rebuilds the telemetry halves and
        starts any loop that did not exist when the app booted unpaired."""
        _sigma["cfg"] = cfg
        old_client = getattr(telemetry, "_sigma", None)
        if old_client is not None:
            try:
                old_client.close()
            except Exception:
                pass   # closing a stale client must never break pairing
        telemetry.configure_sigma(
            sigma_client.SigmaClient(cfg) if cfg else None)

    def _setup_status() -> dict:
        cfg = _sigma["cfg"]
        # Deliberately no password — this shape is what the Setup screen renders.
        return {"configured": cfg is not None,
                "baseUrl": cfg.base_url if cfg else "",
                "site": cfg.site if cfg else "",
                "username": cfg.username if cfg else ""}

    @app.get("/api/setup/status")
    def setup_status():
        return _setup_status()

    @app.post("/api/setup/manual")
    def setup_manual(body: ManualSetupRequest):
        """Credentials typed by hand. Needs nothing from the SIGMA team, so this
        path works today and is the fallback when pairing is unavailable."""
        cfg = sigma_client.SigmaConfig(base_url=body.baseUrl.rstrip("/"),
                                       username=body.username,
                                       password=body.password, site=body.site)
        with _setup_lock:
            try:
                # Verify BEFORE persisting: a box must never be left holding
                # credentials that do not work.
                with sigma_client.SigmaClient(cfg) as c:
                    c.login()
            except sigma_client.SigmaError as e:
                raise HTTPException(status_code=502, detail=e.status)
            _refuse_dangerous_repoint(cfg)
            sigma_client.save_config(cfg)
            _apply_sigma(cfg)
            return _setup_status()

    @app.post("/api/setup/pair")
    def setup_pair(body: PairRequest):
        """Redeem a one-time code for this box's own credentials."""
        with _setup_lock:
            try:
                cfg = sigma_client.redeem_code(body.baseUrl, body.code,
                                               body.agentName)
            except sigma_client.SigmaError as e:
                raise HTTPException(status_code=502, detail=e.status)
            _refuse_dangerous_repoint(cfg)
            sigma_client.save_config(cfg)
            _apply_sigma(cfg)
            return _setup_status()

    def _designation(mac: str, port: int) -> str:
        # Must match how the collector labels the point it writes, or a published
        # signal/alarm never lines up with its readings: CHxx for a remote-IO
        # channel, Xxx for an M12 port. The kind comes from the inventory.
        from iolink.gateway.collector import designation
        m = inv.get(mac)
        return designation(m.kind if m else "", port)

    @app.on_event("startup")
    def _start_telemetry():
        telemetry.run_live()

    @app.on_event("shutdown")
    def _stop_telemetry():
        telemetry.stop()

    @app.get("/api/telemetry/status")
    def telemetry_status():
        return telemetry.status()

    @app.get("/api/sigma/machines")
    def sigma_machines():
        client = _sigma_client()
        if client is None:
            return []
        try:
            machines = client.machines()
        except sigma_client.SigmaError:
            return []      # offline is a normal edge state, not an error page
        out = []
        for m in machines:
            code = m.get("code") or ""
            label = " — ".join(str(x) for x in (code, m.get("designation")) if x)
            out.append({"id": m.get("id"), "code": code,
                        "label": label or str(m.get("id"))})
        return out

    @app.get("/api/masters/{mac}/ports/{port}/signal")
    def get_signal(mac: str, port: int):
        row = sig_registry.get(mac, _designation(mac, port))
        if row is None:
            return None
        return {"type": row.type, "name": row.published_name,
                "iotNumber": row.iot_number, "machineId": row.machine_id,
                "unit": row.published_unit, "port": row.port,
                "signalId": row.signal_id, "multiplier": row.multiplier}

    @app.post("/api/masters/{mac}/ports/{port}/signal")
    def save_signal(mac: str, port: int, body: SignalDraftRequest):
        designation = _designation(mac, port)
        existing = sig_registry.get(mac, designation)
        if existing is not None and existing.signal_id is not None:
            raise HTTPException(status_code=409, detail="already_published")
        sig_registry.save_draft(
            mac, designation, type=body.type, name=body.name, unit=body.unit,
            iot_number=body.iotNumber, machine_id=body.machineId,
            multiplier=body.multiplier)
        return get_signal(mac, port)

    @app.post("/api/masters/{mac}/ports/{port}/signal/multiplier")
    def set_multiplier(mac: str, port: int, body: MultiplierRequest):
        designation = _designation(mac, port)
        row = sig_registry.get(mac, designation)
        if row is None:
            raise HTTPException(status_code=404, detail="no_signal")
        # Retunable live, published or not — it scales the emitted value, never
        # the immutable SIGMA signal identity. Anchor at the CURRENT raw count
        # and the value emitted so far, so only future pulses use the new factor
        # and SIGMA's cumulative series never jumps.
        raw = counter_store.get(mac, designation)
        current_value = (row.mult_base_value
                         + (raw - row.mult_base_raw) * row.multiplier)
        sig_registry.set_multiplier(mac, designation, body.multiplier,
                                    base_raw=raw, base_value=current_value)
        return get_signal(mac, port)

    @app.post("/api/masters/{mac}/ports/{port}/signal/publish")
    def publish_signal(mac: str, port: int):
        from datetime import datetime, timezone
        client = _sigma_client()
        if client is None:
            raise HTTPException(status_code=409, detail="sigma_not_configured")
        designation = _designation(mac, port)
        row = sig_registry.get(mac, designation)
        if row is None:
            raise HTTPException(status_code=404, detail="no_draft")
        if row.signal_id is not None:
            raise HTTPException(status_code=409, detail="already_published")
        try:
            signal_id = None
            for s in client.signals():          # dedupe — adopt a match
                if (s.get("machineId") == row.machine_id and
                        s.get("iotNumber") == row.iot_number and
                        s.get("port") == row.port):
                    signal_id = s.get("id")
                    break
            if signal_id is None:
                created = client.create_signal({
                    "machineId": row.machine_id, "iotNumber": row.iot_number,
                    "port": row.port, "name": row.published_name,
                    "unit": row.published_unit, "type": row.type})
                signal_id = created.get("id") or created.get("signalId")
        except sigma_client.SigmaError as e:
            raise HTTPException(status_code=502, detail=e.status)
        sig_registry.mark_published(mac, designation, int(signal_id),
                                    datetime.now(timezone.utc).isoformat())
        return get_signal(mac, port)

    # --- alarms (a DI port whose High raises a SIGMA alert) -----------------
    # Plain registry CRUD: an alarm is live once defined, so there is no publish
    # step. The AlarmWatcher (telemetry loop) raises/re-arms it against SIGMA.

    @app.get("/api/masters/{mac}/ports/{port}/alarm")
    def get_alarm(mac: str, port: int):
        d = alarm_registry.get(mac, _designation(mac, port))
        if d is None:
            return None
        return {"machineId": d.machine_id, "message": d.message,
                "severity": d.severity, "type": d.type, "port": d.port,
                "openAlertId": d.open_alert_id}

    @app.post("/api/masters/{mac}/ports/{port}/alarm")
    def save_alarm(mac: str, port: int, body: AlarmRequest):
        alarm_registry.save_def(mac, _designation(mac, port),
                                machine_id=body.machineId, message=body.message,
                                severity=body.severity, type=body.type)
        return get_alarm(mac, port)

    @app.delete("/api/masters/{mac}/ports/{port}/alarm")
    def delete_alarm(mac: str, port: int):
        alarm_registry.delete(mac, _designation(mac, port))
        return {"ok": True}

    # --- IO-Link event alarms (an IO-Link port's events -> SIGMA alerts) -----
    # The watcher auto-raises alerts from the sensor's events; message + severity
    # come from the event + IODD, so the config is just the machine + type.

    @app.get("/api/masters/{mac}/ports/{port}/event-alarm")
    def get_event_alarm(mac: str, port: int):
        c = event_registry.get_config(mac, _designation(mac, port))
        if c is None:
            return None
        return {"machineId": c.machine_id, "type": c.type,
                "enabled": c.enabled, "port": c.port}

    @app.post("/api/masters/{mac}/ports/{port}/event-alarm")
    def save_event_alarm(mac: str, port: int, body: EventAlarmRequest):
        event_registry.save_config(mac, _designation(mac, port),
                                   machine_id=body.machineId, type=body.type,
                                   enabled=body.enabled)
        return get_event_alarm(mac, port)

    @app.delete("/api/masters/{mac}/ports/{port}/event-alarm")
    def delete_event_alarm(mac: str, port: int):
        event_registry.delete_config(mac, _designation(mac, port))
        return {"ok": True}

    @app.get("/api/masters/{mac}/ports/{port}/events")
    def event_catalogue(mac: str, port: int):
        """The events this port's device can raise, decoded from its IODD — so
        the UI can show what alarms it will forward. Empty without a device/IODD."""
        p = next((x for x in inv.list_ports(mac) if x.port == port), None)
        if p is None or p.vendor_id is None:
            return []
        desc = param_svc.describe(p.vendor_id, p.device_id)
        if desc is None:
            return []
        return [{"code": e.code, "hex": f"0x{e.code:04X}", "type": e.type,
                 "name": e.name, "description": e.description}
                for e in sorted(desc.events.values(), key=lambda ev: ev.code)]

    @app.get("/api/config")
    def config():
        return {"edge_subnet": edge_subnet}

    @app.post("/api/scan")
    def scan():
        res = discovery.scan()
        candidates: list[str] = []
        for src in extra_scans:
            try:
                candidates.extend(src())
            except Exception:
                continue   # one broken source must not kill the scan
        added = 0
        for ip in dict.fromkeys(candidates):   # dedupe, keep order
            try:
                add_svc.add(ip)
                added += 1
            except AddByIpError:
                continue   # answered the probe but isn't an identifiable device
        res["ip_probed"] = len(candidates)
        res["ip_added"] = added
        return res

    @app.get("/api/masters")
    def masters():
        return [asdict(m) for m in inv.list_masters()]

    @app.post("/api/masters/refresh")
    def refresh_masters():
        refresh_liveness(inv, probe=liveness_probe)
        return [asdict(m) for m in inv.list_masters()]

    @app.post("/api/masters/{mac}/ip")
    def set_ip(mac: str, body: IpRequest):
        try:
            ip_svc.set_ip(mac, body.ip, body.netmask, body.gateway, body.permanent,
                          body.restart)
        except IpWriteError as e:
            raise HTTPException(status_code=409, detail=e.status)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)
        return {"ok": True}

    @app.post("/api/masters/{mac}/reboot")
    def reboot(mac: str):
        try:
            ip_svc.reboot(mac)
        except IpWriteError as e:
            raise HTTPException(status_code=404, detail=e.status)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)
        return {"ok": True}

    @app.post("/api/masters/add")
    def add_by_ip(body: AddByIpRequest):
        try:
            m = add_svc.add(body.ip)
        except AddByIpError as e:
            raise HTTPException(status_code=422, detail=e.status)
        return asdict(m)

    @app.post("/api/masters/{mac}/blink")
    def blink(mac: str):
        try:
            ip_svc.blink(mac)
        except Exception as e:
            raise HTTPException(status_code=502, detail=getattr(e, "status", "blink_failed"))
        return {"ok": True}

    @app.get("/api/masters/{mac}/ports")
    def get_ports(mac: str):
        try:
            return port_svc.read_ports(mac)
        except PortError as e:
            code = 404 if e.status == "not_found" else 409
            raise HTTPException(status_code=code, detail=e.status)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.post("/api/masters/{mac}/ports/{port}")
    def set_port(mac: str, port: int, body: PortRequest):
        try:
            return port_svc.set_port(mac, port, body.name, body.unit, body.mode, body.settings)
        except PortError as e:
            code = 404 if e.status == "not_found" else 409
            raise HTTPException(status_code=code, detail=e.status)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    _IDENTITY_STATUS = {"not_found": 404, "no_ip": 409, "isdu_unsupported": 501}

    def _identity_fail(exc: IdentityError):
        raise HTTPException(status_code=_IDENTITY_STATUS.get(exc.status, 502),
                            detail=exc.status)

    @app.get("/api/masters/{mac}/identity")
    def get_identity(mac: str):
        try:
            return identity_svc.cached(mac)
        except IdentityError as e:
            _identity_fail(e)

    @app.post("/api/masters/{mac}/identity/refresh")
    def refresh_identity(mac: str):
        try:
            return identity_svc.refresh(mac)
        except IdentityError as e:
            _identity_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.post("/api/masters/{mac}/ports/{port}/identity/confirm")
    def confirm_identity(mac: str, port: int):
        try:
            return identity_svc.confirm(mac, port)
        except IdentityError as e:
            _identity_fail(e)

    _ISDU_STATUS = {"not_found": 404, "no_ip": 409, "isdu_unsupported": 501,
                    "isdu_index_forbidden": 422, "isdu_confirm_mismatch": 422,
                    "isdu_bad_hex": 422}

    def _isdu_fail(exc: IsduError):
        raise HTTPException(status_code=_ISDU_STATUS.get(exc.status, 502),
                            detail=exc.status)

    @app.post("/api/masters/{mac}/ports/{port}/isdu")
    def read_isdu(mac: str, port: int, body: IsduReadRequest):
        try:
            return isdu_svc.read(mac, port, body.index, body.subindex)
        except IsduError as e:
            _isdu_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.put("/api/masters/{mac}/ports/{port}/isdu")
    def write_isdu(mac: str, port: int, body: IsduWriteRequest):
        try:
            return isdu_svc.write(mac, port, body.index, body.subindex,
                                  body.value, body.confirm)
        except IsduError as e:
            _isdu_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    # An IODD package is a few hundred kB; the largest observed is under 200 kB.
    # An upload endpoint without a bound is a denial-of-service waiting to happen.
    _MAX_IODD_BYTES = 5 * 1024 * 1024

    @app.post("/api/iodd")
    async def upload_iodd(request: Request):
        """Accepts the ZIP as the raw request body rather than multipart, so the
        edge deployment does not need python-multipart for one endpoint. A
        browser posts a File object directly as the body."""
        body = await request.body()
        if len(body) > _MAX_IODD_BYTES:
            raise HTTPException(status_code=422, detail="iodd_too_large")
        if not body:
            raise HTTPException(status_code=422, detail="iodd_invalid")
        try:
            return iodd_store.add(body)
        except IoddStoreError as e:
            raise HTTPException(status_code=422, detail=e.status)

    @app.get("/api/iodd")
    def list_iodd():
        # Each entry carries how many ports currently resolve to it. Deleting an
        # IODD takes the reading away from every sensor of that model at once,
        # and a confirmation that cannot say how many is not a real confirmation.
        usage = inv.count_ports_by_device()
        out = []
        for entry in iodd_store.list():
            ports, masters = usage.get(
                (entry.get("vendor_id"), entry.get("device_id")), (0, 0))
            out.append({**entry, "used_by_ports": ports,
                        "used_by_masters": masters})
        return out

    @app.delete("/api/iodd/{vendor_id}/{device_id}")
    def delete_iodd(vendor_id: int, device_id: int):
        if not iodd_store.delete(vendor_id, device_id):
            raise HTTPException(status_code=404, detail="not_found")
        return {"ok": True}

    _PARAM_STATUS = {"not_found": 404, "no_ip": 409, "no_iodd": 409,
                     "no_identity": 409, "isdu_unsupported": 501,
                     "param_out_of_range": 422, "param_read_only": 422,
                     "unknown_param": 422, "no_device": 404,
                     "pdin_unsupported": 501}

    def _param_fail(exc: ParamError):
        raise HTTPException(status_code=_PARAM_STATUS.get(exc.status, 502),
                            detail=exc.status)

    @app.get("/api/masters/{mac}/ports/{port}/params")
    def get_params(mac: str, port: int, role: str = "maintenance"):
        try:
            return param_svc.read(mac, port, role)
        except ParamError as e:
            _param_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.get("/api/masters/{mac}/ports/{port}/process-data")
    def get_process_data(mac: str, port: int, role: str = "maintenance"):
        try:
            return param_svc.read_process_data(mac, port, role)
        except ParamError as e:
            _param_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.put("/api/masters/{mac}/ports/{port}/params")
    def put_params(mac: str, port: int, body: ParamWriteRequest):
        try:
            return param_svc.write(mac, port, body.changes)
        except ParamError as e:
            _param_fail(e)
        except DriverError as e:
            raise HTTPException(status_code=502, detail=e.status)

    @app.post("/api/masters/{mac}/location")
    def set_location(mac: str, body: LocationRequest):
        m = inv.set_location(mac, body.line, body.machine)
        if m is None:
            raise HTTPException(status_code=404, detail="not_found")
        return {"ok": True}

    @app.post("/api/masters/{mac}/name")
    def set_name(mac: str, body: NameRequest):
        m = inv.set_name(mac, body.name.strip())
        if m is None:
            raise HTTPException(status_code=404, detail="not_found")
        return {"ok": True}

    @app.post("/api/masters/{mac}/port-count")
    def set_port_count(mac: str, body: PortCountRequest):
        if body.port_count not in (4, 6, 8, 12, 16):
            raise HTTPException(status_code=422, detail="invalid")
        m = inv.set_port_count(mac, body.port_count)
        if m is None:
            raise HTTPException(status_code=404, detail="not_found")
        return {"ok": True}

    @app.get("/api/locations")
    def locations():
        return inv.distinct_locations()

    return app
