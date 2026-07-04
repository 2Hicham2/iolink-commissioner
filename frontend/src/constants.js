export const UNITS = ["°C", "°F", "bar", "kPa", "%", "mm", "A", "V", "rpm", "l/min", "count"];

export const MODES = ["IO-Link", "DI", "DO", "Disabled"];

export const SYSTEM_CONNECTORS = [
  { id: "XF1", kind: "net" },
  { id: "XF2", kind: "net" },
  { id: "PWR", kind: "pwr" },
  { id: "IoT", kind: "iot" },
];

export const LED = {
  ok: "#2E9E6B",
  warn: "#BA7517",
  empty: "#C9D2DC",
  net: "#2E9E6B",
  iot: "#22B8E6",
  pwr: "#FFFFFF",
};

export function systemLed(kind) {
  return kind === "net" ? LED.net : kind === "iot" ? LED.iot : LED.pwr;
}

export function portLed(p) {
  if (!p.connected_device) return LED.empty;
  return p.name_written ? LED.ok : LED.warn;
}

// Live LED for a remote-IO digital-input channel: lit when the input reads High.
export function channelLed(ch) {
  return ch.value === "High" ? LED.ok : LED.empty;
}
