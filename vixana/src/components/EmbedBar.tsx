import type { ReactNode } from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useRail } from "../lib/rail";

/** The slim bar above a full-window page (Automations, Code, Deploy): the navigation switch, the page's name, and its
 *  own controls. Closing the left navigation here gives the embedded tool the whole window. */
export function EmbedBar({ title, icon, children }: { title: string; icon?: ReactNode; children?: ReactNode }) {
  const { collapsed, toggle } = useRail();
  return (
    <div className="embed-bar">
      <button
        className="icon-btn"
        onClick={toggle}
        aria-label={collapsed ? "Show navigation" : "Hide navigation"}
        title={`${collapsed ? "Show" : "Hide"} navigation (Ctrl+B)`}
      >
        {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
      </button>
      <span className="embed-title">{icon}{title}</span>
      {children}
    </div>
  );
}
