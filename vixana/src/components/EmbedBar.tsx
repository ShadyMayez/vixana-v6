import type { ReactNode } from "react";
import { PanelLeftOpen } from "lucide-react";
import { useOwnRailToggle, useRail } from "../lib/rail";

/** The slim bar above a full-window page (Automations, Code, Deploy): shows the reveal toggle only while the left
 *  navigation is folded so the fold and unfold buttons never appear side-by-side. */
export function EmbedBar({ title, icon, children }: { title: string; icon?: ReactNode; children?: ReactNode }) {
  const { collapsed, toggle } = useRail();
  useOwnRailToggle();
  return (
    <div className="embed-bar">
      {collapsed && (
        <button
          className="icon-btn"
          onClick={toggle}
          aria-label="Show navigation"
          title="Show navigation (Ctrl+B)"
        >
          <PanelLeftOpen size={17} />
        </button>
      )}
      <span className="embed-title">{icon}{title}</span>
      {children}
    </div>
  );
}
