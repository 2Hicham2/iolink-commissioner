import appIcon from "../assets/app-icon.svg";

export default function Header({ subnet, masters }) {
  const connected = masters.some((m) => m.online);
  return (
    <header className="appbar">
      <div className="appbar-brand">
        <img className="appbar-logo" src={appIcon} width="40" height="40" alt="" aria-hidden="true" />
        <div className="appbar-title">
          <div className="appbar-name">SIGMA 4.0</div>
          <div className="appbar-sub">Hardware Configuration</div>
        </div>
      </div>
      <div className={"hw-badge" + (connected ? " ok" : "")}>
        <span className="hw-dot" aria-hidden="true"></span>
        <span className="hw-label">{connected ? "Edge connecté" : "Edge en attente"}</span>
        <span className="hw-meta mono">eth0 · {subnet}</span>
      </div>
    </header>
  );
}
