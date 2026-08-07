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

  it("shows the Signal SIGMA block on a DI/DO port too, with digital-only types", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    expect(await screen.findByText("Signal SIGMA")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Rechercher une machine…")).toBeInTheDocument();
    // A digital signal carries a default unit (TOR/État → bool) so SIGMA's
    // required unit is never empty.
    expect(screen.getByText("bool")).toBeInTheDocument();
    // Digital types only — no analog physical quantities.
    const type = screen.getByLabelText("Type");
    const labels = [...type.options].map((o) => o.textContent);
    expect(labels).toContain("TOR (tout ou rien)");
    expect(labels).toContain("Comptage");
    expect(labels).not.toContain("Pression");
    expect(labels).not.toContain("Température");
  });

  it("auto-fills the name from the port designation on a DO port", async () => {
    const doPort = { port: 3, mode: "DO", connected_device: null, name: "", pin2: "DO" };
    render(<PortConfigPanel port={doPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const nameInput = await screen.findByLabelText("Nom du port");
    expect(nameInput.value).toBe("DO X03");
  });

  it("does not auto-fill the name on a DI port (a sensor keeps its own label)", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const nameInput = await screen.findByLabelText("Nom du port");
    expect(nameInput.value).toBe("");
  });

  it("reveals an optional unit field only for Comptage, defaulting to count", async () => {
    const diPort = { port: 3, mode: "DI", connected_device: null, name: "", pin2: "DI" };
    render(<PortConfigPanel port={diPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const type = await screen.findByLabelText("Type");
    // No optional-unit field for the default TOR.
    expect(screen.queryByLabelText("Unité (optionnel)")).toBeNull();
    fireEvent.change(type, { target: { value: "Comptage" } });
    // The field appears and the read-only unit falls back to the default.
    expect(screen.getByLabelText("Unité (optionnel)")).toBeInTheDocument();
    expect(screen.getByText("count")).toBeInTheDocument();
    // Typing a unit overrides the default.
    fireEvent.change(screen.getByLabelText("Unité (optionnel)"), { target: { value: "pcs" } });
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
