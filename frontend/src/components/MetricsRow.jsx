import { conflictIps } from "../lib/validation.js";

export default function MetricsRow({ masters }) {
  const conflicts = conflictIps(masters);
  const online = masters.filter((m) => m.online).length;
  const cards = [
    { label: "Maîtres", value: masters.length },
    { label: "En ligne", value: online },
    { label: "Conflits IP", value: conflicts.size, cls: conflicts.size ? "danger" : "" },
    { label: "Ports à nommer", value: "—" },
  ];
  return (
    <section className="metrics">
      {cards.map((c) => (
        <div className="metric" key={c.label}>
          <div className="label">{c.label}</div>
          <div className={"value " + (c.cls || "")}>{c.value}</div>
        </div>
      ))}
    </section>
  );
}
