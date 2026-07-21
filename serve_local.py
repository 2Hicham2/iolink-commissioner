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

app = create_app(
    DcpDriver(os.environ["IOLINK_NIC_IP"]),
    db_path=os.path.join(ROOT, "iolink_local.db"),
    edge_subnet="192.168.1.0/24",
)
app.mount("/", StaticFiles(directory=os.path.join(ROOT, "served"), html=True), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
