import { useState } from "react";
import { api } from "../api.js";

// Expert-mode acyclic parameter access. Every guard that matters (index 2
// refused, hex validated, confirm must match) is enforced server-side too —
// this UI only mirrors those rules so a mistake is caught before the request.
export default function IsduPanel({ mac, port, caps }) {
  const [index, setIndex] = useState("");
  const [subindex, setSubindex] = useState("0");
  const [readBusy, setReadBusy] = useState(false);
  const [readResult, setReadResult] = useState(null);
  const [readError, setReadError] = useState("");

  const [value, setValue] = useState("");
  const [confirm, setConfirm] = useState("");
  const [writeBusy, setWriteBusy] = useState(false);
  const [writeResult, setWriteResult] = useState(null);
  const [writeError, setWriteError] = useState("");

  if (!caps?.can_read_isdu) return null;

  const canWrite = !!caps.can_write_isdu;
  const writeDisabled = !value.trim() || !confirm.trim()
    || value.trim().toUpperCase() !== confirm.trim().toUpperCase();

  async function read() {
    setReadBusy(true);
    setReadError("");
    setReadResult(null);
    try {
      const r = await api.readIsdu(mac, port, {
        index: Number(index), subindex: Number(subindex) || 0 });
      if (r.ok) setReadResult(r.body);
      else setReadError(r.body?.detail || "erreur");
    } finally {
      setReadBusy(false);
    }
  }

  async function write() {
    if (writeDisabled) return;
    setWriteBusy(true);
    setWriteError("");
    setWriteResult(null);
    try {
      const r = await api.writeIsdu(mac, port, {
        index: Number(index), subindex: Number(subindex) || 0, value, confirm });
      if (r.ok) setWriteResult(r.body);
      else setWriteError(r.body?.detail || "erreur");
    } finally {
      setWriteBusy(false);
    }
  }

  return (
    // Collapsed by default: this writes to live equipment, so it should be
    // something you open deliberately, not something that is simply there.
    <details className="isdu-panel">
      <summary>Accès expert (ISDU)</summary>
      <p className="isdu-warning">
        Écriture directe sur un appareil en service. Vérifiez l'index.
      </p>

      <div className="row2">
        <label>Index
          <input type="number" value={index} onChange={(e) => setIndex(e.target.value)} />
        </label>
        <label>Subindex
          <input type="number" value={subindex} onChange={(e) => setSubindex(e.target.value)} />
        </label>
      </div>
      <button type="button" onClick={read} disabled={readBusy || index === ""}>
        {readBusy ? "Lecture…" : "Lire"}
      </button>
      {readError && <p className="field-status danger">{readError}</p>}
      {readResult && (
        <div className="isdu-result mono">
          <div>Hex : {readResult.value}</div>
          <div>Texte : {readResult.text || "—"}</div>
          <div>Entier : {readResult.uint ?? "—"}</div>
        </div>
      )}

      {canWrite && (
        <>
          <label>Valeur (hex)
            <input type="text" value={value} onChange={(e) => setValue(e.target.value)} />
          </label>
          <label>Confirmer (hex)
            <input type="text" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </label>
          <button type="button" onClick={write} disabled={writeDisabled || writeBusy}>
            {writeBusy ? "Écriture…" : "Écrire"}
          </button>
          {writeError && <p className="field-status danger">{writeError}</p>}
          {writeResult && (
            <div className="isdu-result mono">
              <div>Écrit : {writeResult.written}</div>
              <div>Relecture : {writeResult.readback ?? "—"} ({writeResult.readback_status})</div>
            </div>
          )}
        </>
      )}
    </details>
  );
}
