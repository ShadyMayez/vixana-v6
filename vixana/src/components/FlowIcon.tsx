import {
  ArrowDownWideNarrow, Clock, Columns3, FileInput, FileOutput, FolderInput, Funnel, Globe, Merge, Play, Reply, Rows3,
  Send, Sigma, Split, Webhook, Workflow, type LucideIcon,
} from "lucide-react";
import { Mark } from "./Brand";

const ICONS: Record<string, LucideIcon> = {
  play: Play, clock: Clock, webhook: Webhook, folder: FolderInput, "file-in": FileInput, globe: Globe, rows: Rows3,
  columns: Columns3, filter: Funnel, sigma: Sigma, sort: ArrowDownWideNarrow, merge: Merge, split: Split,
  "file-out": FileOutput, send: Send, reply: Reply,
};

/** A node type's icon; model nodes carry the Vixana mark. */
export function FlowIcon({ name, size = 16 }: { name: string; size?: number }) {
  if (name === "vixana") return <Mark className="flow-mark" title="" />;
  const Icon = ICONS[name] ?? Workflow;
  return <Icon size={size} strokeWidth={1.6} aria-hidden />;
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
