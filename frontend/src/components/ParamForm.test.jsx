import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import ParamForm, { coerce } from "./ParamForm";

describe("coerce", () => {
  // DOM inputs hand back strings; the backend validates against the IODD's own
  // types. Sending "1" where an integer enum key is expected fails validation,
  // and sending "30" where a numeric minimum is compared raises on the server.
  it("turns a numeric enum choice into a number", () => {
    expect(coerce({ kind: "UIntegerT", values: { 0: "NPN", 1: "PNP" } }, "1")).toBe(1);
  });

  it("leaves a non-numeric enum key alone", () => {
    expect(coerce({ kind: "StringT", values: { a: "A", b: "B" } }, "b")).toBe("b");
  });

  it("turns a ranged input into a number", () => {
    expect(coerce({ kind: "UIntegerT", values: {} }, "30")).toBe(30);
    expect(coerce({ kind: "UIntegerT", values: {} }, "30.5")).toBe(30.5);
  });

  it("keeps strings as strings", () => {
    expect(coerce({ kind: "StringT", values: {} }, "Cuve 3")).toBe("Cuve 3");
  });

  it("makes booleans real booleans", () => {
    expect(coerce({ kind: "BooleanT", values: {} }, true)).toBe(true);
    expect(coerce({ kind: "BooleanT", values: {} }, "")).toBe(false);
  });

  it("passes an empty field through untouched", () => {
    expect(coerce({ kind: "UIntegerT", values: {} }, "")).toBe("");
  });
});

const menu = (params) => [{ name: "Paramètres", params, submenus: [] }];

describe("ParamForm", () => {
  it("renders an enum as a dropdown", () => {
    render(<ParamForm menus={menu([{ key: "61:0", name: "Logique", access: "rw",
      value: 1, values: { 0: "NPN", 1: "PNP" } }])} />);
    expect(screen.getByRole("combobox")).toBeInTheDocument();
  });

  it("renders a range as a bounded number input", () => {
    render(<ParamForm menus={menu([{ key: "61:1", name: "SP1", access: "rw",
      value: 30, unit: "bar", minimum: 0, maximum: 100 }])} />);
    const input = screen.getByRole("spinbutton");
    expect(input).toHaveAttribute("min", "0");
    expect(input).toHaveAttribute("max", "100");
  });

  it("does not allow editing a read-only parameter", () => {
    render(<ParamForm menus={menu([{ key: "62:0", name: "Serial",
      access: "ro", value: "ABC" }])} />);
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("disables save until something changes", () => {
    render(<ParamForm menus={menu([{ key: "61:1", name: "SP1", access: "rw",
      value: 30, minimum: 0, maximum: 100 }])} />);
    expect(screen.getByRole("button", { name: /enregistrer/i })).toBeDisabled();
  });
});
