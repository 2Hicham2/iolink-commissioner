import { render, screen, waitFor, cleanup, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import EventAlarmBlock from "./EventAlarmBlock.jsx";
import { api } from "../api.js";

vi.mock("../api.js", () => ({
  api: {
    getEventAlarm: vi.fn(async () => ({ ok: true, body: null })),
    saveEventAlarm: vi.fn(async () => ({ ok: true, body: { enabled: true } })),
    deleteEventAlarm: vi.fn(async () => ({ ok: true, body: { ok: true } })),
    eventCatalogue: vi.fn(async () => ({ ok: true, body: [] })),
  },
}));

const machines = [{ id: 40, code: "PET-01", label: "PET-01 — Pétrin L1" }];

beforeEach(() => vi.clearAllMocks());
afterEach(() => cleanup());

describe("EventAlarmBlock", () => {
  it("shows the forward toggle, off by default", async () => {
    render(<EventAlarmBlock mac="aa" port={2} machines={machines} />);
    const toggle = await screen.findByLabelText(/Transférer les événements IO-Link/);
    expect(toggle).not.toBeChecked();
    expect(screen.queryByPlaceholderText("Rechercher une machine…")).toBeNull();
  });

  it("reveals the machine + type + save when toggled on", async () => {
    render(<EventAlarmBlock mac="aa" port={2} machines={machines} />);
    fireEvent.click(await screen.findByLabelText(/Transférer les événements IO-Link/));
    expect(screen.getByPlaceholderText("Rechercher une machine…")).toBeInTheDocument();
    expect(screen.getByLabelText("Type")).toBeInTheDocument();
  });

  it("saves the config with the chosen machine and type", async () => {
    render(<EventAlarmBlock mac="aa" port={2} machines={machines} />);
    fireEvent.click(await screen.findByLabelText(/Transférer les événements IO-Link/));
    fireEvent.change(screen.getByPlaceholderText("Rechercher une machine…"),
      { target: { value: "PET-01 — Pétrin L1" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));
    await waitFor(() => expect(api.saveEventAlarm).toHaveBeenCalled());
    const [mac, port, body] = api.saveEventAlarm.mock.calls[0];
    expect(mac).toBe("aa");
    expect(port).toBe(2);
    expect(body).toMatchObject({ machineId: 40, type: "maintenance", enabled: true });
  });

  it("shows the decoded event catalogue", async () => {
    api.eventCatalogue.mockResolvedValueOnce({ ok: true, body: [
      { code: 16384, hex: "0x4000", type: "Error", name: "Surchauffe", description: "" }] });
    render(<EventAlarmBlock mac="aa" port={2} machines={machines} />);
    expect(await screen.findByText(/Surchauffe/)).toBeInTheDocument();
    expect(screen.getByText(/0x4000/)).toBeInTheDocument();
  });

  it("loads an existing config into the form", async () => {
    api.getEventAlarm.mockResolvedValueOnce({ ok: true, body: {
      machineId: 40, type: "safety", enabled: true, port: "X02" } });
    render(<EventAlarmBlock mac="aa" port={2} machines={machines} />);
    const toggle = await screen.findByLabelText(/Transférer les événements IO-Link/);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(screen.getByDisplayValue("PET-01 — Pétrin L1")).toBeInTheDocument();
  });
});
