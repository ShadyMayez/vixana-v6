import {
  ArrowDownWideNarrow, ArrowRight, BookOpen, Bot, Brain, Calculator, Calendar, ClipboardList, Clock, Code, Columns3,
  CopyMinus, Database, FileOutput, FileSpreadsheet, FolderInput, Funnel, GitCompare, Globe, Group, Link, ListEnd, Lock,
  Mail, Merge, MessageSquare, OctagonX, Pause, Pencil, Play, Replace, Reply, Route, Rows3, Rss, Send, Sigma, Split,
  SquareTerminal, TriangleAlert, Ungroup, Webhook, Workflow, type LucideIcon,
} from "lucide-react";
import { Mark } from "./Brand";

const ICONS: Record<string, LucideIcon> = {
  play: Play, clock: Clock, webhook: Webhook, folder: FolderInput, "file-in": FileSpreadsheet, globe: Globe, rows: Rows3,
  columns: Columns3, filter: Funnel, sigma: Sigma, sort: ArrowDownWideNarrow, merge: Merge, split: Split,
  "file-out": FileOutput, send: Send, reply: Reply, switch: Route, pause: Pause, arrow: ArrowRight, stop: OctagonX,
  workflow: Workflow, pen: Pencil, rename: Replace, "split-out": Ungroup, aggregate: Group, limit: ListEnd,
  dedupe: CopyMinus, compare: GitCompare, calendar: Calendar, lock: Lock, code: Code, terminal: SquareTerminal,
  mail: Mail, rss: Rss, form: ClipboardList, chat: MessageSquare, alert: TriangleAlert, bot: Bot, link: Link,
  brain: Brain, database: Database, calculator: Calculator, book: BookOpen,
};

/**
 * Each kind of step has its own icon colour, as in other workflow tools, so a canvas reads at a glance: files are
 * spreadsheet green, web calls indigo, webhooks pink, timers blue… The cards themselves stay black and white; the
 * Vixana model step keeps the brand's own mark.
 */
export const ICON_COLORS: Record<string, string> = {
  play: "#f59e0b", clock: "#3b82f6", webhook: "#e0457b", folder: "#d4a017", form: "#10b981", chat: "#a78bfa",
  alert: "#ef4444", "file-in": "#1f9d55", "file-out": "#1f9d55", globe: "#6366f1", send: "#6366f1", rows: "#64748b",
  columns: "#0ea5e9", filter: "#8b5cf6", sigma: "#f43f5e", sort: "#14b8a6", merge: "#06b6d4", split: "#22c55e",
  reply: "#e0457b", switch: "#3b82f6", pause: "#ec4899", arrow: "#94a3b8", stop: "#ef4444", workflow: "#f97316",
  pen: "#7c6af7", rename: "#0ea5e9", "split-out": "#14b8a6", aggregate: "#14b8a6", limit: "#0ea5e9", dedupe: "#0ea5e9",
  compare: "#8b5cf6", calendar: "#2563eb", lock: "#64748b", code: "#f97316", terminal: "#64748b", mail: "#22c55e",
  rss: "#f97316", bot: "#6366f1", link: "#6366f1", brain: "#f43f5e", database: "#8b5cf6", calculator: "#64748b",
  book: "#94a3b8",
};

/** A node type's icon in its own colour; model nodes carry the Vixana mark in the text colour. */
export function FlowIcon({ name, size = 16, plain = false }: { name: string; size?: number; plain?: boolean }) {
  if (name === "vixana") return <Mark className="flow-mark" title="" />;
  const Icon = ICONS[name] ?? Workflow;
  const color = plain ? undefined : ICON_COLORS[name];
  return <Icon size={size} strokeWidth={1.8} aria-hidden style={color ? { color } : undefined} />;
}

export const TRIGGER_LABELS: Record<string, string> = {
  "trigger.manual": "Manual",
  "trigger.schedule": "Schedule",
  "trigger.webhook": "Webhook",
  "trigger.folder": "Folder",
  "trigger.form": "Form",
  "trigger.chat": "Chat",
  "trigger.error": "Error",
  "trigger.called": "Called by a workflow",
};

export const TRIGGER_ICONS: Record<string, string> = {
  "trigger.manual": "play",
  "trigger.schedule": "clock",
  "trigger.webhook": "webhook",
  "trigger.folder": "folder",
  "trigger.form": "form",
  "trigger.chat": "chat",
  "trigger.error": "alert",
  "trigger.called": "workflow",
};
