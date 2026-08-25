import { channelLed } from "../constants.js";

// One physical M12 socket of a remote-IO module, carrying two DI channels:
// pin 4 (left) and pin 2 (right). Each pin is a live LED dot and a click
// target that selects its channel.
function PinChip({ pin, ch, selected, onSelect }) {
  if (!ch) return <span className="pin-chip pin-chip-empty">·{pin}</span>;
  return (
    <button
      type="button"
      className={"pin-chip" + (selected ? " pin-chip-sel" : "")}
      aria-label={`Canal broche ${pin}`}
      onClick={() => onSelect(ch)}
    >
      <i className="led-dot" style={{ background: channelLed(ch) }}></i>{pin}
    </button>
  );
}

export default function M12DiConnector({ label, pin4, pin2, selectedPort, onSelect }) {
  const sel4 = pin4 && selectedPort === pin4.port;
  const sel2 = pin2 && selectedPort === pin2.port;
  const led4 = pin4 ? channelLed(pin4) : "#5A6470";
  const led2 = pin2 ? channelLed(pin2) : "#5A6470";
  return (
    <div className="m12" style={{ textAlign: "center" }}>
      <svg width="64" height="64" viewBox="0 0 72 72" aria-hidden="true">
        {(sel4 || sel2) && <circle cx="36" cy="36" r="34" fill="none" stroke="#3743F6" strokeWidth="2.5" />}
        <circle cx="36" cy="36" r="29" fill="#C9D2DC" stroke="rgba(0,0,0,0.28)" strokeWidth="1" />
        <circle cx="36" cy="36" r="29" fill="none" stroke="rgba(0,0,0,0.22)" strokeWidth="2.5" strokeDasharray="2.4 2.4" />
        <circle cx="36" cy="36" r="23" fill="#3A434F" />
        <circle cx="36" cy="36" r="18.5" fill="#13171C" />
        <rect x="34.4" y="18.5" width="3.2" height="5" rx="1" fill="#5A6470" />
        {/* top + bottom pins: plain contacts */}
        <circle cx="36" cy="28" r="2.6" fill="#D9B45A" />
        <circle cx="36" cy="44" r="2.6" fill="#D9B45A" />
        {/* pin 4 (left) and pin 2 (right): live channel LEDs */}
        {sel4 && <circle cx="28" cy="36" r="6.4" fill="none" stroke="#3743F6" strokeWidth="1.8" />}
        {sel2 && <circle cx="44" cy="36" r="6.4" fill="none" stroke="#3743F6" strokeWidth="1.8" />}
        <circle cx="28" cy="36" r="4.4" fill={led4} stroke="rgba(0,0,0,0.35)" strokeWidth="1" />
        <circle cx="44" cy="36" r="4.4" fill={led2} stroke="rgba(0,0,0,0.35)" strokeWidth="1" />
        <circle cx="36" cy="36" r="2.2" fill="#B9933F" />
      </svg>
      <div style={{ fontSize: 10, marginTop: -2, color: sel4 || sel2 ? "#9FB0FF" : "#C7CDD4",
        fontFamily: "ui-monospace, monospace" }}>{label}</div>
      <div className="m12-pins">
        <PinChip pin="4" ch={pin4} selected={sel4} onSelect={onSelect} />
        <PinChip pin="2" ch={pin2} selected={sel2} onSelect={onSelect} />
      </div>
    </div>
  );
}
