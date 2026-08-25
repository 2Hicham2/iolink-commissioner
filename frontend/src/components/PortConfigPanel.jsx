import { useState, useEffect } from "react";
import { CircleCheck, Circle, MousePointerClick, Save, RefreshCw, Radio as Broadcast, UploadCloud, Bell } from "lucide-react";
import { UNITS, PIN4_MODES, PIN2_MODES, SIGNAL_TYPES, DIGITAL_SIGNAL_TYPES, ALARM_SEVERITIES, ALARM_TYPES, ALARM_SEVERITY_DEFAULT, unitToType } from "../constants.js";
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

export default function PortConfigPanel({ port, caps, mac, onSave }) {
  const [cq, setCq] = useState(initialCq(port));
  const [iq, setIq] = useState(initialIq(port));
  const [name, setName] = useState(port?.name || "");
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

  // A DI port is either a telemetry signal or an ALARM (its High raises a SIGMA
  // alert). The machine picker (machineId/machineText) is shared by both modes.
  const [diMode, setDiMode] = useState("signal");           // "signal" | "alarm"
  const [alarmMessage, setAlarmMessage] = useState("");
  const [alarmSeverity, setAlarmSeverity] = useState(ALARM_SEVERITY_DEFAULT);
  const [alarmType, setAlarmType] = useState(ALARM_TYPES[0].value);
  const [alarmOpenId, setAlarmOpenId] = useState(null);     // the live alert id, if any
  const [alarmBusy, setAlarmBusy] = useState(false);
  const [alarmError, setAlarmError] = useState("");
  const [alarmSaved, setAlarmSaved] = useState(false);

  // IO-Link event forwarding. A port is one measuring point on one machine, so
  // events reuse the signal's machine (no second picker) and are saved together
  // with the signal (no separate button).
  const [evtEnabled, setEvtEnabled] = useState(false);
  const [evtType, setEvtType] = useState(ALARM_TYPES[0].value);
  const [evtCatalogue, setEvtCatalogue] = useState([]);
  const [evtSaved, setEvtSaved] = useState(false);
  const [evtError, setEvtError] = useState("");

  useEffect(() => {
    const initCq = initialCq(port);
    setCq(initCq);
    setIq(initialIq(port));
    setName(port?.name || "");
    setUnit(port?.unit || UNITS[0]);
    setIdentityError("");
    setIdentityRow(null);
    setPdStatus("");
    setIoddUnit("");
    const digital = initCq === "DI";
    setSigType((digital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES)[0].value);
    setCountUnit("");
    setIotNumber("");
    setMachineId("");
    setMachineText("");
    setMachineOpen(false);
    setSignalId(null);
    setSigError("");
    setDraftLoaded(false);
    setDiMode("signal");
    setAlarmMessage("");
    setAlarmSeverity(ALARM_SEVERITY_DEFAULT);
    setAlarmType(ALARM_TYPES[0].value);
    setAlarmOpenId(null);
    setAlarmError("");
    setAlarmSaved(false);
    setEvtEnabled(false);
    setEvtType(ALARM_TYPES[0].value);
    setEvtCatalogue([]);
    setEvtSaved(false);
    setEvtError("");
  }, [port]);

  const isIoLink = cq === IOLINK;
  // A DI port carries no IODD and no unit, but it still produces a value
  // (High/Low -> 1/0), so it can become a SIGMA signal just like an IO-Link one.
  const isDigital = cq === "DI";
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
  // signal, the preset's default (Comptage='count'), with the user's optional
  // entry taking over when editable — so SIGMA's required unit is never empty.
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
  // (IO-Link or DI) port.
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
        // Restore a Comptage draft's custom unit into its editable field.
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
      // A DI port may instead be an alarm; if one is stored, open in that mode.
      if (isDigital) {
        const ar = await api.getAlarm(mac, port.port);
        if (cancelled) return;
        const al = ar.ok ? ar.body : null;
        if (al) {
          setDiMode("alarm");
          setAlarmMessage(al.message || "");
          if (al.severity) setAlarmSeverity(al.severity);
          if (al.type) setAlarmType(al.type);
          setAlarmOpenId(al.openAlertId ?? null);
          setMachineId(al.machineId ?? "");
          const m = list.find((x) => x.id === al.machineId);
          if (m) setMachineText(m.label);
        }
      }
      // An IO-Link port also carries event forwarding, which shares this port's
      // machine — load the decoded catalogue and any stored config.
      if (initialCq(port) === IOLINK) {
        const cr = await api.eventCatalogue(mac, port.port);
        if (cancelled) return;
        setEvtCatalogue(cr.ok && Array.isArray(cr.body) ? cr.body : []);
        const er = await api.getEventAlarm(mac, port.port);
        if (cancelled) return;
        const ecfg = er.ok ? er.body : null;
        if (ecfg) {
          setEvtEnabled(!!ecfg.enabled);
          setEvtType(ecfg.type || ALARM_TYPES[0].value);
          // Adopt the event alarm's machine only if the signal draft didn't
          // already set one — the two must resolve to the same machine.
          if (!sig && ecfg.machineId != null) {
            setMachineId(ecfg.machineId);
            const m = list.find((x) => x.id === ecfg.machineId);
            if (m) setMachineText(m.label);
          }
        }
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

  // Write the physical port config to the master (pin modes, name, unit label).
  // Store what the IODD says when it says anything, so the saved label can never
  // disagree with the value on screen.
  async function writeDevice() {
    await onSave(port.port, { name, unit: ioddUnit || unit, mode: cq,
                              pin2: isIoLink ? IOLINK : iq });
  }

  // ONE save for the whole port: the device config AND its SIGMA config
  // (signal + event alarms, or a DI alarm). Publishing a signal stays a separate,
  // deliberate button because it is irreversible. A device-write failure does not
  // abort the SIGMA save — the two are independent and each reports its own error.
  async function saveAll() {
    setBusy(true);
    setSigError(""); setEvtError(""); setAlarmError("");
    try {
      try { await writeDevice(); } catch { /* device error surfaces via onSave */ }
      if (showSignal && !published) {
        if (isDigital && diMode === "alarm") await saveAlarm();
        else await saveSignal();          // signal draft + event alarms
      } else if (isIoLink && published) {
        await persistEventAlarm();         // signal locked; events can still change
      }
    } finally {
      setBusy(false);
    }
  }

  const published = signalId != null;
  // The type is one of the presets, or a custom string the user typed. When it
  // is not a preset the dropdown shows "Type personnalisé…" and a text field.
  const CUSTOM_TYPE = "__custom__";
  // Analog physical types for IO-Link, digital state types for DI.
  const typeOptions = isDigital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES;
  const isPresetType = typeOptions.some((t) => t.value === sigType);

  function onTypeChange(e) {
    const v = e.target.value;
    setSigType(v === CUSTOM_TYPE ? "" : v);   // "" -> the custom field opens
  }

  // Switching Pin 4 between an analog (IO-Link) and a digital (DI) mode
  // swaps which type list applies, so reset the type to the new list's default
  // rather than leave a now-invalid one stranded in the custom field.
  function onCqChange(e) {
    const v = e.target.value;
    const nowDigital = v === "DI";
    if (nowDigital !== isDigital && signalId == null) {
      setSigType((nowDigital ? DIGITAL_SIGNAL_TYPES : SIGNAL_TYPES)[0].value);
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

  // Save (or clear) this port's IO-Link event forwarding. It shares the signal's
  // machine, so it is persisted alongside the signal rather than on its own.
  // Returns false (with an error shown) when forwarding is on but no machine is
  // chosen, so a save that silently drops the alarm can't happen.
  async function persistEventAlarm() {
    if (!isIoLink) return true;
    setEvtError("");
    if (evtEnabled) {
      if (!machineId) { setEvtError("Choisir une machine pour les alarmes."); return false; }
      const r = await api.saveEventAlarm(mac, port.port,
        { machineId: Number(machineId), type: evtType, enabled: true });
      if (!r.ok) { setEvtError(r.body?.detail || "erreur"); return false; }
    } else {
      await api.deleteEventAlarm(mac, port.port);
    }
    setEvtSaved(true);
    return true;
  }

  async function saveSignal() {
    setSigBusy(true); setSigError(""); setEvtSaved(false);
    try {
      const body = { type: sigType, name, iotNumber,
                     machineId: Number(machineId), unit: signalUnit };
      const r = await api.saveSignalDraft(mac, port.port, body);
      if (!r.ok) { setSigError(r.body?.detail || "erreur"); return false; }
      return await persistEventAlarm();
    } finally { setSigBusy(false); }
  }

  async function publishSignal() {
    if (!window.confirm(
      "Créer ce signal dans SIGMA ?\n\nCette action est définitive : " +
      "un signal SIGMA ne peut être ni renommé ni supprimé.")) return;
    setSigBusy(true); setSigError(""); setEvtSaved(false);
    try {
      // Publishing commits the whole port, so write the device first too.
      try { await writeDevice(); } catch { /* device error surfaces via onSave */ }
      const body = { type: sigType, name, iotNumber,
                     machineId: Number(machineId), unit: signalUnit };
      const saved = await api.saveSignalDraft(mac, port.port, body);
      if (!saved.ok) { setSigError(saved.body?.detail || "erreur"); return; }
      const r = await api.publishSignal(mac, port.port);
      if (!r.ok) { setSigError(r.body?.detail || "échec de publication"); return; }
      setSignalId(r.body?.signalId ?? null);
      await persistEventAlarm();
    } finally { setSigBusy(false); }
  }

  async function saveAlarm() {
    if (!machineId || !alarmMessage.trim()) {
      setAlarmError("Choisir une machine et saisir un message."); return;
    }
    setAlarmBusy(true); setAlarmError(""); setAlarmSaved(false);
    try {
      const body = { machineId: Number(machineId), message: alarmMessage.trim(),
                     severity: alarmSeverity, type: alarmType };
      const r = await api.saveAlarm(mac, port.port, body);
      if (!r.ok) { setAlarmError(r.body?.detail || "erreur"); return; }
      setAlarmOpenId(r.body?.openAlertId ?? null);
      setAlarmSaved(true);
    } finally { setAlarmBusy(false); }
  }

  // Shared searchable machine picker — the signal and the alarm forms use the
  // same `machineText`/`machineId` state, so the field is factored out here.
  function machinePicker() {
    return (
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
    );
  }

  // IO-Link event forwarding controls — a toggle and, when on, the alert type.
  // No machine picker: it reuses the signal's machine (a port is one machine).
  function eventControls() {
    return (
      <div className="event-inline">
        <label className="event-toggle">
          <input type="checkbox" checked={evtEnabled}
            onChange={(e) => { setEvtEnabled(e.target.checked); setEvtSaved(false); }} />
          <span>Transférer les événements IO-Link vers SIGMA</span>
        </label>
        {evtEnabled && (
          <label className="field">
            <span>Type d'alarme</span>
            <select value={evtType} onChange={(e) => setEvtType(e.target.value)}>
              {ALARM_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
          </label>
        )}
      </div>
    );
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
        <input type="text" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="ex. Température convoyeur"
          onKeyDown={(e) => { if (e.key === "Enter") saveAll(); }} />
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

      {/* What this port sends to SIGMA. IO-Link / DI as a telemetry signal
          (a draft, then an irreversible publish that locks it), or a DI as an
          alarm (its High raises a SIGMA alert; live as soon as it is saved). */}
      {showSignal && (
        <div className="field signal-sigma">
          <span>
            {isDigital && diMode === "alarm"
              ? <><Bell size={14} /> Alarme SIGMA</>
              : <><Broadcast size={14} /> Signal SIGMA</>}
          </span>

          {isDigital && !published && (
            <div className="di-mode">
              <button type="button" className={diMode === "signal" ? "active" : ""}
                onClick={() => setDiMode("signal")}>Signal (télémétrie)</button>
              <button type="button" className={diMode === "alarm" ? "active" : ""}
                onClick={() => setDiMode("alarm")}>Alarme (SIGMA)</button>
            </div>
          )}

          {isDigital && diMode === "alarm" ? (
            <>
              <label className="field">
                <span>Message</span>
                <input type="text" value={alarmMessage}
                  placeholder="ex. Niveau cuve trop haut"
                  onChange={(e) => { setAlarmMessage(e.target.value); setAlarmSaved(false); }} />
              </label>

              <label className="field">
                <span>Sévérité</span>
                <select value={alarmSeverity} onChange={(e) => setAlarmSeverity(e.target.value)}>
                  {ALARM_SEVERITIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                </select>
              </label>

              <label className="field">
                <span>Type</span>
                <select value={alarmType} onChange={(e) => setAlarmType(e.target.value)}>
                  {ALARM_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </label>

              {machinePicker()}

              <div className="signal-readonly">
                <span>Port <strong>{`X${String(port.port).padStart(2, "0")}`}</strong></span>
              </div>

              {alarmOpenId != null && (
                <p className="field-status ok">Alarme active #{alarmOpenId} dans SIGMA.</p>
              )}
              {machines.length === 0 && (
                <p className="field-note">SIGMA non connecté — définition enregistrée localement.</p>
              )}
              {alarmSaved && (
                <p className="field-status ok">Alarme enregistrée — active dès que l'entrée passe à High.</p>
              )}
              {alarmError && <p className="field-status danger">{alarmError}</p>}
            </>
          ) : published ? (
            <>
              <p className="field-status ok">Signal #{signalId} publié — verrouillé.</p>
              {/* Immutable, but still show what the port is bound to. */}
              <div className="signal-readonly">
                <span>Machine <strong>{machineText || `#${machineId}`}</strong></span>
                <span>Unité <strong>{signalUnit || "—"}</strong></span>
              </div>
              {isIoLink && (
                <>
                  {eventControls()}
                  {evtSaved && <p className="field-status ok">Alarmes événements enregistrées.</p>}
                  {evtError && <p className="field-status danger">{evtError}</p>}
                </>
              )}
            </>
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

              {machinePicker()}

              {/* Event forwarding shares the machine above and saves with the
                  signal — one machine, one save, no duplication. */}
              {isIoLink && eventControls()}

              <div className="signal-readonly">
                <span>Port <strong>{`X${String(port.port).padStart(2, "0")}`}</strong></span>
                <span>Unité <strong>{signalUnit || "—"}</strong></span>
              </div>

              {isIoLink && evtEnabled && (
                <p className="field-note">Les alarmes d'événements utilisent la machine ci-dessus et sont enregistrées avec le signal.</p>
              )}
              {machines.length === 0 && (
                <p className="field-note">SIGMA non connecté — brouillon enregistré localement.</p>
              )}
              {sigError && <p className="field-status danger">{sigError}</p>}
              {evtError && <p className="field-status danger">{evtError}</p>}
              {evtSaved && <p className="field-status ok">Signal et alarmes enregistrés.</p>}
            </>
          )}
        </div>
      )}

      {/* What events this IO-Link sensor can raise, decoded from its IODD, so the
          user sees what the forwarding above will send to SIGMA. */}
      {isIoLink && evtCatalogue.length > 0 && (
        <div className="field event-catalogue">
          <p className="field-note">Événements que ce capteur peut lever :</p>
          <ul>
            {evtCatalogue.map((e) => (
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

      {/* ONE save for the whole port — device config + SIGMA signal/alarms.
          Publishing a signal stays a separate, irreversible button. */}
      <div className="port-actions">
        <button className="btn-primary port-save" onClick={saveAll} disabled={busy}>
          <Save size={16} /> {busy ? "Enregistrement…" : "Enregistrer"}
        </button>
        {showSignal && !published && !(isDigital && diMode === "alarm") && (
          <button type="button" className="btn-ghost" onClick={publishSignal}
            disabled={sigBusy || !machineId || !sigType || machines.length === 0}>
            <UploadCloud size={16} /> Créer le signal SIGMA
          </button>
        )}
      </div>
    </div>
  );
}
