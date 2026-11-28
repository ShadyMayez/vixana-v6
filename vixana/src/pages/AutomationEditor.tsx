import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Check, ChevronLeft, CircleAlert, Copy, Maximize2, Play, Sparkles, Trash2, X, ZoomIn, ZoomOut } from "lucide-react";
import {
  api, webhookUrl, type Automation, type ExperimentModel, type FlowEdge, type FlowNode, type NodeRun, type NodeSpec,
  type ParamSpec, type RunRecord, type RunSummary,
} from "../lib/api";
import {
  NODE_H, NODE_W, bestExperiment, connect, edgePath, isTrigger, makeNode, portPoint, removeNode, visible,
  type Point, type Specs,
} from "../lib/flow";
import { METRIC_LABELS, fmt } from "../lib/format";
import { FlowIcon } from "../components/FlowIcon";
import { AssistantPanel } from "../components/AssistantPanel";

type Selection = { kind: "node" | "edge"; id: string } | null;
type View = { x: number; y: number; z: number };

const EDGE_BOX = 6000;
const GROUP_ORDER = ["Triggers", "Data", "Transform", "Logic", "Models", "Output"];
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

function fileName(path: unknown): string {
  const text = String(path ?? "").trim();
  return text ? text.split(/[\\/]/).pop()! : "";
}

/** One line under a node's name: what it is set to do. */
function subtitle(node: FlowNode, spec: NodeSpec | undefined, models: ExperimentModel[]): string {
  const p = node.params;
  switch (node.type) {
    case "trigger.schedule":
      return (p.mode ?? "interval") === "daily" ? `Daily at ${p.at ?? "08:00"}` : `Every ${p.minutes ?? 60} min`;
    case "trigger.folder":
      return p.folder ? `${fileName(p.folder)}/${p.pattern ?? "*.csv"}` : "Choose a folder";
    case "data.read":
      return fileName(p.path) || "The file that started the run";
    case "output.write":
      return fileName(p.path) || "Choose a file";
    case "data.http":
    case "output.http":
      try { return p.url ? new URL(String(p.url)).host : "Set a URL"; } catch { return "Set a URL"; }
    case "transform.filter":
    case "logic.condition":
      return p.column ? `${p.column} ${p.operator ?? ">"} ${p.value ?? ""}`.trim() : "Set a condition";
    case "transform.formula":
      return p.column ? `${p.column} = ${p.expression || "…"}` : "Set a formula";
    case "transform.merge":
      return `${p.mode ?? "stack"}${p.mode === "join" && p.key ? ` on ${p.key}` : ""}`;
    case "model.predict": {
      if (p.source === "file") return fileName(p.file) || "Choose a model file";
      const m = models.find((x) => x.run_id === p.run_id);
      return m ? `${m.name} → ${m.target}` : "Choose an experiment";
    }
    default:
      return spec?.description.split(".")[0] ?? "";
  }
}

function statusLine(run: NodeRun | undefined): ReactNode {
  if (!run || run.status === "waiting") return null;
  if (run.status === "running") return <span>Running…</span>;
  if (run.status === "error") return <span className="bad">Failed</span>;
  if (run.status === "blocked") return <span>Not run</span>;
  if (run.status === "skipped") return <span>No rows</span>;
  return <span><Check size={11} strokeWidth={2.2} /> {run.rows_out ?? 0} rows · {fmt(run.seconds ?? 0, 2)} s</span>;
}

// ------------------------------------------------------------------------------------------------ canvas
function Canvas({
  nodes, edges, specs, models, selected, run, onNodes, onEdges, onSelect, onAdd, onError,
}: {
  nodes: FlowNode[];
  edges: FlowEdge[];
  specs: Specs;
  models: ExperimentModel[];
  selected: Selection;
  run: RunRecord | null;
  onNodes: (nodes: FlowNode[]) => void;
  onEdges: (edges: FlowEdge[]) => void;
  onSelect: (s: Selection) => void;
  onAdd: (type: string, at: Point) => void;
  onError: (text: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 40, y: 40, z: 1 });
  const [wire, setWire] = useState<{ from: Point; to: Point } | null>(null);
  const drag = useRef<
    | { kind: "pan"; sx: number; sy: number; vx: number; vy: number }
    | { kind: "node"; id: string; dx: number; dy: number; moved: boolean }
    | { kind: "wire"; source: string; port: string; from: Point }
    | null
  >(null);
  const fitted = useRef(false);

  const toWorld = useCallback((cx: number, cy: number): Point => {
    const rect = ref.current?.getBoundingClientRect() ?? { left: 0, top: 0 };
    return { x: (cx - rect.left - view.x) / view.z, y: (cy - rect.top - view.y) / view.z };
  }, [view]);

  const fit = useCallback(() => {
    const el = ref.current;
    if (!el || !nodes.length) return;
    const minX = Math.min(...nodes.map((n) => n.x)), maxX = Math.max(...nodes.map((n) => n.x + NODE_W));
    const minY = Math.min(...nodes.map((n) => n.y)), maxY = Math.max(...nodes.map((n) => n.y + NODE_H + 24));
    const w = el.clientWidth || 900, h = el.clientHeight || 600;
    const z = clamp(Math.min((w - 120) / (maxX - minX || 1), (h - 120) / (maxY - minY || 1)), 0.45, 1.1);
    setView({ z, x: (w - (maxX - minX) * z) / 2 - minX * z, y: (h - (maxY - minY) * z) / 2 - minY * z });
  }, [nodes]);

  useEffect(() => {
    if (!fitted.current && nodes.length) {
      fitted.current = true;
      fit();
    }
  }, [nodes.length, fit]);

  // wheel zoom around the cursor (a non-passive listener, so the page itself does not scroll)
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left, cy = e.clientY - rect.top;
      setView((v) => {
        const z = clamp(v.z * Math.exp(-e.deltaY * 0.0015), 0.35, 1.8);
        return { z, x: cx - ((cx - v.x) * z) / v.z, y: cy - ((cy - v.y) * z) / v.z };
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const zoomBy = (factor: number) => {
    const el = ref.current;
    const cx = (el?.clientWidth ?? 800) / 2, cy = (el?.clientHeight ?? 600) / 2;
    setView((v) => {
      const z = clamp(v.z * factor, 0.35, 1.8);
      return { z, x: cx - ((cx - v.x) * z) / v.z, y: cy - ((cy - v.y) * z) / v.z };
    });
  };

  function capture(e: ReactPointerEvent) {
    try { ref.current?.setPointerCapture(e.pointerId); } catch { /* not supported */ }
  }

  function onBackgroundDown(e: ReactPointerEvent) {
    if (e.button !== 0) return;
    drag.current = { kind: "pan", sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y };
    onSelect(null);
    capture(e);
  }

  function onNodeDown(e: ReactPointerEvent, node: FlowNode) {
    if (e.button !== 0) return;
    e.stopPropagation();
    const p = toWorld(e.clientX, e.clientY);
    drag.current = { kind: "node", id: node.id, dx: p.x - node.x, dy: p.y - node.y, moved: false };
    onSelect({ kind: "node", id: node.id });
    capture(e);
  }

  function onPortDown(e: ReactPointerEvent, node: FlowNode, port: string) {
    if (e.button !== 0) return;
    e.stopPropagation();
    const from = portPoint(node, specs[node.type], "out", port);
    drag.current = { kind: "wire", source: node.id, port, from };
    setWire({ from, to: from });
    capture(e);
  }

  function onMove(e: ReactPointerEvent) {
    const d = drag.current;
    if (!d) return;
    if (d.kind === "pan") {
      setView((v) => ({ ...v, x: d.vx + e.clientX - d.sx, y: d.vy + e.clientY - d.sy }));
    } else if (d.kind === "node") {
      const p = toWorld(e.clientX, e.clientY);
      d.moved = true;
      onNodes(nodes.map((n) => (n.id === d.id ? { ...n, x: Math.round(p.x - d.dx), y: Math.round(p.y - d.dy) } : n)));
    } else {
      setWire({ from: d.from, to: toWorld(e.clientX, e.clientY) });
    }
  }

  function onUp(e: ReactPointerEvent) {
    const d = drag.current;
    drag.current = null;
    if (d?.kind !== "wire") return;
    setWire(null);
    const hit = document.elementFromPoint(e.clientX, e.clientY) as HTMLElement | null;
    const portEl = hit?.closest<HTMLElement>("[data-in-port]");
    const nodeEl = portEl ?? hit?.closest<HTMLElement>("[data-node]");
    const target = nodeEl?.dataset.node;
    if (!target || target === d.source) return;
    const result = connect(edges, nodes, specs, d.source, d.port, target, portEl?.dataset.inPort);
    if ("error" in result) onError(result.error);
    else onEdges(result.edges);
  }

  const byId = useMemo(() => Object.fromEntries(nodes.map((n) => [n.id, n])), [nodes]);
  const live = run?.status === "running";
  const grid = 22 * view.z;

  return (
    <div
      ref={ref}
      className="flow-canvas"
      style={{ backgroundSize: `${grid}px ${grid}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
      onPointerDown={onBackgroundDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={() => { drag.current = null; setWire(null); }}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("application/x-vixana-node")) e.preventDefault(); }}
      onDrop={(e) => {
        const type = e.dataTransfer.getData("application/x-vixana-node");
        if (!type) return;
        e.preventDefault();
        const p = toWorld(e.clientX, e.clientY);
        onAdd(type, { x: p.x - NODE_W / 2, y: p.y - NODE_H / 2 });
      }}
      role="application"
      aria-label="Automation canvas"
    >
      <div className="flow-world" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})` }}>
        {/* a large box around the origin, so connections far from it still receive clicks */}
        <svg className="flow-edges" width={EDGE_BOX * 2} height={EDGE_BOX * 2} aria-hidden>
          <g transform={`translate(${EDGE_BOX} ${EDGE_BOX})`}>
          {edges.map((edge) => {
            const a = byId[edge.source], b = byId[edge.target];
            if (!a || !b) return null;
            const spec = specs[b.type];
            const d = edgePath(portPoint(a, specs[a.type], "out", edge.port),
              portPoint(b, spec, "in", edge.target_port || spec?.inputs[0] || "in"));
            const isSel = selected?.kind === "edge" && selected.id === edge.id;
            const flowing = live && run?.nodes[edge.source]?.status === "success" && run?.nodes[edge.target]?.status === "running";
            return (
              <g key={edge.id}>
                <path d={d} className="flow-edge-hit"
                  onPointerDown={(e) => { e.stopPropagation(); onSelect({ kind: "edge", id: edge.id }); }} />
                <path d={d} className={`flow-edge${isSel ? " selected" : ""}${flowing ? " flowing" : ""}`} />
              </g>
            );
          })}
          {wire && <path d={edgePath(wire.from, wire.to)} className="flow-edge drafting" />}
          </g>
        </svg>
        {nodes.map((node) => {
          const spec = specs[node.type];
          const status = run?.nodes[node.id];
          const isSel = selected?.kind === "node" && selected.id === node.id;
          const classes = ["flow-node", isTrigger(node.type) ? "trigger" : "", node.type === "model.predict" ? "model" : "",
            isSel ? "selected" : "", status ? `st-${status.status}` : ""].filter(Boolean).join(" ");
          return (
            <div key={node.id} className={classes} data-node={node.id} style={{ left: node.x, top: node.y, width: NODE_W, height: NODE_H }}
              onPointerDown={(e) => onNodeDown(e, node)} title={status?.error ?? undefined}>
              <span className="flow-node-icon"><FlowIcon name={spec?.icon ?? ""} /></span>
              <span className="flow-node-text">
                <strong>{node.name || spec?.label}</strong>
                <span>{subtitle(node, spec, models)}</span>
              </span>
              {(spec?.inputs ?? []).map((port) => {
                const y = portPoint(node, spec, "in", port).y - node.y;
                return (
                  <span key={`in-${port}`} className="flow-port in" data-in-port={port} data-node={node.id} style={{ top: y }}>
                    {spec.inputs.length > 1 && <em>{port}</em>}
                  </span>
                );
              })}
              {(spec?.outputs ?? []).map((port) => {
                const y = portPoint(node, spec, "out", port).y - node.y;
                return (
                  <span key={`out-${port}`} className="flow-port out" style={{ top: y }} onPointerDown={(e) => onPortDown(e, node, port)}
                    aria-label={`Connect from ${port}`}>
                    {port !== "main" && <em>{port}</em>}
                  </span>
                );
              })}
              {status && status.status !== "waiting" && <div className={`flow-node-status ${status.status}`}>{statusLine(status)}</div>}
            </div>
          );
        })}
      </div>
      <div className="flow-zoom">
        <button className="icon-btn" aria-label="Zoom in" onClick={() => zoomBy(1.2)} onPointerDown={(e) => e.stopPropagation()}><ZoomIn size={15} /></button>
        <button className="icon-btn" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.2)} onPointerDown={(e) => e.stopPropagation()}><ZoomOut size={15} /></button>
        <button className="icon-btn" aria-label="Fit to view" onClick={fit} onPointerDown={(e) => e.stopPropagation()}><Maximize2 size={15} /></button>
      </div>
      {!nodes.length && <div className="flow-hint">Drag a step here from the list on the left.</div>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ inspector
function ModelPicker({ value, models, onChange }: { value: string; models: ExperimentModel[]; onChange: (runId: string) => void }) {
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
        <label htmlFor="mp-target">Predicts</label>
        <select id="mp-target" className="input" value={target} onChange={(e) => {
          setTarget(e.target.value);
          const b = bestExperiment(models, e.target.value);
          if (b) onChange(b.run_id);
        }}>
          {targets.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="mp-run">Experiment</label>
        <select id="mp-run" className="input" value={value} onChange={(e) => onChange(e.target.value)}>
          {!current && <option value="">Choose…</option>}
          {pool.map((m) => (
            <option key={m.run_id} value={m.run_id}>
              {m.run_id === best?.run_id ? "★ " : ""}{m.name} · {METRIC_LABELS[m.metric] ?? m.metric} {fmt(m.score)}
            </option>
          ))}
        </select>
        {current && (
          <span className="hint">
            {current.system} · {current.task_type.toLowerCase()} · trained on {current.dataset}
            {current.run_id === best?.run_id ? " · the best for this target" : ""}
          </span>
        )}
        {best && value !== best.run_id && <button className="btn small quiet" style={{ alignSelf: "flex-start" }} onClick={() => onChange(best.run_id)}>Use the best ({best.name})</button>}
      </div>
    </>
  );
}

function ParamField({ spec, param, params, models, filesDir, onChange, nodeName }: {
  spec: NodeSpec; param: ParamSpec; params: Record<string, unknown>; models: ExperimentModel[]; filesDir: string | null;
  onChange: (key: string, value: unknown) => void; nodeName: string;
}) {
  const [jsonError, setJsonError] = useState<string | null>(null);
  if (!visible(param, params, spec)) return null;
  const id = `p-${param.key}`;
  const value = params[param.key] ?? param.default;
  if (param.kind === "model") return <ModelPicker value={String(value ?? "")} models={models} onChange={(v) => onChange(param.key, v)} />;
  if (param.kind === "bool")
    return (
      <label className="check-row">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(param.key, e.target.checked)} />
        <span>{param.label}</span>
      </label>
    );
  let control: ReactNode;
  if (param.kind === "select") {
    control = (
      <select id={id} className="input" value={String(value ?? "")} onChange={(e) => onChange(param.key, e.target.value)}>
        {(param.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    );
  } else if (param.kind === "json") {
    control = (
      <textarea id={id} className="input mono" rows={6} spellCheck={false} value={typeof value === "string" ? value : JSON.stringify(value, null, 2)}
        onChange={(e) => onChange(param.key, e.target.value)}
        onBlur={(e) => { try { JSON.parse(e.target.value || "null"); setJsonError(null); } catch (exc) { setJsonError(message(exc)); } }} />
    );
  } else if (param.kind === "integer" || param.kind === "number") {
    control = (
      <input id={id} className="input" type="number" min={param.min} max={param.max} step={param.kind === "integer" ? 1 : "any"}
        value={value === null || value === undefined ? "" : String(value)}
        onChange={(e) => onChange(param.key, e.target.value === "" ? null : Number(e.target.value))} />
    );
  } else {
    const placeholder = param.key === "prefix" ? `${nodeName.toLowerCase().replace(/[^0-9a-z]+/g, "_").replace(/^_|_$/g, "")}_` : param.placeholder;
    control = (
      <input id={id} className={`input${param.kind === "expression" || param.kind === "path" ? " mono" : ""}`}
        type={param.kind === "time" ? "time" : "text"} spellCheck={false} value={value === null || value === undefined ? "" : String(value)}
        placeholder={placeholder ?? ""} onChange={(e) => onChange(param.key, param.key === "prefix" && e.target.value === "" ? null : e.target.value)} />
    );
  }
  return (
    <div className="field">
      <label htmlFor={id}>{param.label}{param.required ? "" : ""}</label>
      {control}
      {jsonError && <span className="hint bad">Not valid JSON: {jsonError}</span>}
      {param.help && <span className="hint">{param.help}</span>}
      {param.kind === "path" && filesDir && <span className="hint">A name without a folder goes in {filesDir}</span>}
    </div>
  );
}

function CopyLine({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="copy-line">
      <code>{text}</code>
      <button className="icon-btn" aria-label="Copy" onClick={() => void navigator.clipboard?.writeText(text).then(() => { setDone(true); window.setTimeout(() => setDone(false), 1400); })}>
        {done ? <Check size={14} /> : <Copy size={14} />}
      </button>
    </div>
  );
}

function Inspector({ flow, selected, specs, models, filesDir, run, onNode, onDelete, onFlow }: {
  flow: Automation; selected: Selection; specs: Specs; models: ExperimentModel[]; filesDir: string | null; run: RunRecord | null;
  onNode: (node: FlowNode) => void; onDelete: () => void; onFlow: (patch: Partial<Automation>) => void;
}) {
  const node = selected?.kind === "node" ? flow.nodes.find((n) => n.id === selected.id) : undefined;
  if (selected?.kind === "edge")
    return (
      <aside className="flow-inspector">
        <h2>Connection</h2>
        <p className="muted">Rows flow along it from left to right.</p>
        <button className="btn danger" onClick={onDelete}><Trash2 size={14} /> Remove connection</button>
      </aside>
    );
  if (!node) {
    const trigger = flow.nodes.find((n) => isTrigger(n.type));
    return (
      <aside className="flow-inspector">
        <h2>This automation</h2>
        <div className="field">
          <label htmlFor="flow-desc">Notes</label>
          <textarea id="flow-desc" className="input" rows={3} value={flow.description} placeholder="What it is for"
            onChange={(e) => onFlow({ description: e.target.value })} />
        </div>
        <dl className="kv narrow">
          <dt>Starts</dt><dd>{trigger ? specs[trigger.type]?.description : "Add a trigger"}</dd>
          <dt>Steps</dt><dd>{flow.nodes.length}</dd>
          <dt>Runs</dt><dd>{flow.active ? "On its own (it is on)" : "Only when you press Run"}</dd>
        </dl>
        {trigger?.type === "trigger.webhook" && <><h3 style={{ marginTop: 18 }}>Webhook address</h3><CopyLine text={webhookUrl(flow)} /></>}
        <div className="flow-tips">
          <p>Drag steps in from the left. Drag from a step's right-hand dot to another step to connect them.</p>
          <p>Select a step to set it up. Delete removes the selected step or connection. Ctrl+S saves.</p>
        </div>
      </aside>
    );
  }
  const spec = specs[node.type];
  const result = run?.nodes[node.id];
  const setParam = (key: string, value: unknown) => onNode({ ...node, params: { ...node.params, [key]: value } });
  return (
    <aside className="flow-inspector">
      <div className="row" style={{ marginBottom: 6 }}>
        <span className={`flow-chip${node.type === "model.predict" ? " model" : ""}`}><FlowIcon name={spec?.icon ?? ""} /></span>
        <span className="faint">{spec?.group} · {spec?.label}</span>
        <span className="spacer" />
        <button className="icon-btn" aria-label="Delete step" title="Delete step" onClick={onDelete}><Trash2 size={15} /></button>
      </div>
      <input className="inspector-name" value={node.name} aria-label="Step name" onChange={(e) => onNode({ ...node, name: e.target.value })} />
      <p className="muted inspector-desc">{spec?.description}</p>
      {spec?.params.map((p) => (
        <ParamField key={p.key} spec={spec} param={p} params={node.params} models={models} filesDir={filesDir} onChange={setParam} nodeName={node.name} />
      ))}
      {node.type === "trigger.webhook" && (
        <>
          <h3>Address</h3>
          <CopyLine text={webhookUrl(flow)} />
          <p className="hint">POST JSON rows from a program on this computer, for example:</p>
          <CopyLine text={`curl -s -X POST -H 'Content-Type: application/json' -d '{"rows":[{…}]}' ${webhookUrl(flow)}`} />
          <p className="hint">{flow.active ? "On: calls start a run." : "Turn the automation on to accept calls."}</p>
          <div className="field">
            <label htmlFor="test-rows">Rows for a test run (JSON)</label>
            <textarea id="test-rows" className="input mono" rows={5} spellCheck={false} value={String(node.params.test_rows ?? "[\n  {}\n]")}
              onChange={(e) => setParam("test_rows", e.target.value)} />
          </div>
        </>
      )}
      {result && result.status !== "waiting" && (
        <div className={`inspector-result ${result.status}`}>
          <strong>{result.status === "success" ? "Last run: done" : result.status === "error" ? "Last run: failed" : `Last run: ${result.status}`}</strong>
          {result.error && <p>{result.error}</p>}
          {result.note && <p>{result.note}</p>}
          {(result.notes ?? []).map((n, i) => <p key={i}>{n}</p>)}
        </div>
      )}
    </aside>
  );
}

// ------------------------------------------------------------------------------------------------ run drawer
function RowsTable({ preview }: { preview: { rows: Record<string, unknown>[]; columns: string[]; count: number } }) {
  if (!preview.columns.length) return <p className="faint" style={{ padding: 14 }}>No columns.</p>;
  const isPred = (c: string) => /(^|_)prediction$|_p_/.test(c);
  const columns = [...preview.columns.filter(isPred), ...preview.columns.filter((c) => !isPred(c))];
  return (
    <div className="flow-rows">
      <table className="table">
        <thead><tr>{columns.map((c) => <th key={c} className={isPred(c) ? "pred" : ""}>{c}</th>)}</tr></thead>
        <tbody>
          {preview.rows.map((row, i) => (
            <tr key={i}>{columns.map((c) => {
              const v = row[c];
              return <td key={c} className={typeof v === "number" ? "num" : ""}>{v === null || v === undefined ? <span className="faint">—</span> : typeof v === "number" ? fmt(v) : String(v)}</td>;
            })}</tr>
          ))}
        </tbody>
      </table>
      {preview.count > preview.rows.length && <p className="faint" style={{ padding: "8px 14px" }}>First {preview.rows.length} of {preview.count} rows.</p>}
    </div>
  );
}

function RunDrawer({ runs, run, node, onPick, onClose }: {
  runs: RunSummary[]; run: RunRecord | null; node: FlowNode | undefined; onPick: (id: string) => void; onClose: () => void;
}) {
  const result = node && run ? run.nodes[node.id] : undefined;
  const ports = Object.keys(result?.outputs ?? {});
  const [port, setPort] = useState<string>("");
  const shown = result?.outputs?.[port] ?? (ports.length ? result?.outputs?.[ports[0]] : undefined);
  return (
    <section className="flow-drawer" aria-label="Runs">
      <div className="flow-drawer-runs">
        <div className="flow-drawer-head"><strong>Runs</strong><span className="spacer" /><button className="icon-btn" aria-label="Hide runs" onClick={onClose}><X size={14} /></button></div>
        {!runs.length ? <p className="faint" style={{ padding: "4px 14px" }}>No runs yet. Press Run.</p> : (
          <ul>
            {runs.map((r) => (
              <li key={r.id}>
                <button className={`run-item${run?.id === r.id ? " active" : ""}`} onClick={() => onPick(r.id)}>
                  <span className={`run-dot ${r.status}`} />
                  <span>{new Date(r.started_at).toLocaleTimeString()}</span>
                  <span className="faint">{r.trigger}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="flow-drawer-body">
        {!run ? <p className="faint pad">Run the automation to see each step's rows here.</p> : run.status === "error" && !node ? (
          <div className="notice error" style={{ margin: 14 }}><CircleAlert size={14} /> {run.error}</div>
        ) : !node ? (
          <p className="faint pad">{run.status === "running" ? "Running…" : `Finished ${run.finished_at ? new Date(run.finished_at).toLocaleTimeString() : ""}${run.source_file ? ` · ${fileName(run.source_file)}` : ""}.`} Select a step to see its rows.</p>
        ) : !result || result.status === "waiting" ? <p className="faint pad">{node.name} has not run in this run.</p>
          : result.status === "error" ? <div className="notice error" style={{ margin: 14 }}>{result.error}</div>
          : result.status !== "success" ? <p className="faint pad">{node.name}: {result.note ?? result.status}.</p>
          : (
            <>
              <div className="flow-drawer-head">
                <strong>{node.name}</strong><span className="faint">{result.rows_out} rows</span>
                {ports.length > 1 && (
                  <span className="seg">
                    {ports.map((p) => <button key={p} className={(port || ports[0]) === p ? "on" : ""} onClick={() => setPort(p)}>{p}</button>)}
                  </span>
                )}
              </div>
              {shown ? <RowsTable preview={shown} /> : <p className="faint pad">This step passes nothing on.</p>}
            </>
          )}
      </div>
    </section>
  );
}

/** Where a step added from the list goes: right of the selected step, else below the others; never on top of one. */
function freeSpot(nodes: FlowNode[], after?: FlowNode): Point {
  if (!nodes.length) return { x: 120, y: 160 };
  const spot = after ? { x: after.x + NODE_W + 60, y: after.y }
    : { x: Math.min(...nodes.map((n) => n.x)), y: Math.max(...nodes.map((n) => n.y)) + NODE_H + 70 };
  while (nodes.some((n) => Math.abs(n.x - spot.x) < NODE_W && Math.abs(n.y - spot.y) < NODE_H + 30)) spot.y += NODE_H + 40;
  return spot;
}

// ------------------------------------------------------------------------------------------------ page
export function AutomationEditor() {
  const { automationId = "" } = useParams();
  const navigate = useNavigate();
  const [catalog, setCatalog] = useState<NodeSpec[]>([]);
  const [models, setModels] = useState<ExperimentModel[]>([]);
  const [filesDir, setFilesDir] = useState<string | null>(null);
  const [flow, setFlow] = useState<Automation | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [selected, setSelected] = useState<Selection>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<RunRecord | null>(null);
  const [drawer, setDrawer] = useState(true);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [assistant, setAssistant] = useState(() => {
    try {
      return localStorage.getItem("vixana.assistant.automation") === "open";
    } catch {
      return false;
    }
  });
  const flowRef = useRef<Automation | null>(null);
  flowRef.current = flow;
  const specs: Specs = useMemo(() => Object.fromEntries(catalog.map((s) => [s.type, s])), [catalog]);

  useEffect(() => {
    let live = true;
    Promise.all([api.automationCatalog(), api.automationModels(), api.automationStatus(), api.automation(automationId), api.automationRuns(automationId)])
      .then(async ([c, m, s, a, r]) => {
        if (!live) return;
        setCatalog(c.nodes);
        setModels(m.models);
        setFilesDir(s.files_dir);
        setFlow(a);
        setRuns(r.runs);
        if (r.runs[0]) setRun(await api.automationRun(automationId, r.runs[0].id));
      })
      .catch((exc) => live && setError(message(exc)));
    return () => { live = false; };
  }, [automationId]);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(t);
  }, [toast]);

  // runs started by the schedule, a folder or the webhook show up on their own
  useEffect(() => {
    const id = window.setInterval(async () => {
      try {
        const r = await api.automationRuns(automationId);
        setRuns((old) => {
          if (r.runs[0] && r.runs[0].id !== old[0]?.id) void api.automationRun(automationId, r.runs[0].id).then(setRun);
          return r.runs;
        });
      } catch { /* the next poll retries */ }
    }, 5000);
    return () => window.clearInterval(id);
  }, [automationId]);

  const change = (patch: Partial<Automation>) => {
    setFlow((f) => (f ? { ...f, ...patch } : f));
    setDirty(true);
  };

  const save = useCallback(async (patch: Partial<Automation> = {}) => {
    const current = flowRef.current;
    if (!current) return null;
    setSaving(true);
    try {
      const saved = await api.saveAutomation(current.id, { ...current, ...patch });
      setFlow(saved);
      setDirty(false);
      setError(null);
      return saved;
    } catch (exc) {
      setError(message(exc));
      return null;
    } finally {
      setSaving(false);
    }
  }, []);

  const poll = useCallback(async (runId: string) => {
    for (let i = 0; i < 6000; i += 1) {
      const record = await api.automationRun(automationId, runId);
      setRun(record);
      if (record.status !== "running") break;
      await new Promise((r) => window.setTimeout(r, 600));
    }
    setRuns((await api.automationRuns(automationId)).runs);
  }, [automationId]);

  async function runNow() {
    if (!flow) return;
    setError(null);
    const current = dirty ? await save() : flow;
    if (!current) return;
    const trigger = current.nodes.find((n) => isTrigger(n.type));
    let rows: Record<string, unknown>[] | undefined;
    if (trigger?.type === "trigger.webhook") {
      try {
        const parsed = JSON.parse(String(trigger.params.test_rows ?? "[{}]"));
        rows = Array.isArray(parsed) ? parsed : [parsed];
      } catch {
        setError("The webhook's test rows are not valid JSON.");
        return;
      }
    }
    try {
      const started = await api.runAutomation(current.id, rows);
      setRun(started);
      setDrawer(true);
      await poll(started.id);
    } catch (exc) {
      setError(message(exc));
    }
  }

  function addNode(type: string, at?: Point) {
    if (!flow || !specs[type]) return;
    if (isTrigger(type) && flow.nodes.some((n) => isTrigger(n.type))) {
      setToast("An automation has one trigger. Delete the current one first.");
      return;
    }
    const place = at ?? freeSpot(flow.nodes, flow.nodes.find((n) => selected?.kind === "node" && n.id === selected.id));
    const node = makeNode(specs[type], flow.nodes, place, models);
    change({ nodes: [...flow.nodes, node] });
    setSelected({ kind: "node", id: node.id });
  }

  const deleteSelected = useCallback(() => {
    const f = flowRef.current;
    if (!f || !selected) return;
    if (selected.kind === "node") change(removeNode(f.nodes, f.edges, selected.id));
    else change({ edges: f.edges.filter((e) => e.id !== selected.id) });
    setSelected(null);
  }, [selected]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement | null)?.isContentEditable;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      } else if (!typing && (e.key === "Delete" || e.key === "Backspace") && selected) {
        e.preventDefault();
        deleteSelected();
      } else if (!typing && e.key === "Escape") {
        setSelected(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save, deleteSelected, selected]);

  async function toggleActive() {
    if (!flow) return;
    const saved = await save({ active: !flow.active });
    if (saved) setToast(saved.active ? "On: it now runs on its own while Vixana is open." : "Off: it runs only when you press Run.");
  }

  async function remove() {
    if (!flow) return;
    try {
      await api.deleteAutomation(flow.id);
      navigate("/automations");
    } catch (exc) {
      setError(message(exc));
    }
  }

  const toggleAssistant = () => setAssistant((v) => {
    try {
      localStorage.setItem("vixana.assistant.automation", v ? "closed" : "open");
    } catch {
      /* storage unavailable */
    }
    return !v;
  });

  // the assistant changed the automation: show its version, and the run it just made
  const reloadFromAssistant = useCallback(async () => {
    try {
      const fresh = await api.automation(automationId);
      setFlow(fresh);
      setDirty(false);
      const r = await api.automationRuns(automationId);
      setRuns(r.runs);
      if (r.runs[0]) setRun(await api.automationRun(automationId, r.runs[0].id));
    } catch {
      /* the next change reloads again */
    }
  }, [automationId]);

  if (!flow) {
    return <div className="flow-loading">{error ? <div className="notice error">{error}</div> : <p className="muted">Opening automation…</p>}</div>;
  }

  const groups = GROUP_ORDER.map((g) => ({ group: g, items: catalog.filter((s) => s.group === g) })).filter((g) => g.items.length);
  const running = run?.status === "running";
  const selectedNode = selected?.kind === "node" ? flow.nodes.find((n) => n.id === selected.id) : undefined;

  return (
    <div className={`flow-shell${drawer ? " with-drawer" : ""}`}>
      <div className="flow-bar">
        <Link to="/automations" className="icon-btn" aria-label="All automations"><ChevronLeft size={17} /></Link>
        <input className="nb-title" value={flow.name} aria-label="Automation name" onChange={(e) => change({ name: e.target.value })} />
        <span className="faint nb-saved">{saving ? "Saving…" : dirty ? "Unsaved changes" : "Saved"}</span>
        <span className="spacer" />
        {error && <span className="flow-error" role="alert"><CircleAlert size={14} /> {error}</span>}
        <button className={`switch${flow.active ? " on" : ""}`} role="switch" aria-checked={flow.active} onClick={() => void toggleActive()}
          title={flow.active ? "Turn off" : "Turn on: run on its own while Vixana is open"}>
          <span className="knob" />{flow.active ? "On" : "Off"}
        </button>
        <button className="btn small" onClick={() => void save()} disabled={!dirty || saving}>Save</button>
        <button className="btn small primary" onClick={() => void runNow()} disabled={running}><Play size={13} /> {running ? "Running…" : "Run"}</button>
        {!drawer && <button className="btn small quiet" onClick={() => setDrawer(true)}>Runs</button>}
        <button className={`btn small${assistant ? " primary" : ""}`} onClick={toggleAssistant} aria-pressed={assistant} title="Assistant">
          <Sparkles size={13} /> Assistant
        </button>
        {confirmDelete ? (
          <span className="row" style={{ gap: 4 }}>
            <button className="btn small danger" onClick={() => void remove()}>Delete</button>
            <button className="btn small quiet" onClick={() => setConfirmDelete(false)}>Keep</button>
          </span>
        ) : <button className="icon-btn" aria-label="Delete automation" title="Delete automation" onClick={() => setConfirmDelete(true)}><Trash2 size={15} /></button>}
      </div>
      <nav className="flow-palette" aria-label="Steps">
        {groups.map(({ group, items }) => (
          <div key={group} className="palette-group">
            <div className="nav-group">{group}</div>
            {items.map((s) => (
              <button key={s.type} className={`palette-item${s.type === "model.predict" ? " model" : ""}`} draggable title={s.description}
                onDragStart={(e) => { e.dataTransfer.setData("application/x-vixana-node", s.type); e.dataTransfer.effectAllowed = "copy"; }}
                onClick={() => addNode(s.type)}>
                <FlowIcon name={s.icon} size={15} />
                <span>{s.label}</span>
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="flow-main">
        <Canvas nodes={flow.nodes} edges={flow.edges} specs={specs} models={models} selected={selected} run={run}
          onNodes={(nodes) => change({ nodes })} onEdges={(edges) => change({ edges })} onSelect={setSelected}
          onAdd={(type, at) => addNode(type, at)} onError={setToast} />
        {toast && <div className="flow-toast" role="status">{toast}</div>}
        {drawer && (
          <RunDrawer runs={runs} run={run} node={selectedNode}
            onPick={(id) => void api.automationRun(flow.id, id).then(setRun).catch((exc) => setError(message(exc)))}
            onClose={() => setDrawer(false)} />
        )}
      </div>
      {assistant ? (
        <AssistantPanel kind="automation" target={flow.id} onClose={toggleAssistant}
          onChanged={() => void reloadFromAssistant()}
          beforeSend={async () => {
            if (dirty) await save();
          }} />
      ) : (
        <Inspector flow={flow} selected={selected} specs={specs} models={models} filesDir={filesDir} run={run}
          onNode={(node) => change({ nodes: flow.nodes.map((n) => (n.id === node.id ? node : n)) })}
          onDelete={deleteSelected} onFlow={change} />
      )}
    </div>
  );
}
