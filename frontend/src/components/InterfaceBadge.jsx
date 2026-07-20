const LABELS = { iot: "IoT", fieldbus: "Fieldbus" };

export function badgeLabel(role) {
  return LABELS[role] ?? null;
}

export default function InterfaceBadge({ role }) {
  const label = badgeLabel(role);
  if (!label) return null;
  return <span className={"iface-badge iface-" + role}>{label}</span>;
}
