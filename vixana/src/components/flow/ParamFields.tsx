import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { api, type AutomationRow, type Credential, type ExperimentModel, type NodeSpec, type ParamSpec } from "../../lib/api";
import { bestExperiment, visible } from "../../lib/flow";
import { METRIC_LABELS, fmt } from "../../lib/format";
import { DRAG_TYPE } from "./DataView";

const OPS = ["is equal to", "is not equal to", "contains", "does not contain", "starts with", "ends with", "matches regex",
  "is greater than", "is greater or equal", "is less than", "is less or equal", "is empty", "is not empty", "is true",
  "is false", "exists", "does not exist"];
const UNARY = new Set(["is empty", "is not empty", "is true", "is false", "exists", "does not exist"]);
type Row = Record<string, unknown>;

/** A text input that takes a dragged field from the input panel as a {{ $json… }} expression at the cursor. */
export function ExprInput({ value, onChange, placeholder, multiline, mono, rows, ariaLabel, type = "text" }: {
  value: string; onChange: (v: string) => void; placeholder?: string; multiline?: boolean; mono?: boolean; rows?: number;
  ariaLabel?: string; type?: string;
}) {
  const [over, setOver] = useState(false);
  const isExpr = value.includes("{{");
  const props = {
    value, placeholder, "aria-label": ariaLabel, spellCheck: false,
    className: `input${mono || isExpr ? " mono" : ""}${isExpr ? " expr" : ""}${over ? " drop" : ""}`,
    onDragOver: (e: React.DragEvent) => { if (e.dataTransfer.types.includes(DRAG_TYPE)) { e.preventDefault(); setOver(true); } },
    onDragLeave: () => setOver(false),
    onDrop: (e: React.DragEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      const expr = e.dataTransfer.getData(DRAG_TYPE);
      setOver(false);
      if (!expr) return;
      e.preventDefault();
      const el = e.currentTarget;
      const at = el.selectionStart ?? value.length;
      onChange(value.slice(0, at) + expr + value.slice(el.selectionEnd ?? at));
    },
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange(e.target.value),
  };
  return multiline ? <textarea {...props} rows={rows ?? 4} /> : <input {...props} type={type} />;
}

function ListEditor<T extends Row>({ rows, blank, onChange, render, addLabel }: {
  rows: T[]; blank: T; onChange: (rows: T[]) => void; addLabel: string;
  render: (row: T, set: (patch: Partial<T>) => void) => ReactNode;
}) {
  return (
    <div className="pf-list">
      {rows.map((row, i) => (
        <div className="pf-row" key={i}>
          <div className="pf-row-main">{render(row, (patch) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r))))}</div>
          <button className="icon-btn" aria-label="Remove" title="Remove" onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 size={13} /></button>
        </div>
      ))}
      <button className="btn small quiet pf-add" onClick={() => onChange([...rows, { ...blank }])}><Plus size={13} /> {addLabel}</button>
    </div>
  );
}

const asRows = <T extends Row>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);
const str = (v: unknown) => (v === null || v === undefined ? "" : typeof v === "string" ? v : JSON.stringify(v));

export function ModelPicker({ value, models, onChange }: { value: string; models: ExperimentModel[]; onChange: (runId: string) => void }) {
  const current = models.find((m) => m.run_id === value);
  const targets = [...new Set(models.map((m) => m.target))];
  const [target, setTarget] = useState(current?.target ?? models[0]?.target ?? "");
  useEffect(() => { if (current) setTarget(current.target); }, [current]);
  if (!models.length)
    return <div className="notice">No finished experiments yet. Train a model in <Link to="/automl/create">Experiments</Link>, then pick it here.</div>;
  const pool = models.filter((m) => m.target === target);
  const best = bestExperiment(models, target);
  return (
    <>
      <div className="field">
        <label>Predicts</label>
        <select className="input" value={target} onChange={(e) => {
          setTarget(e.target.value);
          const b = bestExperiment(models, e.target.value);
          if (b) onChange(b.run_id);
        }}>{targets.map((t) => <option key={t} value={t}>{t}</option>)}</select>
      </div>
      <div className="field">
        <label>Experiment</label>
        <select className="input" value={value} onChange={(e) => onChange(e.target.value)} aria-label="Experiment">
          {!current && <option value="">Choose…</option>}
          {pool.map((m) => <option key={m.run_id} value={m.run_id}>{m.run_id === best?.run_id ? "★ " : ""}{m.name} · {METRIC_LABELS[m.metric] ?? m.metric} {fmt(m.score)}</option>)}
        </select>
        {current && <span className="hint">{current.system} · {current.task_type.toLowerCase()} · trained on {current.dataset}</span>}
        {best && current && current.run_id !== best.run_id && (
          <button className="btn small quiet" style={{ marginTop: 6 }} onClick={() => onChange(best.run_id)}>Use the best ({best.name})</button>
        )}
      </div>
    </>
  );
}

const CRED_FIELDS: Record<string, string[]> = {
  smtp: ["host", "port", "user", "password"], bearer: ["token"], header: ["name", "value"], basic: ["user", "password"],
};

function CredentialPicker({ value, types, onChange }: { value: string; types: string[]; onChange: (v: string) => void }) {
  const [list, setList] = useState<Credential[]>([]);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState(types[0] ?? "bearer");
  const [data, setData] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const load = () => api.credentials().then((r) => setList(r.credentials)).catch(() => undefined);
  useEffect(() => { void load(); }, []);
  const pool = list.filter((c) => !types.length || types.includes(c.type));
  return (
    <div className="pf-cred">
      <div className="row" style={{ gap: 6 }}>
        <select className="input" style={{ flex: 1 }} value={value} onChange={(e) => (e.target.value === "__new" ? setAdding(true) : onChange(e.target.value))}>
          <option value="">None</option>
          {pool.map((c) => <option key={c.name} value={c.name}>{c.name} ({c.type})</option>)}
          <option value="__new">+ New credential…</option>
        </select>
      </div>
      {adding && (
        <div className="pf-cred-new">
          <input className="input" placeholder="Name, e.g. My SMTP" value={name} onChange={(e) => setName(e.target.value)} />
          <select className="input" value={type} onChange={(e) => setType(e.target.value)}>{types.map((t) => <option key={t}>{t}</option>)}</select>
          {CRED_FIELDS[type].map((f) => (
            <input key={f} className="input" placeholder={f} autoComplete="off"
              type={/password|token|value/.test(f) ? "password" : "text"} value={data[f] ?? ""}
              onChange={(e) => setData({ ...data, [f]: e.target.value })} />
          ))}
          {error && <span className="bad-text">{error}</span>}
          <div className="row" style={{ gap: 6 }}>
            <button className="btn small primary" onClick={() => void api.saveCredential(name, type, data).then(async () => {
              await load();
              onChange(name);
              setAdding(false);
              setData({});
            }).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)))}>Save credential</button>
            <button className="btn small quiet" onClick={() => setAdding(false)}>Cancel</button>
          </div>
          <span className="hint">Kept on this computer only; never shown again.</span>
        </div>
      )}
    </div>
  );
}

function WorkflowPicker({ value, onChange, self }: { value: string; onChange: (v: string) => void; self: string }) {
  const [list, setList] = useState<AutomationRow[]>([]);
  useEffect(() => { void api.automations().then((r) => setList(r.automations)).catch(() => undefined); }, []);
  return (
    <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose an automation…</option>
      {list.filter((a) => a.id !== self).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
    </select>
  );
}

/** One parameter of a node, drawn by its kind. */
export function ParamField({ spec, param, params, models, onChange, selfId }: {
  spec: NodeSpec; param: ParamSpec; params: Record<string, unknown>; models: ExperimentModel[];
  onChange: (key: string, value: unknown) => void; selfId: string;
}) {
  if (!visible(param, params, spec)) return null;
  const value = params[param.key] ?? param.default;
  const set = (v: unknown) => onChange(param.key, v);
  let control: ReactNode;
  switch (param.kind) {
    case "model":
      return <ModelPicker value={String(value ?? "")} models={models} onChange={set} />;
    case "bool":
      return (
        <label className="pf-toggle">
          <input type="checkbox" checked={Boolean(value)} onChange={(e) => set(e.target.checked)} />
          <span className="pf-switch" aria-hidden />
          <span>{param.label}</span>
        </label>
      );
    case "select":
      control = <select className="input" value={str(value)} onChange={(e) => set(e.target.value)}>{(param.options ?? []).map((o) => <option key={o}>{o}</option>)}</select>;
      break;
    case "integer":
    case "number":
      control = <ExprInput value={str(value)} onChange={(v) => set(v === "" ? null : v.includes("{{") ? v : Number(v))} />;
      break;
    case "textarea":
    case "json":
    case "code":
      control = <ExprInput multiline mono={param.kind !== "textarea"} rows={param.kind === "code" ? 12 : 4} value={str(value)} onChange={set} />;
      break;
    case "conditions":
    case "rules":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ left: "", operator: "is equal to", right: "", ...(param.kind === "rules" ? { output: "" } : {}) }}
          onChange={set} addLabel={param.kind === "rules" ? "Add rule" : "Add condition"}
          render={(row, patch) => (
            <div className="pf-cond">
              <ExprInput value={str(row.left)} onChange={(v) => patch({ left: v })} placeholder="value (drag a field here)" />
              <select className="input" value={String(row.operator ?? "is equal to")} onChange={(e) => patch({ operator: e.target.value })}>{OPS.map((o) => <option key={o}>{o}</option>)}</select>
              {!UNARY.has(String(row.operator)) && <ExprInput value={str(row.right)} onChange={(v) => patch({ right: v })} placeholder="compared with" />}
              {param.kind === "rules" && <input className="input" value={str(row.output)} placeholder="output name" onChange={(e) => patch({ output: e.target.value })} />}
            </div>
          )} />
      );
      break;
    case "assignments":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ name: "", value: "", type: "auto" }} onChange={set} addLabel="Add field"
          render={(row, patch) => (
            <div className="pf-assign">
              <input className="input" value={str(row.name)} placeholder="name (a.b for nested)" onChange={(e) => patch({ name: e.target.value })} />
              <select className="input" value={String(row.type ?? "auto")} onChange={(e) => patch({ type: e.target.value })}>{["auto", "text", "number", "boolean", "json"].map((o) => <option key={o}>{o}</option>)}</select>
              <ExprInput value={str(row.value)} onChange={(v) => patch({ value: v })} placeholder="value or {{ expression }}" />
            </div>
          )} />
      );
      break;
    case "keyvalues":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ key: "", value: "" }} onChange={set} addLabel="Add"
          render={(row, patch) => (
            <div className="pf-kv">
              <input className="input" value={str(row.key)} placeholder="name" onChange={(e) => patch({ key: e.target.value })} />
              <ExprInput value={str(row.value)} onChange={(v) => patch({ value: v })} placeholder="value" />
            </div>
          )} />
      );
      break;
    case "aggregations":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ aggregation: "count", field: "" }} onChange={set} addLabel="Add aggregation"
          render={(row, patch) => (
            <div className="pf-kv">
              <select className="input" value={String(row.aggregation ?? "count")} onChange={(e) => patch({ aggregation: e.target.value })}>
                {["count", "count unique", "sum", "average", "min", "max", "concatenate", "append"].map((o) => <option key={o}>{o}</option>)}
              </select>
              <input className="input" value={str(row.field)} placeholder="field" onChange={(e) => patch({ field: e.target.value })} />
            </div>
          )} />
      );
      break;
    case "sortfields":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ field: "", order: "ascending" }} onChange={set} addLabel="Add field"
          render={(row, patch) => (
            <div className="pf-kv">
              <input className="input" value={str(row.field)} placeholder="field" onChange={(e) => patch({ field: e.target.value })} />
              <select className="input" value={String(row.order ?? "ascending")} onChange={(e) => patch({ order: e.target.value })}>{["ascending", "descending"].map((o) => <option key={o}>{o}</option>)}</select>
            </div>
          )} />
      );
      break;
    case "formfields":
      control = (
        <ListEditor rows={asRows<Row>(value)} blank={{ label: "", name: "", type: "text", required: false }} onChange={set} addLabel="Add field"
          render={(row, patch) => (
            <div className="pf-form">
              <input className="input" value={str(row.label)} placeholder="label" onChange={(e) => patch({ label: e.target.value, name: str(row.name) || e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, "_") })} />
              <select className="input" value={String(row.type ?? "text")} onChange={(e) => patch({ type: e.target.value })}>{["text", "email", "number", "date", "textarea", "password"].map((o) => <option key={o}>{o}</option>)}</select>
              <label className="check-row" style={{ margin: 0 }}><input type="checkbox" checked={Boolean(row.required)} onChange={(e) => patch({ required: e.target.checked })} /> required</label>
            </div>
          )} />
      );
      break;
    case "credential":
      control = <CredentialPicker value={str(value)} types={param.credential_types ?? []} onChange={set} />;
      break;
    case "workflow":
      control = <WorkflowPicker value={str(value)} onChange={set} self={selfId} />;
      break;
    default:
      control = <ExprInput value={str(value)} onChange={(v) => set(v)} placeholder={param.placeholder} mono={param.kind === "path" || param.kind === "expression"} type={param.kind === "time" ? "time" : "text"} />;
  }
  return (
    <div className="field">
      <label>{param.label}{param.required && <span className="req"> *</span>}</label>
      {control}
      {param.help && <span className="hint">{param.help}</span>}
    </div>
  );
}
