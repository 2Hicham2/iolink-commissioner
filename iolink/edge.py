"""Shared edge-app wiring for both entrypoints.

`serve.py` (production, env-driven, binds all interfaces) and `serve_local.py`
(dev convenience, localhost) build the SAME app — same driver cache, scan list,
no-cache-HTML middleware, and static mount. Keeping that in one factory means a
change to the scan list or the cache headers can't silently diverge between dev
and prod.
"""
from fastapi.staticfiles import StaticFiles

from iolink.api import create_app
from iolink.discovery.dcp import DcpDriver
from iolink.discovery.enip import list_identity
from iolink.discovery.sweep import sweep_http, sweep_opcua
from iolink.vendors.ifm_io import IfmIoDriver
from iolink.vendors.opcua import OpcUaDriver
from iolink.vendors.registry import get_driver


def build_edge_app(nic, subnet, db_path, static_dir, *,
                   report_interval: float = 0.5, forward_concurrency: int = 4):
    """The mounted FastAPI app for an edge box on `subnet`, reachable via `nic`,
    serving the built frontend from `static_dir`."""
    # One driver instance per (name, ip): the AutoDriver caches a device's
    # static `gettree` profile on the instance, so a fresh instance per read
    # would re-fetch the tree (~3 s) every collect sweep. Live values are never
    # cached — only the device's static shape.
    driver_cache: dict = {}

    def cached_driver(name, ip=None):
        key = (name, ip)
        d = driver_cache.get(key)
        if d is None:
            d = get_driver(name, ip=ip)
            driver_cache[key] = d
        return d

    app = create_app(
        DcpDriver(nic),
        db_path=db_path,
        edge_subnet=subnet,
        driver_lookup=cached_driver,
        extra_scans=[
            lambda: [d["ip"] for d in list_identity(nic)],
            lambda: sweep_http(subnet, skip_ips={nic}),
            lambda: sweep_opcua(subnet, skip_ips={nic}),
        ],
        add_drivers=[IfmIoDriver(), OpcUaDriver()],
        report_interval=report_interval,
        forward_concurrency=forward_concurrency,
    )

    @app.middleware("http")
    async def _no_cache_html(request, call_next):
        # index.html points at content-hashed JS/CSS; a cached index.html pins
        # the browser to an OLD bundle after every rebuild. Force revalidation
        # for the HTML entrypoint only; the hashed assets stay cacheable.
        resp = await call_next(request)
        if resp.headers.get("content-type", "").startswith("text/html"):
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp

    app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
    return app
