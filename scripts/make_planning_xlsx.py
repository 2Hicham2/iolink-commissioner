"""Generate PLANNING.xlsx — every task, status, and time estimate.
Re-run after editing the TASKS table to regenerate the file."""
import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "PLANNING.xlsx")

# (id, phase, task, description, status, estimate_days, depends_on, notes)
TASKS = [
    # ---------------- DONE ----------------
    ("D1", "Discovery", "PROFINET DCP scan",
     "Find masters by MAC broadcast, even with no/wrong IP", "Done", 2, "",
     "Validated on AL1590"),
    ("D2", "Discovery", "EtherNet/IP List Identity",
     "UDP broadcast 44818, devices announce name/IP/serial", "Done", 0.5, "",
     "No EtherNet/IP hardware yet to confirm live"),
    ("D3", "Discovery", "IoT-Core subnet sweep",
     "Probe segment port 80, identify whatever answers", "Done", 0.5, "",
     "Finds AL4042 in ~1.2s"),
    ("D4", "Discovery", "Add by IP (manual)",
     "Identify + add any reachable IoT-Core device", "Done", 1, "", ""),
    ("D5", "Inventory", "SQLite inventory + classifier",
     "Store by MAC; brand/model via catalog + type-string + OUI", "Done", 2, "", ""),
    ("D6", "Inventory", "Multi-interface handling",
     "Interface role badges + sibling dedupe (offline hidden only if sibling online)",
     "Done", 1, "", ""),
    ("D7", "Commissioning", "Set IP + Blink",
     "DCP for masters, IoT-Core for modules; locate LED", "Done", 1.5, "", ""),
    ("D8", "Commissioning", "AutoDriver (self-describing)",
     "Introspects IoT-Core tree; master vs remote-IO detectors; zero per-model code",
     "Done", 3, "", "Live-validated AL1590 + AL4042"),
    ("D9", "Commissioning", "Port config (masters)",
     "Mode IO-Link/DI/DO/Disabled, port naming, device product name", "Done", 2, "",
     "Mode cycling validated live"),
    ("D10", "Commissioning", "Remote-IO channels",
     "16 DI channels, invert/debounce/hold, live High/Low", "Done", 2, "", ""),
    ("D11", "Commissioning", "DI/DO live pin state",
     "High=green / Low=gray under DI/DO ports", "Done", 0.5, "", ""),
    ("D12", "Quality", "Test suites",
     "146 backend + 22 frontend tests", "Done", "", "", "Grown alongside features"),

    # ---------------- SHORT TERM ----------------
    ("T1", "Drivers", "OPC UA driver",
     "2nd self-describing protocol behind the probe cascade (AL1590 IoT = 4843/TLS)",
     "Next", 2, "", "Truly 'any master with an IoT interface'"),
    ("T2", "UI", "Live auto-refresh of port view",
     "Poll ~2s while open so DI/DO High/Low updates in real time", "Next", 0.5, "", ""),
    ("T3", "Repo", "Merge feature branch to master",
     "Review + merge feat/remote-io-ifm-support (25+ commits)", "Next", 0.5, "", ""),
    ("T4", "UI", "Both-interfaces-offline dedupe",
     "Pair by serial so a fully offline 2-interface master shows one row",
     "Next", 0.5, "T3", ""),

    # ---------------- INFRASTRUCTURE (new) ----------------
    ("I1", "Infrastructure", "Install Linux on the server",
     "OS install, users, SSH, firewall basics", "Planned", 1, "",
     "Production home of the app"),
    ("I2", "Infrastructure", "Internet access for the server",
     "Network config, dual-NIC (plant segment + internet), security hardening",
     "Planned", 0.5, "I1", "Keep plant segment isolated from internet"),
    ("I3", "Infrastructure", "Install RTX A5000 GPU",
     "Physical install, NVIDIA drivers, CUDA toolkit, verify with nvidia-smi",
     "Planned", 0.5, "I1", "24 GB VRAM"),
    ("I4", "Infrastructure", "Deploy app on the Linux server",
     "Systemd service, NIC binding to plant segment, smoke test vs real hardware",
     "Planned", 1, "I1, I2", "Roadmap #7"),
    # -------- AI for SIGMA analytics (runs on the A5000) --------
    ("A1", "AI / SIGMA", "AI serving stack install",
     "CUDA runtime + inference server (e.g. Ollama or vLLM) on the A5000, "
     "verify a model loads and answers", "Planned", 0.5, "I3", ""),
    ("A2", "AI / SIGMA", "SIGMA data pipeline",
     "Extract downtimes, production declarations and TRS history from SIGMA "
     "into an analytics-ready store (scheduled sync)", "Planned", 1, "I1", ""),
    ("A3", "AI / SIGMA", "Anomaly detection on TRS/downtimes",
     "Model flags abnormal downtime patterns and TRS drops per machine/line",
     "Planned", 2, "A1, A2", ""),
    ("A4", "AI / SIGMA", "Local LLM analytics assistant",
     "Natural-language questions over the KPIs ('why did TRS drop on line 2 "
     "yesterday?') answered by a local model on the A5000", "Planned", 2,
     "A1, A2", "Data never leaves the server"),
    ("A5", "AI / SIGMA", "Insights in the dashboard",
     "Surface anomalies + assistant in the SIGMA dashboard; scheduled "
     "daily/weekly insight reports", "Planned", 1, "A3, A4", ""),
    ("A6", "AI / SIGMA", "Evaluate + tune on real data",
     "Run against live production data, tune thresholds/prompts, validate "
     "with operators", "Planned", 1, "A5", ""),

    # ---------------- MID TERM ----------------
    ("T5", "Drivers", "IODD sensor-parameter config",
     "Upload IODD, read/write the sensor's OWN parameters via ISDU over REST",
     "Mid", 4, "T1", "Full sensor commissioning"),
    ("T6", "Drivers", "Modbus TCP driver + register maps",
     "Register-map catalog; unblocks Wellauto AUCP 12DIOP port config",
     "Mid", 2, "", "Blocked on obtaining Wellauto register map"),
    ("T7", "Security", "Auth + audit log",
     "Login + who-changed-what-when trail", "Mid", 2, "I4", ""),

    # ---------------- LONG TERM ----------------
    ("T8", "Drivers", "EtherNet/IP config path",
     "CIP objects / EDS-based configuration, not just discovery", "Long", 4, "", ""),
    ("T9", "Drivers", "PROFINET DA-AR",
     "Acyclic Read/Write Record without a PLC — config on fieldbus-only masters",
     "Long", 10, "", "Needs a PROFINET controller stack; no ready Python lib"),
    ("T10", "Drivers", "Balluff / Turck faceplates",
     "Concrete drivers + exact per-model faceplates", "Long", 2, "", ""),
    ("T11", "Discovery", "mDNS discovery",
     "4th discovery protocol (some brands announce via mDNS)", "Long", 1, "", ""),
]

STATUS_FILL = {
    "Done": "C6EFCE", "Next": "FFEB9C", "Planned": "BDD7EE",
    "Mid": "FCE4D6", "Long": "E4DFEC",
}
STATUS_FONT = {
    "Done": "276738", "Next": "9C6500", "Planned": "1F4E79",
    "Mid": "833C00", "Long": "403151",
}

wb = Workbook()
ws = wb.active
ws.title = "Planning"

headers = ["ID", "Phase", "Task", "Description", "Status",
           "Estimate (days)", "Depends on", "Notes"]
ws.append(headers)
for c, _ in enumerate(headers, 1):
    cell = ws.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", start_color="3743F6")
    cell.alignment = Alignment(vertical="center")

for t in TASKS:
    ws.append(list(t))
    r = ws.max_row
    st = t[4]
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=r, column=c)
        cell.alignment = Alignment(vertical="top", wrap_text=(c in (4, 8)))
    sc = ws.cell(row=r, column=5)
    sc.fill = PatternFill("solid", start_color=STATUS_FILL[st])
    sc.font = Font(color=STATUS_FONT[st], bold=True)

widths = [6, 15, 30, 52, 10, 14, 11, 34]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = "A2"
ws.auto_filter.ref = f"A1:H{ws.max_row}"

# Summary sheet
s = wb.create_sheet("Summary")
s.append(["Status", "Tasks", "Estimated days"])
for c in range(1, 4):
    cell = s.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", start_color="3743F6")
for st in ("Done", "Next", "Planned", "Mid", "Long"):
    rows = [t for t in TASKS if t[4] == st]
    days = sum(t[5] for t in rows if isinstance(t[5], (int, float)))
    s.append([st, len(rows), days])
    sc = s.cell(row=s.max_row, column=1)
    sc.fill = PatternFill("solid", start_color=STATUS_FILL[st])
    sc.font = Font(color=STATUS_FONT[st], bold=True)
for i, w in enumerate([12, 8, 15], 1):
    s.column_dimensions[get_column_letter(i)].width = w

wb.save(OUT)
print("wrote", OUT)
