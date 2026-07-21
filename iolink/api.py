from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from iolink.catalog import Catalog
from iolink.inventory import Inventory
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


class AddByIpRequest(BaseModel):
    ip: str


class PortRequest(BaseModel):
    name: str = ""
    unit: str = ""
    mode: str = ""
    settings: dict | None = None


class LocationRequest(BaseModel):
    line: str = ""
    machine: str = ""


class NameRequest(BaseModel):
    name: str = ""


class PortCountRequest(BaseModel):
    port_count: int


def create_app(driver, db_path: str, edge_subnet: str, driver_lookup=get_driver,
               liveness_probe=probe_online, blink_seconds: float = 60.0,
               blink_runner=None, extra_scans=None, add_drivers=None) -> FastAPI:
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
    add_svc = AddByIpService(catalog, inv,
                             drivers=add_drivers if add_drivers is not None
                             else [IfmIoDriver()])
    extra_scans = extra_scans or []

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
            ip_svc.set_ip(mac, body.ip, body.netmask, body.gateway, body.permanent)
        except IpWriteError as e:
            raise HTTPException(status_code=409, detail=e.status)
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
