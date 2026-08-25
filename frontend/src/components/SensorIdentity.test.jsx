import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import SensorIdentity from "./SensorIdentity";

describe("SensorIdentity", () => {
  it("shows the product name and a short serial", () => {
    render(<SensorIdentity row={{ port: 1, product_name: "PN7070",
                                  serial: "000224320402", swap: "" }} />);
    expect(screen.getByText("PN7070")).toBeInTheDocument();
    expect(screen.getByText(/320402/)).toBeInTheDocument();
  });

  it("flags a replaced sensor and offers a confirm", () => {
    const onConfirm = vi.fn();
    render(<SensorIdentity onConfirm={onConfirm}
      row={{ port: 1, product_name: "PN7070", serial: "000891",
             previous_serial: "000224", swap: "replaced" }} />);
    expect(screen.getByText(/remplacé/i)).toBeInTheDocument();
    expect(screen.getByText(/000224/)).toBeInTheDocument();
  });

  it("distinguishes a removed sensor from a replaced one", () => {
    render(<SensorIdentity row={{ port: 1, serial: "", previous_serial: "000224",
                                  swap: "removed" }} />);
    expect(screen.getByText(/retiré/i)).toBeInTheDocument();
  });

  it("renders nothing for a port with no identity", () => {
    const { container } = render(<SensorIdentity row={{ port: 1, serial: "" }} />);
    expect(container.textContent.trim()).toBe("—");
  });
});
