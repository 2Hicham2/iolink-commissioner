import { useState, useEffect, useRef } from "react";
import { ipToInt, inSubnet } from "../lib/validation.js";
import Modal from "./Modal.jsx";

// Which transport the backend will actually use for this device, mirroring
// IpService.set_ip: DCP addresses a master by MAC on its fieldbus interface,
// while remote-IO modules and IoT interfaces are rewritten over IoT-Core.
// Announcing "DCP" for an IoT-Core write is how a payload bug stayed hidden.
export function writeTransport(master) {
  const viaIot = master.kind === "remote_io"
    || master.interface_role === "iot" || master.interface_role === "single";
  return viaIot ? "IoT-Core" : "DCP";
}

export default function EditIpModal({ master, masters, subnet, onClose, onApply }) {
  const [ip, setIp] = useState(master.ip || "");
  const [mask, setMask] = useState(master.netmask || "255.255.255.0");
  const [gw, setGw] = useState(master.gateway || "");
  const [perm, setPerm] = useState(true);
  const [busy, setBusy] = useState(false);
  // Some interfaces only store the address and apply it at boot. Restarting is
  // off by default because it drops the device's I/O.
  const [restart, setRestart] = useState(false);

  const ipRef = useRef(null);
  useEffect(() => { ipRef.current?.focus(); }, []);

  const used = masters.filter((m) => m.mac !== master.mac && m.ip).map((m) => m.ip);
  let status = "free";
  if (ipToInt(ip) === null) status = "invalid";
  else if (used.includes(ip)) status = "used";
  else if (!inSubnet(ip, subnet)) status = "out_of_subnet";
  const statusText = { free: "✓ adresse libre", invalid: "✕ format invalide",
    used: "✕ déjà utilisée", out_of_subnet: "⚠ hors du sous-réseau de l'edge" }[status];
  const statusCls = { free: "ok", invalid: "danger", used: "danger", out_of_subnet: "warn" }[status];
  const transport = writeTransport(master);

  async function apply() {
    if (status === "invalid" || status === "used") return;
    setBusy(true);
    try {
      await onApply({ ip, netmask: mask || "255.255.255.0", gateway: gw,
                      permanent: perm, restart });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Configurer l'adresse IP"
           subtitle={`${master.name || master.mac} · ${master.mac}`} onClose={onClose}>
      <label>Adresse IP
        <input type="text" ref={ipRef} value={ip} onChange={(e) => setIp(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") apply(); }} />
        <span className={"field-status " + statusCls}>{statusText}</span></label>
      <div className="row2">
        <label>Masque<input type="text" value={mask} onChange={(e) => setMask(e.target.value)} /></label>
        <label>Passerelle<input type="text" value={gw} onChange={(e) => setGw(e.target.value)} /></label>
      </div>
      <label className="check-row"><input type="checkbox" checked={perm}
        onChange={(e) => setPerm(e.target.checked)} /> Écrire de façon permanente</label>
      {transport === "IoT-Core" && (
        <label className="check-row"><input type="checkbox" checked={restart}
          onChange={(e) => setRestart(e.target.checked)} />
          Redémarrer pour appliquer <span className="hint">— coupe brièvement les E/S</span></label>
      )}
      <div className="note">{transport === "DCP"
        ? "Le maître est adressé par sa MAC (DCP) — l'écriture fonctionne même en conflit d'IP."
        : "Certains appareils enregistrent l'adresse et ne l'appliquent qu'au démarrage. Sans redémarrage, l'adresse est écrite mais l'appareil reste joignable à l'ancienne."}</div>
      {busy && (
        <div className="busy-hint">
          <span className="spinner" aria-hidden="true"></span>
          {restart ? `Redémarrage — l'appareil revient à ${ip}…` : `Vérification à ${ip}…`}
        </div>
      )}
      <div className="modal-foot"><button onClick={onClose} disabled={busy}>Annuler</button>
        <button className="btn-primary" onClick={apply} disabled={busy}>
          {busy ? `Écriture (${transport})…` : "Appliquer"}</button></div>
    </Modal>
  );
}
