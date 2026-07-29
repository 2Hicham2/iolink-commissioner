import { useState } from "react";
import { conflictIps, statusOf, visibleMasters } from "../lib/validation.js";
import { MapPin, Network, Plug, Pencil, ArrowRight } from "lucide-react";
import { PORT_COUNTS } from "../constants.js";
import InterfaceBadge from "./InterfaceBadge.jsx";
import KindBadge from "./KindBadge.jsx";

export default function InventoryTable({ masters, onEditIp, onBlink, onPorts, onRename, onPortCount }) {
  // One row per physical master: hide an offline interface only when its
  // sibling interface (same vendor MAC block) is online. A fully offline
  // master keeps a single visible row instead of vanishing.
  const visible = visibleMasters(masters);
  if (visible.length === 0) return null;
  const conflicts = conflictIps(visible);

  return (
    <section className="card">
      <table>
        <thead><tr>
          <th></th><th>appareil</th><th>modèle</th><th>ip</th><th>ports</th>
          <th className="actions">actions</th>
        </tr></thead>
        <tbody>
          {visible.map((m) => (
            <Row key={m.mac} m={m} conflicts={conflicts}
              onEditIp={onEditIp} onBlink={onBlink} onPorts={onPorts}
              onRename={onRename} onPortCount={onPortCount} />
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Row({ m, conflicts, onEditIp, onBlink, onPorts, onRename, onPortCount }) {
  const conf = m.ip && conflicts.has(m.ip);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(m.name || "");

  function commit() {
    const v = name.trim();
    setEditing(false);
    if (v && v !== m.name) onRename(m.mac, v);
    else setName(m.name || "");
  }
  function startEdit() { setName(m.name || ""); setEditing(true); }

  const count = PORT_COUNTS.includes(m.port_count) ? m.port_count : 8;
  const portsLabel = m.kind === "remote_io" ? "Configurer les voies" : "Configurer les ports";

  return (
    <tr className={conf ? "row-conflict" : ""}>
      <td><span
          className={"dot " + statusOf(m, conflicts)}
          role="img"
          aria-label={conf ? "conflit IP" : (m.online ? "en ligne" : "hors ligne")}
          title={conf ? "conflit IP" : (m.online ? "en ligne" : "hors ligne")}
        ></span></td>
      <td>
        {editing ? (
          <div className="name-edit">
            <input autoFocus type="text" value={name} onChange={(e) => setName(e.target.value)}
              onBlur={commit} placeholder="Nom de l'appareil"
              onKeyDown={(e) => {
                if (e.key === "Enter") commit();
                if (e.key === "Escape") { setName(m.name || ""); setEditing(false); }
              }} />
          </div>
        ) : (
          <div className="name-row">
            <span className="master-name">{m.name || m.mac}</span>
            <button className="btn-ghost name-edit-btn" aria-label="Renommer l'appareil"
              title="Renommer" onClick={startEdit}><Pencil size={13} /></button>
          </div>
        )}
        <div className="master-mac mono">{m.mac}</div>
      </td>
      <td>
        {((m.brand || "") + " " + (m.model || "")).trim() || "—"}
        <KindBadge kind={m.kind} />
        <InterfaceBadge role={m.interface_role} />
      </td>
      <td className={"mono " + (conf ? "ip-conflict" : "")}>{m.ip || "—"}{conf ? " ⚠" : ""}</td>
      <td>
        <select className="portcount-select" aria-label="Nombre de ports"
          value={count} onChange={(e) => onPortCount(m.mac, Number(e.target.value))}>
          {PORT_COUNTS.map((n) => <option key={n} value={n}>{n} ports</option>)}
        </select>
      </td>
      {/* Secondary actions keep their labels when there is room and collapse to
          icons when there isn't (see .btn-label). title matches aria-label so a
          collapsed button still explains itself on hover. */}
      <td className="actions">
        <button className="btn-ghost" aria-label="Localiser" title="Localiser" onClick={() => onBlink(m.mac)}>
          <MapPin size={15} /> <span className="btn-label">Localiser</span>
        </button>
        <button className="btn-ghost" aria-label="Configurer l'IP" title="Configurer l'IP" onClick={() => onEditIp(m)}>
          <Network size={15} /> <span className="btn-label">Configurer l'IP</span>
        </button>
        <button className="btn-go" aria-label={portsLabel} title={portsLabel} disabled={!m.ip} onClick={() => onPorts(m)}>
          <Plug size={15} /> {portsLabel} <ArrowRight size={14} />
        </button>
      </td>
    </tr>
  );
}
