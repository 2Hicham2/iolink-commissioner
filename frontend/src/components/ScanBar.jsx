import { Radar, Loader2 } from "lucide-react";

export default function ScanBar({ subnet, scanning, onScan }) {
  return (
    <header className="topbar">
      <div>
        <h1>Maîtres IO-Link</h1>
        <p className="muted">Segment usine · {subnet}</p>
      </div>
      <div className="topbar-actions">
        <select aria-label="Interface réseau"><option>eth0 · segment masters</option></select>
        <button className="btn-primary" onClick={onScan} disabled={scanning}>
          {scanning ? <><Loader2 size={16} className="spin" /> Découverte…</> : <><Radar size={16} /> Lancer la découverte</>}
        </button>
      </div>
    </header>
  );
}
