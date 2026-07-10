import { useState, useEffect } from "react";
import { CircleCheck, Circle, MousePointerClick, Save } from "lucide-react";
import { UNITS, PIN4_MODES, PIN2_MODES } from "../constants.js";

const IOLINK = "IO-Link";
const CQ_VALUES = PIN4_MODES.map((m) => m.value);
const IQ_VALUES = PIN2_MODES.map((m) => m.value);

function initialCq(port) {
  if (CQ_VALUES.includes(port?.mode)) return port.mode;
  return port?.connected_device ? IOLINK : "Disabled";
}
function initialIq(port) {
  return IQ_VALUES.includes(port?.pin2) ? port.pin2 : "DI";
}

export default function PortConfigPanel({ port, caps, onSave }) {
  const [cq, setCq] = useState(initialCq(port));
  const [iq, setIq] = useState(initialIq(port));
  const [name, setName] = useState(port?.name || "");
  const [unit, setUnit] = useState(port?.unit || UNITS[0]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setCq(initialCq(port));
    setIq(initialIq(port));
    setName(port?.name || "");
    setUnit(port?.unit || UNITS[0]);
  }, [port]);

  if (!port) return (
    <div className="port-empty">
      <MousePointerClick size={30} aria-hidden="true" />
      <p>Sélectionnez un connecteur M12 à gauche pour configurer ses broches.</p>
    </div>
  );

  const isIoLink = cq === IOLINK;
  const locked = !caps.can_write_mode;
  const iqLocked = locked || isIoLink;

  async function save() {
    setBusy(true);
    try {
      await onSave(port.port, { name, unit, mode: cq, pin2: isIoLink ? IOLINK : iq });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="port-panel">
      <div className="port-panel-head">
        <div>
          <div className="port-title">Port {port.port}</div>
          <div className="port-device">{port.connected_device || "Aucun appareil détecté"}</div>
        </div>
        {port.name_written
          ? <span className="badge badge-ok"><CircleCheck size={14} /> écrit</span>
          : <span className="badge badge-warn"><Circle size={14} /> non enregistré</span>}
      </div>

      <div className="field field-pin">
        <div className="pin-row">
          <span className="pin-num">4</span>
          <span className="pin-label">Pin 4 — C/Q<span className="pin-sub">signal principal</span></span>
        </div>
        <select value={cq} disabled={locked} onChange={(e) => setCq(e.target.value)}>
          {PIN4_MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
      </div>

      <div className="field field-pin">
        <div className="pin-row">
          <span className="pin-num">2</span>
          <span className="pin-label">Pin 2 — I/Q<span className="pin-sub">auxiliaire</span></span>
        </div>
        <select value={isIoLink ? "" : iq} disabled={iqLocked} onChange={(e) => setIq(e.target.value)}>
          {isIoLink
            ? <option value="">Géré par l'IO-Link</option>
            : PIN2_MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
      </div>
      {isIoLink && !locked && (
        <p className="field-note">En mode IO-Link, la broche 2 (I/Q) est gérée par le protocole selon la classe du port.</p>
      )}
      {locked && (
        <p className="field-note">Le mode n'est pas modifiable sur l'appareil pour cette marque.</p>
      )}

      <label className="field">
        <span>Nom du port</span>
        <input type="text" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="ex. Température convoyeur"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
      </label>

      {isIoLink && (
        <>
          <label className="field field-unit">
            <span>Unité</span>
            <select value={unit} onChange={(e) => setUnit(e.target.value)}>
              {UNITS.map((u) => <option key={u}>{u}</option>)}
            </select>
          </label>
          {!caps.can_write_unit && (
            <p className="field-note">L'unité est stockée comme étiquette (non écrite sur l'appareil pour cette marque).</p>
          )}
        </>
      )}

      <div className="pin-power-note">Pin 1 (L+) et Pin 3 (L−) = alimentation, non configurables.</div>

      <button className="btn-primary port-save" onClick={save} disabled={busy}>
        <Save size={16} /> {busy ? "Écriture…" : "Enregistrer"}
      </button>
    </div>
  );
}
