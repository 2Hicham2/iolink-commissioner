const SWAP_LABEL = {
  replaced: "Capteur remplacé",
  removed: "Capteur retiré",
};

function shortSerial(serial) {
  return serial.length > 6 ? `…${serial.slice(-6)}` : serial;
}

export default function SensorIdentity({ row, onConfirm }) {
  if (!row || (!row.serial && !row.product_name && !row.swap)) return <>—</>;

  const title = [row.vendor_name, row.product_name, row.serial,
                 row.hw_rev && `HW ${row.hw_rev}`, row.fw_rev && `FW ${row.fw_rev}`]
    .filter(Boolean).join(" · ");

  return (
    <div className="sensor-identity" title={title}>
      <span className="sensor-name">{row.product_name || "—"}</span>
      {row.serial && <span className="mono sensor-serial">{shortSerial(row.serial)}</span>}
      {row.swap && (
        <div className="swap-badge">
          <strong>{SWAP_LABEL[row.swap]}</strong>
          {row.previous_serial && (
            <span className="mono"> {row.previous_serial} → {row.serial || "∅"}</span>
          )}
          {onConfirm && (
            <button type="button" className="btn-mini"
                    onClick={() => onConfirm(row.port)}>Confirmer</button>
          )}
        </div>
      )}
    </div>
  );
}
