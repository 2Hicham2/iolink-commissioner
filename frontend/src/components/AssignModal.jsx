import { useState, useEffect, useRef } from "react";
import Modal from "./Modal.jsx";

export default function AssignModal({ master, locations, onClose, onSave }) {
  const [line, setLine] = useState(master.line || "");
  const [busy, setBusy] = useState(false);

  const lineRef = useRef(null);
  useEffect(() => { lineRef.current?.focus(); }, []);

  async function save() {
    setBusy(true);
    try {
      await onSave({ line: line.trim() });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Assigner à une ligne"
           subtitle={`${master.name || master.mac} · ${master.mac}`} onClose={onClose}>
      <datalist id="dl-lines">
        {(locations.lines || []).map((l) => <option key={l} value={l} />)}
      </datalist>
      <label>Ligne
        <input type="text" ref={lineRef} list="dl-lines" value={line}
          onChange={(e) => setLine(e.target.value)} placeholder="ex. LIG-01"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }} /></label>
      <div className="note">Laisser la ligne vide place le maître sous « Sans ligne ».</div>
      <div className="modal-foot"><button onClick={onClose}>Annuler</button>
        <button className="btn-primary" onClick={save} disabled={busy}>
          {busy ? "Enregistrement…" : "Enregistrer"}</button></div>
    </Modal>
  );
}
