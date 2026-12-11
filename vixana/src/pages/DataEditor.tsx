import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, ChevronLeft, ChevronRight, LoaderCircle, Redo2, Save, Trash2, Undo2, X } from "lucide-react";
import { api, type PreparePage, type PrepareStep } from "../lib/api";

const PAGE = 100;
const OPERATORS = ["=", "≠", "<", "≤", ">", "≥", "contains", "is empty", "is not empty"];
type Tool = "filter" | "keep" | "add" | "column" | "dedupe" | null;

/** One line of words for a recorded step. */
export function describeStep(s: PrepareStep): string {
  switch (s.op) {
    case "set_cell": return `Row ${Number(s.row) + 1}: ${s.column} = ${s.value === "" ? "empty" : s.value}`;
    case "delete_rows": return `Delete ${(s.rows as number[]).length} row(s)`;
    case "keep_range": return `Keep rows ${s.start} to ${s.end}`;
    case "filter_rows": return `${s.keep ? "Keep" : "Remove"} rows where ${s.column} ${s.operator} ${s.value ?? ""}`.trim();
    case "add_column": return `Column ${s.name} = ${s.formula}`;
    case "rename": return `Rename ${s.column} to ${s.to}`;
    case "drop_columns": return `Remove column ${(s.columns as string[]).join(", ")}`;
    case "set_type": return `${s.column} as ${s.type}`;
    case "fill_missing": return `Fill empty ${s.column} with ${s.method === "value" ? s.value : `the ${s.method}`}`;
    case "drop_missing": return `Remove rows with empty ${(s.columns as string[] | undefined)?.join(", ") || "cells"}`;
    case "drop_duplicates": return "Remove duplicate rows";
    case "sort": return `Sort by ${s.column}, ${s.ascending ? "ascending" : "descending"}`;
    case "replace": return `In ${s.column}, replace ${s.find || "empty"} with ${s.value || "empty"}`;
    default: return String(s.op);
  }
}

function Tools({ tool, columns, rows, add, close }: {
  tool: Tool; columns: string[]; rows: number; add: (step: PrepareStep) => void; close: () => void;
}) {
  const [column, setColumn] = useState(columns[0] ?? "");
  const [operator, setOperator] = useState("=");
  const [value, setValue] = useState("");
  const [name, setName] = useState("");
  const [from, setFrom] = useState("1");
  const [to, setTo] = useState(String(rows));
  const [action, setAction] = useState("fill_missing");
  const [method, setMethod] = useState("value");
  const [type, setType] = useState("number");
  if (!tool) return null;
  const pick = (
    <label className="field"><span>Column</span>
      <select className="input" value={column} onChange={(e) => setColumn(e.target.value)}>{columns.map((c) => <option key={c}>{c}</option>)}</select>
    </label>
  );
  const text = (label: string, v: string, set: (v: string) => void, hint?: string) => (
    <label className="field"><span>{label}</span><input className="input" value={v} onChange={(e) => set(e.target.value)} />{hint && <span className="hint">{hint}</span>}</label>
  );
  const send = (step: PrepareStep) => { add(step); close(); };
  return (
    <div className="panel">
      <div className="section-title">
        <h2>{{ filter: "Filter rows", keep: "Keep a range of rows", add: "New column", column: "Change a column", dedupe: "Duplicates and empty rows" }[tool]}</h2>
        <span className="spacer" />
        <button className="icon-btn" aria-label="Close" onClick={close}><X size={15} /></button>
      </div>
      <div className="data-form">
        {tool === "filter" && (
          <>
            {pick}
            <label className="field"><span>Comparison</span>
              <select className="input" value={operator} onChange={(e) => setOperator(e.target.value)}>{OPERATORS.map((o) => <option key={o}>{o}</option>)}</select>
            </label>
            {!operator.startsWith("is ") && text("Value", value, setValue)}
          </>
        )}
        {tool === "keep" && <>{text("From row", from, setFrom)}{text("To row", to, setTo, "For example, train on the first rows only.")}</>}
        {tool === "add" && <>{text("Name", name, setName)}{text("Formula", value, setValue, 'e.g. monthly_charge * 12, or age > 40 and plan == "Basic"')}</>}
        {tool === "column" && (
          <>
            {pick}
            <label className="field"><span>Change</span>
              <select className="input" value={action} onChange={(e) => setAction(e.target.value)}>
                <option value="fill_missing">Fill empty cells</option>
                <option value="replace">Replace a value</option>
                <option value="set_type">Change the type</option>
                <option value="rename">Rename</option>
                <option value="sort">Sort ascending</option>
                <option value="sort_desc">Sort descending</option>
                <option value="drop_columns">Remove the column</option>
              </select>
            </label>
            {action === "fill_missing" && (
              <label className="field"><span>With</span>
                <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
                  <option value="value">a value</option><option value="mean">the mean</option><option value="median">the median</option><option value="mode">the most common value</option>
                </select>
              </label>
            )}
            {action === "fill_missing" && method === "value" && text("Value", value, setValue)}
            {action === "replace" && <>{text("Find", name, setName)}{text("Replace with", value, setValue)}</>}
            {action === "rename" && text("New name", name, setName)}
            {action === "set_type" && (
              <label className="field"><span>Type</span>
                <select className="input" value={type} onChange={(e) => setType(e.target.value)}><option>number</option><option>text</option><option>boolean</option><option>date</option></select>
              </label>
            )}
          </>
        )}
      </div>
      <div className="row" style={{ gap: 8 }}>
        {tool === "filter" && (
          <>
            <button className="btn primary" onClick={() => send({ op: "filter_rows", column, operator, value, keep: true })}>Keep matching rows</button>
            <button className="btn" onClick={() => send({ op: "filter_rows", column, operator, value, keep: false })}>Remove matching rows</button>
          </>
        )}
        {tool === "keep" && <button className="btn primary" onClick={() => send({ op: "keep_range", start: Number(from) || 1, end: Number(to) || rows })}>Keep these rows</button>}
        {tool === "add" && <button className="btn primary" disabled={!name || !value} onClick={() => send({ op: "add_column", name, formula: value })}>Add column</button>}
        {tool === "column" && (
          <button className="btn primary" onClick={() => send(
            action === "fill_missing" ? { op: action, column, method, value }
            : action === "replace" ? { op: action, column, find: name, value }
            : action === "set_type" ? { op: action, column, type }
            : action === "rename" ? { op: action, column, to: name }
            : action === "drop_columns" ? { op: action, columns: [column] }
            : { op: "sort", column, ascending: action === "sort" })}>Apply</button>
        )}
        {tool === "dedupe" && (
          <>
            <button className="btn primary" onClick={() => send({ op: "drop_duplicates" })}>Remove duplicate rows</button>
            <button className="btn" onClick={() => send({ op: "drop_missing", columns: [] })}>Remove rows with empty cells</button>
          </>
        )}
      </div>
    </div>
  );
}

/** A spreadsheet view of a dataset. Every change is a step; the dataset itself is never overwritten. */
export function DataEditor() {
  const [params] = useSearchParams();
  const id = params.get("id") ?? "";
  const name = params.get("name") ?? "dataset";
  const navigate = useNavigate();
  const [steps, setSteps] = useState<PrepareStep[]>([]);
  const [undone, setUndone] = useState<PrepareStep[]>([]);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<PreparePage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tool, setTool] = useState<Tool>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState<{ row: number; column: string; value: string } | null>(null);
  const [saveAs, setSaveAs] = useState(`${name.replace(/\.[^.]+$/, "")} prepared`);
  const [format, setFormat] = useState("csv");

  useEffect(() => {
    let current = true;
    setBusy(true);
    api.prepareDataset({ id, steps, offset, limit: PAGE })
      .then((next) => { if (current) { setPage(next); setError(null); setPicked(new Set()); } })
      .catch((exc) => {
        if (!current) return;
        setError(exc instanceof Error ? exc.message : String(exc));
        // a step that cannot be applied is taken back, so the table stays usable
        if (steps.length) setSteps((s) => s.slice(0, -1));
      })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [id, steps, offset]);

  const add = useCallback((step: PrepareStep) => { setSteps((s) => [...s, step]); setUndone([]); }, []);
  const undo = () => { const last = steps.at(-1); if (last) { setSteps(steps.slice(0, -1)); setUndone([...undone, last]); } };
  const redo = () => { const next = undone.at(-1); if (next) { setUndone(undone.slice(0, -1)); setSteps([...steps, next]); } };
  const commit = () => {
    if (!editing || !page) return;
    const before = page.rows[editing.row - page.offset]?.[editing.column];
    if (String(before ?? "") !== editing.value) add({ op: "set_cell", row: editing.row, column: editing.column, value: editing.value });
    setEditing(null);
  };
  const save = async () => {
    setBusy(true);
    try {
      await api.savePrepared({ id, steps, name: saveAs, format });
      navigate("/data?tab=datasets");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };
  const columns = page?.columns.map((c) => c.name) ?? [];

  return (
    <div className="de">
      <div className="de-bar">
        <Link className="icon-btn" to="/data" aria-label="Back to Data"><ArrowLeft size={16} /></Link>
        <strong>{name}</strong>
        <span className="faint">{page ? `${page.count.toLocaleString()} rows · ${columns.length} columns` : "Opening…"}</span>
        {busy && <LoaderCircle size={14} className="spin" />}
        <span className="spacer" />
        <button className="icon-btn" aria-label="Undo" title="Undo" disabled={!steps.length} onClick={undo}><Undo2 size={15} /></button>
        <button className="icon-btn" aria-label="Redo" title="Redo" disabled={!undone.length} onClick={redo}><Redo2 size={15} /></button>
        <input className="input" aria-label="Name of the new version" value={saveAs} onChange={(e) => setSaveAs(e.target.value)} style={{ width: 220 }} />
        <select className="as-select" aria-label="Format" value={format} onChange={(e) => setFormat(e.target.value)}>
          <option value="csv">CSV</option><option value="xlsx">Excel</option><option value="parquet">Parquet</option><option value="json">JSON</option>
        </select>
        <button className="btn primary" disabled={busy || !steps.length} onClick={() => void save()}><Save size={14} /> Save as new version</button>
      </div>
      <div className="de-bar">
        <button className="btn small" onClick={() => setTool("filter")}>Filter rows</button>
        <button className="btn small" onClick={() => setTool("keep")}>Keep rows</button>
        <button className="btn small" onClick={() => setTool("column")}>Change column</button>
        <button className="btn small" onClick={() => setTool("add")}>New column</button>
        <button className="btn small" onClick={() => setTool("dedupe")}>Duplicates and empties</button>
        <button className="btn small" disabled={!picked.size} onClick={() => add({ op: "delete_rows", rows: [...picked] })}>
          <Trash2 size={13} /> Delete selected{picked.size ? ` (${picked.size})` : ""}
        </button>
        <span className="faint" style={{ fontSize: 12.5 }}>Double-click a cell to edit it.</span>
      </div>
      {error && <div className="notice error" style={{ margin: "8px 14px" }}>{error}</div>}
      <div className="de-body">
        <div className="de-main">
          <Tools tool={tool} columns={columns} rows={page?.count ?? 0} add={add} close={() => setTool(null)} />
          {page && (
            <table className="table de-table">
              <thead>
                <tr>
                  <th className="num">#</th>
                  {page.columns.map((c) => (
                    <th key={c.name} title={`${c.type} · ${c.missing} empty`}>
                      {c.name}<span className="de-type">{c.type}{c.missing ? ` · ${c.missing} empty` : ""}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {page.rows.map((r, i) => {
                  const row = page.offset + i;
                  return (
                    <tr key={row} className={picked.has(row) ? "selected" : ""}>
                      <td className="num de-num" onClick={() => setPicked((p) => { const n = new Set(p); if (!n.delete(row)) n.add(row); return n; })}>
                        <label><input type="checkbox" aria-label={`Select row ${row + 1}`} checked={picked.has(row)} readOnly /> {row + 1}</label>
                      </td>
                      {columns.map((c) => (
                        <td key={c} onDoubleClick={() => setEditing({ row, column: c, value: String(r[c] ?? "") })}>
                          {editing && editing.row === row && editing.column === c ? (
                            <input className="de-input" autoFocus aria-label={`${c}, row ${row + 1}`} value={editing.value}
                              onChange={(e) => setEditing({ ...editing, value: e.target.value })} onBlur={commit}
                              onKeyDown={(e) => { if (e.key === "Enter") commit(); if (e.key === "Escape") setEditing(null); }} />
                          ) : r[c] == null ? <span className="faint">empty</span> : String(r[c])}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
        <aside className="de-steps" aria-label="Steps">
          <h3>Steps</h3>
          {!steps.length && <p className="faint">No changes yet. The original stays as it is: saving makes a new version.</p>}
          <ol>
            {steps.map((s, i) => (
              <li key={i}>
                <span>{describeStep(s)}</span>
                <button className="icon-btn" aria-label={`Remove step ${i + 1}`} onClick={() => setSteps(steps.filter((_, j) => j !== i))}><X size={13} /></button>
              </li>
            ))}
          </ol>
        </aside>
      </div>
      {page && page.count > PAGE && (
        <div className="de-bar de-foot">
          <button className="icon-btn" aria-label="Previous rows" disabled={!page.offset} onClick={() => setOffset(Math.max(0, page.offset - PAGE))}><ChevronLeft size={15} /></button>
          <span className="faint">Rows {(page.offset + 1).toLocaleString()} to {(page.offset + page.rows.length).toLocaleString()} of {page.count.toLocaleString()}</span>
          <button className="icon-btn" aria-label="Next rows" disabled={page.offset + PAGE >= page.count} onClick={() => setOffset(page.offset + PAGE)}><ChevronRight size={15} /></button>
        </div>
      )}
    </div>
  );
}
