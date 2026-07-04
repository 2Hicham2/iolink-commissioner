import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api } from "../api.js";
import { SYSTEM_CONNECTORS, systemLed, portLed, channelLed } from "../constants.js";
import PortConfigPanel from "./PortConfigPanel.jsx";
import DiChannelPanel from "./DiChannelPanel.jsx";
import M12Connector from "./M12Connector.jsx";

export default function ConnectorView({ master, onBack, flash }) {
  const [data, setData] = useState(null);
  const [sel, setSel] = useState(null);

  const isRemoteIo = master.kind === "remote_io";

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

  async function save(portNum, body) {
    const r = await api.setPort(master.mac, portNum, body);
    if (r.ok) { flash("Port enregistré"); await load(); }
    else flash("Erreur : " + (r.body?.detail || "échec"));
  }

  const chLabel = (p) => "P" + p.phys_port + "·" + (p.pin === "pin4" ? "4" : "2");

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
            {SYSTEM_CONNECTORS.map((s) => (
              <M12Connector key={s.id} label={s.id} ledColor={systemLed(s.kind)} />
            ))}
            {isRemoteIo
              ? ports.map((p) => (
                  <M12Connector key={p.port} label={chLabel(p)}
                    ledColor={channelLed(p)} selected={sel === p.port} onClick={() => setSel(p.port)} />
                ))
              : ports.map((p) => (
                  <M12Connector key={p.port} label={"X" + String(p.port).padStart(2, "0")}
                    ledColor={portLed(p)} selected={sel === p.port} onClick={() => setSel(p.port)} />
                ))}
          </div>
        </div>
        <div className="port-config-col">
          {isRemoteIo
            ? <DiChannelPanel port={selPort} onSave={save} />
            : <PortConfigPanel port={selPort} caps={data.capabilities} onSave={save} />}
        </div>
      </div>
    </section>
  );
}
