import { useEffect, useState } from "react";
import { Radar } from "lucide-react";
import { api } from "./api.js";
import ScanBar from "./components/ScanBar.jsx";
import MetricsRow from "./components/MetricsRow.jsx";
import InventoryTable from "./components/InventoryTable.jsx";
import EditIpModal from "./components/EditIpModal.jsx";
import AddByIpModal from "./components/AddByIpModal.jsx";
import AssignModal from "./components/AssignModal.jsx";
import Toast from "./components/Toast.jsx";
import ConnectorView from "./components/ConnectorView.jsx";

export default function App() {
  const [masters, setMasters] = useState([]);
  const [subnet, setSubnet] = useState("192.168.1.0/24");
  const [scanning, setScanning] = useState(false);
  const [toast, setToast] = useState("");
  const [editing, setEditing] = useState(null);
  const [addingByIp, setAddingByIp] = useState(false);
  const [viewing, setViewing] = useState(null);
  const [assigning, setAssigning] = useState(null);
  const [locations, setLocations] = useState({ lines: [], machines: [] });

  const flash = (m) => { setToast(m); setTimeout(() => setToast(""), 2600); };

  const [refreshing, setRefreshing] = useState(false);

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
  async function loadLocations() {
    const r = await api.locations();
    if (r.ok && r.body) setLocations(r.body);
  }
  useEffect(() => {
    api.config().then((r) => { if (r.ok && r.body) setSubnet(r.body.edge_subnet); });
    refresh();
    loadLocations();
  }, []);

  async function scan() {
    setScanning(true);
    const r = await api.scan();
    setScanning(false);
    if (r.ok) flash(`${r.body.masters} maître(s), ${r.body.others} autre(s)`);
    await load();
  }
  async function saveLocation(body) {
    const r = await api.setLocation(assigning.mac, body);
    if (r.ok) { setAssigning(null); flash("Ligne / machine enregistrée"); await load(); await loadLocations(); }
    else { flash("Erreur : " + (r.body?.detail || "échec")); }
  }
  async function blink(mac) {
    const r = await api.blink(mac);
    flash(r.ok ? "Le maître clignote — repérez le boîtier" : "Échec du clignotement");
  }
  async function applyIp(body) {
    const r = await api.setIp(editing.mac, body);
    if (r.ok) { setEditing(null); flash("Adresse IP mise à jour"); await load(); }
    else {
      const fr = { used: "déjà utilisée", invalid: "format invalide",
        verify_failed: "vérification échouée" }[r.body?.detail] || r.body?.detail || "échec";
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

  return (
    <div className="wrap">
      <ScanBar subnet={subnet} scanning={scanning} onScan={scan}
        onAddByIp={() => setAddingByIp(true)}
        onRefresh={() => refresh(true)} refreshing={refreshing} />
      <MetricsRow masters={masters} />
      {viewing ? (
        <ConnectorView master={viewing} onBack={() => setViewing(null)} flash={flash} />
      ) : masters.length === 0 ? (
        <div className="card"><div className="empty">
          <Radar size={40} className="empty-icon" aria-hidden="true" />
          <h2>Aucun maître dans l'inventaire</h2>
          <p>Branchez les maîtres sur le même segment, puis lancez une découverte.</p>
          <button className="btn-primary" onClick={scan}><Radar size={16} /> Lancer la découverte</button>
        </div></div>
      ) : (
        <InventoryTable masters={masters} onBlink={blink}
          onEditIp={(m) => setEditing(m)} onPorts={(m) => setViewing(m)}
          onAssign={(m) => setAssigning(m)} />
      )}
      {editing && <EditIpModal master={editing} masters={masters} subnet={subnet}
        onClose={() => setEditing(null)} onApply={applyIp} />}
      <AddByIpModal open={addingByIp} onClose={() => setAddingByIp(false)} onSubmit={addByIp} />
      {assigning && <AssignModal master={assigning} locations={locations}
        onClose={() => setAssigning(null)} onSave={saveLocation} />}
      <Toast msg={toast} />
    </div>
  );
}
