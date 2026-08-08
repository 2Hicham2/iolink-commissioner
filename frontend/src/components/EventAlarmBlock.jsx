import { useState, useEffect } from "react";
import { Bell, Save } from "lucide-react";
import { ALARM_TYPES } from "../constants.js";
import { api } from "../api.js";

// The IO-Link event alarm block, shown on an IO-Link port. A sensor's events are
// self-describing (code + qualifier), so the message and severity come from the
// event + IODD automatically — the only choice is the machine (and the alert
// type). The catalogue below shows which events this sensor can raise.
export default function EventAlarmBlock({ mac, port, machines }) {
  const [enabled, setEnabled] = useState(false);
  const [machineId, setMachineId] = useState("");
  const [machineText, setMachineText] = useState("");
  const [machineOpen, setMachineOpen] = useState(false);
  const [type, setType] = useState(ALARM_TYPES[0].value);
  const [catalogue, setCatalogue] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setEnabled(false); setMachineId(""); setMachineText(""); setMachineOpen(false);
    setType(ALARM_TYPES[0].value); setCatalogue([]); setError(""); setSaved(false);
    if (!mac || port == null) return;
    (async () => {
      const cr = await api.eventCatalogue(mac, port);
      if (cancelled) return;
      setCatalogue(cr.ok && Array.isArray(cr.body) ? cr.body : []);
      const gr = await api.getEventAlarm(mac, port);
      if (cancelled) return;
      const cfg = gr.ok ? gr.body : null;
      if (cfg) {
        setEnabled(!!cfg.enabled);
        setType(cfg.type || ALARM_TYPES[0].value);
        setMachineId(cfg.machineId ?? "");
        const m = machines.find((x) => x.id === cfg.machineId);
        if (m) setMachineText(m.label);
      }
    })();
    return () => { cancelled = true; };
  }, [mac, port]);

  function onMachineText(v) {
    setMachineText(v);
    const m = machines.find((x) => x.label === v || x.code === v);
    setMachineId(m ? m.id : "");
  }
  function selectMachine(m) {
    setMachineText(m.label); setMachineId(m.id); setMachineOpen(false);
  }
  const _q = machineText.trim().toLowerCase();
  const _chosen = machines.find((m) => m.id === machineId);
  const machineMatches = (!_q || (_chosen && machineText === _chosen.label))
    ? machines
    : machines.filter((m) => `${m.code} ${m.label}`.toLowerCase().includes(_q));

  async function save() {
    setBusy(true); setError(""); setSaved(false);
    try {
      const r = await api.saveEventAlarm(mac, port,
        { machineId: Number(machineId), type, enabled: true });
      if (!r.ok) { setError(r.body?.detail || "erreur"); return; }
      setSaved(true);
    } finally { setBusy(false); }
  }

  return (
    <div className="field signal-sigma">
      <span><Bell size={14} /> Alarmes événements IO-Link</span>

      <label className="event-toggle">
        <input type="checkbox" checked={enabled}
          onChange={(e) => { setEnabled(e.target.checked); setSaved(false); }} />
        <span>Transférer les événements IO-Link vers SIGMA</span>
      </label>

      {enabled && (
        <>
          <label className="field">
            <span>Type</span>
            <select value={type} onChange={(e) => setType(e.target.value)}>
              {ALARM_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
          </label>

          <div className="field">
            <span>Machine</span>
            <div className="machine-combo">
              <input type="text" value={machineText} className="signal-machine"
                placeholder="Rechercher une machine…"
                onChange={(e) => { onMachineText(e.target.value); setMachineOpen(true); }}
                onFocus={() => setMachineOpen(true)}
                onBlur={() => setTimeout(() => setMachineOpen(false), 120)} />
              {machineOpen && machineMatches.length > 0 && (
                <ul className="machine-list">
                  {machineMatches.map((m) => (
                    <li key={m.id} className={m.id === machineId ? "active" : ""}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => selectMachine(m)}>{m.label}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="signal-actions">
            <button type="button" className="btn-primary" onClick={save}
              disabled={busy || !machineId || machines.length === 0}>
              <Save size={14} /> Enregistrer les alarmes événements
            </button>
          </div>
          {machines.length === 0 && (
            <p className="field-note">SIGMA non connecté — définition enregistrée localement.</p>
          )}
          {saved && (
            <p className="field-status ok">Alarmes activées — un événement du capteur lèvera une alerte SIGMA.</p>
          )}
          {error && <p className="field-status danger">{error}</p>}
        </>
      )}

      {catalogue.length > 0 && (
        <div className="event-catalogue">
          <p className="field-note">Événements que ce capteur peut lever :</p>
          <ul>
            {catalogue.map((e) => (
              <li key={e.code}>
                <strong>{e.name || e.hex}</strong>{" "}
                <span className="event-hex">{e.hex}</span>
                {e.type && (
                  <span className={`event-type event-${e.type.toLowerCase()}`}>{e.type}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
