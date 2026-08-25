import { useState, useEffect, useRef } from "react";
import { isValidIp } from "../lib/validation.js";
import Modal from "./Modal.jsx";

export default function AddByIpModal({ open, onClose, onSubmit }) {
  const [ip, setIp] = useState("");
  const [busy, setBusy] = useState(false);

  const ipRef = useRef(null);
  useEffect(() => { if (open) ipRef.current?.focus(); }, [open]);
  useEffect(() => { if (open) { setIp(""); setBusy(false); } }, [open]);

  if (!open) return null;

  const valid = isValidIp(ip);
  const statusText = ip === "" ? "" : valid ? "✓ format valide" : "✕ format invalide";
  const statusCls = valid ? "ok" : "danger";

  async function submit() {
    if (!valid) return;
    setBusy(true);
    try {
      await onSubmit(ip);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Ajouter par adresse IP"
           subtitle="Pour les appareils non détectés par la découverte DCP" onClose={onClose}>
      <label>Adresse IP
        <input type="text" ref={ipRef} value={ip} onChange={(e) => setIp(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") submit(); }} />
        {statusText && <span className={"field-status " + statusCls}>{statusText}</span>}</label>
      <div className="modal-foot"><button onClick={onClose}>Annuler</button>
        <button className="btn-primary" onClick={submit} disabled={!valid || busy}>
          {busy ? "Ajout…" : "Ajouter"}</button></div>
    </Modal>
  );
}
