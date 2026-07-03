import { describe, it, expect } from "vitest";
import { ipToInt, inSubnet, conflictIps, statusOf, isValidIp } from "./validation.js";

describe("validation", () => {
  it("parses valid ip and rejects bad", () => {
    expect(ipToInt("192.168.1.1")).toBeGreaterThan(0);
    expect(ipToInt("999.1.1.1")).toBeNull();
    expect(ipToInt("nope")).toBeNull();
  });
  it("checks subnet membership", () => {
    expect(inSubnet("192.168.1.20", "192.168.1.0/24")).toBe(true);
    expect(inSubnet("10.0.0.4", "192.168.1.0/24")).toBe(false);
  });
  it("finds duplicate ips", () => {
    const set = conflictIps([{ ip: "1.1.1.1" }, { ip: "1.1.1.1" }, { ip: "2.2.2.2" }]);
    expect(set.has("1.1.1.1")).toBe(true);
    expect(set.has("2.2.2.2")).toBe(false);
  });
  it("derives status", () => {
    const set = new Set(["1.1.1.1"]);
    expect(statusOf({ online: true, ip: "1.1.1.1" }, set)).toBe("danger");
    expect(statusOf({ online: true, ip: "2.2.2.2" }, set)).toBe("ok");
    expect(statusOf({ online: false, ip: "" }, set)).toBe("off");
  });
  it("validates ipv4 dotted-quad format", () => {
    expect(isValidIp("192.168.1.1")).toBe(true);
    expect(isValidIp("0.0.0.0")).toBe(true);
    expect(isValidIp("255.255.255.255")).toBe(true);
    expect(isValidIp("999.1.1.1")).toBe(false);
    expect(isValidIp("1.2.3")).toBe(false);
    expect(isValidIp("1.2.3.4.5")).toBe(false);
    expect(isValidIp("nope")).toBe(false);
    expect(isValidIp("")).toBe(false);
  });
});
