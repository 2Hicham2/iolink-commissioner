import { useState, useEffect } from "react";

const UNITS = ["°C", "°F", "bar", "kPa", "%", "mm", "A", "V", "rpm", "l/min", "count"];

export default function PortConfigPanel({ port, caps, onSave }) {
  const [name, setName] = useState(port?.name || "");
  const [unit, setUnit] = useState(port?.unit || UNITS[0]);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setName(port?.name || ""); setUnit(port?.unit || UNITS[0]); }, [port]);

  if (!port) return <div className="muted" style={{ padding: 24, textAlign: "center" }}>
    Sélectionnez un connecteur M12 à gauche pour le configurer.</div>;
  if (!port.connected_device) return <div className="muted" style={{ padding: 24, textAlign: "center" }}>
    Port {port.port} — aucun appareil connecté.</div>;

  async function save() {
    setBusy(true);
    try {
      await onSave(port.port, { name, unit });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div style={{ fontWeight: 500, marginBottom: 4 }}>
        Port {port.port} · {port.connected_device}</div>
      <div style={{ fontSize: 11, marginBottom: 14 }}>
        <span style={{ background: "#E7E9FE", color: "#3743F6", borderRadius: 6, padding: "1px 7px" }}>
          {port.mode || "IO-Link"}</span>
        {port.name_written ? <span style={{ color: "#2E9E6B", marginLeft: 8 }}>✓ écrit</span>
          : <span style={{ color: "#BA7517", marginLeft: 8 }}>○ non enregistré</span>}
      </div>
      <label style={{ fontSize: 12, color: "#6B7689" }}>Nom du port
        <input type="text" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="ex. Température convoyeur" /></label>
      <div className="row2" style={{ alignItems: "flex-end", marginTop: 10 }}>
        <label style={{ fontSize: 12, color: "#6B7689" }}>Unité
          <select value={unit} onChange={(e) => setUnit(e.target.value)}>
            {UNITS.map((u) => <option key={u}>{u}</option>)}</select></label>
        <button className="btn-primary" onClick={save} disabled={busy}>
          {busy ? "Écriture…" : "Enregistrer"}</button>
      </div>
      {!caps.can_write_unit && <div style={{ fontSize: 11, color: "#6B7689", marginTop: 10 }}>
        L'unité est stockée comme étiquette (non écrite sur l'appareil pour cette marque).</div>}
    </div>
  );
}
