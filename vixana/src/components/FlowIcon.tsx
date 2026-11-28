import {
  ArrowDownWideNarrow, Clock, Columns3, FileOutput, FileSpreadsheet, FolderInput, Funnel, Globe, Merge, Play, Reply, Rows3,
  Send, Sigma, Split, Webhook, Workflow, type LucideIcon,
} from "lucide-react";
import { Mark } from "./Brand";

const ICONS: Record<string, LucideIcon> = {
  play: Play, clock: Clock, webhook: Webhook, folder: FolderInput, "file-in": FileSpreadsheet, globe: Globe, rows: Rows3,
  columns: Columns3, filter: Funnel, sigma: Sigma, sort: ArrowDownWideNarrow, merge: Merge, split: Split,
  "file-out": FileOutput, send: Send, reply: Reply,
};

/**
 * Each kind of step has its own icon colour, as in other workflow tools, so a canvas reads at a glance: files are
 * spreadsheet green, web calls indigo, webhooks pink, timers blue… The cards themselves stay black and white; the
 * Vixana model step keeps the brand's own mark.
 */
export const ICON_COLORS: Record<string, string> = {
  play: "#f59e0b",       // manual trigger: amber
  clock: "#3b82f6",      // schedule: blue
  webhook: "#e0457b",    // webhook: pink
  folder: "#d4a017",     // folder: folder yellow
  "file-in": "#1f9d55",  // read file: spreadsheet green
  "file-out": "#1f9d55", // write file: spreadsheet green
  globe: "#6366f1",      // HTTP request: indigo
  send: "#6366f1",       // HTTP send: indigo
  rows: "#64748b",       // typed rows: slate
  columns: "#0ea5e9",    // columns: sky
  filter: "#8b5cf6",     // filter: violet
  sigma: "#f43f5e",      // formula: rose
  sort: "#14b8a6",       // sort and limit: teal
  merge: "#06b6d4",      // merge: cyan
  split: "#22c55e",      // condition: green
  reply: "#e0457b",      // respond to the webhook: pink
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
};

export const TRIGGER_ICONS: Record<string, string> = {
  "trigger.manual": "play",
  "trigger.schedule": "clock",
  "trigger.webhook": "webhook",
  "trigger.folder": "folder",
};
