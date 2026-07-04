"""Live smoke test for ifm AL4042 remote-IO support.

Requires the AL4042 connected at 192.168.1.250. Run from anywhere:
    .venv/Scripts/python.exe scripts/smoke_al4042.py

Validates identify + read_ports + a write_channel round-trip. The write step
also confirms the ifm IoT-Core setdata payload key ("newvalue"); if the debounce
assertion fails, the driver's _set/set_ip payload key is wrong.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from iolink.vendors.ifm_io import IfmIoDriver

IP = "192.168.1.250"
d = IfmIoDriver()
info = d.identify(IP)
print("identify:", info)
assert info["product_code"] == "AL4042"

ports = d.read_ports(IP)
print(f"channels: {len(ports)}")
for p in ports[:4]:
    print(f"  ch{p.port} P{p.phys_port}/{p.pin} value={p.value} "
          f"invert={p.invert} debounce={p.debounce_ms}")

# write + verify on channel 1 (port1/pin4)
d.write_channel(IP, 1, {"debounce_ms": 7})
after = {p.port: p for p in d.read_ports(IP)}[1]
print("after write debounce:", after.debounce_ms)
assert after.debounce_ms == 7, "setdata format wrong (check newvalue vs value)"
# restore
d.write_channel(IP, 1, {"debounce_ms": 0})
print("SMOKE OK")
