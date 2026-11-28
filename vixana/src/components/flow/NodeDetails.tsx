import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, CircleAlert, Copy, LoaderCircle, Play } from "lucide-react";
import { formUrl, webhookUrl, type Automation, type ExperimentModel, type FlowNode, type NodeSettings, type NodeSpec, type RunRecord } from "../../lib/api";
import { isTrigger, outputsOf, type Specs } from "../../lib/flow";
import { FlowIcon } from "../FlowIcon";
import { DataView, ViewSwitch, type View } from "./DataView";
import { ParamField } from "./ParamFields";

function Copyable({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="copy-line">
      <code>{text}</code>
      <button className="icon-btn" aria-label="Copy" onClick={() => void navigator.clipboard?.writeText(text).then(() => { setDone(true); window.setTimeout(() => setDone(false), 1200); })}>
        {done ? <Check size={14} /> : <Copy size={14} />}
      </button>
    </div>
  );
}

function SettingsTab({ node, onChange }: { node: FlowNode; onChange: (n: FlowNode) => void }) {
  const s = node.settings ?? {};
  const set = (patch: Partial<NodeSettings>) => onChange({ ...node, settings: { ...s, ...patch } });
  const toggle = (key: keyof NodeSettings, label: string, hint: string) => (
    <label className="pf-toggle">
      <input type="checkbox" checked={Boolean(s[key])} onChange={(e) => set({ [key]: e.target.checked })} />
      <span className="pf-switch" aria-hidden />
      <span>{label}<span className="hint block">{hint}</span></span>
    </label>
  );
  return (
    <div className="nd-settings">
      {toggle("always_output", "Always output data", "Send on one empty item when this step returns nothing.")}
      {toggle("execute_once", "Execute once", "Run with the first item only.")}
      {toggle("retry", "Retry on fail", "Try again when it fails.")}
      {s.retry && (
        <div className="pf-kv">
          <label className="field"><span>Max tries</span><input className="input" type="number" min={2} max={10} value={s.max_tries ?? 3} onChange={(e) => set({ max_tries: Number(e.target.value) })} /></label>
          <label className="field"><span>Wait between (ms)</span><input className="input" type="number" min={0} value={s.wait_ms ?? 1000} onChange={(e) => set({ wait_ms: Number(e.target.value) })} /></label>
        </div>
      )}
      <div className="field">
        <label>On error</label>
        <select className="input" value={s.on_error ?? "stop"} onChange={(e) => set({ on_error: e.target.value as NodeSettings["on_error"] })}>
          <option value="stop">Stop the workflow</option>
          <option value="continue">Continue (pass the items on, with the error)</option>
          <option value="error_output">Continue through an error output</option>
        </select>
      </div>
      <label className="pf-toggle">
        <input type="checkbox" checked={Boolean(node.disabled)} onChange={(e) => onChange({ ...node, disabled: e.target.checked })} />
        <span className="pf-switch" aria-hidden />
        <span>Deactivate<span className="hint block">Items pass through this step unchanged.</span></span>
      </label>
      <div className="field">
        <label>Notes</label>
        <textarea className="input" rows={3} value={s.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} />
      </div>
      {toggle("notes_on_canvas", "Show the notes on the canvas", "Under the step's name.")}
    </div>
  );
}

export function NodeDetails({ flow, node, specs, models, run, onChange, onClose, onExecuteStep, running }: {
  flow: Automation; node: FlowNode; specs: Specs; models: ExperimentModel[]; run: RunRecord | null;
  onChange: (n: FlowNode) => void; onClose: () => void; onExecuteStep: (nodeId: string) => void; running: boolean;
}) {
  const spec: NodeSpec | undefined = specs[node.type];
  const [tab, setTab] = useState<"parameters" | "settings">("parameters");
  const [inView, setInView] = useState<View>("schema");
  const [outView, setOutView] = useState<View>("table");
  const parents = useMemo(() => flow.edges.filter((e) => e.target === node.id && e.port !== "ai")
    .map((e) => ({ edge: e, node: flow.nodes.find((n) => n.id === e.source) })).filter((p) => p.node), [flow, node.id]);
  const [parent, setParent] = useState(0);
  const [outPort, setOutPort] = useState("");
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const p = parents[parent];
  const input = p && run ? run.nodes[p.node!.id]?.outputs?.[p.edge.port || "main"] : undefined;
  const result = run?.nodes[node.id];
  const ports = Object.keys(result?.outputs ?? {});
  const shownPort = ports.includes(outPort) ? outPort : ports[0];
  const output = shownPort ? result?.outputs?.[shownPort] : undefined;
  const setParam = (key: string, value: unknown) => onChange({ ...node, params: { ...node.params, [key]: value } });

  return (
    <div className="nd-overlay" role="dialog" aria-label={`${node.name} details`}>
      <button className="nd-back" onClick={onClose}><ArrowLeft size={14} /> Back to canvas</button>
      <div className="nd">
        <section className="nd-side">
          <div className="nd-side-head">
            <strong>Input</strong>
            {parents.length > 1 && (
              <select className="as-select" value={parent} onChange={(e) => setParent(Number(e.target.value))}>
                {parents.map((x, i) => <option key={x.edge.id} value={i}>{x.node!.name}</option>)}
              </select>
            )}
            <span className="spacer" />
            {input && <span className="faint">{input.count} item{input.count === 1 ? "" : "s"}</span>}
            {input && <ViewSwitch view={inView} onView={setInView} />}
          </div>
          <div className="nd-side-body">
            {isTrigger(node.type) ? <div className="dv-empty">This trigger starts the workflow, so it has no input.</div>
              : !parents.length ? <div className="dv-empty">Nothing is connected to this step yet.</div>
              : input ? <DataView data={input} view={inView} empty="No items reached this step." />
              : (
                <div className="dv-empty">
                  <p>No input yet. Run the steps before this one to see what reaches it.</p>
                  <button className="btn small" onClick={() => onExecuteStep(p!.node!.id)} disabled={running}><Play size={13} /> Execute previous steps</button>
                </div>
              )}
            {input && <p className="faint nd-tip">Drag a field into a parameter to use it.</p>}
          </div>
        </section>

        <section className="nd-main">
          <div className="nd-head">
            <span className={`flow-chip${node.type === "model.predict" ? " model" : ""}`}><FlowIcon name={spec?.icon ?? ""} size={18} /></span>
            <input className="inspector-name" value={node.name} aria-label="Step name" onChange={(e) => onChange({ ...node, name: e.target.value })} />
            {!spec?.sub && (
              <button className="btn small primary nd-exec" onClick={() => onExecuteStep(node.id)} disabled={running}>
                {running ? <LoaderCircle size={13} className="spin" /> : <Play size={13} />} Execute step
              </button>
            )}
          </div>
          <div className="tabs nd-tabs">
            <button className={`tab${tab === "parameters" ? " active" : ""}`} onClick={() => setTab("parameters")}>Parameters</button>
            <button className={`tab${tab === "settings" ? " active" : ""}`} onClick={() => setTab("settings")}>Settings</button>
          </div>
          <div className="nd-body">
            {tab === "settings" ? <SettingsTab node={node} onChange={onChange} /> : (
              <>
                <p className="muted nd-desc">{spec?.description}</p>
                {node.type === "trigger.webhook" && <><label className="nd-label">Webhook address</label><Copyable text={webhookUrl(flow)} /><p className="hint">{flow.active ? "On: calls start a run." : "Turn the automation on to accept calls."}</p></>}
                {node.type === "trigger.form" && <><label className="nd-label">Form address</label><Copyable text={formUrl(flow)} /><p className="hint">{flow.active ? "On: open it in a browser." : "Turn the automation on to open the form."}</p></>}
                {spec?.params.map((param) => (
                  <ParamField key={param.key} spec={spec} param={param} params={node.params} models={models} onChange={setParam} selfId={flow.id} />
                ))}
                {spec && !spec.params.length && node.type !== "trigger.webhook" && <p className="faint">This step has no parameters.</p>}
                {spec?.ai_inputs && <p className="hint">Attach a chat model{spec.ai_inputs.includes("tool") ? ", memory and tools" : ""} with the + under this node on the canvas.</p>}
              </>
            )}
          </div>
        </section>

        <section className="nd-side">
          <div className="nd-side-head">
            <strong>Output</strong>
            {ports.length > 1 && (
              <span className="seg">{ports.map((port) => <button key={port} className={shownPort === port ? "on" : ""} onClick={() => setOutPort(port)}>{port}</button>)}</span>
            )}
            <span className="spacer" />
            {result?.status === "success" && <span className="ok-text"><Check size={13} /> {result.rows_out ?? 0} item{result.rows_out === 1 ? "" : "s"}</span>}
            {output && <ViewSwitch view={outView} onView={setOutView} />}
          </div>
          <div className="nd-side-body">
            {result?.status === "running" ? <div className="dv-empty"><LoaderCircle size={16} className="spin" /> Running…</div>
              : result?.error ? <div className="nd-error"><CircleAlert size={14} /> {result.error}</div> : null}
            {result?.status === "success" ? <DataView data={output} view={outView} empty="This step returned no items." />
              : !result || result.status === "waiting" ? (
                <div className="dv-empty">
                  <p>Execute this step to see its output.</p>
                  {!spec?.sub && <button className="btn small" onClick={() => onExecuteStep(node.id)} disabled={running}><Play size={13} /> Execute step</button>}
                </div>
              ) : result.status === "skipped" ? <div className="dv-empty">No items reached this step.</div> : null}
            {(result?.notes ?? []).map((n, i) => <p key={i} className="faint nd-tip">{n}</p>)}
            {outputsOf(node, spec).length === 0 && <p className="faint nd-tip">This step ends the workflow.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
