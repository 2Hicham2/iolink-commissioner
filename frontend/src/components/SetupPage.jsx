import { useState } from "react";
import { Link2, KeyRound, UploadCloud } from "lucide-react";
import { api } from "../api.js";

// Machine-readable reasons from the backend -> what the operator should read.
// Anything unmapped falls through to a generic message rather than a raw code.
const MESSAGES = {
  code_invalid: "Code de jumelage invalide. Vérifiez la saisie.",
  code_expired: "Ce code a expiré. Générez-en un nouveau dans SIGMA.",
  code_already_used:
    "Ce code a déjà été utilisé. Générez-en un nouveau dans SIGMA.",
  pairing_unsupported:
    "Le jumelage par code n'est pas encore disponible sur ce serveur SIGMA. " +
    "Utilisez la saisie manuelle.",
  unreachable: "Serveur SIGMA injoignable. Vérifiez l'adresse et le réseau.",
  auth_failed: "Identifiants refusés par SIGMA.",
};

const explain = (detail) =>
  MESSAGES[detail] || "La connexion à SIGMA a échoué. Réessayez.";

export default function SetupPage({ onDone, onSkip }) {
  const [mode, setMode] = useState("pair");     // "pair" | "manual"
  const [baseUrl, setBaseUrl] = useState("");
  const [code, setCode] = useState("");
  const [agentName, setAgentName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [site, setSite] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const canSubmit = mode === "pair"
    ? baseUrl.trim() && code.trim()
    : baseUrl.trim() && username.trim() && password;

  async function submit() {
    setBusy(true); setError("");
    try {
      const r = mode === "pair"
        ? await api.setupPair({ baseUrl: baseUrl.trim(), code: code.trim(),
                                agentName: agentName.trim() })
        : await api.setupManual({ baseUrl: baseUrl.trim(),
                                  username: username.trim(),
                                  password, site: site.trim() });
      if (r.ok) onDone(r.body);
      else setError(explain(r.body?.detail));
    } finally { setBusy(false); }
  }

  return (
    <div className="setup-page">
      <div className="setup-card">
        <h1><Link2 size={20} aria-hidden="true" /> Connexion à SIGMA</h1>
        <p className="setup-intro">
          Connectez cet équipement à votre compte SIGMA. La configuration des
          équipements IO-Link fonctionne aussi sans SIGMA.
        </p>

        <label className="field">
          <span>Adresse du serveur SIGMA</span>
          <input type="text" value={baseUrl} placeholder="https://sigma.exemple.com"
            onChange={(e) => setBaseUrl(e.target.value)} />
        </label>

        {mode === "pair" ? (
          <>
            <label className="field">
              <span>Code de jumelage</span>
              <input type="text" value={code} placeholder="ex. K7M2-9QXP"
                onChange={(e) => setCode(e.target.value)} />
            </label>
            <label className="field">
              <span>Nom de cet équipement (optionnel)</span>
              <input type="text" value={agentName} placeholder="ex. Edge-Usine-1"
                onChange={(e) => setAgentName(e.target.value)} />
            </label>
            <p className="field-note">
              Le code se trouve dans SIGMA, sur la page de téléchargement.
            </p>
          </>
        ) : (
          <>
            <label className="field">
              <span>Nom d'utilisateur</span>
              <input type="text" value={username}
                onChange={(e) => setUsername(e.target.value)} />
            </label>
            <label className="field">
              <span>Mot de passe</span>
              <input type="password" value={password}
                onChange={(e) => setPassword(e.target.value)} />
            </label>
            <label className="field">
              <span>Site (optionnel)</span>
              <input type="text" value={site}
                onChange={(e) => setSite(e.target.value)} />
            </label>
          </>
        )}

        {error && <p className="field-status danger">{error}</p>}

        <div className="port-actions">
          <button className="btn-primary" onClick={submit}
            disabled={busy || !canSubmit}>
            <UploadCloud size={16} /> {busy ? "Connexion…" : "Connecter"}
          </button>
          <button type="button" className="btn-ghost"
            onClick={() => { setMode(mode === "pair" ? "manual" : "pair");
                             setError(""); }}>
            <KeyRound size={16} />
            {mode === "pair" ? "Saisir les identifiants" : "Utiliser un code"}
          </button>
          <button type="button" className="btn-ghost" onClick={onSkip}>
            Configurer plus tard
          </button>
        </div>
      </div>
    </div>
  );
}
