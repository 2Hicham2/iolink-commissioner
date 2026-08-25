# IO-Link Commissioner — project instructions

## Shared project journal (IMPORTANT)

Hicham works on this project from **two Claude Code accounts** on this machine. The single source of truth for project state across accounts is **[JOURNAL.md](JOURNAL.md)** in this folder.

Rules for every Claude session working on this project:
1. **At session start**, read `JOURNAL.md` for current state, decisions, and pending items.
2. **After any meaningful change** (feature, fix, design decision, hardware test result), append a dated entry to `JOURNAL.md` under "Session log" — newest first: what changed, decisions, test results, pending items.
3. Never delete old entries. Use `git log` for code-level history; the journal is for context git can't carry.

## Project summary

Edge-hosted web app for commissioning **IO-Link masters of any brand**: discover on the plant segment by MAC (PROFINET DCP), view/change IP, name ports + set units via per-brand vendor drivers. Runs on a Linux edge box. SIGMA is a separate project (read-only display).

- Stack: Python + FastAPI + pnio_dcp + SQLite; React+Vite frontend (plain JS) building to `served/`, FastAPI serves it (Node is build-time only).
- **Design constraint: FACTORY-AGNOSTIC.** Never hardcode SIGMA-specific lines/machines/articles — lines, machines, and location hierarchy are user-defined per deployment.
- Discovery + IP-set are MAC-based via DCP; port config is IP-based via vendor drivers; a device catalog + classifier decides "is it a master, which brand".
- Local dev: `python demo.py` (fake drivers, no hardware) → http://127.0.0.1:8099.
- Specs/plans in `C:/Users/Administrateur/docs/superpowers/` (specs/ + plans/, dated files).
- Brand colors: #3743F6 accent, #F0F5F8 background, #FFFFFF cards.
- Test hardware: Wellauto AUCP 12DIOP master at 192.168.1.253; ifm AL4042 (NOT a master — 16-DI Remote I/O, Modbus TCP + IoT Core JSON on port 80) at 192.168.1.250.
