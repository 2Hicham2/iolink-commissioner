import { describe, it, expect } from "vitest";
import { notConfigurableMessage } from "./NotConfigurable.jsx";

describe("NotConfigurable notConfigurableMessage", () => {
  it("tells the user the master is offline when unreachable", () => {
    expect(notConfigurableMessage("unreachable")).toMatch(/ne répond pas/i);
  });
  it("explains a REST/OPC-UA interface is needed otherwise", () => {
    expect(notConfigurableMessage("no_selfdescribing_interface")).toMatch(/OPC UA/);
  });
  it("falls back to the interface message for an unknown reason", () => {
    expect(notConfigurableMessage(undefined)).toMatch(/OPC UA/);
  });
});
