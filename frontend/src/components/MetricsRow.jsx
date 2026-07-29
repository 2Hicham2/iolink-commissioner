import { conflictIps } from "../lib/validation.js";
import { Cpu, Wifi, AlertTriangle, Boxes } from "lucide-react";

export default function MetricsRow({ masters }) {
  const conflicts = conflictIps(masters);
  const online = masters.filter((m) => m.online).length;
  const cards = [
    { label: "Maîtres", value: masters.filter((m) => m.kind !== "remote_io").length, Icon: Cpu },
    { label: "Modules E/S", value: masters.filter((m) => m.kind === "remote_io").length, Icon: Boxes },
    { label: "En ligne", value: online, Icon: Wifi },
    { label: "Conflits IP", value: conflicts.size, cls: conflicts.size ? "danger" : "", Icon: AlertTriangle },
  ];
  return (
    <section className="metrics">
      {cards.map((c) => (
        <div className="metric" key={c.label}>
          <div className="label"><c.Icon size={14} aria-hidden="true" /> {c.label}</div>
          <div className={"value " + (c.cls || "")}>{c.value}</div>
        </div>
      ))}
    </section>
  );
}
