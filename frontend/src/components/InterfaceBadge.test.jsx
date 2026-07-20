import { describe, it, expect } from "vitest";
import { badgeLabel } from "./InterfaceBadge.jsx";

describe("InterfaceBadge badgeLabel", () => {
  it("labels the iot role", () => {
    expect(badgeLabel("iot")).toBe("IoT");
  });
  it("labels the fieldbus role", () => {
    expect(badgeLabel("fieldbus")).toBe("Fieldbus");
  });
  it("has no label for single", () => {
    expect(badgeLabel("single")).toBe(null);
  });
  it("has no label for an unknown or missing role", () => {
    expect(badgeLabel(undefined)).toBe(null);
    expect(badgeLabel("wat")).toBe(null);
  });
});
