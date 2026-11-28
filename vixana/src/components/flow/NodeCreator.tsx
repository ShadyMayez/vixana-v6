import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronRight, Search, X, Zap } from "lucide-react";
import type { NodeSpec } from "../../lib/api";
import { FlowIcon } from "../FlowIcon";

export type CreatorMode = { kind: "trigger" } | { kind: "next" } | { kind: "sub"; sub: string };

const CATEGORIES: { key: string; title: string; text: string; icon: string }[] = [
  { key: "AI", title: "AI", text: "Build autonomous agents, summarize or search with models", icon: "bot" },
  { key: "Vixana", title: "Vixana", text: "Predict with the models you trained", icon: "vixana" },
  { key: "Action in an app", title: "Action in an app", text: "Do something in an app or service like Google Sheets or Slack", icon: "globe" },
  { key: "Data transformation", title: "Data transformation", text: "Change, filter, sort, combine or reshape items", icon: "pen" },
  { key: "Flow", title: "Flow", text: "Branch, merge, wait or run another workflow", icon: "switch" },
  { key: "Files", title: "Files", text: "Read and write CSV, Excel, JSON and other files", icon: "file-in" },
  { key: "Core", title: "Core", text: "HTTP requests, email, commands, webhooks answers", icon: "terminal" },
];
const SUB_TITLES: Record<string, string> = { model: "Chat models", memory: "Memory", tool: "Tools" };

function Item({ spec, onPick }: { spec: NodeSpec; onPick: () => void }) {
  return (
    <button className="nc-item" onClick={onPick}>
      <span className="nc-icon"><FlowIcon name={spec.icon} size={18} /></span>
      <span className="nc-text">
        <strong>{spec.label}{spec.type.startsWith("trigger.") && spec.type !== "trigger.manual" && <Zap size={11} className="nc-bolt" />}</strong>
        <span>{spec.description}</span>
      </span>
    </button>
  );
}

/** The node list (right side): search, categories, and the nodes in each. */
export function NodeCreator({ specs, mode, onPick, onClose }: {
  specs: NodeSpec[]; mode: CreatorMode; onPick: (type: string) => void; onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), [mode]);
  useEffect(() => {
    setCategory(null);
    setQuery("");
  }, [mode]);

  const offered = useMemo(() => specs.filter((s) => !s.hidden && (
    mode.kind === "trigger" ? s.type.startsWith("trigger.")
      : mode.kind === "sub" ? s.sub === mode.sub
      : !s.type.startsWith("trigger.") && !s.sub)), [specs, mode]);
  const q = query.trim().toLowerCase();
  const results = q ? offered.filter((s) => `${s.label} ${s.description} ${s.type} ${s.group}`.toLowerCase().includes(q)) : [];
  const title = mode.kind === "trigger" ? "What triggers this workflow?" : mode.kind === "sub" ? SUB_TITLES[mode.sub] ?? "Attach" : category ?? "What happens next?";
  const subtitle = mode.kind === "trigger" ? "A trigger is a step that starts your workflow" : mode.kind === "sub" ? "Attach it to the AI node" : "";

  return (
    <aside className="nc" aria-label="Add a step" onKeyDown={(e) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Enter" && results[0]) onPick(results[0].type);
    }}>
      <div className="nc-head">
        {category && !q && <button className="icon-btn" aria-label="Back" onClick={() => setCategory(null)}><ArrowLeft size={15} /></button>}
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <span className="spacer" />
        <button className="icon-btn" aria-label="Close" onClick={onClose}><X size={15} /></button>
      </div>
      <label className="nc-search">
        <Search size={14} />
        <input ref={input} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search nodes…" aria-label="Search nodes" />
      </label>
      <div className="nc-list">
        {q ? (results.length ? results.map((s) => <Item key={s.type} spec={s} onPick={() => onPick(s.type)} />)
          : <p className="faint nc-none">Nothing matches “{query}”.</p>)
          : mode.kind !== "next" ? offered.map((s) => <Item key={s.type} spec={s} onPick={() => onPick(s.type)} />)
          : category === "Action in an app" ? (
            <div className="nc-soon">
              <p><strong>App integrations come next.</strong> Slack, Gmail, Google Sheets, Telegram, Notion and others, each with its own account connection.</p>
              <p>Until then, <em>HTTP Request</em> calls any app that has an API, and a <em>Webhook</em> lets any app start a workflow.</p>
              {offered.filter((s) => s.type === "core.http").map((s) => <Item key={s.type} spec={s} onPick={() => onPick(s.type)} />)}
            </div>
          )
          : category ? offered.filter((s) => s.group === category).map((s) => <Item key={s.type} spec={s} onPick={() => onPick(s.type)} />)
          : CATEGORIES.map((c) => (
            <button key={c.key} className="nc-item nc-cat" onClick={() => setCategory(c.key)}>
              <span className="nc-icon"><FlowIcon name={c.icon} size={18} /></span>
              <span className="nc-text"><strong>{c.title}</strong><span>{c.text}</span></span>
              <ChevronRight size={15} className="faint" />
            </button>
          ))}
      </div>
    </aside>
  );
}
