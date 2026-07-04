import { describe, it, expect } from "vitest";
import { buildChannelPayload } from "./DiChannelPanel.jsx";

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
