import os

import uvicorn
from fastapi.staticfiles import StaticFiles

from iolink.api import create_app
from iolink.discovery.dcp import DcpDriver


def main():
    send_ip = os.environ.get("IOLINK_NIC_IP", "192.168.1.10")
    subnet = os.environ.get("IOLINK_SUBNET", "192.168.1.0/24")
    db = os.environ.get("IOLINK_DB", "iolink.db")
    app = create_app(DcpDriver(send_ip), db_path=db, edge_subnet=subnet)
    app.mount("/", StaticFiles(directory="served", html=True), name="web")
    uvicorn.run(app, host="0.0.0.0", port=8080)


if __name__ == "__main__":
    main()
