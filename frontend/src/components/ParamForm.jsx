import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { api } from "../api.js";

// DOM inputs always hand back strings. The backend validates against the
// IODD's own types — an enum's keys are integers and a range's bounds are
// numbers — so sending "1" instead of 1 fails validation, and sending "30"
// where a minimum is compared raises on the server. Coerce at the edge.
export function coerce(param, raw) {
  if (param.kind === "BooleanT") return !!raw;
  if (raw === "" || raw == null) return raw;
  const isEnum = param.values && Object.keys(param.values).length > 0;
  if (isEnum) {
    // Enum keys arrive as JSON object keys (strings) but are integers in the
    // IODD unless the vendor used something non-numeric.
    const keys = Object.keys(param.values);
    return keys.every((k) => /^-?\d+$/.test(k)) ? Number(raw) : raw;
  }
  if (param.kind === "StringT" || param.kind === "OctetStringT") return String(raw);
  const n = Number(raw);
  return Number.isNaN(n) ? raw : n;
}

// One control per parameter, chosen by shape rather than by a hardcoded list of
// names — this is what keeps the form factory-agnostic across every vendor's
// IODD. Read-only and errored parameters are never editable.
function Control({ param, value, onChange }) {
  if (param.error) {
    return <span className="field-status danger">{param.error}</span>;
  }
  if (param.access === "ro") {
    return <span className="param-value mono">{String(param.value ?? "—")} {param.unit_symbol}</span>;
  }
  if (param.values && Object.keys(param.values).length > 0) {
    // String(value) because option values are JSON object keys (strings) while
    // the decoded value is a number — without this the select shows no
    // selection for a perfectly valid current value.
    return (
      <select value={String(value ?? "")}
        onChange={(e) => onChange(coerce(param, e.target.value))}>
        {Object.entries(param.values).map(([raw, label]) => (
          <option key={raw} value={raw}>{label}</option>
        ))}
      </select>
    );
  }
  if (param.kind === "BooleanT") {
    return (
      <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
    );
  }
  if (param.minimum != null || param.maximum != null) {
    return (
      <input type="number" value={value ?? ""}
        min={param.minimum != null ? param.minimum : undefined}
        max={param.maximum != null ? param.maximum : undefined}
        onChange={(e) => onChange(coerce(param, e.target.value))} />
    );
  }
  return <input type="text" value={value ?? ""}
    onChange={(e) => onChange(coerce(param, e.target.value))} />;
}

function ParamRow({ param, value, dirty, verdict, onChange }) {
  const isCheck = !param.error && param.access !== "ro"
    && (!param.values || Object.keys(param.values).length === 0) && param.kind === "BooleanT";
  return (
    <label className={`field${isCheck ? " field-check" : ""}${dirty ? " field-dirty" : ""}`}>
      <span>
        {param.name}
        {!param.error && param.access !== "ro" && param.unit_symbol
          ? ` (${param.unit_symbol})` : ""}
      </span>
      <Control param={param} value={value} onChange={onChange} />
      {verdict && (
        <span className={`field-status ${verdict.verdict === "written" ? "ok" : "danger"}`}>
          {verdict.verdict}{verdict.detail ? ` — ${verdict.detail}` : ""}
        </span>
      )}
    </label>
  );
}

function MenuSection({ menu, values, dirtyKeys, verdicts, onChange }) {
  return (
    <div className="param-menu">
      <div className="param-menu-title">{menu.name}</div>
      {menu.params.map((param) => (
        <ParamRow key={param.key} param={param} value={values[param.key]}
          dirty={dirtyKeys.has(param.key)} verdict={verdicts?.[param.key]}
          onChange={(v) => onChange(param.key, v)} />
      ))}
      {(menu.submenus || []).map((sub) => (
        <MenuSection key={sub.name} menu={sub} values={values} dirtyKeys={dirtyKeys}
          verdicts={verdicts} onChange={onChange} />
      ))}
    </div>
  );
}

function initialValues(menus) {
  const values = {};
  const walk = (menu) => {
    for (const p of menu.params) values[p.key] = p.value;
    for (const sub of menu.submenus || []) walk(sub);
  };
  for (const menu of menus) walk(menu);
  return values;
}

export default function ParamForm({ menus, mac, port, onSaved }) {
  const [values, setValues] = useState(() => initialValues(menus));
  const [dirtyKeys, setDirtyKeys] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [verdicts, setVerdicts] = useState(null);

  // Switching role, or reloading after a save, hands us a different menu tree.
  // Without this the form keeps showing the values it was first mounted with,
  // so an edit could be sent against a parameter the user is no longer seeing.
  useEffect(() => {
    setValues(initialValues(menus));
    setDirtyKeys(new Set());
    setVerdicts(null);
    setSaveError("");
  }, [menus]);

  function onChange(key, v) {
    setValues((prev) => ({ ...prev, [key]: v }));
    setDirtyKeys((prev) => new Set(prev).add(key));
    setVerdicts(null);
  }

  async function save() {
    if (dirtyKeys.size === 0) return;
    setBusy(true);
    setSaveError("");
    try {
      const changes = {};
      for (const key of dirtyKeys) changes[key] = values[key];
      const r = await api.writeParams(mac, port, changes);
      if (r.ok) {
        const byKey = {};
        for (const v of r.body) byKey[v.key] = v;
        setVerdicts(byKey);
        setDirtyKeys(new Set());
        if (onSaved) onSaved();
      } else {
        setSaveError(r.body?.detail || "erreur");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="param-form">
      {menus.map((menu) => (
        <MenuSection key={menu.name} menu={menu} values={values} dirtyKeys={dirtyKeys}
          verdicts={verdicts} onChange={onChange} />
      ))}
      {saveError && <p className="field-status danger">{saveError}</p>}
      <button type="button" className="btn-primary" onClick={save} disabled={busy || dirtyKeys.size === 0}>
        <Save size={16} /> {busy ? "Écriture…" : "Enregistrer"}
      </button>
    </div>
  );
}
