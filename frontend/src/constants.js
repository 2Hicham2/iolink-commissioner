export const UNITS = ["°C", "°F", "bar", "kPa", "%", "mm", "A", "V", "rpm", "l/min", "count"];

// Pin 4 (C/Q) — the main signal of an M12 IO-Link port.
export const PIN4_MODES = [
  { value: "IO-Link", label: "IO-Link" },
  { value: "DI", label: "Entrée numérique (DI)" },
  { value: "DO-PNP", label: "Sortie PNP (DO)" },
  { value: "DO-NPN", label: "Sortie NPN (DO)" },
  { value: "Disabled", label: "Désactivé" },
];

// Pin 2 (I/Q) — the auxiliary line (locked while Pin 4 is in IO-Link mode).
export const PIN2_MODES = [
  { value: "DI", label: "Entrée numérique (DI)" },
  { value: "DO", label: "Sortie numérique (DO)" },
  { value: "Disabled", label: "Désactivé" },
];

export const PORT_COUNTS = [4, 6, 8, 12, 16];

export const LED = {
  ok: "#2E9E6B",     // vert : connecté et configuré
  warn: "#9AA3AE",   // gris : connecté, à configurer
  off: "#E0483F",    // rouge : déconnecté (aucun appareil)
  empty: "#C9D2DC",  // gris : canal DI au repos (état bas)
};

// IO-Link port status LED:
//  rouge = déconnecté, gris = connecté à configurer, vert = configuré
//  A port set to a digital mode (DI/DO) is a deliberate configuration for a
//  plain (non-IO-Link) sensor/actuator, so it counts as configured even with
//  no IO-Link device present.
export function portLed(p) {
  if (p.mode === "DI" || p.mode === "DO") return LED.ok;
  if (!p.connected_device) return LED.off;
  return p.name_written ? LED.ok : LED.warn;
}

// Live LED for a remote-IO digital-input channel: lit when the input reads High.
export function channelLed(ch) {
  return ch.value === "High" ? LED.ok : LED.empty;
}
