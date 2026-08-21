import { useEffect, useState } from "react";
import { Radar, Plug } from "lucide-react";
import { api } from "./api.js";
import Header from "./components/Header.jsx";
import Tabs from "./components/Tabs.jsx";
import ScanBar from "./components/ScanBar.jsx";
import MetricsRow from "./components/MetricsRow.jsx";
import InventoryTable from "./components/InventoryTable.jsx";
import EditIpModal from "./components/EditIpModal.jsx";
import AddByIpModal from "./components/AddByIpModal.jsx";
import Toast from "./components/Toast.jsx";
import ConnectorView from "./components/ConnectorView.jsx";
import SetupPage from "./components/SetupPage.jsx";

const TABS = [
  { id: "discovery", label: "Découverte & configuration", Icon: Radar },
  { id: "ports", label: "Configuration des ports", Icon: Plug },
];

export default function App() {
  const [masters, setMasters] = useState([]);
  const [subnet, setSubnet] = useState("192.168.1.0/24");
  const [scanning, setScanning] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState("");
  const [editing, setEditing] = useState(null);
  const [addingByIp, setAddingByIp] = useState(false);
  const [tab, setTab] = useState("discovery");
  const [selectedMac, setSelectedMac] = useState(null);
  // null = not checked yet; skipping is allowed because commissioning does not
  // need SIGMA, so this screen must never be a hard gate.
  const [setup, setSetup] = useState(null);
  const [skippedSetup, setSkippedSetup] = useState(false);

  const flash = (m) => { setToast(m); setTimeout(() => setToast(""), 2600); };

  async function load() {
    const r = await api.masters();
    setMasters(r.ok && Array.isArray(r.body) ? r.body : []);
  }
  async function refresh(announce) {
    setRefreshing(true);
    const r = await api.refreshMasters();
    setRefreshing(false);
    if (r.ok && Array.isArray(r.body)) setMasters(r.body);
    else await load();
    if (announce) flash("Statut actualisé");
  }
  useEffect(() => {
    api.setupStatus().then((r) =>
      setSetup(r.ok && r.body ? r.body : { configured: true }));
    api.config().then((r) => { if (r.ok && r.body) setSubnet(r.body.edge_subnet); });
    refresh();
  }, []);

  const selected = masters.find((m) => m.mac === selectedMac) || null;

  async function scan() {
    setScanning(true);
    const r = await api.scan();
    setScanning(false);
    if (r.ok) flash(`${r.body.masters} maître(s), ${r.body.others} autre(s)`);
    await load();
  }
  async function blink(mac) {
    const r = await api.blink(mac);
    flash(r.ok ? "Le maître clignote pendant 1 min — repérez le boîtier" : "Échec du clignotement");
  }
  async function applyIp(body) {
    const r = await api.setIp(editing.mac, body);
    if (r.ok) { setEditing(null); flash("Adresse IP mise à jour"); await load(); }
    else if (r.body?.detail === "pending_restart") {
      // The write worked; this device applies its address at boot. Say so —
      // reporting it as a failure sends the user back to retry a write that
      // already succeeded.
      setEditing(null);
      flash(`Adresse enregistrée — redémarrez l'appareil pour appliquer ${body.ip}`);
      await load();
    }
    else {
      const detail = r.body?.detail || "";
      const fr = { used: "déjà utilisée", invalid: "format invalide",
        verify_failed: "vérification échouée" }[detail]
        || (detail.startsWith("unreachable") ? "appareil injoignable — réessayez" : null)
        // Show the device's own error code rather than guessing a cause — a
        // wrong guess here hid a payload bug behind "config verrouillée".
        || (detail.startsWith("iot_") ? `refusé par l'appareil (code ${detail.slice(4)})` : null)
        || detail || "échec";
      flash("Erreur : " + fr);
    }
  }
  async function addByIp(ip) {
    const r = await api.addMasterByIp(ip);
    if (r.ok) { setAddingByIp(false); flash("Appareil ajouté"); await load(); }
    else {
      const fr = { unreachable: "appareil injoignable", unrecognized: "appareil non reconnu",
        duplicate: "déjà présent" }[r.body?.detail] || r.body?.detail || "échec";
      flash("Erreur : " + fr);
    }
  }
  async function rename(mac, name) {
    const r = await api.setName(mac, { name });
    if (r.ok) { flash("Maître renommé"); await load(); }
    else flash("Erreur : " + (r.body?.detail || "échec"));
  }
  async function changePortCount(mac, port_count) {
    const r = await api.setPortCount(mac, { port_count });
    if (r.ok) await load();
    else flash("Erreur : " + (r.body?.detail || "échec"));
  }
  function openPorts(m) { setSelectedMac(m.mac); setTab("ports"); }

  if (setup && !setup.configured && !skippedSetup) {
    return (
      <SetupPage
        onDone={(s) => setSetup(s)}
        onSkip={() => setSkippedSetup(true)}
      />
    );
  }

  return (
    <div className="wrap">
      <Header subnet={subnet} masters={masters} />
      <Tabs tabs={TABS} active={tab} onChange={setTab} />

      {tab === "discovery" ? (
        <>
          <ScanBar subnet={subnet} scanning={scanning} onScan={scan}
            onAddByIp={() => setAddingByIp(true)}
            onRefresh={() => refresh(true)} refreshing={refreshing} />
          <MetricsRow masters={masters} />
          {masters.length === 0 ? (
            <div className="card"><div className="empty">
              <Radar size={40} className="empty-icon" aria-hidden="true" />
              <h2>Aucun maître dans l'inventaire</h2>
              <p>Branchez les maîtres sur le même segment, puis lancez une découverte.</p>
              <button className="btn-primary" onClick={scan}><Radar size={16} /> Lancer la découverte</button>
            </div></div>
          ) : (
            <InventoryTable masters={masters} onBlink={blink}
              onEditIp={(m) => setEditing(m)} onPorts={openPorts}
              onRename={rename} onPortCount={changePortCount} />
          )}
        </>
      ) : (
        selected ? (
          <ConnectorView master={selected} onBack={() => setTab("discovery")}
            flash={flash} onRename={rename} />
        ) : (
          <div className="card"><div className="empty">
            <Plug size={40} className="empty-icon" aria-hidden="true" />
            <h2>Aucun maître sélectionné</h2>
            <p>Choisissez un maître dans « Découverte &amp; configuration », puis « Configurer les ports ».</p>
            <button className="btn-primary" onClick={() => setTab("discovery")}>
              <Radar size={16} /> Aller à la découverte</button>
          </div></div>
        )
      )}

      {editing && <EditIpModal master={editing} masters={masters} subnet={subnet}
        onClose={() => setEditing(null)} onApply={applyIp} />}
      <AddByIpModal open={addingByIp} onClose={() => setAddingByIp(false)} onSubmit={addByIp} />
      <Toast msg={toast} />
    </div>
  );
}
