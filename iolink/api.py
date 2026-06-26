from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from iolink.catalog import Catalog
from iolink.inventory import Inventory
from iolink.services import DiscoveryService, IpService, IpWriteError


class IpRequest(BaseModel):
    ip: str
    netmask: str = "255.255.255.0"
    gateway: str = ""
    permanent: bool = True


def create_app(driver, db_path: str, edge_subnet: str) -> FastAPI:
    app = FastAPI(title="IO-Link commissioner")
    inv = Inventory(db_path)
    catalog = Catalog.load_default()
    discovery = DiscoveryService(driver, catalog, inv)
    ip_svc = IpService(driver, inv, edge_subnet)

    @app.get("/api/config")
    def config():
        return {"edge_subnet": edge_subnet}

    @app.post("/api/scan")
    def scan():
        return discovery.scan()

    @app.get("/api/masters")
    def masters():
        return [asdict(m) for m in inv.list_masters()]

    @app.post("/api/masters/{mac}/ip")
    def set_ip(mac: str, body: IpRequest):
        try:
            ip_svc.set_ip(mac, body.ip, body.netmask, body.gateway, body.permanent)
        except IpWriteError as e:
            raise HTTPException(status_code=409, detail=e.status)
        return {"ok": True}

    @app.post("/api/masters/{mac}/blink")
    def blink(mac: str):
        ip_svc.blink(mac)
        return {"ok": True}

    return app
