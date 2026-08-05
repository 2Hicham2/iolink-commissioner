import { render, screen, waitFor, cleanup } from "@testing-library/react";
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
    await waitFor(() => expect(screen.getByText(/PET-01/)).toBeInTheDocument());
  });

  it("auto-suggests id IoT as IOT-<mac>-<designation>", async () => {
    render(<PortConfigPanel port={ioLinkPort} caps={caps} mac="aa" onSave={vi.fn()} />);
    const iot = await screen.findByLabelText("id IoT");
    expect(iot.value).toBe("IOT-aa-X02");
  });
});
