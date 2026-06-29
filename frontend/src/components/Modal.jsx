import { useEffect } from "react";
import { X } from "lucide-react";

export default function Modal({ title, subtitle, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-overlay"
         onClick={(e) => e.target.classList.contains("modal-overlay") && onClose()}>
      <div className="modal">
        <div className="modal-accent"></div>
        <div className="modal-body">
          <div className="modal-head">
            <h3>{title}</h3>
            <button className="btn-ghost" aria-label="Fermer" onClick={onClose}><X size={18} /></button>
          </div>
          {subtitle && (
            <div className="muted mono" style={{ fontSize: 12, margin: "4px 0 14px" }}>{subtitle}</div>
          )}
          {children}
        </div>
      </div>
    </div>
  );
}
