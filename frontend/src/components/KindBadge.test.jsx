import { describe, it, expect } from "vitest";
import { kindLabel } from "./KindBadge.jsx";

describe("KindBadge kindLabel", () => {
  it("labels the iolink_master kind", () => {
    expect(kindLabel("iolink_master")).toBe("Maître");
  });
  it("labels the remote_io kind", () => {
    expect(kindLabel("remote_io")).toBe("Module E/S");
  });
  it("has no label for an unknown or missing kind", () => {
    expect(kindLabel(undefined)).toBe(null);
    expect(kindLabel("wat")).toBe(null);
  });
});
