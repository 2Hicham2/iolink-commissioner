import { useState } from "react";
import { conflictIps, statusOf } from "../lib/validation.js";
import { MapPin, Network, Plug, Pencil, ArrowRight } from "lucide-react";
import { PORT_COUNTS } from "../constants.js";
import InterfaceBadge from "./InterfaceBadge.jsx";

export default function InventoryTable({ masters, onEditIp, onBlink, onPorts, onRename, onPortCount }) {
  // Only show the interface that is actually connected. A multiprotocol master
  // exposes two interfaces (fieldbus + IoT); with one cable only one is online
  // at a time, so filtering to online shows a single, live row per master.
  const visible = masters.filter((m) => m.online);
  if (visible.length === 0) return null;
  const conflicts = conflictIps(visible);

  return (
    <section className="card">
      <table>
        <thead><tr>
          <th></th><th>maître</th><th>modèle</th><th>ip</th><th>ports</th>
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
              onBlur={commit} placeholder="Nom du maître"
              onKeyDown={(e) => {
                if (e.key === "Enter") commit();
                if (e.key === "Escape") { setName(m.name || ""); setEditing(false); }
              }} />
          </div>
        ) : (
          <div className="name-row">
            <span className="master-name">{m.name || m.mac}</span>
            <button className="btn-ghost name-edit-btn" aria-label="Renommer le maître"
              title="Renommer" onClick={startEdit}><Pencil size={13} /></button>
          </div>
        )}
        <div className="master-mac mono">{m.mac}</div>
      </td>
      <td>
        {((m.brand || "") + " " + (m.model || "")).trim() || "—"}
        <InterfaceBadge role={m.interface_role} />
      </td>
      <td className={"mono " + (conf ? "ip-conflict" : "")}>{m.ip || "—"}{conf ? " ⚠" : ""}</td>
      <td>
        <select className="portcount-select" aria-label="Nombre de ports"
          value={count} onChange={(e) => onPortCount(m.mac, Number(e.target.value))}>
          {PORT_COUNTS.map((n) => <option key={n} value={n}>{n} ports</option>)}
        </select>
      </td>
      <td className="actions">
        <button className="btn-ghost" aria-label="Localiser" onClick={() => onBlink(m.mac)}><MapPin size={15} /> Localiser</button>
        <button className="btn-ghost" aria-label="Configurer l'IP" onClick={() => onEditIp(m)}><Network size={15} /> Configurer l'IP</button>
        <button className="btn-go" aria-label="Configurer les ports" disabled={!m.ip} onClick={() => onPorts(m)}>
          <Plug size={15} /> Configurer les ports <ArrowRight size={14} />
        </button>
      </td>
    </tr>
  );
}
