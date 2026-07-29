import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import IsduPanel from "./IsduPanel";

describe("IsduPanel", () => {
  it("is hidden when the driver cannot do ISDU", () => {
    const { container } = render(
      <IsduPanel mac="aa" port={1} caps={{ can_read_isdu: false }} />);
    expect(container.textContent.trim()).toBe("");
  });

  it("disables write until the confirm field matches", () => {
    render(<IsduPanel mac="aa" port={1}
                      caps={{ can_read_isdu: true, can_write_isdu: true }} />);
    expect(screen.getByRole("button", { name: /écrire/i })).toBeDisabled();
  });

  it("does not offer write when the driver is read-only", () => {
    render(<IsduPanel mac="aa" port={1}
                      caps={{ can_read_isdu: true, can_write_isdu: false }} />);
    expect(screen.queryByRole("button", { name: /écrire/i })).toBeNull();
  });
});
