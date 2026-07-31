import { useState, useEffect } from "react";
import { CircleCheck, Circle, MousePointerClick, Save, RefreshCw } from "lucide-react";
import { UNITS, PIN4_MODES, PIN2_MODES } from "../constants.js";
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

  useEffect(() => {
    setCq(initialCq(port));
    setIq(initialIq(port));
    setName(port?.name || "");
    setUnit(port?.unit || UNITS[0]);
    setIdentityError("");
    setIdentityRow(null);
    setPdStatus("");
    setIoddUnit("");
  }, [port]);

  const isIoLink = cq === IOLINK;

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
    </div>
  );
}
