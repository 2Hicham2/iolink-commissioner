"""Local runner for the REAL app (real drivers + IoT-Core) against hardware on
the 192.168.1.0/24 segment. Dev convenience: binds localhost with a fixed NIC.
For a client edge box use serve.py (env-driven, binds all interfaces).

    .venv/Scripts/python.exe serve_local.py   # then open http://127.0.0.1:8080
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
os.environ.setdefault("IOLINK_NIC_IP", "192.168.1.249")  # PC's Ethernet IP on .1

NIC = os.environ["IOLINK_NIC_IP"]
SUBNET = "192.168.1.0/24"

from iolink.edge import build_edge_app

app = build_edge_app(NIC, SUBNET, os.path.join(ROOT, "iolink_local.db"),
                     os.path.join(ROOT, "served"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
