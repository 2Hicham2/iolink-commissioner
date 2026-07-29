import { useState, useEffect } from "react";
import { CircleCheck, Circle, MousePointerClick, Save, RefreshCw } from "lucide-react";
import { UNITS, PIN4_MODES, PIN2_MODES } from "../constants.js";
import { api } from "../api.js";
import SensorIdentity from "./SensorIdentity.jsx";
import IsduPanel from "./IsduPanel.jsx";
import ParamForm from "./ParamForm.jsx";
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

  const [paramsData, setParamsData] = useState(null);
  const [paramsError, setParamsError] = useState("");
  const [paramsBusy, setParamsBusy] = useState(false);
  const [role, setRole] = useState("");

  useEffect(() => {
    setCq(initialCq(port));
    setIq(initialIq(port));
    setName(port?.name || "");
    setUnit(port?.unit || UNITS[0]);
    setIdentityError("");
    setIdentityRow(null);
    setParamsData(null);
    setParamsError("");
    setRole("");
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

  async function loadParams(nextRole) {
    if (!port || !isIoLink || !mac) return;
    setParamsBusy(true);
    setParamsError("");
    try {
      const r = await api.params(mac, port.port, nextRole);
      if (r.ok) {
        setParamsData(r.body);
        setRole(r.body.role);
      } else {
        setParamsData(null);
        setParamsError(r.body?.detail || "erreur");
      }
    } finally {
      setParamsBusy(false);
    }
  }

  // Parameters are fetched whenever a different IO-Link port is selected, same
  // cadence as the cached sensor identity above — never on every render.
  useEffect(() => {
    if (!port || !isIoLink || !mac) return;
    loadParams();
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
      await onSave(port.port, { name, unit, mode: cq, pin2: isIoLink ? IOLINK : iq });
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

      {isIoLink && <ProcessDataStrip mac={mac} port={port.port} />}

      {isIoLink && (
        <div className="field">
          <span>Paramètres</span>

          {paramsData && paramsData.roles.length > 1 && (
            <div className="role-switch row2">
              {paramsData.roles.map((r) => (
                <button key={r} type="button"
                  className={r === role ? "btn-primary" : "btn-ghost"}
                  onClick={() => loadParams(r)} disabled={paramsBusy}>
                  {r === "maintenance" ? "Maintenance" : r === "specialist" ? "Spécialiste" : r}
                </button>
              ))}
            </div>
          )}

          {paramsBusy && (
            <div className="busy-hint">
              <span className="spinner" aria-hidden="true"></span>
              Lecture des paramètres…
            </div>
          )}

          {/* units_loaded false no longer means "no unit at all": bar, MPa and
              psi are derived from the IODD's own gradients. Saying nothing is
              installed while the form displays "bar" contradicts itself. */}
          {paramsData && paramsData.units_loaded === false && (
            <p className="field-note">
              Table d'unités incomplète : seules bar, MPa et psi sont reconnues.
              Les autres valeurs s'affichent sans unité.
            </p>
          )}

          {paramsData && (
            <ParamForm menus={paramsData.menus} mac={mac} port={port.port}
              onSaved={() => loadParams(role)} />
          )}

          {!paramsData && paramsError === "no_iodd" && (
            <>
              <p className="field-note">Aucun IODD pour ce capteur.</p>
              <IoddManager onChanged={() => loadParams(role)} />
            </>
          )}

          {!paramsData && paramsError === "no_identity" && (
            <p className="field-note">Identité du capteur inconnue. Rafraîchissez l'identité ci-dessus avant de charger les paramètres.</p>
          )}

          {!paramsData && paramsError && paramsError !== "no_iodd" && paramsError !== "no_identity" && (
            <p className="field-status danger">{paramsError}</p>
          )}
        </div>
      )}

      {isIoLink && <IsduPanel mac={mac} port={port.port} caps={caps} />}
    </div>
  );
}
