import { render, screen, waitFor, cleanup, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import PortConfigPanel from "./PortConfigPanel.jsx";
import { api } from "../api.js";

// The panel renders SensorIdentity, IoddManager and ProcessDataStrip, so every
// api method those touch must exist on the mock or the subtree throws on mount.
vi.mock("../api.js", () => ({
  api: {
    identity: vi.fn(async () => ({ ok: true, body: [] })),
    processData: vi.fn(async () => ({ ok: false, status: 404, body: { detail: "no_iodd" } })),
    ioddList: vi.fn(async () => ({ ok: true, body: [] })),
    sigmaMachines: vi.fn(async () => ({ ok: true, body: [{ id: 40, code: "PET-01", label: "PET-01 — Pétrin L1" }] })),
    getSignal: vi.fn(async () => ({ ok: true, body: null })),
    saveSignalDraft: vi.fn(async () => ({ ok: true, body: {} })),
    publishSignal: vi.fn(async () => ({ ok: true, body: { signalId: 500 } })),
    getAlarm: vi.fn(async () => ({ ok: true, body: null })),
    saveAlarm: vi.fn(async () => ({ ok: true, body: { openAlertId: null } })),
    deleteAlarm: vi.fn(async () => ({ ok: true, body: { ok: true } })),
    getEventAlarm: vi.fn(async () => ({ ok: true, body: null })),
    saveEventAlarm: vi.fn(async () => ({ ok: true, body: { enabled: true } })),
    deleteEventAlarm: vi.fn(async () => ({ ok: true, body: { ok: true } })),
    eventCatalogue: vi.fn(async () => ({ ok: true, body: [] })),
  },
}));

const ioLinkPort = { port: 2, mode: "IO-Link", connected_device: "TA2105",
                     name: "", unit: "", pin2: "IO-Link" };
const caps = { can_write_mode: true, can_write_unit: true, can_read_isdu: true };

beforeEach(() => vi.clearAllMocks());
afterEach(() => cleanup());

describe("Signal SIGMA block", () => {
  it("shows the block for an IO-Link port with the machine list", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    expect(await screen.findByText("Signal SIGMA")).toBeInTheDocument();
    // The suggestions render in a custom dropdown, shown once the field is focused.
    fireEvent.focus(await screen.findByPlaceholderText("Rechercher une machine…"));
    await waitFor(() => expect(screen.getByText(/PET-01/)).toBeInTheDocument());
  });

  it("shows the Signal SIGMA block on a DI port, with Comptage as the only digital type", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    expect(await screen.findByText("Signal SIGMA")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Rechercher une machine…")).toBeInTheDocument();
    // Comptage is the default digital type; its unit is "count", never empty.
    expect(screen.getByText("count")).toBeInTheDocument();
    // Only Comptage (plus the custom escape hatch) — no TOR/État, no analog types.
    const type = screen.getByLabelText("Type");
    const labels = [...type.options].map((o) => o.textContent);
    expect(labels).toContain("Comptage");
    expect(labels).not.toContain("TOR (tout ou rien)");
    expect(labels).not.toContain("État");
    expect(labels).not.toContain("Pression");
    expect(labels).not.toContain("Température");
  });

  it("shows the optional unit field for Comptage, defaulting to count", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    // Comptage is the default, so the optional-unit field is shown right away.
    const unitField = await screen.findByLabelText("Unité (optionnel)");
    expect(unitField).toBeInTheDocument();
    expect(screen.getByText("count")).toBeInTheDocument();
    // Typing a unit overrides the default.
    fireEvent.change(unitField, { target: { value: "pcs" } });
    expect(screen.getByText("pcs")).toBeInTheDocument();
  });

  it("gives a custom digital type an editable unit (never empty for SIGMA)", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const type = await screen.findByLabelText("Type");
    fireEvent.change(type, { target: { value: "__custom__" } });
    fireEvent.change(await screen.findByPlaceholderText("Saisir un type"),
      { target: { value: "Défaut moteur" } });
    // The optional unit field appears (defaulting to bool), so the unit isn't empty.
    expect(await screen.findByText("Unité (optionnel)")).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/défaut : bool/)).toBeInTheDocument();
  });

  it("selects a machine by clicking a suggestion", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const input = await screen.findByPlaceholderText("Rechercher une machine…");
    fireEvent.focus(input);
    const opt = await screen.findByText(/PET-01 — Pétrin L1/);
    fireEvent.mouseDown(opt);
    fireEvent.click(opt);
    expect(input.value).toBe("PET-01 — Pétrin L1");
  });

  it("auto-suggests id IoT as IOT-<mac>-<designation>", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const iot = await screen.findByLabelText("id IoT");
    expect(iot.value).toBe("IOT-aa-X02");
  });

  it("lets you type to search and pick a machine", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const input = await screen.findByPlaceholderText("Rechercher une machine…");
    const publish = screen.getByRole("button", { name: /Créer le signal SIGMA/ });
    expect(publish).toBeDisabled();                       // no machine chosen yet
    fireEvent.change(input, { target: { value: "PET-01 — Pétrin L1" } });
    expect(publish).not.toBeDisabled();                   // typed text resolved to an id
    fireEvent.change(input, { target: { value: "PET" } }); // partial, not a real machine
    expect(publish).toBeDisabled();
  });

  it("lets you enter a custom type", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const type = await screen.findByLabelText("Type");
    const labels = [...type.options].map((o) => o.textContent);
    expect(labels).not.toContain("Autre");
    expect(labels).toContain("Type personnalisé…");
    fireEvent.change(type, { target: { value: "__custom__" } });
    const input = await screen.findByPlaceholderText("Saisir un type");
    fireEvent.change(input, { target: { value: "Humidité" } });
    expect(input.value).toBe("Humidité");
  });

  it("offers a Signal/Alarme choice on a DI port, but not on IO-Link", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    const { unmount } = render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    expect(await screen.findByRole("button", { name: /Alarme/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Signal \(télémétrie\)/ })).toBeInTheDocument();
    unmount();
    // An IO-Link port is telemetry-only — no alarm choice.
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    await screen.findByText("Signal SIGMA");
    expect(screen.queryByRole("button", { name: /Alarme/ })).toBeNull();
  });

  it("saves an alarm with its message, severity, type and machine", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: /Alarme \(SIGMA\)/ }));
    fireEvent.change(await screen.findByLabelText("Message"),
      { target: { value: "Niveau trop haut" } });
    fireEvent.change(screen.getByPlaceholderText("Rechercher une machine…"),
      { target: { value: "PET-01 — Pétrin L1" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer l'alarme/ }));
    await waitFor(() => expect(api.saveAlarm).toHaveBeenCalled());
    const [mac, port, body] = api.saveAlarm.mock.calls[0];
    expect(mac).toBe("aa");
    expect(port).toBe(3);
    expect(body).toMatchObject({ message: "Niveau trop haut", severity: "warning",
      type: "maintenance", machineId: 40 });
  });

  it("loads an existing alarm def into the Alarme form", async () => {
    api.getAlarm.mockResolvedValueOnce({ ok: true, body: {
      machineId: 40, message: "Défaut moteur", severity: "critical",
      type: "maintenance", port: "X03", openAlertId: 12 } });
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    // Opens straight in Alarme mode with the stored message.
    expect(await screen.findByDisplayValue("Défaut moteur")).toBeInTheDocument();
    expect(screen.getByText(/#12/)).toBeInTheDocument();     // the live alert id
  });

  it("auto-selects the type from the IODD unit (bar → Pression)", async () => {
    // The strip decodes a bar reading from the IODD; the type must follow.
    api.processData.mockResolvedValue({ ok: true, status: 200, body: {
      role: "maintenance", units_loaded: true, read_at: "",
      values: [{ key: "pd:1", name: "Pression", value: 3, kind: "IntegerT",
        unit_symbol: "bar", display_format: "Dec.0", values: {}, error: "" }] } });
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const type = await screen.findByLabelText("Type");
    await waitFor(() => expect(type.value).toBe("Pression"));
  });
});
