import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi, beforeEach } from "vitest";
import SetupPage from "./SetupPage.jsx";
import { api } from "../api.js";

vi.mock("../api.js", () => ({
  api: { setupPair: vi.fn(), setupManual: vi.fn() },
}));

beforeEach(() => vi.clearAllMocks());

const status = { configured: true, baseUrl: "https://s.example",
                 site: "Usine A", username: "edge-1" };

it("pairs with the code and the server address", async () => {
  api.setupPair.mockResolvedValue({ ok: true, body: status });
  const onDone = vi.fn();
  render(<SetupPage onDone={onDone} onSkip={() => {}} />);
  await userEvent.type(screen.getByLabelText(/adresse/i), "https://s.example");
  await userEvent.type(screen.getByLabelText(/code/i), "K7M2-9QXP");
  await userEvent.click(screen.getByRole("button", { name: /connecter/i }));
  await waitFor(() => expect(api.setupPair).toHaveBeenCalledWith({
    baseUrl: "https://s.example", code: "K7M2-9QXP", agentName: "" }));
  expect(onDone).toHaveBeenCalled();
});

it("explains an expired code in plain French", async () => {
  api.setupPair.mockResolvedValue({ ok: false, body: { detail: "code_expired" } });
  render(<SetupPage onDone={() => {}} onSkip={() => {}} />);
  await userEvent.type(screen.getByLabelText(/adresse/i), "https://s.example");
  await userEvent.type(screen.getByLabelText(/code/i), "OLD");
  await userEvent.click(screen.getByRole("button", { name: /connecter/i }));
  expect(await screen.findByText(/expiré/i)).toBeInTheDocument();
});

it("says pairing is unavailable when SIGMA has no pair endpoint yet", async () => {
  api.setupPair.mockResolvedValue({ ok: false,
                                    body: { detail: "pairing_unsupported" } });
  render(<SetupPage onDone={() => {}} onSkip={() => {}} />);
  await userEvent.type(screen.getByLabelText(/adresse/i), "https://s.example");
  await userEvent.type(screen.getByLabelText(/code/i), "K7M2-9QXP");
  await userEvent.click(screen.getByRole("button", { name: /connecter/i }));
  expect(await screen.findByText(/pas encore disponible/i)).toBeInTheDocument();
});

it("submits manual credentials in manual mode", async () => {
  api.setupManual.mockResolvedValue({ ok: true, body: status });
  const onDone = vi.fn();
  render(<SetupPage onDone={onDone} onSkip={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: /saisir/i }));
  await userEvent.type(screen.getByLabelText(/adresse/i), "https://s.example");
  await userEvent.type(screen.getByLabelText(/utilisateur/i), "edge-1");
  await userEvent.type(screen.getByLabelText(/mot de passe/i), "hunter2");
  await userEvent.click(screen.getByRole("button", { name: /connecter/i }));
  await waitFor(() => expect(api.setupManual).toHaveBeenCalledWith({
    baseUrl: "https://s.example", username: "edge-1", password: "hunter2",
    site: "" }));
  expect(onDone).toHaveBeenCalled();
});

it("lets the user skip, because commissioning works without SIGMA", async () => {
  const onSkip = vi.fn();
  render(<SetupPage onDone={() => {}} onSkip={onSkip} />);
  await userEvent.click(screen.getByRole("button", { name: /plus tard/i }));
  expect(onSkip).toHaveBeenCalled();
});
