# IO-Link Master Commissioning Console

Edge-hosted web app to commission **IO-Link masters of any brand** on a plant
network: discover them, set their IP, and configure their ports — line by line.

- **Discovery + IP** over PROFINET **DCP** (addressed by MAC, so it works even with
  duplicate or unset IPs).
- **Port configuration** (name, unit, mode: IO-Link / DI / DO / Disabled) via a
  pluggable **vendor-driver** layer (ifm + a generic IO-Link REST driver; more
  brands drop in behind the same interface).
- **Factory-agnostic:** lines are user-defined; masters of **4 / 6 / 8 / 16 ports**
  are supported via an editable device catalog.
- **FastAPI** backend serving a **React + Vite** frontend (built to static files).

## Run a local demo (no hardware)

```bash
python demo.py          # then open http://127.0.0.1:8099
```

Seeds sample masters (4/6/8/16 ports) using fake drivers so you can click through
the whole UI without any IO-Link hardware.

## Run on the edge box (real hardware)

Runs on a Linux/Windows edge device wired to the masters' Ethernet segment.

```bash
# point it at the NIC that faces the masters' segment
export IOLINK_NIC_IP=192.168.1.10        # the edge box's IP on that segment
export IOLINK_SUBNET=192.168.1.0/24
python -m iolink                          # serves on http://<edge-ip>:8080
```

Requires raw-socket access for DCP: `CAP_NET_RAW` on Linux, or **Npcap** on Windows.

## Develop

```bash
# backend
python -m venv .venv && . .venv/Scripts/activate   # (Windows) or .venv/bin/activate
pip install -e ".[dev]"
pytest -q

# frontend
cd frontend
npm install
npm run dev        # Vite dev server, proxies /api -> http://localhost:8080
npm run build      # outputs to ../served (served by FastAPI)
```

## Architecture

```
iolink/                FastAPI backend
  discovery/           DCP driver (MAC-based discover / set-IP / blink) + aggregator
  catalog.py           device catalog (which model, how many ports, which driver)
  classifier.py        is-it-a-master / which brand
  vendors/             pluggable port-config drivers (base, registry, generic, ifm)
  ports.py             read/write ports (name/unit/mode) with read-back verify
  inventory.py         SQLite store (masters + ports)
  api.py               REST API (scan / masters / ip / blink / ports / location)
frontend/src/          React + Vite (plain JS) UI -> built into served/
demo.py                local demo runner (fake drivers, no hardware)
```

> **Note:** the live discovery/IP/port features need the edge box on the masters'
> network. GitHub hosts the source; it does not run the hardware-facing backend.
