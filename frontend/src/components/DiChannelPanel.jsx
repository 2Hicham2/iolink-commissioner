import { useState, useEffect } from "react";
import { MousePointerClick, Save, CircleCheck, Circle,
         Radio as Broadcast, UploadCloud } from "lucide-react";
import { DIGITAL_SIGNAL_TYPES } from "../constants.js";
import { api } from "../api.js";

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

const CUSTOM_TYPE = "__custom__";

export default function DiChannelPanel({ port, mac, onSave }) {
  const [name, setName] = useState(port?.name || "");
  const [invert, setInvert] = useState(!!port?.invert);
  const [debounce, setDebounce] = useState(port?.debounce_ms ?? 0);
  const [holdTime, setHoldTime] = useState(port?.hold_time_ms ?? 0);
  const [holdLevel, setHoldLevel] = useState(port?.hold_level || "low");
  const [busy, setBusy] = useState(false);

  // A channel becomes a SIGMA signal exactly like a master DI port: a digital
  // type (Comptage) + a machine + an optional unit. Its High/Low is sent as 1/0.
  const [machines, setMachines] = useState([]);
  const [sigType, setSigType] = useState(DIGITAL_SIGNAL_TYPES[0].value);
  const [countUnit, setCountUnit] = useState("");
  const [iotNumber, setIotNumber] = useState("");
  const [machineId, setMachineId] = useState("");
  const [machineText, setMachineText] = useState("");
  const [machineOpen, setMachineOpen] = useState(false);
  const [signalId, setSignalId] = useState(null);
  const [sigError, setSigError] = useState("");
  // Pieces per pulse for a Comptage signal (e.g. a rotatif that fires once per
  // box of 16). Kept as text so the input can be cleared while typing.
  const [multiplier, setMultiplier] = useState("1");

  const designation = port ? `CH${String(port.port).padStart(2, "0")}` : "";

  useEffect(() => {
    setName(port?.name || "");
    setInvert(!!port?.invert);
    setDebounce(port?.debounce_ms ?? 0);
    setHoldTime(port?.hold_time_ms ?? 0);
    setHoldLevel(port?.hold_level || "low");
    setSigType(DIGITAL_SIGNAL_TYPES[0].value);
    setCountUnit(""); setMachineId(""); setMachineText(""); setMachineOpen(false);
    setSignalId(null); setSigError(""); setMultiplier("1");
    setIotNumber(mac && port ? `IOT-${mac}-${designation}` : "");
  }, [port]);

  // Machine list + any stored signal for this channel, on each new channel.
  useEffect(() => {
    let cancelled = false;
    if (!port || !mac) return;
    (async () => {
      const ms = await api.sigmaMachines();
      if (cancelled) return;
      const list = ms.ok && Array.isArray(ms.body) ? ms.body : [];
      setMachines(list);
      const sr = await api.getSignal(mac, port.port);
      if (cancelled) return;
      const sig = sr.ok ? sr.body : null;
      if (sig) {
        if (sig.type) setSigType(sig.type);
        const ddef = DIGITAL_SIGNAL_TYPES.find((t) => t.value === sig.type);
        if (ddef?.editable && sig.unit) setCountUnit(sig.unit);
        setIotNumber(sig.iotNumber || `IOT-${mac}-${designation}`);
        setMachineId(sig.machineId ?? "");
        const m = list.find((x) => x.id === sig.machineId);
        setMachineText(m ? m.label : "");
        setSignalId(sig.signalId ?? null);
        if (sig.multiplier != null) setMultiplier(String(sig.multiplier));
      }
    })();
    return () => { cancelled = true; };
  }, [mac, port?.port]);

  if (!port) return (
    <div className="port-empty">
      <MousePointerClick size={30} aria-hidden="true" />
      <p>Sélectionnez un canal à gauche pour le configurer.</p>
    </div>
  );

  const isHigh = port.value === "High";
  const digitalDef = DIGITAL_SIGNAL_TYPES.find((t) => t.value === sigType);
  const isCustom = sigType && !digitalDef;
  const unitDefault = digitalDef?.unit || "bool";
  const unitEditable = !!digitalDef?.editable || isCustom;
  const signalUnit = unitEditable ? (countUnit.trim() || unitDefault) : unitDefault;
  const published = signalId != null;
  const isPresetType = DIGITAL_SIGNAL_TYPES.some((t) => t.value === sigType);
  // Multiplier only means something for a counter (pieces per pulse).
  const isCount = sigType === "Comptage";
  const multNum = Number(multiplier) > 0 ? Number(multiplier) : 1;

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

  const channelBody = () =>
    buildChannelPayload({ name, invert, debounce, holdTime, holdLevel });

  // Persist the SIGMA signal draft for this channel. A physical-only save (no
  // machine chosen) is fine — it just skips the signal.
  async function persistSignalDraft() {
    if (!mac || !machineId) return true;
    const r = await api.saveSignalDraft(mac, port.port, {
      type: sigType, name, iotNumber, machineId: Number(machineId),
      unit: signalUnit, multiplier: isCount ? multNum : 1 });
    if (!r.ok) { setSigError(r.body?.detail || "erreur"); return false; }
    return true;
  }

  // A published Comptage signal can have its pieces-per-pulse retuned live —
  // the factor scales the emitted value, not the immutable SIGMA signal.
  async function applyMultiplier() {
    setBusy(true); setSigError("");
    try {
      const r = await api.setMultiplier(mac, port.port, multNum);
      if (!r.ok) setSigError(r.body?.detail || "erreur");
    } finally { setBusy(false); }
  }

  // ONE save: the channel's device settings AND its SIGMA signal draft.
  async function saveAll() {
    setBusy(true); setSigError("");
    try {
      await onSave(port.port, channelBody());
      await persistSignalDraft();
    } finally { setBusy(false); }
  }

  async function publish() {
    if (!window.confirm(
      "Créer ce signal dans SIGMA ?\n\nCette action est définitive : " +
      "un signal SIGMA ne peut être ni renommé ni supprimé.")) return;
    setBusy(true); setSigError("");
    try {
      await onSave(port.port, channelBody());
      if (!(await persistSignalDraft())) return;
      const r = await api.publishSignal(mac, port.port);
      if (!r.ok) setSigError(r.body?.detail || "échec de publication");
      else setSignalId(r.body?.signalId ?? null);
    } finally { setBusy(false); }
  }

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
          onKeyDown={(e) => { if (e.key === "Enter") saveAll(); }} />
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

      {/* Send this channel to SIGMA — same block as a master DI port, keyed as
          CHxx. Its High/Low becomes a 1/0 telemetry value on the machine. */}
      <div className="field signal-sigma">
        <span><Broadcast size={14} /> Signal SIGMA</span>
        {published ? (
          <>
            <p className="field-status ok">Signal #{signalId} publié — verrouillé.</p>
            {/* A published signal is immutable, but the user still needs to SEE
                what this channel is bound to. */}
            <div className="signal-readonly">
              <span>Machine <strong>{machineText || `#${machineId}`}</strong></span>
              <span>Type <strong>{sigType || "—"}</strong></span>
            </div>
            <div className="signal-readonly">
              <span>Canal <strong>{designation}</strong></span>
              <span>Unité <strong>{signalUnit || "—"}</strong></span>
            </div>
            <div className="signal-readonly">
              <span>id IoT <strong>{iotNumber}</strong></span>
            </div>
            {isCount && (
              <label className="field">
                <span>Pièces par impulsion (×)</span>
                <div className="machine-combo">
                  <input type="number" min={1} step={1} value={multiplier}
                    className="count-mult"
                    onChange={(e) => setMultiplier(e.target.value)} />
                  <button type="button" className="btn-ghost" onClick={applyMultiplier}
                    disabled={busy}>Appliquer</button>
                </div>
                <span className="field-note">1 impulsion = {multNum} pièce(s).
                  Ajustable sans republier.</span>
              </label>
            )}
          </>
        ) : (
          <>
            <label className="field">
              <span>Type</span>
              <select value={isPresetType ? sigType : CUSTOM_TYPE}
                onChange={(e) => setSigType(e.target.value === CUSTOM_TYPE ? "" : e.target.value)}>
                {DIGITAL_SIGNAL_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                <option value={CUSTOM_TYPE}>Type personnalisé…</option>
              </select>
              {!isPresetType && (
                <input type="text" className="type-custom" value={sigType} autoFocus
                  placeholder="Saisir un type" onChange={(e) => setSigType(e.target.value)} />
              )}
            </label>

            {unitEditable && (
              <label className="field">
                <span>Unité (optionnel)</span>
                <input type="text" value={countUnit} className="count-unit"
                  placeholder={`ex. pcs, coups, cycles — défaut : ${unitDefault}`}
                  onChange={(e) => setCountUnit(e.target.value)} />
              </label>
            )}

            <label className="field">
              <span>id IoT</span>
              <input type="text" value={iotNumber}
                onChange={(e) => setIotNumber(e.target.value)} />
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

            <div className="signal-readonly">
              <span>Canal <strong>{designation}</strong></span>
              <span>Unité <strong>{signalUnit || "—"}</strong></span>
            </div>

            {isCount && (
              <label className="field">
                <span>Pièces par impulsion (×)</span>
                <input type="number" min={1} step={1} value={multiplier}
                  className="count-mult"
                  onChange={(e) => setMultiplier(e.target.value)} />
                <span className="field-note">1 impulsion = {multNum} pièce(s).
                  Ex. un rotatif qui pulse une fois par carton de 16.</span>
              </label>
            )}

            {machines.length === 0 && (
              <p className="field-note">SIGMA non connecté — brouillon enregistré localement.</p>
            )}
            {sigError && <p className="field-status danger">{sigError}</p>}
          </>
        )}
      </div>

      <div className="port-actions">
        <button className="btn-primary port-save" onClick={saveAll} disabled={busy}>
          <Save size={16} /> {busy ? "Enregistrement…" : "Enregistrer"}
        </button>
        {!published && (
          <button type="button" className="btn-ghost" onClick={publish}
            disabled={busy || !machineId || !sigType || machines.length === 0}>
            <UploadCloud size={16} /> Créer le signal SIGMA
          </button>
        )}
      </div>
    </div>
  );
}
