import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Check, LayoutGrid, LoaderCircle, Maximize, Play, Plus, Power, Trash2, TriangleAlert, Zap, ZoomIn, ZoomOut } from "lucide-react";
import type { ExperimentModel, FlowEdge, FlowNode, NodeRun, RunRecord } from "../../lib/api";
import { boxOf, connect, edgePath, isTrigger, midPoint, outputsOf, portPoint, type Point, type Specs } from "../../lib/flow";
import { FlowIcon } from "../FlowIcon";

export type AddRequest =
  | { kind: "first" }
  | { kind: "after"; source: string; port: string }
  | { kind: "between"; edge: FlowEdge }
  | { kind: "sub"; target: string; sub: string };

type View = { x: number; y: number; z: number };
const EDGE_BOX = 8000;
const GRID = 20;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const snap = (v: number) => Math.round(v / GRID) * GRID;

function subtitle(node: FlowNode, models: ExperimentModel[]): string {
  const p = node.params;
  if (node.settings?.notes_on_canvas && node.settings.notes) return node.settings.notes;
  switch (node.type) {
    case "model.predict": {
      const m = models.find((x) => x.run_id === p.run_id);
      return m ? `predict: ${m.target}` : "";
    }
    case "core.http":
    case "data.http": return String(p.method ?? "GET");
    case "trigger.schedule": return (p.mode ?? "interval") === "daily" ? `daily ${p.at ?? ""}` : `every ${p.minutes ?? 60} min`;
    case "flow.merge": return String(p.mode ?? "");
    case "data.set": return "manual";
    case "model.chat": return [p.provider, p.model].filter(Boolean).join(" · ");
    case "flow.wait": return `${p.amount ?? 5} ${p.unit ?? "seconds"}`;
    default: return "";
  }
}

export function FlowCanvas({
  nodes, edges, specs, models, selected, run, onNodes, onEdges, onSelect, onOpen, onAdd, onExecuteStep, onDelete,
  onToggle, onTidy, onError, fitSignal,
}: {
  nodes: FlowNode[]; edges: FlowEdge[]; specs: Specs; models: ExperimentModel[]; selected: string | null;
  run: RunRecord | null; onNodes: (n: FlowNode[]) => void; onEdges: (e: FlowEdge[]) => void;
  onSelect: (id: string | null, edge?: string) => void; onOpen: (id: string) => void; onAdd: (req: AddRequest) => void;
  onExecuteStep: (id: string) => void; onDelete: (id: string) => void; onToggle: (id: string) => void; onTidy: () => void;
  onError: (text: string) => void; fitSignal: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, z: 1 });
  const [wire, setWire] = useState<{ from: Point; to: Point; vertical: boolean } | null>(null);
  const [hoverEdge, setHoverEdge] = useState<string | null>(null);
  const drag = useRef<
    | { kind: "pan"; sx: number; sy: number; vx: number; vy: number; moved: boolean }
    | { kind: "node"; id: string; dx: number; dy: number; moved: boolean }
    | { kind: "wire"; source: string; port: string; from: Point; vertical: boolean }
    | null
  >(null);
  // the canvas captures the pointer while dragging, so a node never sees its own dblclick: count quick presses instead
  const lastPress = useRef<{ id: string; t: number }>({ id: "", t: 0 });
  const byId = useMemo(() => Object.fromEntries(nodes.map((n) => [n.id, n])), [nodes]);

  const toWorld = useCallback((cx: number, cy: number): Point => {
    const rect = ref.current?.getBoundingClientRect() ?? { left: 0, top: 0 };
    return { x: (cx - rect.left - view.x) / view.z, y: (cy - rect.top - view.y) / view.z };
  }, [view]);

  const fit = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    if (!nodes.length) return setView({ x: 0, y: 0, z: 1 });
    const boxes = nodes.map((n) => ({ n, b: boxOf(specs[n.type]) }));
    const minX = Math.min(...boxes.map(({ n }) => n.x)) - 40, maxX = Math.max(...boxes.map(({ n, b }) => n.x + b.w)) + 60;
    const minY = Math.min(...boxes.map(({ n }) => n.y)) - 40, maxY = Math.max(...boxes.map(({ n, b }) => n.y + b.h)) + 70;
    const w = el.clientWidth || 900, h = el.clientHeight || 600;
    const z = clamp(Math.min(w / (maxX - minX), h / (maxY - minY)), 0.3, 1.2);
    setView({ z, x: (w - (maxX - minX) * z) / 2 - minX * z, y: (h - (maxY - minY) * z) / 2 - minY * z });
  }, [nodes, specs]);

  // fit when the parent asks (open, tidy up)
  useEffect(() => { fit(); }, [fitSignal]); // eslint-disable-line react-hooks/exhaustive-deps

  // the wheel pans; with Ctrl (or a trackpad pinch) it zooms around the pointer
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const rect = el.getBoundingClientRect();
        const cx = e.clientX - rect.left, cy = e.clientY - rect.top;
        setView((v) => {
          const z = clamp(v.z * Math.exp(-e.deltaY * 0.004), 0.25, 2);
          return { z, x: cx - ((cx - v.x) * z) / v.z, y: cy - ((cy - v.y) * z) / v.z };
        });
      } else {
        setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const zoomBy = (f: number) => {
    const el = ref.current;
    const cx = (el?.clientWidth ?? 800) / 2, cy = (el?.clientHeight ?? 600) / 2;
    setView((v) => {
      const z = clamp(v.z * f, 0.25, 2);
      return { z, x: cx - ((cx - v.x) * z) / v.z, y: cy - ((cy - v.y) * z) / v.z };
    });
  };

  const capture = (e: ReactPointerEvent) => {
    try { ref.current?.setPointerCapture(e.pointerId); } catch { /* not supported */ }
  };

  function onUp(e: ReactPointerEvent) {
    const d = drag.current;
    drag.current = null;
    if (d?.kind === "pan" && !d.moved) onSelect(null);
    if (d?.kind === "node" && d.moved) onNodes(nodes.map((n) => (n.id === d.id ? { ...n, x: snap(n.x), y: snap(n.y) } : n)));
    if (d?.kind !== "wire") return;
    setWire(null);
    const hit = document.elementFromPoint(e.clientX, e.clientY) as HTMLElement | null;
    const portEl = hit?.closest<HTMLElement>("[data-in-port], [data-ai-port]");
    const target = (portEl ?? hit?.closest<HTMLElement>("[data-node]"))?.dataset.node;
    if (!target || target === d.source) {
      if (d.port !== "ai" && !hit?.closest("[data-node]")) onAdd({ kind: "after", source: d.source, port: d.port });
      return;
    }
    const result = connect(edges, nodes, specs, d.source, d.port, target, portEl?.dataset.inPort ?? portEl?.dataset.aiPort);
    if ("error" in result) onError(result.error);
    else onEdges(result.edges);
  }

  const status = (id: string): NodeRun | undefined => run?.nodes[id];
  const grid = GRID * view.z;
  const live = run?.status === "running";

  return (
    <div ref={ref} className="fc" style={{ backgroundSize: `${grid}px ${grid}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
      onPointerDown={(e) => {
        if (e.button !== 0 && e.button !== 1) return;
        drag.current = { kind: "pan", sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false };
        capture(e);
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d) return;
        if (d.kind === "pan") {
          if (Math.abs(e.clientX - d.sx) + Math.abs(e.clientY - d.sy) > 3) d.moved = true;
          setView((v) => ({ ...v, x: d.vx + e.clientX - d.sx, y: d.vy + e.clientY - d.sy }));
        } else if (d.kind === "node") {
          const p = toWorld(e.clientX, e.clientY);
          d.moved = true;
          onNodes(nodes.map((n) => (n.id === d.id ? { ...n, x: Math.round(p.x - d.dx), y: Math.round(p.y - d.dy) } : n)));
        } else {
          setWire({ from: d.from, to: toWorld(e.clientX, e.clientY), vertical: d.vertical });
        }
      }}
      onPointerUp={onUp}
      onPointerCancel={() => { drag.current = null; setWire(null); }}
      role="application" aria-label="Workflow canvas">
      <div className="fc-world" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})` }}>
        <svg className="fc-edges" width={EDGE_BOX * 2} height={EDGE_BOX * 2} aria-hidden>
          <g transform={`translate(${EDGE_BOX} ${EDGE_BOX})`}>
            {edges.map((edge) => {
              const a = byId[edge.source], b = byId[edge.target];
              if (!a || !b) return null;
              const ai = edge.port === "ai";
              const from = ai ? portPoint(a, specs[a.type], "out", "ai") : portPoint(a, specs[a.type], "out", edge.port);
              const to = ai ? portPoint(b, specs[b.type], "ai", edge.target_port || "")
                : portPoint(b, specs[b.type], "in", edge.target_port || specs[b.type]?.inputs[0] || "in");
              const d = edgePath(from, to, ai);
              const st = status(edge.source);
              const count = !ai && st?.status === "success" ? st.outputs?.[edge.port || "main"]?.count : undefined;
              const flowing = live && st?.status === "success" && status(edge.target)?.status === "running";
              return (
                <g key={edge.id} className={`fc-edge-g${hoverEdge === edge.id ? " hover" : ""}`}
                  onPointerEnter={() => setHoverEdge(edge.id)} onPointerLeave={() => setHoverEdge((h) => (h === edge.id ? null : h))}>
                  <path d={d} className="fc-edge-hit" onPointerDown={(e) => { e.stopPropagation(); onSelect(null, edge.id); }} />
                  <path d={d} className={`fc-edge${ai ? " ai" : ""}${count !== undefined && count > 0 ? " ok" : ""}${flowing ? " flowing" : ""}`} />
                  {count !== undefined && <text className={`fc-count${count ? "" : " zero"}`} x={midPoint(from, to).x} y={midPoint(from, to).y - 8} textAnchor="middle">{count} item{count === 1 ? "" : "s"}</text>}
                </g>
              );
            })}
            {wire && <path d={edgePath(wire.from, wire.to, wire.vertical)} className="fc-edge drafting" />}
          </g>
        </svg>

        {/* + and delete on the hovered connection */}
        {hoverEdge && (() => {
          const edge = edges.find((e) => e.id === hoverEdge);
          if (!edge || edge.port === "ai") return null;
          const a = byId[edge.source], b = byId[edge.target];
          if (!a || !b) return null;
          const m = midPoint(portPoint(a, specs[a.type], "out", edge.port), portPoint(b, specs[b.type], "in", edge.target_port || specs[b.type]?.inputs[0] || "in"));
          return (
            <div className="fc-edge-tools" style={{ left: m.x, top: m.y }} onPointerEnter={() => setHoverEdge(edge.id)}
              onPointerLeave={() => setHoverEdge(null)} onPointerDown={(e) => e.stopPropagation()}>
              <button aria-label="Add a step here" title="Add a step here" onClick={() => onAdd({ kind: "between", edge })}><Plus size={13} /></button>
              <button aria-label="Delete connection" title="Delete connection" onClick={() => onEdges(edges.filter((x) => x.id !== edge.id))}><Trash2 size={12} /></button>
            </div>
          );
        })()}

        {nodes.map((node) => {
          const spec = specs[node.type];
          const box = boxOf(spec);
          const st = status(node.id);
          const outs = spec?.sub ? [] : outputsOf(node, spec);
          const isSel = selected === node.id;
          const cls = ["fn", box.shape, isTrigger(node.type) ? "trigger" : "", isSel ? "selected" : "", node.disabled ? "disabled" : "",
            st ? `st-${st.status}` : "", node.type === "model.predict" ? "vixana" : ""].filter(Boolean).join(" ");
          const sub = subtitle(node, models);
          return (
            <div key={node.id} className="fn-wrap" style={{ left: node.x, top: node.y, width: box.w }}>
              <div className={cls} data-node={node.id} style={{ width: box.w, height: box.h }}
                onPointerDown={(e) => {
                  if (e.button !== 0) return;
                  e.stopPropagation();
                  const now = e.timeStamp || Date.now();
                  if (lastPress.current.id === node.id && now - lastPress.current.t < 400) {
                    lastPress.current = { id: "", t: 0 };
                    onOpen(node.id);
                    return;
                  }
                  lastPress.current = { id: node.id, t: now };
                  const p = toWorld(e.clientX, e.clientY);
                  drag.current = { kind: "node", id: node.id, dx: p.x - node.x, dy: p.y - node.y, moved: false };
                  onSelect(node.id);
                  capture(e);
                }}
                onDoubleClick={(e) => { e.stopPropagation(); onOpen(node.id); }}
                title={st?.error ?? spec?.description}>
                {isTrigger(node.type) && node.type !== "trigger.manual" && <Zap size={14} className="fn-bolt" />}
                <span className="fn-icon"><FlowIcon name={spec?.icon ?? ""} size={box.shape === "round" ? 26 : 34} /></span>
                {box.shape === "wide" && <span className="fn-inner-label">{node.name || spec?.label}</span>}
                {st?.status === "success" && <span className="fn-state ok"><Check size={13} strokeWidth={2.6} /></span>}
                {st?.status === "error" && <span className="fn-state bad"><TriangleAlert size={13} /></span>}
                {st?.status === "running" && <span className="fn-state run"><LoaderCircle size={13} className="spin" /></span>}

                {(spec?.inputs ?? []).map((port, i, all) => (
                  <span key={`in-${port}`} className="fn-port in" data-in-port={port} data-node={node.id}
                    style={{ top: portPoint(node, spec, "in", port).y - node.y }}>{all.length > 1 && <em>{port}</em>}</span>
                ))}
                {outs.map((port) => {
                  const y = portPoint(node, spec, "out", port).y - node.y;
                  const free = !edges.some((e) => e.source === node.id && (e.port || "main") === port);
                  return (
                    <Fragment key={`out-${port}`}>
                      <span className={`fn-port out${port === "error" ? " err" : ""}`} style={{ top: y }}
                        onPointerDown={(e) => {
                          if (e.button !== 0) return;
                          e.stopPropagation();
                          const from = portPoint(node, spec, "out", port);
                          drag.current = { kind: "wire", source: node.id, port, from, vertical: false };
                          setWire({ from, to: from, vertical: false });
                          capture(e);
                        }} aria-label={`Connect from ${port}`}>{port !== "main" && <em>{port}</em>}</span>
                      {free && port !== "ai" && (
                        <button className="fn-plus" style={{ top: y }} aria-label="Add the next step" title="Add the next step"
                          onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); onAdd({ kind: "after", source: node.id, port }); }}>
                          <Plus size={14} />
                        </button>
                      )}
                    </Fragment>
                  );
                })}
                {spec?.sub && (
                  <span className="fn-port ai-top" onPointerDown={(e) => {
                    if (e.button !== 0) return;
                    e.stopPropagation();
                    const from = portPoint(node, spec, "out", "ai");
                    drag.current = { kind: "wire", source: node.id, port: "ai", from, vertical: true };
                    setWire({ from, to: from, vertical: true });
                    capture(e);
                  }} aria-label="Attach to an AI node" />
                )}
                {(spec?.ai_inputs ?? []).map((kind) => {
                  const x = portPoint(node, spec, "ai", kind).x - node.x;
                  const attached = edges.some((e) => e.target === node.id && e.target_port === kind);
                  const required = spec?.ai_required?.includes(kind);
                  return (
                    <span key={kind} className="fn-ai" style={{ left: x }}>
                      <span className="fn-port ai" data-ai-port={kind} data-node={node.id} />
                      <em>{kind === "model" ? "Chat Model" : kind === "memory" ? "Memory" : "Tool"}{required ? "*" : ""}</em>
                      {(!attached || kind === "tool") && (
                        <button className="fn-ai-plus" aria-label={`Add ${kind}`} title={`Add ${kind}`} onPointerDown={(e) => e.stopPropagation()}
                          onClick={(e) => { e.stopPropagation(); onAdd({ kind: "sub", target: node.id, sub: kind }); }}><Plus size={12} /></button>
                      )}
                    </span>
                  );
                })}
                <div className="fn-tools" onPointerDown={(e) => e.stopPropagation()}>
                  {!spec?.sub && <button title="Execute step" aria-label="Execute step" onClick={() => onExecuteStep(node.id)}><Play size={13} /></button>}
                  <button title={node.disabled ? "Activate" : "Deactivate"} aria-label="Deactivate" onClick={() => onToggle(node.id)}><Power size={13} /></button>
                  <button title="Delete" aria-label="Delete step" onClick={() => onDelete(node.id)}><Trash2 size={13} /></button>
                </div>
              </div>
              {box.shape !== "wide" && <div className="fn-label">{node.name || spec?.label}</div>}
              {sub && <div className="fn-sub">{sub}</div>}
            </div>
          );
        })}
      </div>

      {!nodes.length && (
        <button className="fc-first" onPointerDown={(e) => e.stopPropagation()} onClick={() => onAdd({ kind: "first" })}>
          <span><Plus size={30} strokeWidth={1.4} /></span>Add first step…
        </button>
      )}
      <div className="fc-controls" onPointerDown={(e) => e.stopPropagation()}>
        <button aria-label="Fit to view" title="Fit to view" onClick={fit}><Maximize size={15} /></button>
        <button aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(1.2)}><ZoomIn size={15} /></button>
        <button aria-label="Zoom out" title="Zoom out" onClick={() => zoomBy(1 / 1.2)}><ZoomOut size={15} /></button>
        <button aria-label="Tidy up" title="Tidy up" onClick={onTidy}><LayoutGrid size={15} /></button>
      </div>
    </div>
  );
}
