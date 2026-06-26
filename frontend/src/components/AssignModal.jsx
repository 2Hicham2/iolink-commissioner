import { useState } from "react";

export default function AssignModal({ master, locations, onClose, onSave }) {
  const [line, setLine] = useState(master.line || "");
  const [machine, setMachine] = useState(master.machine || "");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await onSave({ line: line.trim(), machine: machine.trim() });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-overlay" onClick={(e) => e.target.classList.contains("modal-overlay") && onClose()}>
      <div className="modal"><div className="modal-accent"></div><div className="modal-body">
        <div className="modal-head"><h3>Assigner à une ligne / machine</h3>
          <button className="btn-ghost" onClick={onClose}>✕</button></div>
        <div className="muted mono" style={{ fontSize: 12, margin: "4px 0 14px" }}>
          {master.name || master.mac} · {master.mac}</div>
        <datalist id="dl-lines">
          {(locations.lines || []).map((l) => <option key={l} value={l} />)}
        </datalist>
        <datalist id="dl-machines">
          {(locations.machines || []).map((m) => <option key={m} value={m} />)}
        </datalist>
        <label>Ligne
          <input type="text" list="dl-lines" value={line}
            onChange={(e) => setLine(e.target.value)} placeholder="ex. LIG-01" /></label>
        <label>Machine
          <input type="text" list="dl-machines" value={machine}
            onChange={(e) => setMachine(e.target.value)} placeholder="ex. M40" /></label>
        <div className="note">Laisser la ligne vide place le maître sous « Sans ligne ».</div>
        <div className="modal-foot"><button onClick={onClose}>Annuler</button>
          <button className="btn-primary" onClick={save} disabled={busy}>
            {busy ? "Enregistrement…" : "Enregistrer"}</button></div>
      </div></div>
    </div>
  );
}
