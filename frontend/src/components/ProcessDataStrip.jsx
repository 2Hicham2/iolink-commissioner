import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const POLL_MS = 1000;
const FAILURE_LIMIT = 3;
// These reflect a port we simply cannot decode right now (nothing plugged in,
// no IODD installed, identity not yet read, or a master with no pdin support)
// — normal, expected states rather than failures worth surfacing or backing
// off for. They reset the failure counter instead of tripping it.
const SILENT_DETAILS = new Set(["no_device", "no_iodd", "no_identity", "pdin_unsupported"]);

function formatNumeric(row) {
  const m = typeof row.display_format === "string" && /^Dec\.(\d+)$/.exec(row.display_format);
  const value = m ? Number(row.value).toFixed(Number(m[1])) : String(row.value);
  // unit_symbol "" means "no symbol", never fall back to the raw numeric unit
  // code — "39 1137" reads as a second number, not a unit.
  const symbol = typeof row.unit_symbol === "string" && row.unit_symbol !== "" ? ` ${row.unit_symbol}` : "";
  return `${value}${symbol}`;
}

function ValueRow({ row }) {
  if (row.error) {
    return (
      <div className="pd-row">
        <span className="pd-row-name">{row.name}</span>
        <span className="field-status danger">{row.error}</span>
      </div>
    );
  }
  if (row.kind === "BooleanT") {
    // The IODD's own label, not a hardcoded true/false — vendors translate
    // these differently and some use meanings other than active/inactive.
    const label = row.values?.[String(row.value)] ?? String(row.value);
    return (
      <div className="pd-row">
        <span className="pd-row-name">{row.name}</span>
        <span className={`pd-pill${row.value ? " pd-pill-on" : ""}`}>{label}</span>
      </div>
    );
  }
  return (
    <div className="pd-row pd-row-numeric">
      <span className="pd-row-name">{row.name}</span>
      <span className="pd-value">{formatNumeric(row)}</span>
    </div>
  );
}

// Live process-data readout: what an operator actually looks at, so it sits
// above the (occasionally touched) parameter form. Polls at a fixed cadence
// but never against a dead master — 3 consecutive real failures stop the
// polling and surface the reason instead of retrying silently forever.
// The unit the sensor is actually reading in, taken from the first numeric row
// that has one. The IODD is the authority on this — it beats any label a human
// picked, and it follows the device if somebody switches bar to psi.
function decodedUnit(body) {
  const row = (body?.values || []).find(
    (r) => r.kind !== "BooleanT" && r.unit_symbol);
  return row ? row.unit_symbol : "";
}

export default function ProcessDataStrip({ mac, port, onStatus, onUnit }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [stopped, setStopped] = useState(false);

  // Held in a ref so a caller passing an inline arrow does not restart polling
  // on every render.
  const statusRef = useRef(onStatus);
  statusRef.current = onStatus;
  const unitRef = useRef(onUnit);
  unitRef.current = onUnit;

  useEffect(() => {
    setData(null);
    setError("");
    setStopped(false);
    if (!mac || !port) return;

    let cancelled = false;
    let failures = 0;
    let intervalId = null;
    let inFlight = false;

    async function tick() {
      // A master slower than the poll interval would otherwise accumulate
      // overlapping requests, and the reply order is not guaranteed — the
      // strip could settle on an older reading than the one it already showed.
      if (cancelled || inFlight || document.hidden) return;
      inFlight = true;
      let r;
      try {
        r = await api.processData(mac, port, "maintenance");
      } finally {
        inFlight = false;
      }
      if (cancelled) return;
      if (r.ok) {
        failures = 0;
        setError("");
        setData(r.body);
        statusRef.current?.("");
        unitRef.current?.(decodedUnit(r.body));
      } else if (SILENT_DETAILS.has(r.body?.detail)) {
        failures = 0;
        setError("");
        setData(null);
        // No reading means no authoritative unit; the manual label takes over.
        unitRef.current?.("");
        // The panel turns these into the right next step — uploading an IODD,
        // or reading the identity first — so they must not stay swallowed here.
        statusRef.current?.(r.body.detail);
      } else {
        failures += 1;
        setData(null);
        setError(r.body?.detail || "erreur");
        statusRef.current?.(r.body?.detail || "erreur");
        unitRef.current?.("");
        if (failures >= FAILURE_LIMIT) {
          setStopped(true);
          if (intervalId) { clearInterval(intervalId); intervalId = null; }
        }
      }
    }

    tick();
    intervalId = setInterval(tick, POLL_MS);

    // A backgrounded tab has no operator reading the strip — don't hammer
    // the master while hidden, and catch up as soon as it's visible again.
    function onVisibility() {
      if (!document.hidden && intervalId) tick();
    }
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelled = true;
      if (intervalId) clearInterval(intervalId);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [mac, port]);

  if (!mac || !port) return null;

  if (stopped) {
    return (
      <div className="process-data-strip process-data-strip-stopped">
        <span className="field-status danger">{error}</span>
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="process-data-strip">
      {data.values.map((row) => <ValueRow key={row.key} row={row} />)}
    </div>
  );
}
