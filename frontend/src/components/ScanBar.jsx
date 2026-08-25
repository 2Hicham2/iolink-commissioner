import { Radar, Loader2, Plus, RefreshCw } from "lucide-react";

export default function ScanBar({ subnet, scanning, onScan, onAddByIp, onRefresh, refreshing }) {
  return (
    <header className="topbar">
      <div>
        <h1>Appareils IO-Link</h1>
        <p className="muted">Segment usine · {subnet}</p>
      </div>
      <div className="topbar-actions">
        <select aria-label="Interface réseau"><option>eth0 · segment masters</option></select>
        <button onClick={onRefresh} disabled={refreshing}>
          {refreshing
            ? <><Loader2 size={16} className="spin" /> Actualisation…</>
            : <><RefreshCw size={16} /> Actualiser</>}
        </button>
        <button onClick={onAddByIp}>
          <Plus size={16} /> Ajouter par IP
        </button>
        <button className="btn-primary" onClick={onScan} disabled={scanning}>
          {scanning ? <><Loader2 size={16} className="spin" /> Découverte…</> : <><Radar size={16} /> Lancer la découverte</>}
        </button>
      </div>
    </header>
  );
}
