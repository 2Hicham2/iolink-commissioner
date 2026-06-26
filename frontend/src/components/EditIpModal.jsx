import { useState, useEffect, useRef } from "react";
import { X } from "lucide-react";
import { ipToInt, inSubnet } from "../lib/validation.js";

export default function EditIpModal({ master, masters, subnet, onClose, onApply }) {
  const [ip, setIp] = useState(master.ip || "");
  const [mask, setMask] = useState(master.netmask || "255.255.255.0");
  const [gw, setGw] = useState(master.gateway || "");
  const [perm, setPerm] = useState(true);
  const [busy, setBusy] = useState(false);

  const ipRef = useRef(null);
  useEffect(() => {
    ipRef.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const used = masters.filter((m) => m.mac !== master.mac && m.ip).map((m) => m.ip);
  let status = "free";
  if (ipToInt(ip) === null) status = "invalid";
  else if (used.includes(ip)) status = "used";
  else if (!inSubnet(ip, subnet)) status = "out_of_subnet";
  const statusText = { free: "✓ adresse libre", invalid: "✕ format invalide",
    used: "✕ déjà utilisée", out_of_subnet: "⚠ hors du sous-réseau de l'edge" }[status];
  const statusCls = { free: "ok", invalid: "danger", used: "danger", out_of_subnet: "warn" }[status];

  async function apply() {
    if (status === "invalid" || status === "used") return;
    setBusy(true);
    try {
      await onApply({ ip, netmask: mask || "255.255.255.0", gateway: gw, permanent: perm });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-overlay" onClick={(e) => e.target.classList.contains("modal-overlay") && onClose()}>
      <div className="modal"><div className="modal-accent"></div><div className="modal-body">
        <div className="modal-head"><h3>Configurer l'adresse IP</h3>
          <button className="btn-ghost" aria-label="Fermer" onClick={onClose}><X size={18} /></button></div>
        <div className="muted mono" style={{ fontSize: 12, margin: "4px 0 14px" }}>
          {master.name || master.mac} · {master.mac}</div>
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
        <div className="note">Le maître est adressé par sa MAC (DCP) — l'écriture fonctionne même en conflit d'IP.</div>
        <div className="modal-foot"><button onClick={onClose}>Annuler</button>
          <button className="btn-primary" onClick={apply} disabled={busy}>
            {busy ? "Écriture (DCP)…" : "Appliquer"}</button></div>
      </div></div>
    </div>
  );
}
