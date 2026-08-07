export const UNITS = ["°C", "°F", "bar", "kPa", "%", "mm", "A", "V", "rpm", "l/min", "count"];

// SIGMA signal categories. `value` is the string sent to SIGMA (the dashboard
// shows it verbatim when it recognises it); `label` is the French display.
// The confirmed-recognised set — refine once SIGMA's canonical list is known.
export const SIGNAL_TYPES = [
  { value: "Temperature", label: "Température" },
  { value: "Pression", label: "Pression" },
  { value: "Vitesse", label: "Vitesse" },
  { value: "Courant", label: "Courant" },
  { value: "Débit", label: "Débit" },
];

// A DI port is on/off, so its signal is a digital state — the analog types
// above do not apply. This is offered instead on a digital (DI) port.
// Digital (DI) signal type. It carries the unit sent to SIGMA, whose `unit`
// field is required — so it is never empty. Comptage is a count whose unit the
// user may override (pcs, coups…); it defaults to "count".
export const DIGITAL_SIGNAL_TYPES = [
  { value: "Comptage", label: "Comptage", unit: "count", editable: true },
];

// A DI marked as an ALARM raises a SIGMA alert (not a telemetry value) when it
// goes High. These feed the alert API's `severity` and `type` — the exact enums
// SIGMA accepts (from /api/admin/settings/reference-options, confirmed live).
export const ALARM_SEVERITIES = [
  { value: "critical", label: "Critique" },
  { value: "warning", label: "Avertissement" },
  { value: "info", label: "Information" },
];
export const ALARM_TYPES = [
  { value: "maintenance", label: "Maintenance" },
  { value: "quality", label: "Qualité" },
  { value: "process", label: "Process" },
  { value: "safety", label: "Sécurité" },
];
// The severity a new alarm defaults to (a valid enum value).
export const ALARM_SEVERITY_DEFAULT = "warning";

// The IODD unit implies the physical quantity, so the signal type can follow it
// (bar -> Pression, °C -> Température). Returns a SIGNAL_TYPES value, or "" when
// the unit maps to no known category so the manual choice stands.
const _UNIT_TYPE = {
  pression: ["bar", "mbar", "mpa", "kpa", "pa", "hpa", "psi"],
  temperature: ["c", "f", "k", "degc", "degf"],
  vitesse: ["rpm", "m/s", "hz", "1/min", "min-1", "tr/min"],
  courant: ["a", "ma", "ua"],
  debit: ["l/min", "l/h", "l/s", "m³/h", "m3/h", "m³/s", "m3/s", "gpm"],
};
const _TYPE_VALUE = { pression: "Pression", temperature: "Temperature",
                      vitesse: "Vitesse", courant: "Courant", debit: "Débit" };

export function unitToType(unit) {
  const u = (unit || "").toLowerCase().replace(/°/g, "").trim();
  if (!u) return "";
  for (const [key, units] of Object.entries(_UNIT_TYPE))
    if (units.includes(u)) return _TYPE_VALUE[key];
  return "";
}

// Pin 4 (C/Q) — the main signal of an M12 IO-Link port.
export const PIN4_MODES = [
  { value: "IO-Link", label: "IO-Link" },
  { value: "DI", label: "Entrée numérique (DI)" },
  { value: "Disabled", label: "Désactivé" },
];

// Pin 2 (I/Q) — the auxiliary line (locked while Pin 4 is in IO-Link mode).
export const PIN2_MODES = [
  { value: "DI", label: "Entrée numérique (DI)" },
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
//  A port set to a digital input (DI) shows its LIVE pin state instead:
//  vert = High, gris clair = Low (like a remote-IO channel).
export function portLed(p) {
  if (p.mode === "DI")
    return p.value === "High" ? LED.ok : LED.empty;
  if (!p.connected_device) return LED.off;
  return p.name_written ? LED.ok : LED.warn;
}

// Sub-label under a digital port: its live value ("High"/"Low"), or null
// for IO-Link/Disabled ports (they keep the plain label).
export function portSub(p) {
  if (p.mode !== "DI") return null;
  return p.value === "High" ? "High" : "Low";
}

// Live LED for a remote-IO digital-input channel: lit when the input reads High.
export function channelLed(ch) {
  return ch.value === "High" ? LED.ok : LED.empty;
}
