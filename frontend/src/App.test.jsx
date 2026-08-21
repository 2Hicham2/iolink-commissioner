import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi, beforeEach } from "vitest";
import App from "./App.jsx";
import { api } from "./api.js";

// The Setup screen must never be a hard gate: a status-check failure or a
// skip must both fall through to the normal app. Every api.* call App makes
// on mount is mocked with a benign, empty result.
vi.mock("./api.js", () => ({
  api: {
    setupStatus: vi.fn(),
    config: vi.fn(),
    masters: vi.fn(),
    refreshMasters: vi.fn(),
  },
}));

beforeEach(() => {
  vi.clearAllMocks();
  api.config.mockResolvedValue({ ok: true, body: { edge_subnet: "192.168.1.0/24" } });
  api.masters.mockResolvedValue({ ok: true, body: [] });
  api.refreshMasters.mockResolvedValue({ ok: true, body: [] });
});

it("fails open: a setup-status error still renders the normal app, not the Setup screen", async () => {
  api.setupStatus.mockResolvedValue({ ok: false, body: null });
  render(<App />);
  await waitFor(() => expect(api.setupStatus).toHaveBeenCalled());
  expect(screen.queryByRole("button", { name: /plus tard/i })).not.toBeInTheDocument();
  expect(await screen.findByText(/Appareils IO-Link/i)).toBeInTheDocument();
});

it("shows the Setup screen when the box reports it is not configured", async () => {
  api.setupStatus.mockResolvedValue({ ok: true, body: { configured: false } });
  render(<App />);
  expect(await screen.findByRole("button", { name: /plus tard/i })).toBeInTheDocument();
});

it("is never a hard gate: skipping dismisses the Setup screen and renders the app", async () => {
  api.setupStatus.mockResolvedValue({ ok: true, body: { configured: false } });
  render(<App />);
  const skip = await screen.findByRole("button", { name: /plus tard/i });
  await userEvent.click(skip);
  expect(screen.queryByRole("button", { name: /plus tard/i })).not.toBeInTheDocument();
  expect(await screen.findByText(/Appareils IO-Link/i)).toBeInTheDocument();
});
