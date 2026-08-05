import { describe, it, expect } from "vitest";
import { unitToType } from "./constants.js";

describe("unitToType — deriving a SIGMA type from the IODD unit", () => {
  it("maps pressure units to Pression", () => {
    for (const u of ["bar", "mbar", "MPa", "kPa", "Pa", "psi", "hPa"])
      expect(unitToType(u)).toBe("Pression");
  });

  it("maps temperature units to Temperature", () => {
    for (const u of ["°C", "°F", "C", "degC", "K"])
      expect(unitToType(u)).toBe("Temperature");
  });

  it("maps speed/frequency units to Vitesse", () => {
    for (const u of ["rpm", "m/s", "Hz", "1/min"])
      expect(unitToType(u)).toBe("Vitesse");
  });

  it("maps current units to Courant", () => {
    for (const u of ["A", "mA"])
      expect(unitToType(u)).toBe("Courant");
  });

  it("maps flow units to Débit", () => {
    for (const u of ["l/min", "l/h", "m³/h", "m3/h", "l/s"])
      expect(unitToType(u)).toBe("Débit");
  });

  it("returns '' for an unmapped or empty unit, so the manual choice stands", () => {
    for (const u of ["", "%", "mm", "count", null, undefined])
      expect(unitToType(u)).toBe("");
  });
});
