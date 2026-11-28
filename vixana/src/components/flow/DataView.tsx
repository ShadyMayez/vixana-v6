import { useState } from "react";
import { ChevronRight } from "lucide-react";
import type { TablePreview } from "../../lib/api";

export type View = "schema" | "table" | "json";
export const DRAG_TYPE = "application/x-vixana-expression";

function kindOf(value: unknown): string {
  if (value === null || value === undefined) return "null";
  if (Array.isArray(value)) return "list";
  return typeof value === "object" ? "object" : typeof value;
}

const KIND_MARK: Record<string, string> = { string: "T", number: "#", boolean: "◐", list: "[ ]", object: "{ }", null: "∅" };

function pathExpr(path: string[]): string {
  const parts = path.map((p) => (/^[A-Za-z_][A-Za-z0-9_]*$/.test(p) ? `.${p}` : `[${JSON.stringify(p)}]`));
  return `{{ $json${parts.join("")} }}`;
}

/** One field of the schema: its type mark, name, an example value; drag it into a parameter for an expression. */
function SchemaField({ name, value, path, depth }: { name: string; value: unknown; path: string[]; depth: number }) {
  const [open, setOpen] = useState(depth < 1);
  const kind = kindOf(value);
  const nested = kind === "object" || (kind === "list" && Array.isArray(value) && value.length > 0 && typeof value[0] === "object");
  const children = kind === "object" ? Object.entries(value as Record<string, unknown>)
    : nested ? Object.entries((value as Record<string, unknown>[])[0] ?? {}) : [];
  return (
    <div className="dv-field" style={{ paddingLeft: depth * 14 }}>
      <div className="dv-field-row">
        {nested ? <button className="dv-twist" onClick={() => setOpen((v) => !v)} aria-label={open ? "Fold" : "Open"}>
          <ChevronRight size={12} className={open ? "turned90" : ""} /></button> : <span className="dv-twist" />}
        <span className="dv-pill" draggable title="Drag into a parameter"
          onDragStart={(e) => {
            e.dataTransfer.setData(DRAG_TYPE, pathExpr(path));
            e.dataTransfer.setData("text/plain", pathExpr(path));
          }}>
          <span className="dv-kind">{KIND_MARK[kind]}</span>{name}
        </span>
        {!nested && <span className="dv-example">{kind === "null" ? "" : String(value).slice(0, 140)}</span>}
      </div>
      {nested && open && children.map(([k, v]) => <SchemaField key={k} name={k} value={v} path={[...path, ...(kind === "list" ? ["0"] : []), k]} depth={depth + 1} />)}
    </div>
  );
}

function cell(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

export function DataView({ data, view, empty }: { data: TablePreview | null | undefined; view: View; empty: string }) {
  if (!data || !data.count) return <div className="dv-empty">{empty}</div>;
  if (view === "json") return <pre className="dv-json">{JSON.stringify(data.rows, null, 2)}</pre>;
  if (view === "table") {
    return (
      <div className="dv-table">
        <table className="table">
          <thead><tr>{data.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{data.rows.map((r, i) => <tr key={i}>{data.columns.map((c) => <td key={c}>{cell(r[c])}</td>)}</tr>)}</tbody>
        </table>
        {data.count > data.rows.length && <p className="faint dv-more">First {data.rows.length} of {data.count} items</p>}
      </div>
    );
  }
  const first = data.rows[0] ?? {};
  return (
    <div className="dv-schema">
      {Object.entries(first).map(([k, v]) => <SchemaField key={k} name={k} value={v} path={[k]} depth={0} />)}
    </div>
  );
}

export function ViewSwitch({ view, onView }: { view: View; onView: (v: View) => void }) {
  return (
    <span className="seg dv-seg">
      {(["schema", "table", "json"] as View[]).map((v) => (
        <button key={v} className={view === v ? "on" : ""} onClick={() => onView(v)}>{v === "json" ? "JSON" : v[0].toUpperCase() + v.slice(1)}</button>
      ))}
    </span>
  );
}
