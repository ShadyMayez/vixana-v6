import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ChevronDown, Settings2 } from "lucide-react";
import type { AssistantAgent, AssistantProvider } from "../lib/api";

/** Agents that have their own interface in the Code editor (an extension panel); picking one there opens it. */
export const OWN_INTERFACE = new Set(["claude-code", "codex"]);

/** The one way to choose an agent, on every page that has one: a button with the current agent, and a menu of the
 *  agents on this computer and the API providers that are ready. */
export function AgentPicker({ value, onChange, programs, apis, disabled, up = true, right = false, inCode = false, className = "" }: {
  value: string; onChange: (id: string) => void; programs: AssistantAgent[]; apis: AssistantProvider[];
  disabled?: boolean; up?: boolean; right?: boolean; inCode?: boolean; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  const current = programs.find((a) => a.id === value)?.label ?? apis.find((p) => `api:${p.id}` === value)?.label ?? "Choose an agent";
  const pick = (id: string) => { setOpen(false); onChange(id); };
  return (
    <div className={`menu-host agent-picker ${className}`} ref={box}>
      <button type="button" className="as-select agent-picker-btn" aria-haspopup="menu" aria-expanded={open} aria-label="Agent"
        disabled={disabled} onClick={() => setOpen((v) => !v)}>
        <span className="agent-picker-name">{current}</span><ChevronDown size={12} />
      </button>
      {open && (
        <div className={`popmenu agent-menu${up ? " up" : ""}${right ? " right" : ""}`} role="menu">
          {programs.length > 0 && <div className="popmenu-label">On this computer</div>}
          {programs.map((a) => (
            <div key={a.id}>
              <button role="menuitemradio" aria-checked={value === a.id} className="popmenu-item" onClick={() => pick(a.id)}>
                <span className="popmenu-check">{value === a.id && <Check size={13} />}</span>
                <span className="popmenu-text"><strong>{a.label}</strong>
                  {inCode && OWN_INTERFACE.has(a.id) && <span className="faint">Opens its own interface in the editor</span>}</span>
              </button>
              {!inCode && OWN_INTERFACE.has(a.id) && (
                <Link role="menuitem" className="popmenu-item popmenu-sub" to={`/code?agent=${a.id}`} onClick={() => setOpen(false)}>
                  <span className="popmenu-check" /><span className="popmenu-text faint">Open {a.label}'s own interface in Code</span>
                </Link>
              )}
            </div>
          ))}
          {apis.length > 0 && <div className="popmenu-label">API and local models</div>}
          {apis.map((p) => (
            <button key={p.id} role="menuitemradio" aria-checked={value === `api:${p.id}`} className="popmenu-item" onClick={() => pick(`api:${p.id}`)}>
              <span className="popmenu-check">{value === `api:${p.id}` && <Check size={13} />}</span>
              <span className="popmenu-text"><strong>{p.label}</strong><span className="faint">{p.model}</span></span>
            </button>
          ))}
          {!programs.length && !apis.length && <div className="popmenu-empty faint">No agent is ready yet.</div>}
          <hr />
          <Link role="menuitem" className="popmenu-item" to="/settings/ai" onClick={() => setOpen(false)}>
            <span className="popmenu-check"><Settings2 size={13} /></span>
            <span className="popmenu-text"><strong>Agents and accounts</strong><span className="faint">Sign in, install, add an API key</span></span>
          </Link>
        </div>
      )}
    </div>
  );
}
