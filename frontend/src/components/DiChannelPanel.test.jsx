import { render, screen, waitFor, cleanup, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import DiChannelPanel, { buildChannelPayload } from "./DiChannelPanel.jsx";
import { api } from "../api.js";

vi.mock("../api.js", () => ({
  api: {
    sigmaMachines: vi.fn(async () => ({ ok: true, body: [
      { id: 40, code: "PET-01", label: "PET-01 — Pétrin L1" }] })),
    getSignal: vi.fn(async () => ({ ok: true, body: null })),
    saveSignalDraft: vi.fn(async () => ({ ok: true, body: {} })),
    publishSignal: vi.fn(async () => ({ ok: true, body: { signalId: 501 } })),
  },
}));

describe("DiChannelPanel buildChannelPayload", () => {
  it("builds a name + settings payload for the backend", () => {
    const p = buildChannelPayload({
      name: "Guard", invert: true, debounce: 10, holdTime: 200, holdLevel: "high",
    });
    expect(p).toEqual({
      name: "Guard",
      settings: { invert: true, debounce_ms: 10, hold_time_ms: 200, hold_level: "high" },
    });
  });

  it("coerces numeric fields to numbers", () => {
    const p = buildChannelPayload({
      name: "", invert: false, debounce: "5", holdTime: "0", holdLevel: "low",
    });
    expect(p.settings.debounce_ms).toBe(5);
    expect(p.settings.hold_time_ms).toBe(0);
    expect(p.settings.invert).toBe(false);
  });
});

const ch = { port: 3, phys_port: 2, pin: "pin4", value: "High", name: "" };

describe("DiChannelPanel signal block", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => cleanup());

  it("shows a Signal SIGMA block with the machine list and a CHxx id IoT", async () => {
    render(<DiChannelPanel port={ch} mac="mod" onSave={vi.fn(async () => ({ ok: true }))} />);
    expect(await screen.findByText("Signal SIGMA")).toBeInTheDocument();
    fireEvent.focus(screen.getByPlaceholderText("Rechercher une machine…"));
    await waitFor(() => expect(screen.getByText(/PET-01/)).toBeInTheDocument());
    // Keyed as a channel, not a master port.
    expect(screen.getByLabelText("id IoT").value).toBe("IOT-mod-CH03");
    // Comptage is the default digital type; its unit is count.
    expect(screen.getByText("count")).toBeInTheDocument();
  });

  it("the one Enregistrer saves the channel settings AND the signal draft", async () => {
    const onSave = vi.fn(async () => ({ ok: true }));
    render(<DiChannelPanel port={ch} mac="mod" onSave={onSave} />);
    fireEvent.change(await screen.findByPlaceholderText("Rechercher une machine…"),
      { target: { value: "PET-01 — Pétrin L1" } });
    fireEvent.click(screen.getByRole("button", { name: /^Enregistrer$/ }));
    await waitFor(() => expect(api.saveSignalDraft).toHaveBeenCalled());
    expect(onSave).toHaveBeenCalled();                     // device settings written
    const [mac, port, body] = api.saveSignalDraft.mock.calls[0];
    expect(mac).toBe("mod");
    expect(port).toBe(3);
    expect(body).toMatchObject({ machineId: 40, type: "Comptage" });
  });

  it("gates 'Créer le signal SIGMA' until a machine is chosen", async () => {
    render(<DiChannelPanel port={ch} mac="mod" onSave={vi.fn(async () => ({ ok: true }))} />);
    const pub = await screen.findByRole("button", { name: /Créer le signal SIGMA/ });
    expect(pub).toBeDisabled();
    fireEvent.change(screen.getByPlaceholderText("Rechercher une machine…"),
      { target: { value: "PET-01 — Pétrin L1" } });
    expect(pub).not.toBeDisabled();
  });

  it("loads an existing published signal as locked, but still shows its binding", async () => {
    api.getSignal.mockResolvedValueOnce({ ok: true, body: {
      type: "Comptage", name: "Rotatif", iotNumber: "IOT-mod-CH03",
      machineId: 40, unit: "count", port: "CH03", signalId: 77 } });
    render(<DiChannelPanel port={ch} mac="mod" onSave={vi.fn(async () => ({ ok: true }))} />);
    expect(await screen.findByText(/#77 publié/)).toBeInTheDocument();
    // The locked view still surfaces the machine + channel it's bound to.
    await waitFor(() => expect(screen.getByText(/PET-01/)).toBeInTheDocument());
    expect(screen.getByText("CH03")).toBeInTheDocument();
    // No editable machine field once locked.
    expect(screen.queryByPlaceholderText("Rechercher une machine…")).toBeNull();
  });
});
