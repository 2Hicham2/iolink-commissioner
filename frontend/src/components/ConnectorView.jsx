import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api } from "../api.js";
import PortConfigPanel from "./PortConfigPanel.jsx";
import M12Connector from "./M12Connector.jsx";

const SYSTEM = [
  { id: "XF1", kind: "net" }, { id: "XF2", kind: "net" },
  { id: "PWR", kind: "pwr" }, { id: "IoT", kind: "iot" },
];

export default function ConnectorView({ master, onBack, flash }) {
  const [data, setData] = useState(null);
  const [sel, setSel] = useState(null);

  async function load() {
    const r = await api.ports(master.mac);
    if (r.ok) setData(r.body);
    else flash("Ports indisponibles : " + (r.body?.detail || "erreur"));
  }
  useEffect(() => { load(); }, [master.mac]);

  if (!data) return (
    <section className="card"><div className="loading"><span className="spinner"></span>
      <span>Chargement des ports…</span></div></section>
  );

  const ports = data.ports;
  const selPort = ports.find((p) => p.port === sel) || null;
  const ledOf = (p) => !p.connected_device ? "#C9D2DC" : (p.name_written ? "#2E9E6B" : "#BA7517");

  async function save(portNum, body) {
    const r = await api.setPort(master.mac, portNum, body);
    if (r.ok) { flash("Port enregistré"); await load(); }
    else flash("Erreur : " + (r.body?.detail || "échec"));
  }

  return (
    <section className="card" style={{ padding: 16 }}>
      <div style={{ marginBottom: 12 }}>
        <button className="btn-ghost" onClick={onBack}><ArrowLeft size={15} /> Inventaire</button>
        <div style={{ fontWeight: 500, marginTop: 6 }}>{master.name || master.mac}</div>
        <div className="muted mono" style={{ fontSize: 12 }}>{master.brand} {master.model} · {master.ip}</div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "248px 1fr", gap: 16 }}>
        <div style={{ background: "#2B333D", borderRadius: 14, padding: 16 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2,1fr)", gap: 12, justifyItems: "center" }}>
            {SYSTEM.map((s) => (
              <M12Connector key={s.id} label={s.id}
                ledColor={s.kind === "net" ? "#2E9E6B" : s.kind === "iot" ? "#22B8E6" : "#FFFFFF"} />
            ))}
            {ports.map((p) => (
              <M12Connector key={p.port} label={"X" + String(p.port).padStart(2, "0")}
                ledColor={ledOf(p)} selected={sel === p.port} onClick={() => setSel(p.port)} />
            ))}
          </div>
        </div>
        <div className="port-config-col"><PortConfigPanel port={selPort} caps={data.capabilities} onSave={save} /></div>
      </div>
    </section>
  );
}
