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
          {scanning ? "Découverte…" : "Lancer la découverte"}
        </button>
      </div>
    </header>
  );
}
