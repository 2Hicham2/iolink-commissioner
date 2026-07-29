const LABELS = { iolink_master: "Maître", remote_io: "Module E/S" };

export function kindLabel(kind) {
  return LABELS[kind] ?? null;
}

export default function KindBadge({ kind }) {
  const label = kindLabel(kind);
  if (!label) return null;
  return <span className={"kind-badge kind-" + kind}>{label}</span>;
}
