# IO-Link Commissioner — Roadmap

Snapshot date: 2026-07-21. Companion to [JOURNAL.md](JOURNAL.md) (history) — this file is the forward-looking plan. Update it when priorities change.

---

## ✅ What the app does today (DONE)

### Discovery — finds devices 3 ways, one click
- **PROFINET DCP** broadcast: finds masters by MAC even with no/wrong IP (AL1590 ✓)
- **EtherNet/IP List Identity** broadcast: finds EtherNet/IP devices (built, no such hardware yet)
- **IoT-Core subnet sweep**: probes the segment's port 80, identifies whatever answers (AL4042 ✓, ~1.2 s)
- Manual **Add by IP** fallback for anything else

### Inventory
- SQLite store keyed by MAC; brand/model classification (device catalog + type-string + MAC OUI)
- Multiprotocol masters: interface role badges (fieldbus / IoT / single); **sibling dedupe** — offline interface hidden only when its sibling is online, fully-offline master keeps one red row
- Rename, port-count select, user-defined line/machine (factory-agnostic), IP-conflict warning

### Commissioning
- **Set IP** via DCP (masters) or IoT-Core (modules); **Blink/Locate** LED
- **Port config** (self-describing AutoDriver — zero per-model code):
  - IO-Link masters: port mode (IO-Link / DI / DO / Disabled), port naming (device-side where supported), connected-device product name
  - Remote-IO modules: 16 DI channels, invert / debounce / hold, live High/Low
  - **DI/DO ports show live pin state** (High = green / Low = gray)
- Capability-driven UI: only offers what each device can actually do

### Drivers
- `auto` (AutoDriver): introspects any ifm-style IoT-Core device tree, detectors decide master vs remote-IO — **live-validated on AL1590 (master) + AL4042 (remote-IO)**
- `ifm`, `ifm_io`, `generic` concrete drivers

### Quality
- 146 backend tests + 22 frontend tests, all green
- Live hardware validation on every feature (AL1590 @ IoT interface, AL4042 @ 192.168.1.250)

---

## 🔜 Next up (short term)

| # | Item | Why | Size |
|---|------|-----|------|
| 1 | **OPC UA driver** behind the same probe cascade | Masters whose IoT interface speaks only OPC UA (AL1590's is on 4843/TLS); 2nd self-describing protocol → truly "any master with an IoT interface" | M |
| 2 | **Live auto-refresh** of the port view (poll ~2 s while open) | DI/DO High/Low currently updates only on page load | S |
| 3 | **Merge `feat/remote-io-ifm-support` → master** | 25+ commits validated live; branch review then merge | S |
| 4 | **Both-interfaces-offline dedupe** | If both interfaces of one master are stored and both offline, two rows show; pair by serial to show one | S |

## 🖥️ Infrastructure (Hicham, planned 2026-07-21)

| # | Item | Notes | Size |
|---|------|-------|------|
| I1 | **Install Linux on the server** | OS, users, SSH, firewall | M |
| I2 | **Internet access for the server** | Dual-NIC: plant segment + internet, keep the plant side isolated | S |
| I3 | **Install RTX A5000 GPU** | Drivers + CUDA, verify `nvidia-smi` (24 GB VRAM) | S |
| I4 | **Deploy the app on the server** | Systemd service, NIC on plant segment, hardware smoke test (was #7) | M |
| A1–A6 | **AI for SIGMA analytics on the A5000** | Serving stack → SIGMA data pipeline → anomaly detection on TRS/downtimes → local LLM assistant → dashboard insights → tuning on real data (~7.5 d total, all local, data never leaves the server) | L |

> Detailed per-task time estimates live in **[PLANNING.xlsx](PLANNING.xlsx)** (regenerate with `python scripts/make_planning_xlsx.py` after editing the task table in that script).

## 🧭 Mid term

| # | Item | Why | Size |
|---|------|-----|------|
| 6 | **Modbus TCP driver + register-map catalog** | Wellauto AUCP 12DIOP port config (blocked on obtaining its register map); generic Modbus-only devices | M |
| 7 | **Deploy on the Linux edge box** on the plant segment | The real production home (M1 smoke test pending) | M |
| 8 | **Auth + audit log** | Who changed which port, when — plant requirement | M |

## 🌄 Long term / opportunistic

| # | Item | Why | Size |
|---|------|-----|------|
| 11 | **Balluff / Turck concrete faceplates + drivers** | Broaden brand coverage beyond what AutoDriver self-describes | M |
| 12 | **mDNS discovery** | 4th discovery protocol, some brands announce via mDNS | S |

Sizes: S ≈ hours · M ≈ a day-ish · L ≈ several days · XL ≈ project-scale.

## ⛔ Dropped (2026-07-22 decision)

North star is now **REST + OPC UA = configure any master with an IoT interface.** These were dropped as not worth the time:
- **IODD sensor-parameter config** — we configure the master's ports, not the sensor's internals.
- **GSDML + PROFINET DA-AR** — port config on fieldbus-only masters needed a licensed PROFINET stack (XL). Fieldbus-only masters stay **discover / set-IP / blink only**.
- **EtherNet/IP config path** — same rationale; discovery of EtherNet/IP devices stays, config does not.

---

## Known constraints (decided / physics)

- A master **cannot detect** a plain DI sensor's presence (empty port and idle sensor are both ~0 V) — only IO-Link devices announce themselves. UI reflects live signal instead of pretending.
- Analog 4–20 mA sensors need an IO-Link converter — master ports are digital-only.
- Fieldbus-only interfaces (PROFINET side of the AL1590) stay **discover / IP / blink only** until #10.
- The Wellauto master stays config-blocked until its Modbus register map is obtained (#6).
