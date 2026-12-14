import { useEffect, useState } from "react";
import { CircleAlert, Check, X } from "lucide-react";
import { TOAST_EVENT, type Toast } from "../lib/download";

/** Short messages at the bottom of the window ("Saved to Downloads"); each goes away by itself. */
export function Toaster() {
  const [items, setItems] = useState<(Toast & { id: number })[]>([]);
  useEffect(() => {
    let next = 1;
    const on = (e: Event) => {
      const id = next++;
      setItems((cur) => [...cur.slice(-2), { ...(e as CustomEvent<Toast>).detail, id }]);
      window.setTimeout(() => setItems((cur) => cur.filter((t) => t.id !== id)), 7000);
    };
    window.addEventListener(TOAST_EVENT, on);
    return () => window.removeEventListener(TOAST_EVENT, on);
  }, []);
  if (!items.length) return null;
  return (
    <div className="toaster" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.tone ?? ""}`}>
          {t.tone === "error" ? <CircleAlert size={15} /> : <Check size={15} />}
          <span>{t.text}</span>
          {t.action && <button className="link-btn" onClick={t.action.run}>{t.action.label}</button>}
          <button className="icon-btn" aria-label="Dismiss" onClick={() => setItems((cur) => cur.filter((x) => x.id !== t.id))}><X size={13} /></button>
        </div>
      ))}
    </div>
  );
}
