"""Local runner for the REAL app (real drivers + IoT-Core) against hardware on
the 192.168.1.0/24 segment. Serves the built frontend from served/.

    .venv/Scripts/python.exe serve_local.py   # then open http://127.0.0.1:8080
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
os.environ.setdefault("IOLINK_NIC_IP", "192.168.1.249")  # PC's Ethernet IP on the .1 segment

import uvicorn
from fastapi.staticfiles import StaticFiles

from iolink.api import create_app
from iolink.discovery.dcp import DcpDriver
from iolink.discovery.enip import list_identity
from iolink.discovery.sweep import sweep_http, sweep_opcua
from iolink.vendors.ifm_io import IfmIoDriver
from iolink.vendors.opcua import OpcUaDriver
from iolink.vendors.registry import get_driver

NIC = os.environ["IOLINK_NIC_IP"]
SUBNET = "192.168.1.0/24"

# Reuse one driver instance per (name, ip). The AutoDriver caches a device's
# `gettree` profile on the instance, so without this every read (and every
# collect sweep) re-fetched the tree — ~3 s of device work each time — on a
# fresh instance. Live values are never cached, only the device's static shape.
_driver_cache: dict = {}


def cached_driver(name, ip=None):
    key = (name, ip)
    d = _driver_cache.get(key)
    if d is None:
        d = get_driver(name, ip=ip)
        _driver_cache[key] = d
    return d


app = create_app(
    DcpDriver(NIC),
    db_path=os.path.join(ROOT, "iolink_local.db"),
    edge_subnet=SUBNET,
    driver_lookup=cached_driver,
    extra_scans=[
        # EtherNet/IP List Identity broadcast (true EtherNet/IP devices)
        lambda: [d["ip"] for d in list_identity(NIC)],
        # IoT-Core HTTP sweep (devices with neither DCP nor EtherNet/IP,
        # e.g. the AL4042: Modbus TCP + IoT-Core only)
        lambda: sweep_http(SUBNET, skip_ips={NIC}),
        # OPC UA sweep (standardized IO-Link masters answering on 4843)
        lambda: sweep_opcua(SUBNET, skip_ips={NIC}),
    ],
    add_drivers=[IfmIoDriver(), OpcUaDriver()],
)
@app.middleware("http")
async def _no_cache_html(request, call_next):
    # index.html must never be served stale: it points at the content-hashed
    # JS/CSS bundle, so a cached index.html pins the browser to an OLD bundle
    # after every rebuild — the factory kept clicking a stale UI (invisible new
    # fields, publish buttons that no-op'd). Force revalidation for the HTML
    # entrypoint; the hashed assets carry a fresh name each build and stay
    # cacheable, so this costs nothing but a 304 on the small index.
    resp = await call_next(request)
    if resp.headers.get("content-type", "").startswith("text/html"):
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


app.mount("/", StaticFiles(directory=os.path.join(ROOT, "served"), html=True), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
