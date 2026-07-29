import { useState, useEffect, useRef } from "react";
import { Upload, Trash2 } from "lucide-react";
import { api } from "../api.js";

// Lists stored IODDs and lets an engineer add/remove them. Deliberately kept
// separate from the port panel — uploading an IODD is a rare, master-wide action,
// not something tied to a single port's edit flow.
export default function IoddManager({ onChanged }) {
  const [iodds, setIodds] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(null);
  const fileRef = useRef(null);

  async function load() {
    const r = await api.ioddList();
    if (r.ok) setIodds(r.body);
  }

  useEffect(() => { load(); }, []);

  async function upload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const r = await api.ioddUpload(file);
      if (r.ok) {
        await load();
        if (onChanged) onChanged();
      } else {
        setError(r.body?.detail || "erreur");
      }
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function del(vendorId, deviceId) {
    const r = await api.ioddDelete(vendorId, deviceId);
    if (r.ok) {
      await load();
      if (onChanged) onChanged();
    } else {
      setError(r.body?.detail || "erreur");
    }
    setConfirmDelete(null);
  }

  return (
    <div className="iodd-manager">
      <div className="iodd-manager-head">
        <span>IODD installés</span>
        <label className="btn-ghost iodd-upload">
          <Upload size={14} /> {busy ? "Envoi…" : "Ajouter un IODD"}
          <input ref={fileRef} type="file" accept=".zip" onChange={upload}
            disabled={busy} hidden />
        </label>
      </div>
      {error && <p className="field-status danger">{error}</p>}
      {iodds.length === 0
        ? <p className="field-note">Aucun IODD installé.</p>
        : (
          <ul className="iodd-list">
            {iodds.map((d) => (
              <li key={`${d.vendor_id}-${d.device_id}`} className="iodd-row">
                <div>
                  <div className="iodd-name">{d.product_name || "—"}</div>
                  <div className="iodd-meta mono">
                    vendor {d.vendor_id} / device {d.device_id} · {d.iodd_version}
                  </div>
                </div>
                {confirmDelete === `${d.vendor_id}-${d.device_id}` ? (
                  <span className="row2">
                    <button type="button" className="btn-ghost"
                      onClick={() => del(d.vendor_id, d.device_id)}>Confirmer</button>
                    <button type="button" className="btn-ghost"
                      onClick={() => setConfirmDelete(null)}>Annuler</button>
                  </span>
                ) : (
                  <button type="button" className="btn-ghost"
                    onClick={() => setConfirmDelete(`${d.vendor_id}-${d.device_id}`)}
                    aria-label="Supprimer" title="Supprimer">
                    <Trash2 size={14} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
    </div>
  );
}
