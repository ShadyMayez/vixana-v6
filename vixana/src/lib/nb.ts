// Notebook document helpers: nbformat v4 in and out, ANSI clean-up, safe rendering of rich outputs.
import DOMPurify from "dompurify";
import { marked } from "marked";
import type { NbCell, NbOutput, NotebookDoc } from "./api";

export type Cell = {
  id: string;
  type: "code" | "markdown" | "raw";
  source: string;
  outputs: NbOutput[];
  count: number | null;
  metadata: Record<string, unknown>;
  state: "idle" | "queued" | "running";
  /** clear_output(wait=True): drop the old outputs when the next one arrives. */
  clearPending?: boolean;
};

const join = (v: string | string[] | undefined) => (Array.isArray(v) ? v.join("") : v ?? "");

export const newId = () =>
  (globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`).replace(/-/g, "").slice(0, 12);

export function fromDoc(doc: NotebookDoc): Cell[] {
  return (doc.cells ?? []).map((c) => ({
    id: c.id || newId(),
    type: c.cell_type,
    source: join(c.source),
    outputs: (c.outputs ?? []).map(normalizeOutput),
    count: c.execution_count ?? null,
    metadata: c.metadata ?? {},
    state: "idle",
  }));
}

export function toDoc(cells: Cell[], base: NotebookDoc): NotebookDoc {
  const out: NbCell[] = cells.map((c) => {
    if (c.type === "code") {
      return { id: c.id, cell_type: "code", source: c.source, metadata: c.metadata, outputs: c.outputs, execution_count: c.count };
    }
    return { id: c.id, cell_type: c.type, source: c.source, metadata: c.metadata };
  });
  return { ...base, nbformat: 4, nbformat_minor: Math.max(5, base.nbformat_minor ?? 5), cells: out };
}

export function blankCell(type: Cell["type"] = "code"): Cell {
  return { id: newId(), type, source: "", outputs: [], count: null, metadata: {}, state: "idle" };
}

function normalizeOutput(o: NbOutput): NbOutput {
  const data = o.data ? Object.fromEntries(Object.entries(o.data).map(([k, v]) => [k, join(v)])) : undefined;
  return { ...o, text: o.text !== undefined ? join(o.text) : undefined, data };
}

/** Adds a streamed output; consecutive text on the same stream joins into one block, as Jupyter does. */
export function appendOutput(outputs: NbOutput[], next: NbOutput): NbOutput[] {
  const n = normalizeOutput(next);
  const last = outputs[outputs.length - 1];
  if (n.output_type === "stream" && last?.output_type === "stream" && last.name === n.name) {
    return [...outputs.slice(0, -1), { ...last, text: join(last.text) + join(n.text) }];
  }
  return [...outputs, n];
}

// eslint-disable-next-line no-control-regex
const ANSI = /\x1b\[[0-9;]*[A-Za-z]/g;
export const stripAnsi = (s: string) => s.replace(ANSI, "");

/** Carriage returns overwrite the current line (progress bars). */
export function applyCarriageReturns(s: string): string {
  return s
    .split("\n")
    .map((line) => (line.includes("\r") ? line.split("\r").filter(Boolean).pop() ?? "" : line))
    .join("\n");
}

/** Notebook HTML is untrusted (a downloaded notebook can carry anything): scripts, frames, forms, event handlers and
 * javascript: links are removed before it is shown. */
export const safeHtml = (html: string) =>
  DOMPurify.sanitize(html, { USE_PROFILES: { html: true, svg: true }, FORBID_TAGS: ["style", "script", "iframe", "form", "object", "embed", "base", "link", "meta", "input", "button"],
  });

export const renderMarkdown = (md: string) => safeHtml(marked.parse(md, { async: false, gfm: true }) as string);
