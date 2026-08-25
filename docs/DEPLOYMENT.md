# IO-Link Commissioner — Edge Deployment & Production Cleanup

How to install the app on a **client edge box** (Linux on the plant segment), and
how to strip dev/test/demo artifacts so the client gets a clean build.

---

## 1. What the edge box needs (prerequisites)

| Requirement | Why | Notes |
|-------------|-----|-------|
| **Linux** (Debian/Ubuntu or similar) | Target runtime | pnio_dcp needs raw-socket access on the NIC |
| **Python 3.11+** | App runtime | `requires-python = ">=3.11"` |
| One NIC **on the plant segment** | DCP discovery + device HTTP | e.g. `eth0` with a static IP on the device subnet |
| **InfluxDB 2.9.x** | Telemetry buffer (collector → SIGMA) | Runs as its own service; the app talks to it over HTTP |
| Network path to **SIGMA** | Forwarding signals | Configured in-app on first run (§4) — optional |
| **Node/npm** — **build machine only** | Build the frontend | NOT needed on the edge; ship the built `served/` |

---

## 2. Build the frontend (on the dev machine, once per release)

```bash
cd frontend
npm ci
npm run build      # outputs to ../served/
```

Ship the resulting `served/` directory with the app. The edge box never runs Node.

---

## 3. Install the app on the edge

```bash
# 3.1 copy the app (clean package — see §6 for what to exclude)
sudo mkdir -p /opt/iolink-commissioner
sudo cp -r <package>/* /opt/iolink-commissioner/
cd /opt/iolink-commissioner

# 3.2 virtualenv + dependencies
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install .            # installs everything from pyproject.toml
```

---

## 4. Configure (edge-specific, never committed — `secrets/` is git-ignored)

Create these on the edge box:

**`secrets/sigma.json` is no longer created by hand.** Start the app and open
`http://<edge-ip>:8080` — the Setup screen asks for the SIGMA address plus either
a **pairing code** (from SIGMA's download page) or a username/password. The app
verifies the credentials with SIGMA before saving them, writes them owner-only,
and starts forwarding immediately — no restart.

Configuring SIGMA is optional: **Configurer plus tard** leaves the box in
commissioning-only mode, which is a valid deployment for a site with no SIGMA.

**To change or reset the SIGMA connection on a box that is already
configured:** stop the service, delete `secrets/sigma.json`, start the
service again — the Setup screen returns on the next load, since it only shows
when that file is absent. Note that re-pointing the box at a **different**
SIGMA server is refused (HTTP 409) while any signal is already published:
`signal_id`/`open_alert_id` are issued by, and only meaningful to, the SIGMA
server that issued them, so keeping them while switching servers would
silently forward against IDs that belong to the old one. Re-entering
credentials for the *same* server (a rotation) is unaffected.

The file below is only needed to pre-seed a box (e.g. an image built in advance):

**`secrets/sigma.json`**
```json
{
  "base_url": "https://sigma.client.example",
  "username": "<edge-service-account>",
  "password": "<password>",
  "site": ""
}
```

**`secrets/influx.json`**
```json
{
  "url": "http://127.0.0.1:8086",
  "token": "<influx-api-token>",
  "org": "<org>",
  "bucket": "iolink"
}
```

Set the NIC / subnet for **this** site (do not rely on the dev defaults):

```bash
export IOLINK_NIC_IP=10.20.0.5          # the edge NIC IP on the plant segment
export IOLINK_SUBNET=10.20.0.0/24
```

`serve.py` is the production entrypoint: it reads these from the environment
and binds `0.0.0.0:8080` so other machines on the plant can reach the UI.
`IOLINK_NIC_IP` is required; `IOLINK_SUBNET` defaults to that NIC's /24.
(`serve_local.py` is the dev-only convenience — it hardcodes a NIC and binds
localhost, so never use it on an edge box.)

---

## 5. Run InfluxDB + the app as services (systemd)

**5.1 InfluxDB** — install the official 2.9.x package, enable it, then create the
org, bucket, and an API token; put the token in `secrets/influx.json`:

```bash
sudo systemctl enable --now influxdb
influx setup --org <org> --bucket iolink --username admin --retention 0 --force
influx auth create --org <org> --all-access     # copy token → secrets/influx.json
```

**5.2 The app** — `/etc/systemd/system/iolink.service`:

```ini
[Unit]
Description=IO-Link Commissioner
After=network-online.target influxdb.service
Wants=influxdb.service

[Service]
WorkingDirectory=/opt/iolink-commissioner
Environment=IOLINK_NIC_IP=10.20.0.5
Environment=IOLINK_SUBNET=10.20.0.0/24
ExecStart=/opt/iolink-commissioner/.venv/bin/python serve.py
Restart=on-failure
# raw sockets for DCP without full root:
AmbientCapabilities=CAP_NET_RAW CAP_NET_ADMIN

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now iolink
# open http://<edge-ip>:8080
```

The SQLite DB (`iolink_local.db`) is **created empty on first run** — the client
discovers their own masters. **Never copy the dev DB to the client.**

---

## 5b. Windows edge box (alternative to §5)

Windows is a **fully supported edge target** — the app already runs on Windows
(dev + live hardware). Everything in §1–§4 is the same; only the **service
manager** differs (no systemd on Windows). Extra Windows notes:

| Linux thing | Windows equivalent |
|-------------|--------------------|
| `CAP_NET_RAW` for DCP | **Npcap** installed (WinPcap-compatible) — pnio_dcp uses it for raw DCP frames. Already present on the current dev box. |
| `apt install influxdb` | InfluxDB **2.9.x Windows build** (`influxd.exe`) — same one used on the dev box. |
| systemd unit | **Windows Service** (easiest via **NSSM**) |
| `journalctl` | Service stdout redirected to a log file + Event Viewer |
| `.venv/bin/python` | `.venv\Scripts\python.exe` |

**Run the app as a Windows Service with NSSM** (Non-Sucking Service Manager —
free, wraps any command as an auto-restarting boot service):

```powershell
# after: python -m venv .venv ; .venv\Scripts\pip install .
nssm install IOLinkCommissioner "C:\iolink\.venv\Scripts\python.exe" "C:\iolink\serve.py"
nssm set IOLinkCommissioner AppDirectory C:\iolink
nssm set IOLinkCommissioner AppEnvironmentExtra IOLINK_NIC_IP=10.20.0.5 IOLINK_SUBNET=10.20.0.0/24
nssm set IOLinkCommissioner AppStdout C:\iolink\logs\app.log
nssm set IOLinkCommissioner AppStderr C:\iolink\logs\app.log
nssm set IOLinkCommissioner Start SERVICE_AUTO_START
nssm start IOLinkCommissioner
```

Do the same for InfluxDB (`nssm install InfluxDB "C:\Program Files\InfluxData\influxd.exe"`),
or use its own installer's service option. Then open the firewall for the UI:

```powershell
New-NetFirewallRule -DisplayName "IOLink 8080" -Direction Inbound -LocalPort 8080 -Protocol TCP -Action Allow
```

**Day-to-day:** `nssm restart IOLinkCommissioner`, `sc query IOLinkCommissioner`,
`nssm stop IOLinkCommissioner`, tail `C:\iolink\logs\app.log`.

> `serve.py` is the production entrypoint on Windows **and** Linux — the same
> env-driven runner, binding `0.0.0.0:8080`. `serve_local.py` stays a dev-only
> convenience and must not be used on an edge box.

---

## 6. Production cleanup — what to strip for the client package

**Delete / never ship** (dev, test, scratch — none are needed at runtime):

| Path | What it is |
|------|-----------|
| `demo.py` | Fake-driver dev server (no hardware) |
| `tests/` | Test suite *(keep in the source repo — see decision below)* |
| `scripts/smoke_*.py` | Hardware smoke scripts |
| `_open_test_alerts.json` | Test scratch state |
| `PLANNING.xlsx`, `graphify-out/` | Planning + generated analysis |
| `__pycache__/`, `*.egg-info/`, `.pytest_cache/` | Build/test caches |
| `iolink_local.db*` | **Dev database with factory data — must NOT ship** |
| `secrets/` | Dev credentials — recreate per site (§4) |

> **Decision needed:** *delete* `tests/`+`demo.py` from the repo entirely, or
> *keep them in the source repo* and only exclude them from the client package?
> Recommended: **keep in repo, exclude from package** — the tests are your
> safety net for every future change; losing them makes the app harder to fix,
> not cleaner. The client simply never receives them.

**Database reset (if reusing this working tree as the base):** the current
`iolink_local.db` holds real factory data (the AL4042, published signals,
counters). The client edge must start empty — just don't copy the file; the app
recreates the schema on first launch.

---

## 7. Pre-release QA gate ("fix all bugs" done properly)

"Fix all bugs" isn't a single action — it's a gate. Before cutting the client
build, all of these must pass:

1. `pytest` — full backend suite green.
2. `npm test` (Vitest) in `frontend/` — green.
3. `/code-review` pass on the branch; fix findings.
4. Manual smoke on real hardware: discover → set IP → config a port → publish a
   signal → confirm it reaches SIGMA → raise/clear an alarm.
5. Fresh-install dry-run: empty DB, empty `secrets/` filled per §4, on a clean
   box (or container) — proves the install steps above actually work.

The two release blockers this guide originally flagged (split dependencies,
no production entrypoint) are both fixed: `pip install .` now pulls everything,
and `serve.py` is the env-driven production runner.
