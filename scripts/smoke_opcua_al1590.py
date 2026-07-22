"""Live OPC UA smoke test against the ifm AL1590 IoT interface.

Requires: anonymous enabled on the master's OPC UA settings (Communication ->
OPC UA -> Login: Anonymous), and a client cert in secrets/opcua/ (auto-generated
on first run). Run from the repo root:

    python scripts/smoke_opcua_al1590.py
"""
import json
import os

os.environ.setdefault("PYTHONUTF8", "1")

from iolink.vendors.opcua import OpcUaDriver

IP = "169.254.9.9"


def main():
    os.makedirs("secrets/opcua", exist_ok=True)
    cfgp = "secrets/opcua/opcua_config.json"
    json.dump(
        {IP: {"auth": "anonymous", "security": "Basic256Sha256/SignAndEncrypt", "port": 4843}},
        open(cfgp, "w"),
    )
    d = OpcUaDriver(ip=IP, config_path=cfgp)

    print("probe ->", d.probe(IP))
    print("read_ports:")
    for p in d.read_ports(IP):
        print(f"  port {p.port}: mode={p.mode!r} value={p.value!r} device={p.connected_device!r}")

    print("\nset port 8 -> DI")
    d.write_port_mode(IP, 8, "DI")
    after = [p for p in d.read_ports(IP) if p.port == 8][0]
    print("  readback port 8 mode =", after.mode)


if __name__ == "__main__":
    main()
