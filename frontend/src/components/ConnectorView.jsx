import { useEffect, useState } from "react";
import { ArrowLeft, Pencil } from "lucide-react";
import { api } from "../api.js";
import { portLed, portSub, LED } from "../constants.js";
import { groupChannels } from "../lib/channels.js";
import PortConfigPanel from "./PortConfigPanel.jsx";
import DiChannelPanel from "./DiChannelPanel.jsx";
import M12Connector from "./M12Connector.jsx";
import M12DiConnector from "./M12DiConnector.jsx";
import NotConfigurable from "./NotConfigurable.jsx";

export default function ConnectorView({ master, onBack, flash, onRename }) {
  const [data, setData] = useState(null);
  const [sel, setSel] = useState(null);
  const [renaming, setRenaming] = useState(false);
  const [nm, setNm] = useState(master.name || "");
  useEffect(() => { setNm(master.name || ""); }, [master.name]);

  const isRemoteIo = master.kind === "remote_io";

  function commitName() {
    const v = nm.trim();
    setRenaming(false);
    if (v && v !== master.name) onRename?.(master.mac, v);
    else setNm(master.name || "");
  }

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

  if (data.configurable === false) return (
    <section className="card" style={{ padding: 16 }}>
      <button className="btn-ghost" onClick={onBack}><ArrowLeft size={15} /> Inventaire</button>
      <div className="muted mono" style={{ fontSize: 12, margin: "6px 0 12px" }}>
        {master.brand} {master.model} · {master.ip}
      </div>
      <NotConfigurable reason={data.reason} />
    </section>
  );

  const ports = data.ports;
  const selPort = ports.find((p) => p.port === sel) || null;

  async function save(portNum, body) {
    const r = await api.setPort(master.mac, portNum, body);
    if (r.ok) { flash("Port enregistré"); await load(); }
    else flash("Erreur : " + (r.body?.detail || "échec"));
  }

  return (
    <section className="card" style={{ padding: 16 }}>
      <div style={{ marginBottom: 12 }}>
        <button className="btn-ghost" onClick={onBack}><ArrowLeft size={15} /> Inventaire</button>
        {renaming ? (
          <div className="name-edit" style={{ marginTop: 6 }}>
            <input autoFocus type="text" value={nm} onChange={(e) => setNm(e.target.value)}
              onBlur={commitName} placeholder="Nom du maître"
              onKeyDown={(e) => {
                if (e.key === "Enter") commitName();
                if (e.key === "Escape") { setNm(master.name || ""); setRenaming(false); }
              }} />
          </div>
        ) : (
          <div className="name-row" style={{ marginTop: 6 }}>
            <span style={{ fontWeight: 500 }}>{master.name || master.mac}</span>
            <button className="btn-ghost name-edit-btn" aria-label="Renommer le maître"
              title="Renommer" onClick={() => { setNm(master.name || ""); setRenaming(true); }}>
              <Pencil size={13} /></button>
          </div>
        )}
        <div className="muted mono" style={{ fontSize: 12 }}>{master.brand} {master.model} · {master.ip}</div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "248px 1fr", gap: 16, alignItems: "start" }}>
        <div style={{ background: "#2B333D", borderRadius: 14, padding: 16 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2,1fr)", gap: 12, justifyItems: "center" }}>
            {isRemoteIo
              ? groupChannels(ports).map((s) => (
                  <M12DiConnector key={s.phys} label={"P" + s.phys}
                    pin4={s.pin4} pin2={s.pin2} selectedPort={sel}
                    onSelect={(ch) => setSel(ch.port)} />
                ))
              : ports.map((p) => (
                  <M12Connector key={p.port} label={"X" + String(p.port).padStart(2, "0")}
                    ledColor={portLed(p)} selected={sel === p.port} onClick={() => setSel(p.port)}
                    sub={portSub(p)} subColor={p.value === "High" ? LED.ok : "#8B95A1"} />
                ))}
          </div>
          {isRemoteIo ? (
            <div className="led-legend">
              <span><i className="led-dot" style={{ background: LED.ok }}></i>High</span>
              <span><i className="led-dot" style={{ background: LED.empty }}></i>Low</span>
            </div>
          ) : (
            <>
              <div className="led-legend">
                <span><i className="led-dot" style={{ background: LED.off }}></i>Déconnecté</span>
                <span><i className="led-dot" style={{ background: LED.warn }}></i>À configurer</span>
                <span><i className="led-dot" style={{ background: LED.ok }}></i>Configuré</span>
              </div>
              <div className="led-legend">
                <span><i className="led-dot" style={{ background: LED.ok }}></i>DI/DO : High</span>
                <span><i className="led-dot" style={{ background: LED.empty }}></i>DI/DO : Low</span>
              </div>
            </>
          )}
        </div>
        <div className="port-config-col">
          {isRemoteIo
            ? <DiChannelPanel port={selPort} mac={master.mac} onSave={save} />
            : <PortConfigPanel port={selPort} caps={data.capabilities} mac={master.mac} onSave={save} />}
        </div>
      </div>
    </section>
  );
}
