import { useState, useEffect } from "react";
import { MousePointerClick, Save, CircleCheck, Circle } from "lucide-react";

// Pure helper (unit-tested) — builds the /api/masters/{mac}/ports/{channel} body
// for a remote-IO digital-input channel.
export function buildChannelPayload({ name, invert, debounce, holdTime, holdLevel }) {
  return {
    name,
    settings: {
      invert: !!invert,
      debounce_ms: Number(debounce),
      hold_time_ms: Number(holdTime),
      hold_level: holdLevel,
    },
  };
}

export default function DiChannelPanel({ port, onSave }) {
  const [name, setName] = useState(port?.name || "");
  const [invert, setInvert] = useState(!!port?.invert);
  const [debounce, setDebounce] = useState(port?.debounce_ms ?? 0);
  const [holdTime, setHoldTime] = useState(port?.hold_time_ms ?? 0);
  const [holdLevel, setHoldLevel] = useState(port?.hold_level || "low");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setName(port?.name || "");
    setInvert(!!port?.invert);
    setDebounce(port?.debounce_ms ?? 0);
    setHoldTime(port?.hold_time_ms ?? 0);
    setHoldLevel(port?.hold_level || "low");
  }, [port]);

  if (!port) return (
    <div className="port-empty">
      <MousePointerClick size={30} aria-hidden="true" />
      <p>Sélectionnez un canal à gauche pour le configurer.</p>
    </div>
  );

  async function save() {
    setBusy(true);
    try {
      await onSave(port.port, buildChannelPayload({ name, invert, debounce, holdTime, holdLevel }));
    } finally {
      setBusy(false);
    }
  }

  const isHigh = port.value === "High";

  return (
    <div className="port-panel">
      <div className="port-panel-head">
        <div>
          <div className="port-title">Port {port.phys_port} · {port.pin}</div>
          <div className="port-device">Entrée numérique (canal {port.port})</div>
        </div>
        {isHigh
          ? <span className="badge badge-ok"><CircleCheck size={14} /> High</span>
          : <span className="badge badge-warn"><Circle size={14} /> Low</span>}
      </div>

      <span className="chip">état actuel : {port.value || "—"}</span>

      <label className="field">
        <span>Nom du canal</span>
        <input type="text" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="ex. Capteur de garde"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
      </label>

      <label className="field field-check">
        <input type="checkbox" checked={invert}
          onChange={(e) => setInvert(e.target.checked)} />
        <span>Inverser le signal</span>
      </label>

      <label className="field field-unit">
        <span>Anti-rebond (ms)</span>
        <input type="number" min={0} max={500} value={debounce}
          onChange={(e) => setDebounce(e.target.value)} />
      </label>

      <label className="field field-unit">
        <span>Maintien (ms)</span>
        <input type="number" min={0} max={60000} value={holdTime}
          onChange={(e) => setHoldTime(e.target.value)} />
      </label>

      <label className="field field-unit">
        <span>Niveau maintenu</span>
        <select value={holdLevel} onChange={(e) => setHoldLevel(e.target.value)}>
          <option value="low">low</option>
          <option value="high">high</option>
        </select>
      </label>

      <button className="btn-primary port-save" onClick={save} disabled={busy}>
        <Save size={16} /> {busy ? "Écriture…" : "Enregistrer"}
      </button>
    </div>
  );
}
