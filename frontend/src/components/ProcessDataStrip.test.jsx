import { act, render, screen, cleanup } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import ProcessDataStrip from "./ProcessDataStrip";
import { api } from "../api.js";

vi.mock("../api.js", () => ({ api: { processData: vi.fn() } }));

const ok = (values) => ({ ok: true, status: 200,
  body: { role: "maintenance", units_loaded: true, read_at: "", values } });
const err = (detail) => ({ ok: false, status: 404, body: { detail } });

beforeEach(() => {
  vi.useFakeTimers();
  api.processData.mockReset();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("ProcessDataStrip", () => {
  it("formats a numeric reading using its display_format", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:1", name: "Pression", value: 39.1, unit: "1137", unit_symbol: "bar",
        kind: "IntegerT", display_format: "Dec.2", values: {}, error: "" },
    ]));
    render(<ProcessDataStrip mac="aa" port={1} />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText("39.10 bar")).toBeInTheDocument();
  });

  it("does not show the raw unit code when unit_symbol is empty", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:1", name: "Pression", value: 39.1, unit: "1137", unit_symbol: "",
        kind: "IntegerT", display_format: "Dec.2", values: {}, error: "" },
    ]));
    render(<ProcessDataStrip mac="aa" port={1} />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText("39.10")).toBeInTheDocument();
    expect(screen.queryByText(/1137/)).toBeNull();
  });

  it("renders the IODD label for a boolean, not the raw true/false", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:2", name: "Etat de commutation [OUT2]", value: true, kind: "BooleanT",
        values: { false: "inactif", true: "actif" }, display_format: "", error: "" },
    ]));
    render(<ProcessDataStrip mac="aa" port={1} />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText("actif")).toBeInTheDocument();
    expect(screen.queryByText("true")).toBeNull();
  });

  it("stops polling after 3 consecutive failures", async () => {
    api.processData.mockResolvedValue(err("some_error"));
    render(<ProcessDataStrip mac="aa" port={1} />);
    await act(async () => { await Promise.resolve(); }); // initial call: 1
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); }); // 2
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); }); // 3 -> stops
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); }); // would be 4
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(api.processData).toHaveBeenCalledTimes(3);
  });

  it("clears the interval on unmount", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:1", name: "Pression", value: 1, kind: "IntegerT",
        display_format: "", unit_symbol: "", values: {}, error: "" },
    ]));
    const { unmount } = render(<ProcessDataStrip mac="aa" port={1} />);
    await act(async () => { await Promise.resolve(); });
    unmount();
    api.processData.mockClear();
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(api.processData).not.toHaveBeenCalled();
  });
});


// The IODD is the authority on the unit: it beats a hand-picked label and it
// follows the device if somebody switches the sensor from bar to psi.
describe("reporting the decoded unit", () => {
  const settle = () => act(async () => { await Promise.resolve(); });

  it("reports the unit of the numeric reading", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:1", name: "Pression", value: 3, kind: "IntegerT",
        unit_symbol: "bar", display_format: "Dec.0", values: {}, error: "" },
    ]));
    const onUnit = vi.fn();
    render(<ProcessDataStrip mac="aa" port={2} onUnit={onUnit} />);
    await settle();
    expect(onUnit).toHaveBeenCalledWith("bar");
  });

  it("ignores boolean rows when looking for the unit", async () => {
    api.processData.mockResolvedValue(ok([
      { key: "pd:2", name: "OUT1", value: true, kind: "BooleanT",
        unit_symbol: "", values: { true: "actif" }, error: "" },
      { key: "pd:1", name: "Pression", value: 3, kind: "IntegerT",
        unit_symbol: "psi", display_format: "Dec.0", values: {}, error: "" },
    ]));
    const onUnit = vi.fn();
    render(<ProcessDataStrip mac="aa" port={2} onUnit={onUnit} />);
    await settle();
    expect(onUnit).toHaveBeenCalledWith("psi");
  });

  it("reports no unit when the port cannot be decoded", async () => {
    api.processData.mockResolvedValue(err("no_iodd"));
    const onUnit = vi.fn();
    render(<ProcessDataStrip mac="aa" port={2} onUnit={onUnit} />);
    await settle();
    expect(onUnit).toHaveBeenCalledWith("");
  });

  it("reports no unit when the table cannot name the code", async () => {
    // Never fall back to the raw code: "335 1137" reads as two numbers.
    api.processData.mockResolvedValue(ok([
      { key: "pd:1", name: "X", value: 3, kind: "IntegerT", unit: "9999",
        unit_symbol: "", display_format: "", values: {}, error: "" },
    ]));
    const onUnit = vi.fn();
    render(<ProcessDataStrip mac="aa" port={2} onUnit={onUnit} />);
    await settle();
    expect(onUnit).toHaveBeenCalledWith("");
  });
});
