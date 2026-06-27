import { useState, useEffect } from "react";
import { CircleCheck, Circle, PlugZap, MousePointerClick, Save } from "lucide-react";

const UNITS = ["°C", "°F", "bar", "kPa", "%", "mm", "A", "V", "rpm", "l/min", "count"];
const MODES = ["IO-Link", "DI", "DO", "Disabled"];

function initialMode(port) {
  return MODES.includes(port?.mode) ? port.mode : MODES[0];
}

export default function PortConfigPanel({ port, caps, onSave }) {
  const [name, setName] = useState(port?.name || "");
  const [unit, setUnit] = useState(port?.unit || UNITS[0]);
  const [mode, setMode] = useState(initialMode(port));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setName(port?.name || "");
    setUnit(port?.unit || UNITS[0]);
    setMode(initialMode(port));
  }, [port]);

  if (!port) return (
    <div className="port-empty">
      <MousePointerClick size={30} aria-hidden="true" />
      <p>Sélectionnez un connecteur M12 à gauche pour le configurer.</p>
    </div>
  );
  if (!port.connected_device) return (
    <div className="port-empty">
      <PlugZap size={30} aria-hidden="true" />
      <p>Port {port.port} — aucun appareil connecté.</p>
    </div>
  );

  async function save() {
    setBusy(true);
    try {
      await onSave(port.port, { name, unit, mode });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="port-panel">
      <div className="port-panel-head">
        <div>
          <div className="port-title">Port {port.port}</div>
          <div className="port-device">{port.connected_device}</div>
        </div>
        {port.name_written
          ? <span className="badge badge-ok"><CircleCheck size={14} /> écrit</span>
          : <span className="badge badge-warn"><Circle size={14} /> non enregistré</span>}
      </div>

      <span className="chip">mode actuel : {port.mode || "IO-Link"}</span>

      <label className="field field-unit">
        <span>Mode du port</span>
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          {MODES.map((m) => <option key={m}>{m}</option>)}
        </select>
      </label>
      {!caps.can_write_mode && (
        <p className="field-note">
          Le mode n'est pas modifiable sur l'appareil pour cette marque.
        </p>
      )}

      <label className="field">
        <span>Nom du port</span>
        <input type="text" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="ex. Température convoyeur"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
      </label>

      <label className="field field-unit">
        <span>Unité</span>
        <select value={unit} onChange={(e) => setUnit(e.target.value)}>
          {UNITS.map((u) => <option key={u}>{u}</option>)}
        </select>
      </label>

      {!caps.can_write_unit && (
        <p className="field-note">
          L'unité est stockée comme étiquette (non écrite sur l'appareil pour cette marque).
        </p>
      )}

      <button className="btn-primary port-save" onClick={save} disabled={busy}>
        <Save size={16} /> {busy ? "Écriture…" : "Enregistrer"}
      </button>
    </div>
  );
}
