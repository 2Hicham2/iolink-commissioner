export default function M12Connector({ label, ledColor = "#C9D2DC", selected = false, onClick, sub = null, subColor = "#C7CDD4" }) {
  const interactive = typeof onClick === "function";
  return (
    <div
      className={interactive ? "m12 m12-interactive" : "m12"}
      role={interactive ? "button" : undefined}
      tabIndex={interactive ? 0 : undefined}
      aria-label={interactive ? `Connecteur ${label}` : undefined}
      onClick={onClick}
      onKeyDown={interactive ? (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(); }
      } : undefined}
      style={{ cursor: interactive ? "pointer" : "default", textAlign: "center" }}
    >
      <svg width="64" height="64" viewBox="0 0 72 72" aria-hidden="true">
        {selected && <circle cx="36" cy="36" r="34" fill="none" stroke="#3743F6" strokeWidth="2.5" />}
        <circle cx="36" cy="36" r="29" fill={ledColor} stroke="rgba(0,0,0,0.28)" strokeWidth="1" />
        <circle cx="36" cy="36" r="29" fill="none" stroke="rgba(0,0,0,0.22)" strokeWidth="2.5" strokeDasharray="2.4 2.4" />
        <circle cx="36" cy="36" r="23" fill="#3A434F" />
        <circle cx="36" cy="36" r="18.5" fill="#13171C" />
        <rect x="34.4" y="18.5" width="3.2" height="5" rx="1" fill="#5A6470" />
        <circle cx="36" cy="28" r="2.6" fill="#D9B45A" />
        <circle cx="44" cy="36" r="2.6" fill="#D9B45A" />
        <circle cx="36" cy="44" r="2.6" fill="#D9B45A" />
        <circle cx="28" cy="36" r="2.6" fill="#D9B45A" />
        <circle cx="36" cy="36" r="2.2" fill="#B9933F" />
      </svg>
      <div style={{ fontSize: 10, marginTop: -2,
        color: selected ? "#9FB0FF" : "#C7CDD4", fontFamily: "ui-monospace, monospace" }}>{label}</div>
      {sub && <div style={{ fontSize: 9, marginTop: 1, fontWeight: 600,
        color: subColor, fontFamily: "ui-monospace, monospace" }}>{sub}</div>}
    </div>
  );
}
