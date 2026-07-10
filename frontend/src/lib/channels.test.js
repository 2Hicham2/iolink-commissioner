import { describe, it, expect } from "vitest";
import { groupChannels } from "./channels.js";

const ch = (port, phys, pin, value = "Low") =>
  ({ port, phys_port: phys, pin, value });

describe("groupChannels", () => {
  it("groups 16 channels into 8 sockets with pin4/pin2", () => {
    const ports = [];
    for (let i = 1; i <= 16; i++)
      ports.push(ch(i, Math.ceil(i / 2), i % 2 === 1 ? "pin4" : "pin2"));
    const sockets = groupChannels(ports);
    expect(sockets).toHaveLength(8);
    expect(sockets[0].phys).toBe(1);
    expect(sockets[0].pin4.port).toBe(1);
    expect(sockets[0].pin2.port).toBe(2);
    expect(sockets[7].pin4.port).toBe(15);
    expect(sockets[7].pin2.port).toBe(16);
  });

  it("sorts sockets by physical port even if channels arrive shuffled", () => {
    const sockets = groupChannels([ch(3, 2, "pin4"), ch(1, 1, "pin4"), ch(2, 1, "pin2")]);
    expect(sockets.map((s) => s.phys)).toEqual([1, 2]);
  });

  it("leaves a pin null when its channel is absent", () => {
    const sockets = groupChannels([ch(1, 1, "pin4")]);
    expect(sockets[0].pin4.port).toBe(1);
    expect(sockets[0].pin2).toBeNull();
  });

  it("falls back to pairing by channel number without phys_port/pin", () => {
    const sockets = groupChannels([
      { port: 1, phys_port: null, pin: "" },
      { port: 2, phys_port: null, pin: "" },
      { port: 3, phys_port: null, pin: "" },
    ]);
    expect(sockets).toHaveLength(2);
    expect(sockets[0].pin4.port).toBe(1);
    expect(sockets[0].pin2.port).toBe(2);
    expect(sockets[1].pin4.port).toBe(3);
  });
});
