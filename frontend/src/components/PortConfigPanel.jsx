import { useState, useEffect } from "react";
import { CircleCheck, Circle, MousePointerClick, Save, RefreshCw, Radio as Broadcast, UploadCloud } from "lucide-react";
import { UNITS, PIN4_MODES, PIN2_MODES, SIGNAL_TYPES, DIGITAL_SIGNAL_TYPES, unitToType } from "../constants.js";
import { api } from "../api.js";
import SensorIdentity from "./SensorIdentity.jsx";
import IoddManager from "./IoddManager.jsx";
import ProcessDataStrip from "./ProcessDataStrip.jsx";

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

// A DO port monitors an actuator whose name is rarely meaningful, so its signal
// name defaults to the port designation (DO X03) — the user need only pick the
// machine. DI (a sensor) keeps an empty name so a real sensor label is entered.
function digitalName(mode, portNum) {
  return `${mode} X${String(portNum).padStart(2, "0")}`;
}
function initialName(port) {
  if (port?.name) return port.name;
  return initialCq(port) === "DO" ? digitalName("DO", port.port) : "";
}

export default function PortConfigPanel({ port, caps, mac, onSave }) {
  const [cq, setCq] = useState(initialCq(port));
  const [iq, setIq] = useState(initialIq(port));
  const [name, setName] = useState(initialName(port));
  // True while `name` holds an auto-generated DO default, so switching mode may
  // replace or drop it; a manual edit clears the flag and the name then stays.
  const [autoName, setAutoName] = useState(!port?.name && initialCq(port) === "DO");
  const [unit, setUnit] = useState(port?.unit || UNITS[0]);
  const [busy, setBusy] = useState(false);
  const [identityRow, setIdentityRow] = useState(null);
  const [identityBusy, setIdentityBusy] = useState(false);
  const [identityError, setIdentityError] = useState("");

  // Why the process-data strip could not decode, when it could not: the panel
  // turns that into the next step (upload an IODD, refresh the identity).
  const [pdStatus, setPdStatus] = useState("");
  // The unit the IODD says the sensor reads in, "" when there is no IODD.
  const [ioddUnit, setIoddUnit] = useState("");

  // The SIGMA signal for this port: a local draft until published, then locked.
  const [machines, setMachines] = useState([]);
  const [sigType, setSigType] = useState(SIGNAL_TYPES[0].value);
  // Optional unit for a Comptage signal (pcs, coups, cycles…); blank -> default.
  const [countUnit, setCountUnit] = useState("");
  const [iotNumber, setIotNumber] = useState("");
  const [machineId, setMachineId] = useState("");
  // What is typed in the searchable machine field; machineId is resolved from it.
  const [machineText, setMachineText] = useState("");
  const [machineOpen, setMachineOpen] = useState(false);   // the suggestion list
  const [signalId, setSignalId] = useState(null);
  const [sigBusy, setSigBusy] = useState(false);
  const [sigError, setSigError] = useState("");
  // A saved draft's type wins over the IODD-derived one, so a manual override
  // survives a reopen. Fresh ports (no draft) take the type from the IODD unit.
  const [draftLoaded, setDraftLoaded] = useState(false);

  useEffect(() => {
    const initCq = initialCq(port);
    setCq(initCq);
    setIq(initialIq(port));
    setName(initialName(port));
    setAutoName(!port?.name && initCq === "DO");
    setUnit(port?.unit || UNITS[0]);
    setIdentityError("");
    setIdentityRow(null);
    setPdStatus("");
    setIoddUnit("");
    const digital = initCq === "DI" || initCq === "DO";
    setSigType((digital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES)[0].value);
    setCountUnit("");
    setIotNumber("");
    setMachineId("");
    setMachineText("");
    setMachineOpen(false);
    setSignalId(null);
    setSigError("");
    setDraftLoaded(false);
  }, [port]);

  const isIoLink = cq === IOLINK;
  // A DI/DO port carries no IODD and no unit, but it still produces a value
  // (High/Low -> 1/0), so it can become a SIGMA signal just like an IO-Link one.
  const isDigital = cq === "DI" || cq === "DO";
  const showSignal = isIoLink || isDigital;
  // The unit a signal carries: the IODD/manual unit for IO-Link, none for a
  // digital on/off — never the stale °C default a digital port would otherwise show.
  // Which digital preset (if any) is selected — it carries the signal's default
  // unit and whether the user may override it (Comptage can).
  const digitalDef = isDigital ? DIGITAL_SIGNAL_TYPES.find((t) => t.value === sigType) : null;
  // A typed custom digital type has no preset; give it a "bool" default and let
  // the user edit it, so SIGMA's required unit is never empty for it either.
  const isCustomDigital = isDigital && sigType && !digitalDef;
  const digitalUnitDefault = digitalDef?.unit || "bool";
  const unitEditable = !!digitalDef?.editable || isCustomDigital;
  // The unit a signal carries: the IODD/manual unit for IO-Link; for a digital
  // signal, the preset's fixed default (TOR/État='bool', Comptage='count'), with
  // the user's optional entry taking over for the editable ones — so SIGMA's
  // required unit is never empty.
  const signalUnit = isIoLink
    ? (ioddUnit || unit)
    : unitEditable
      ? (countUnit.trim() || digitalUnitDefault)
      : digitalUnitDefault;

  // Cached identity is read on mount and whenever a different IO-Link port is
  // selected. Never on every render — that would defeat the whole point of a
  // cache and hammer the master for a value that only changes on refresh/confirm.
  useEffect(() => {
    let cancelled = false;
    if (!port || !isIoLink || !mac) return;
    (async () => {
      const r = await api.identity(mac);
      if (cancelled) return;
      if (r.ok) setIdentityRow(r.body.find((row) => row.port === port.port) || null);
    })();
    return () => { cancelled = true; };
  }, [mac, port?.port, isIoLink]);

  // The machine list (for the picker) and any stored signal for this port, on
  // the same trigger as the identity read: mount and each new signal-capable
  // (IO-Link or DI/DO) port.
  useEffect(() => {
    let cancelled = false;
    if (!port || !showSignal || !mac) return;
    const designation = `X${String(port.port).padStart(2, "0")}`;
    (async () => {
      const ms = await api.sigmaMachines();
      if (cancelled) return;
      const list = ms.ok && Array.isArray(ms.body) ? ms.body : [];
      setMachines(list);
      const sr = await api.getSignal(mac, port.port);
      if (cancelled) return;
      const sig = sr.ok ? sr.body : null;
      if (sig) {
        if (sig.type) { setSigType(sig.type); setDraftLoaded(true); }
        // Restore a Comptage draft's custom unit into its editable field; the
        // fixed bool of TOR/État has no field and must not populate it.
        const ddef = DIGITAL_SIGNAL_TYPES.find((t) => t.value === sig.type);
        if (ddef?.editable && sig.unit) setCountUnit(sig.unit);
        setIotNumber(sig.iotNumber || `IOT-${mac}-${designation}`);
        setMachineId(sig.machineId ?? "");
        const m = list.find((x) => x.id === sig.machineId);
        setMachineText(m ? m.label : "");
        setSignalId(sig.signalId ?? null);
      } else {
        setIotNumber(`IOT-${mac}-${designation}`);
      }
    })();
    return () => { cancelled = true; };
  }, [mac, port?.port, showSignal]);

  // The IODD's unit implies the physical quantity, so the type follows it —
  // bar -> Pression, °C -> Température. Only for a fresh port (no saved draft
  // type to respect), and never once published. Fires when the decoded unit
  // changes, so a later manual override in the dropdown is left untouched.
  useEffect(() => {
    if (draftLoaded || signalId != null) return;
    const t = unitToType(ioddUnit);
    if (t) setSigType(t);
  }, [ioddUnit]);

  if (!port) return (
    <div className="port-empty">
      <MousePointerClick size={30} aria-hidden="true" />
      <p>Sélectionnez un connecteur M12 à gauche pour configurer ses broches.</p>
    </div>
  );

  const locked = !caps.can_write_mode;
  const iqLocked = locked || isIoLink;

  async function save() {
    setBusy(true);
    try {
      // Store what the IODD says when it says anything, so the saved label can
      // never disagree with the value on screen.
      await onSave(port.port, { name, unit: ioddUnit || unit, mode: cq,
                                pin2: isIoLink ? IOLINK : iq });
    } finally {
      setBusy(false);
    }
  }

  const published = signalId != null;
  // The type is one of the presets, or a custom string the user typed. When it
  // is not a preset the dropdown shows "Type personnalisé…" and a text field.
  const CUSTOM_TYPE = "__custom__";
  // Analog physical types for IO-Link, digital state types for DI/DO.
  const typeOptions = isDigital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES;
  const isPresetType = typeOptions.some((t) => t.value === sigType);

  function onTypeChange(e) {
    const v = e.target.value;
    setSigType(v === CUSTOM_TYPE ? "" : v);   // "" -> the custom field opens
  }

  // Switching Pin 4 between an analog (IO-Link) and a digital (DI/DO) mode
  // swaps which type list applies, so reset the type to the new list's default
  // rather than leave a now-invalid one stranded in the custom field.
  function onCqChange(e) {
    const v = e.target.value;
    const nowDigital = v === "DI" || v === "DO";
    if (nowDigital !== isDigital && signalId == null) {
      setSigType((nowDigital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES)[0].value);
    }
    // A DO port defaults its signal name to the designation; leaving DO drops an
    // auto name so it never lingers on a DI/IO-Link port. A hand-typed name stays.
    if (signalId == null) {
      if (v === "DO" && (autoName || !name.trim())) {
        setName(digitalName("DO", port.port));
        setAutoName(true);
      } else if (v !== "DO" && autoName) {
        setName("");
        setAutoName(false);
      }
    }
    setCq(v);
  }

  // The machine field is searchable: the user types (or picks a suggestion) and
  // the numeric machineId is resolved from an exact code/label match, or cleared
  // when the text matches no machine, so publish stays gated on a real choice.
  function onMachineText(v) {
    setMachineText(v);
    const m = machines.find((x) => x.label === v || x.code === v);
    setMachineId(m ? m.id : "");
  }

  function selectMachine(m) {
    setMachineText(m.label);
    setMachineId(m.id);
    setMachineOpen(false);
  }

  // Suggestions: everything when the field is empty or already shows a chosen
  // machine (so re-focusing lets you switch), otherwise a substring match on
  // code + label.
  const _q = machineText.trim().toLowerCase();
  const _chosen = machines.find((m) => m.id === machineId);
  const machineMatches =
    (!_q || (_chosen && machineText === _chosen.label))
      ? machines
      : machines.filter((m) => `${m.code} ${m.label}`.toLowerCase().includes(_q));

  async function saveSignal() {
    setSigBusy(true); setSigError("");
    try {
      const body = { type: sigType, name, iotNumber,
                     machineId: Number(machineId), unit: signalUnit };
      const r = await api.saveSignalDraft(mac, port.port, body);
      if (!r.ok) setSigError(r.body?.detail || "erreur");
      return r.ok;
    } finally { setSigBusy(false); }
  }

  async function publishSignal() {
    if (!window.confirm(
      "Créer ce signal dans SIGMA ?\n\nCette action est définitive : " +
      "un signal SIGMA ne peut être ni renommé ni supprimé.")) return;
    setSigBusy(true); setSigError("");
    try {
      const body = { type: sigType, name, iotNumber,
                     machineId: Number(machineId), unit: signalUnit };
      const saved = await api.saveSignalDraft(mac, port.port, body);
      if (!saved.ok) { setSigError(saved.body?.detail || "erreur"); return; }
      const r = await api.publishSignal(mac, port.port);
      if (!r.ok) setSigError(r.body?.detail || "échec de publication");
      else setSignalId(r.body?.signalId ?? null);
    } finally { setSigBusy(false); }
  }

  async function refreshIdentity() {
    setIdentityBusy(true);
    setIdentityError("");
    try {
      const r = await api.refreshIdentity(mac);
      if (r.ok) setIdentityRow(r.body.find((row) => row.port === port.port) || null);
      else setIdentityError(r.body?.detail || "erreur");
    } finally {
      setIdentityBusy(false);
    }
  }

  async function confirmIdentity(portNum) {
    const r = await api.confirmIdentity(mac, portNum);
    if (r.ok) setIdentityRow(r.body);
    else setIdentityError(r.body?.detail || "erreur");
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
        <select value={cq} disabled={locked} onChange={onCqChange}>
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
        <input type="text" value={name}
          onChange={(e) => { setName(e.target.value); setAutoName(false); }}
          placeholder="ex. Température convoyeur"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
      </label>

      {isIoLink && (
        <>
          {/* When the IODD states the unit, that wins. A hand-picked label can
              contradict the reading shown right below it, and it goes stale the
              moment somebody switches the sensor from bar to psi — the device
              follows, a stored label does not. */}
          {ioddUnit ? (
            <div className="field field-unit">
              <span>Unité</span>
              <div className="unit-locked">
                <strong>{ioddUnit}</strong>
                <span className="field-note">d'après l'IODD du capteur</span>
              </div>
            </div>
          ) : (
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
        </>
      )}

      <div className="pin-power-note">Pin 1 (L+) et Pin 3 (L−) = alimentation, non configurables.</div>

      <button className="btn-primary port-save" onClick={save} disabled={busy}>
        <Save size={16} /> {busy ? "Écriture…" : "Enregistrer"}
      </button>

      {isIoLink && (
        <div className="field">
          <span>Capteur</span>
          <SensorIdentity row={identityRow} onConfirm={confirmIdentity} />
          {caps.can_read_isdu && (
            <button type="button" className="btn-ghost" onClick={refreshIdentity} disabled={identityBusy}>
              <RefreshCw size={14} /> {identityBusy ? "Lecture…" : "Rafraîchir l'identité"}
            </button>
          )}
          {identityBusy && (
            <div className="busy-hint">
              <span className="spinner" aria-hidden="true"></span>
              Lecture de l'identité du capteur…
            </div>
          )}
          {identityError && <p className="field-status danger">{identityError}</p>}
        </div>
      )}

      {/* The IODD exists here to give the sensor's READING a meaning. Editing
          the sensor's settings is the vendor's own tool's job, so the parameter
          form was removed; `git log` has it if that judgement changes. */}
      {isIoLink && (
        <div className="field">
          <span>Mesure</span>

          <ProcessDataStrip mac={mac} port={port.port} onStatus={setPdStatus}
            onUnit={setIoddUnit} />

          {pdStatus === "no_iodd" && (
            <p className="field-note">
              Aucun IODD pour ce capteur. Sans lui, ses valeurs ne peuvent pas
              être interprétées.
            </p>
          )}

          {/* Always reachable, not only when a port happens to be missing one:
              IODDs are a master-wide library, and hiding the upload behind an
              error meant they could never be added ahead of the sensor, nor
              replaced once installed. Open by default only when one is missing,
              since that is the moment it needs acting on. */}
          <details className="iodd-details" open={pdStatus === "no_iodd"}>
            <summary>Fichiers IODD</summary>
            <IoddManager onChanged={() => setPdStatus("")} />
          </details>

          {pdStatus === "no_identity" && (
            <p className="field-note">Identité du capteur inconnue. Rafraîchissez l'identité ci-dessus.</p>
          )}

          {pdStatus === "no_device" && (
            <p className="field-note">Aucun appareil connecté sur ce port.</p>
          )}

          {pdStatus === "pdin_unsupported" && (
            <p className="field-note">Ce maître ne fournit pas les données process.</p>
          )}
        </div>
      )}

      {/* The SIGMA signal this port becomes — for IO-Link and for DI/DO ports
          alike (a digital port publishes its High/Low as 1/0). A draft is edited
          freely here; publishing is irreversible, so a published port locks. */}
      {showSignal && (
        <div className="field signal-sigma">
          <span><Broadcast size={14} /> Signal SIGMA</span>

          {published ? (
            <p className="field-status ok">Signal #{signalId} publié — verrouillé.</p>
          ) : (
            <>
              <label className="field">
                <span>Type</span>
                <select value={isPresetType ? sigType : CUSTOM_TYPE} onChange={onTypeChange}>
                  {typeOptions.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                  <option value={CUSTOM_TYPE}>Type personnalisé…</option>
                </select>
                {!isPresetType && (
                  <input type="text" className="type-custom" value={sigType} autoFocus
                    placeholder="Saisir un type"
                    onChange={(e) => setSigType(e.target.value)} />
                )}
              </label>

              {unitEditable && (
                <label className="field">
                  <span>Unité (optionnel)</span>
                  <input type="text" value={countUnit} className="count-unit"
                    placeholder={`ex. pcs, coups, cycles — défaut : ${digitalUnitDefault}`}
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
                <span>Port <strong>{`X${String(port.port).padStart(2, "0")}`}</strong></span>
                <span>Unité <strong>{signalUnit || "—"}</strong></span>
              </div>

              <div className="signal-actions">
                <button type="button" className="btn-ghost" onClick={saveSignal} disabled={sigBusy}>
                  <Save size={14} /> Enregistrer le signal
                </button>
                <button type="button" className="btn-primary" onClick={publishSignal}
                  disabled={sigBusy || !machineId || !sigType || machines.length === 0}>
                  <UploadCloud size={14} /> Créer le signal SIGMA
                </button>
              </div>
              {machines.length === 0 && (
                <p className="field-note">SIGMA non connecté — brouillon enregistré localement.</p>
              )}
              {sigError && <p className="field-status danger">{sigError}</p>}
            </>
          )}
        </div>
      )}
    </div>
  );
}
