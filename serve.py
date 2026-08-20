"""Production runner for the edge box (Windows or Linux).

Unlike serve_local.py (a dev convenience with hardcoded localhost + a fixed NIC),
this reads everything from the environment so the SAME binary serves any site,
and binds all interfaces so other PCs on the plant can reach the UI.

    IOLINK_NIC_IP   (required)  the edge NIC's IPv4 on the plant segment
    IOLINK_SUBNET   (optional)  CIDR to sweep; default: the NIC's /24
    IOLINK_HOST     (optional)  bind address;   default: 0.0.0.0 (all interfaces)
    IOLINK_PORT     (optional)  bind port;       default: 8080
    IOLINK_DB       (optional)  SQLite path;     default: <app>/iolink_local.db

Run under a service manager (systemd on Linux, NSSM on Windows) — see
docs/DEPLOYMENT.md.
"""
import ipaddress
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)


def _env(name, default=None):
    """os.environ.get, but a set-but-EMPTY var falls back to the default too
    (a service manager that exports IOLINK_PORT= must not crash the app)."""
    v = os.environ.get(name)
    return v if v else default


NIC = _env("IOLINK_NIC_IP")
if not NIC:
    sys.exit("IOLINK_NIC_IP is required (the edge NIC's IPv4 on the plant "
             "segment). See docs/DEPLOYMENT.md.")
try:
    ipaddress.IPv4Address(NIC)
except ValueError:
    sys.exit(f"IOLINK_NIC_IP must be an IPv4 address, got {NIC!r}.")

# Default the sweep subnet to the NIC's /24 when not given explicitly.
SUBNET = _env("IOLINK_SUBNET") or NIC.rsplit(".", 1)[0] + ".0/24"
HOST = _env("IOLINK_HOST", "0.0.0.0")
DB_PATH = _env("IOLINK_DB", os.path.join(ROOT, "iolink_local.db"))
_port = _env("IOLINK_PORT", "8080")
try:
    PORT = int(_port)
except ValueError:
    sys.exit(f"IOLINK_PORT must be an integer, got {_port!r}.")

from iolink.edge import build_edge_app

app = build_edge_app(NIC, SUBNET, DB_PATH, os.path.join(ROOT, "served"))


if __name__ == "__main__":
    import uvicorn
    print(f"IO-Link Commissioner: NIC={NIC} subnet={SUBNET} "
          f"listening on {HOST}:{PORT} db={DB_PATH}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
