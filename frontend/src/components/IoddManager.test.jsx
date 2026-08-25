import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import IoddManager from "./IoddManager.jsx";
import { api } from "../api.js";

vi.mock("../api.js", () => ({
  api: { ioddList: vi.fn(), ioddUpload: vi.fn(), ioddDelete: vi.fn() },
}));

const entry = (over = {}) => ({
  vendor_id: 310, device_id: 399, product_name: "PN7070",
  iodd_version: "V1.04", used_by_ports: 3, used_by_masters: 2, ...over,
});

function mount(over) {
  api.ioddList.mockResolvedValue({ ok: true, body: [entry(over)] });
  render(<IoddManager />);
  return screen.findByLabelText("Supprimer");
}

beforeEach(() => {
  vi.clearAllMocks();
  api.ioddDelete.mockResolvedValue({ ok: true, body: { ok: true } });
});

// One IODD serves every sensor of a model, so a delete is never local to one
// port. The confirmation has to say how far it reaches.
describe("IoddManager delete confirmation", () => {
  it("says how many ports and masters lose their reading", async () => {
    fireEvent.click(await mount());
    expect(screen.getByText(/3 ports sur 2 maîtres/)).toBeTruthy();
  });

  it("agrees in the singular", async () => {
    fireEvent.click(await mount({ used_by_ports: 1, used_by_masters: 1 }));
    expect(screen.getByText(
      /Utilisé par 1 port\. Sa valeur ne sera plus interprétée\./)).toBeTruthy();
  });

  it("says plainly when nothing would be affected", async () => {
    fireEvent.click(await mount({ used_by_ports: 0, used_by_masters: 0 }));
    expect(screen.getByText(/aucun port/)).toBeTruthy();
  });

  it("still requires the confirm click", async () => {
    fireEvent.click(await mount());
    expect(api.ioddDelete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Confirmer"));
    await waitFor(() => expect(api.ioddDelete).toHaveBeenCalledWith(310, 399));
  });

  it("cancelling deletes nothing", async () => {
    fireEvent.click(await mount());
    fireEvent.click(screen.getByText("Annuler"));
    expect(api.ioddDelete).not.toHaveBeenCalled();
  });
});
