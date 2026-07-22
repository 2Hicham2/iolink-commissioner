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

NIC = os.environ["IOLINK_NIC_IP"]
SUBNET = "192.168.1.0/24"

app = create_app(
    DcpDriver(NIC),
    db_path=os.path.join(ROOT, "iolink_local.db"),
    edge_subnet=SUBNET,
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
app.mount("/", StaticFiles(directory=os.path.join(ROOT, "served"), html=True), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
