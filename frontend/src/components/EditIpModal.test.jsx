import { describe, it, expect } from "vitest";
import { writeTransport } from "./EditIpModal.jsx";

// The modal must announce the transport the backend will really use. Saying
// "DCP" while the write goes over IoT-Core is what made a payload bug look
// like a locked device.
describe("writeTransport", () => {
  it("uses IoT-Core for a remote-IO module", () => {
    expect(writeTransport({ kind: "remote_io", interface_role: "single" })).toBe("IoT-Core");
  });

  it("uses IoT-Core for a master reached on its IoT interface", () => {
    expect(writeTransport({ kind: "iolink_master", interface_role: "iot" })).toBe("IoT-Core");
  });

  it("uses IoT-Core for a single-interface master", () => {
    expect(writeTransport({ kind: "iolink_master", interface_role: "single" })).toBe("IoT-Core");
  });

  it("uses DCP for a master on its fieldbus interface", () => {
    expect(writeTransport({ kind: "iolink_master", interface_role: "fieldbus" })).toBe("DCP");
  });
});
