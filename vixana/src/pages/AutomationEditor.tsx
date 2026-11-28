import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ChevronLeft, ChevronUp, CircleAlert, FlaskConical, LoaderCircle, MessageSquare, Plus, Send, Sparkles, Trash2, X } from "lucide-react";
import {
  api, type Automation, type ExperimentModel, type FlowEdge, type FlowNode, type NodeSpec, type RunRecord, type RunSummary,
} from "../lib/api";
import { boxOf, connect, isTrigger, makeNode, outputsOf, portPoint, removeNode, tidyUp, type Point, type Specs } from "../lib/flow";
import { AssistantPanel } from "../components/AssistantPanel";
import { FlowIcon } from "../components/FlowIcon";
import { FlowCanvas, type AddRequest } from "../components/flow/FlowCanvas";
import { NodeCreator, type CreatorMode } from "../components/flow/NodeCreator";
import { NodeDetails } from "../components/flow/NodeDetails";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));
type Panel = { kind: "creator"; mode: CreatorMode; request: AddRequest | null } | { kind: "assistant" } | null;

function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : "";
}

/** The Executions tab: every run, and what each step did in it. */
function Executions({ runs, flow, specs, onOpen }: {
  runs: RunSummary[]; flow: Automation; specs: Specs; onOpen: (run: RunRecord) => void;
}) {
  const [picked, setPicked] = useState<RunRecord | null>(null);
  useEffect(() => {
    if (runs[0] && !picked) void api.automationRun(flow.id, runs[0].id).then(setPicked).catch(() => undefined);
  }, [runs, flow.id, picked]);
  return (
    <div className="ex">
      <div className="ex-list">
        {!runs.length && <p className="faint" style={{ padding: 16 }}>No runs yet.</p>}
        {runs.map((r) => (
          <button key={r.id} className={`ex-item${picked?.id === r.id ? " active" : ""}`}
            onClick={() => void api.automationRun(flow.id, r.id).then(setPicked)}>
            <span className={`run-dot ${r.status}`} />
            <span className="ex-when">{when(r.started_at)}</span>
            <span className="faint">{r.trigger}</span>
          </button>
        ))}
      </div>
      <div className="ex-body">
        {picked ? (
          <>
            <div className="ex-head">
              <h2>{picked.status === "success" ? "Succeeded" : picked.status === "error" ? "Failed" : "Running"}</h2>
              <span className="faint">{when(picked.started_at)} · {picked.trigger}</span>
              <span className="spacer" />
              <button className="btn small" onClick={() => onOpen(picked)}>Show on the canvas</button>
            </div>
            {picked.error && <div className="nd-error" style={{ margin: "0 0 12px" }}><CircleAlert size={14} /> {picked.error}</div>}
            <table className="table">
              <thead><tr><th>Step</th><th>Status</th><th className="num">Items in</th><th className="num">Items out</th><th className="num">Time</th></tr></thead>
              <tbody>
                {Object.entries(picked.nodes).map(([id, n]) => {
                  const node = flow.nodes.find((x) => x.id === id);
                  return (
                    <tr key={id}>
                      <td><span className="row" style={{ gap: 8 }}><FlowIcon name={specs[n.type]?.icon ?? ""} size={15} />{n.name || node?.name || id}</span></td>
                      <td><span className={`ex-status ${n.status}`}>{n.status}</span>{n.error && <div className="bad-text">{n.error}</div>}</td>
                      <td className="num">{n.rows_in ?? ""}</td>
                      <td className="num">{n.rows_out ?? ""}</td>
                      <td className="num">{n.seconds != null ? `${n.seconds.toFixed(2)} s` : ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </>
        ) : <p className="faint" style={{ padding: 16 }}>Pick a run.</p>}
      </div>
    </div>
  );
}

/** The chat window for an automation that starts with a Chat trigger. */
function ChatWindow({ flow, onClose, onRun }: { flow: Automation; onClose: () => void; onRun: (runId: string) => void }) {
  const [items, setItems] = useState<{ who: "you" | "bot"; text: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const session = useRef(`editor-${Math.random().toString(36).slice(2, 8)}`);
  const welcome = String(flow.nodes.find((n) => n.type === "trigger.chat")?.params.welcome ?? "");
  async function send() {
    const body = text.trim();
    if (!body || busy) return;
    setText("");
    setItems((x) => [...x, { who: "you", text: body }]);
    setBusy(true);
    try {
      const r = await api.automationChat(flow.id, body, session.current);
      setItems((x) => [...x, { who: "bot", text: r.status === "success" ? r.reply || "(no answer)" : `Error: ${r.error}` }]);
      onRun(r.run_id);
    } catch (exc) {
      setItems((x) => [...x, { who: "bot", text: `Error: ${message(exc)}` }]);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="cw" role="dialog" aria-label="Chat">
      <div className="cw-head"><MessageSquare size={14} /><strong>Chat</strong><span className="spacer" /><button className="icon-btn" aria-label="Close chat" onClick={onClose}><X size={14} /></button></div>
      <div className="cw-body">
        {welcome && <div className="cw-msg bot">{welcome}</div>}
        {items.map((m, i) => <div key={i} className={`cw-msg ${m.who}`}>{m.text}</div>)}
        {busy && <div className="cw-msg bot"><LoaderCircle size={13} className="spin" /></div>}
      </div>
      <form className="cw-input" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a message" aria-label="Chat message" />
        <button className="as-send" aria-label="Send" disabled={!text.trim() || busy}><Send size={13} /></button>
      </form>
    </div>
  );
}

export function AutomationEditor() {
  const { automationId = "" } = useParams();
  const navigate = useNavigate();
  const [catalog, setCatalog] = useState<NodeSpec[]>([]);
  const [models, setModels] = useState<ExperimentModel[]>([]);
  const [flow, setFlow] = useState<Automation | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<RunRecord | null>(null);
  const [tab, setTab] = useState<"editor" | "executions">("editor");
  const [panel, setPanel] = useState<Panel>(null);
  const [ndv, setNdv] = useState<string | null>(null);
  const [chat, setChat] = useState(false);
  const [logs, setLogs] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [fitSignal, setFitSignal] = useState(0);
  const flowRef = useRef<Automation | null>(null);
  flowRef.current = flow;
  const specs: Specs = useMemo(() => Object.fromEntries(catalog.map((s) => [s.type, s])), [catalog]);

  useEffect(() => {
    let live = true;
    Promise.all([api.automationCatalog(), api.automationModels(), api.automation(automationId), api.automationRuns(automationId)])
      .then(async ([c, m, a, r]) => {
        if (!live) return;
        setCatalog(c.nodes);
        setModels(m.models);
        setFlow(a);
        setRuns(r.runs);
        setFitSignal((x) => x + 1);
        if (r.runs[0]) setRun(await api.automationRun(automationId, r.runs[0].id));
        if (!a.nodes.length) setPanel({ kind: "creator", mode: { kind: "trigger" }, request: { kind: "first" } });
      })
      .catch((exc) => live && setError(message(exc)));
    return () => { live = false; };
  }, [automationId]);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 3400);
    return () => window.clearTimeout(t);
  }, [toast]);

  // runs started elsewhere (schedule, webhook, form, the assistant) show up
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

  const follow = useCallback(async (runId: string) => {
    for (let i = 0; i < 6000; i += 1) {
      const record = await api.automationRun(automationId, runId);
      setRun(record);
      if (record.status !== "running") break;
      await new Promise((r) => window.setTimeout(r, 500));
    }
    setRuns((await api.automationRuns(automationId)).runs);
  }, [automationId]);

  async function execute(until?: string) {
    if (!flow) return;
    setError(null);
    const current = dirty ? await save() : flow;
    if (!current) return;
    try {
      let started: RunRecord;
      if (until) started = await api.executeStep(current.id, until);
      else {
        const trigger = current.nodes.find((n) => isTrigger(n.type));
        let rows: Record<string, unknown>[] | undefined;
        if (trigger?.type === "trigger.webhook" && trigger.params.test_rows) {
          try {
            const parsed = JSON.parse(String(trigger.params.test_rows));
            rows = Array.isArray(parsed) ? parsed : [parsed];
          } catch { /* the trigger's own row */ }
        }
        started = await api.runAutomation(current.id, rows);
      }
      setRun(started);
      await follow(started.id);
    } catch (exc) {
      setError(message(exc));
    }
  }

  // ---------------------------------------------------------------- adding steps
  function place(request: AddRequest | null, spec: NodeSpec, f: Automation): Point {
    const box = boxOf(spec);
    if (request?.kind === "after") {
      const src = f.nodes.find((n) => n.id === request.source);
      if (src) {
        const p = portPoint(src, specs[src.type], "out", request.port);
        return { x: src.x + boxOf(specs[src.type]).w + 120, y: p.y - box.h / 2 };
      }
    }
    if (request?.kind === "between") {
      const a = f.nodes.find((n) => n.id === request.edge.source), b = f.nodes.find((n) => n.id === request.edge.target);
      if (a && b) return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 + 30 };
    }
    if (request?.kind === "sub") {
      const parent = f.nodes.find((n) => n.id === request.target);
      if (parent) {
        const p = portPoint(parent, specs[parent.type], "ai", request.sub);
        const taken = f.edges.filter((e) => e.target === parent.id && e.port === "ai").length;
        return { x: p.x - box.w / 2 + taken * 24, y: parent.y + 220 };
      }
    }
    const sel = f.nodes.find((n) => n.id === selected);
    if (sel) return { x: sel.x + boxOf(specs[sel.type]).w + 120, y: sel.y };
    if (!f.nodes.length) return { x: 120, y: 200 };
    return { x: Math.max(...f.nodes.map((n) => n.x)) + 220, y: f.nodes[0].y };
  }

  function addNode(type: string, request: AddRequest | null) {
    const f = flowRef.current;
    const spec = specs[type];
    if (!f || !spec) return;
    if (isTrigger(type) && f.nodes.some((n) => isTrigger(n.type))) {
      setToast("An automation has one trigger. Delete the current one first.");
      return;
    }
    const at = place(request, spec, f);
    const node = makeNode(spec, f.nodes, { x: Math.round(at.x / 20) * 20, y: Math.round(at.y / 20) * 20 }, models);
    let edges: FlowEdge[] = f.edges;
    const nodes = [...f.nodes, node];
    const link = (s: string, port: string, t: string, tp?: string) => {
      const r = connect(edges, nodes, specs, s, port, t, tp);
      if ("error" in r) setToast(r.error);
      else edges = r.edges;
    };
    if (request?.kind === "after") link(request.source, request.port, node.id);
    if (request?.kind === "between") {
      edges = edges.filter((e) => e.id !== request.edge.id);
      link(request.edge.source, request.edge.port, node.id);
      if (outputsOf(node, spec).length) link(node.id, outputsOf(node, spec)[0], request.edge.target, request.edge.target_port ?? undefined);
    }
    if (request?.kind === "sub") link(node.id, "ai", request.target, request.sub);
    if (request?.kind === "first" && !isTrigger(type)) {
      // a first step that is not a trigger: put a manual trigger in front of it
      const trig = makeNode(specs["trigger.manual"], nodes, { x: node.x - 220, y: node.y }, models);
      nodes.push(trig);
      link(trig.id, "main", node.id);
    }
    change({ nodes, edges });
    setSelected(node.id);
    setPanel(null);
    if (!spec.sub && spec.params.length) setNdv(node.id);
  }

  function openCreator(request: AddRequest | null) {
    const f = flowRef.current;
    const hasTrigger = f?.nodes.some((n) => isTrigger(n.type));
    const mode: CreatorMode = request?.kind === "sub" ? { kind: "sub", sub: request.sub }
      : !hasTrigger ? { kind: "trigger" } : { kind: "next" };
    setPanel({ kind: "creator", mode, request });
  }

  const deleteNode = useCallback((id: string) => {
    const f = flowRef.current;
    if (!f) return;
    const n = removeNode(f.nodes, f.edges, id);
    // removing a sub-node's parent leaves its sub-nodes; removing a node keeps the flow joined when it had one in, one out
    const ins = f.edges.filter((e) => e.target === id && e.port !== "ai");
    const outs = f.edges.filter((e) => e.source === id && e.port !== "ai");
    if (ins.length === 1 && outs.length === 1) {
      n.edges.push({ id: `e-${ins[0].source}-${outs[0].target}`, source: ins[0].source, port: ins[0].port, target: outs[0].target, target_port: outs[0].target_port });
    }
    change(n);
    setSelected(null);
    if (ndv === id) setNdv(null);
  }, [ndv]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      const typing = el?.tagName === "INPUT" || el?.tagName === "TEXTAREA" || el?.tagName === "SELECT" || el?.isContentEditable;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      } else if (typing || ndv) {
        return;
      } else if (e.key === "Tab") {
        e.preventDefault();
        openCreator(null);
      } else if ((e.key === "Delete" || e.key === "Backspace") && (selected || selectedEdge)) {
        e.preventDefault();
        if (selected) deleteNode(selected);
        else if (selectedEdge && flowRef.current) change({ edges: flowRef.current.edges.filter((x) => x.id !== selectedEdge) });
        setSelectedEdge(null);
      } else if (e.key === "Enter" && selected) {
        setNdv(selected);
      } else if (e.key === "Escape") {
        setPanel(null);
        setSelected(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save, deleteNode, selected, selectedEdge, ndv]); // eslint-disable-line react-hooks/exhaustive-deps

  const reloadFromAssistant = useCallback(async () => {
    try {
      const fresh = await api.automation(automationId);
      setFlow(fresh);
      setDirty(false);
      const r = await api.automationRuns(automationId);
      setRuns(r.runs);
      if (r.runs[0]) setRun(await api.automationRun(automationId, r.runs[0].id));
    } catch { /* the next change reloads again */ }
  }, [automationId]);

  if (!flow) return <div className="flow-loading">{error ? <div className="notice error">{error}</div> : <p className="muted">Opening automation…</p>}</div>;

  const running = run?.status === "running";
  const hasChat = flow.nodes.some((n) => n.type === "trigger.chat");
  const ndvNode = ndv ? flow.nodes.find((n) => n.id === ndv) : undefined;
  const runNodes = run ? Object.entries(run.nodes) : [];

  return (
    <div className="ae">
      <div className="ae-bar">
        <Link to="/automations" className="icon-btn" aria-label="All automations"><ChevronLeft size={17} /></Link>
        <input className="nb-title" value={flow.name} aria-label="Automation name" onChange={(e) => change({ name: e.target.value })} />
        <span className="faint nb-saved">{saving ? "Saving…" : dirty ? "Unsaved changes" : "Saved"}</span>
        <div className="ae-tabs" role="tablist">
          <button role="tab" aria-selected={tab === "editor"} className={tab === "editor" ? "on" : ""} onClick={() => setTab("editor")}>Editor</button>
          <button role="tab" aria-selected={tab === "executions"} className={tab === "executions" ? "on" : ""} onClick={() => setTab("executions")}>Executions</button>
        </div>
        <span className="spacer" />
        {error && <span className="flow-error" role="alert" title={error}><CircleAlert size={14} /> {error}</span>}
        <button className={`switch${flow.active ? " on" : ""}`} role="switch" aria-checked={flow.active}
          onClick={() => void save({ active: !flow.active }).then((s) => s && setToast(s.active ? "Active: it now runs on its own while Vixana is open." : "Inactive: it runs only when you execute it."))}>
          <span className="knob" />{flow.active ? "Active" : "Inactive"}
        </button>
        <button className="btn small" onClick={() => void save()} disabled={!dirty || saving}>Save</button>
        <button className={`btn small${panel?.kind === "assistant" ? " primary" : ""}`} onClick={() => setPanel(panel?.kind === "assistant" ? null : { kind: "assistant" })}>
          <Sparkles size={13} /> Assistant
        </button>
        {confirmDelete ? (
          <span className="row" style={{ gap: 4 }}>
            <button className="btn small danger" onClick={() => void api.deleteAutomation(flow.id).then(() => navigate("/automations"))}>Delete</button>
            <button className="btn small quiet" onClick={() => setConfirmDelete(false)}>Keep</button>
          </span>
        ) : <button className="icon-btn" aria-label="Delete automation" title="Delete automation" onClick={() => setConfirmDelete(true)}><Trash2 size={15} /></button>}
      </div>

      <div className={`ae-body${panel ? " with-panel" : ""}`}>
        <main className="ae-main">
          {tab === "executions" ? (
            <Executions runs={runs} flow={flow} specs={specs} onOpen={(r) => { setRun(r); setTab("editor"); }} />
          ) : (
            <>
              <FlowCanvas nodes={flow.nodes} edges={flow.edges} specs={specs} models={models} selected={selected} run={run}
                fitSignal={fitSignal}
                onNodes={(nodes) => change({ nodes })} onEdges={(edges) => change({ edges })}
                onSelect={(id, edge) => { setSelected(id); setSelectedEdge(edge ?? null); }}
                onOpen={(id) => setNdv(id)} onAdd={openCreator} onExecuteStep={(id) => void execute(id)}
                onDelete={deleteNode} onToggle={(id) => change({ nodes: flow.nodes.map((n) => (n.id === id ? { ...n, disabled: !n.disabled } : n)) })}
                onTidy={() => { change({ nodes: tidyUp(flow.nodes, flow.edges, specs) }); window.setTimeout(() => setFitSignal((x) => x + 1), 30); }}
                onError={setToast} />
              <button className="ae-add" aria-label="Add a step (Tab)" title="Add a step (Tab)" onClick={() => openCreator(null)}><Plus size={18} /></button>
              <div className="ae-run">
                <button className="btn primary ae-exec" onClick={() => void execute()} disabled={running || !flow.nodes.length}>
                  {running ? <LoaderCircle size={15} className="spin" /> : <FlaskConical size={15} />} {running ? "Executing…" : "Execute workflow"}
                </button>
                {hasChat && <button className="btn" onClick={() => setChat((v) => !v)}><MessageSquare size={15} /> Open chat</button>}
              </div>
              <div className={`ae-logs${logs ? " open" : ""}`}>
                <button className="ae-logs-head" onClick={() => setLogs((v) => !v)}>
                  <strong>Logs</strong>
                  {run && <span className={`run-dot ${run.status}`} />}
                  {run && <span className="faint">{run.status === "running" ? "running" : run.status === "success" ? "succeeded" : "failed"} · {when(run.started_at)}</span>}
                  <span className="spacer" /><ChevronUp size={14} className={logs ? "turned" : ""} />
                </button>
                {logs && (
                  <div className="ae-logs-body">
                    {!run && <p className="faint">Execute the workflow to see what each step did.</p>}
                    {runNodes.map(([id, n]) => (
                      <button key={id} className="ae-log" onClick={() => setNdv(id)}>
                        <FlowIcon name={specs[n.type]?.icon ?? ""} size={14} />
                        <span>{n.name || id}</span>
                        <span className={`ex-status ${n.status}`}>{n.status}</span>
                        <span className="faint">{n.rows_out != null ? `${n.rows_out} items` : ""}</span>
                        <span className="faint">{n.seconds != null ? `${n.seconds.toFixed(2)} s` : ""}</span>
                        {n.error && <span className="bad-text">{n.error}</span>}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {toast && <div className="flow-toast" role="status">{toast}</div>}
              {chat && hasChat && <ChatWindow flow={flow} onClose={() => setChat(false)} onRun={(id) => void follow(id)} />}
            </>
          )}
        </main>
        {panel?.kind === "creator" && (
          <NodeCreator specs={catalog} mode={panel.mode} onClose={() => setPanel(null)} onPick={(type) => addNode(type, panel.request)} />
        )}
        {panel?.kind === "assistant" && (
          <AssistantPanel kind="automation" target={flow.id} onClose={() => setPanel(null)}
            onChanged={() => void reloadFromAssistant()} beforeSend={async () => { if (dirty) await save(); }} />
        )}
      </div>

      {ndvNode && (
        <NodeDetails flow={flow} node={ndvNode} specs={specs} models={models} run={run} running={running}
          onChange={(node) => change({ nodes: flow.nodes.map((n) => (n.id === node.id ? node : n)) })}
          onClose={() => setNdv(null)} onExecuteStep={(id) => void execute(id)} />
      )}
    </div>
  );
}
