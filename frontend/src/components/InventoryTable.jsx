import { conflictIps, statusOf } from "../lib/validation.js";
import { Tag, MapPin, Network, Plug } from "lucide-react";

export default function InventoryTable({ masters, onEditIp, onBlink, onPorts, onAssign }) {
  if (masters.length === 0) return null;
  const conflicts = conflictIps(masters);
  const groups = {};
  for (const m of masters) (groups[m.line || "Sans ligne"] ||= []).push(m);

  return (
    <section className="card">
      <table>
        <thead><tr>
          <th></th><th>maître</th><th>modèle</th><th>machine</th><th>ip</th><th>ports</th>
          <th className="actions">actions</th>
        </tr></thead>
        <tbody>
          {Object.keys(groups).sort().map((g) => (
            <ReactGroup key={g} g={g} rows={groups[g]} conflicts={conflicts}
              onEditIp={onEditIp} onBlink={onBlink} onPorts={onPorts} onAssign={onAssign} />
          ))}
        </tbody>
      </table>
    </section>
  );
}

function ReactGroup({ g, rows, conflicts, onEditIp, onBlink, onPorts, onAssign }) {
  return (
    <>
      <tr className="group-row"><td colSpan="7">{g}</td></tr>
      {rows.map((m) => {
        const conf = m.ip && conflicts.has(m.ip);
        return (
          <tr key={m.mac} className={conf ? "row-conflict" : ""}>
            <td><span
                className={"dot " + statusOf(m, conflicts)}
                role="img"
                aria-label={conf ? "conflit IP" : (m.online ? "en ligne" : "hors ligne")}
                title={conf ? "conflit IP" : (m.online ? "en ligne" : "hors ligne")}
              ></span></td>
            <td><div className="master-name">{m.name || m.mac}</div>
              <div className="master-mac mono">{m.mac}</div></td>
            <td>{((m.brand || "") + " " + (m.model || "")).trim() || "—"}</td>
            <td>{m.machine || "—"}</td>
            <td className={"mono " + (conf ? "ip-conflict" : "")}>{m.ip || "—"}{conf ? " ⚠" : ""}</td>
            <td>{m.port_count || "—"}</td>
            <td className="actions">
              <button className="btn-ghost" aria-label="Assigner" onClick={() => onAssign(m)}><Tag size={15} /> Assigner</button>
              <button className="btn-ghost" aria-label="Localiser" onClick={() => onBlink(m.mac)}><MapPin size={15} /> Localiser</button>
              <button className="btn-ghost" aria-label="Configurer l'IP" onClick={() => onEditIp(m)}><Network size={15} /> Configurer l'IP</button>
              <button className="btn-ghost" aria-label="Gérer les ports" disabled={!m.ip} onClick={() => onPorts(m)}><Plug size={15} /> Gérer les ports</button>
            </td>
          </tr>
        );
      })}
    </>
  );
}
