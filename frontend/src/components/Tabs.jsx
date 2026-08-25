export default function Tabs({ tabs, active, onChange }) {
  return (
    <div className="tabs" role="tablist" aria-label="Étapes de mise en service">
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={active === t.id}
          className={"tab" + (active === t.id ? " tab-active" : "")}
          onClick={() => onChange(t.id)}>
          <t.Icon size={16} aria-hidden="true" /> {t.label}
        </button>
      ))}
    </div>
  );
}
