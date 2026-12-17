import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, Box, Database, FolderGit2, LoaderCircle, NotebookPen, Plus, Trash2, Upload, Workflow, X } from "lucide-react";
import { api, encodePath, type Extra, type LibraryDataset, type LibraryModel, type NotebookEntry, type StoredWorkflow } from "../lib/api";
import { METRIC_LABELS, bytes as size, fmt, when } from "../lib/format";
import { PageHead, useAutomationsEnabled } from "../components/Shell";
import { askConfirm } from "../components/ConfirmDialog";
import { ProjectsPanel } from "../components/ProjectsPanel";
import { DataCenter } from "./DataCenter";

type Tab = "datasets" | "models" | "notebooks" | "automations" | "projects";
const KINDS: Record<string, string> = { vixana: "Vixana", sklearn: "scikit-learn", onnx: "ONNX", huggingface: "Hugging Face" };
const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

// ------------------------------------------------------------------------------------------------ models
function ExtraNote({ extra, onDone }: { extra?: Extra; onDone: () => void }) {
  const [job, setJob] = useState(extra?.job ?? null);
  useEffect(() => {
    if (!job || job.status !== "running") return;
    const id = window.setInterval(async () => {
      const next = await api.extraJob(job.id).catch(() => null);
      if (next) setJob(next);
      if (next && next.status !== "running") onDone();
    }, 1200);
    return () => window.clearInterval(id);
  }, [job, onDone]);
  if (!extra || extra.installed) return null;
  return (
    <div className="notice">
      {extra.label} need extra Python packages on this computer.{" "}
      {job?.status === "running" ? <span><LoaderCircle size={13} className="spin" /> Installing…</span>
        : <button className="btn small" onClick={() => void api.installExtra(extra.name).then(setJob)}>Install support</button>}
      {job?.status === "error" && <pre className="ai-log">{job.lines.slice(-12).join("\n")}</pre>}
    </div>
  );
}

function UploadModel({ tasks, extras, onDone, onClose }: { tasks: string[]; extras: Extra[]; onDone: () => void; onClose: () => void }) {
  const [kind, setKind] = useState<"vixana" | "sklearn" | "onnx" | "huggingface">("huggingface");
  const [name, setName] = useState("");
  const [hfId, setHfId] = useState("");
  const [task, setTask] = useState("text-classification");
  const [textColumn, setTextColumn] = useState("text");
  const [features, setFeatures] = useState("");
  const [trust, setTrust] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const accept = { vixana: ".vixana,.pkl", sklearn: ".joblib,.pkl,.pickle", onnx: ".onnx", huggingface: "" }[kind];
  const extra = extras.find((e) => e.name === (kind === "huggingface" ? "huggingface" : kind === "onnx" ? "onnx" : ""));

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.uploadModel({
        kind, name, hf_id: kind === "huggingface" ? hfId : "", task: kind === "huggingface" ? task : "",
        text_column: kind === "huggingface" ? textColumn : "", features, trust: trust ? "true" : "false",
      }, files);
      onDone();
    } catch (exc) {
      setError(message(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <div className="section-title"><h2>Add a model</h2><span className="spacer" /><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={15} /></button></div>
      <div className="data-form">
        <label className="field"><span>Kind</span>
          <select className="input" value={kind} onChange={(e) => { setKind(e.target.value as typeof kind); setFiles([]); }}>
            <option value="huggingface">Hugging Face (a model id, or its downloaded folder)</option>
            <option value="onnx">ONNX (.onnx)</option>
            <option value="sklearn">scikit-learn (.joblib, .pkl)</option>
            <option value="vixana">Vixana model file (.vixana)</option>
          </select>
        </label>
        <label className="field"><span>Name</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. review sentiment" /></label>
        {kind === "huggingface" && (
          <>
            <label className="field"><span>Model id on Hugging Face</span>
              <input className="input mono" value={hfId} onChange={(e) => setHfId(e.target.value)} placeholder="distilbert/distilbert-base-uncased-finetuned-sst-2-english" />
              <span className="hint">Downloaded the first time it runs. Or leave it empty and choose a downloaded model folder below.</span></label>
            <label className="field"><span>Task</span>
              <select className="input" value={task} onChange={(e) => setTask(e.target.value)}>{tasks.map((t) => <option key={t}>{t}</option>)}</select></label>
            <label className="field"><span>Input column</span><input className="input mono" value={textColumn} onChange={(e) => setTextColumn(e.target.value)} />
              <span className="hint">The field that holds the text in your rows.</span></label>
          </>
        )}
        {(kind === "onnx" || kind === "sklearn") && (
          <label className="field"><span>Feature columns, in order (optional)</span>
            <input className="input mono" value={features} onChange={(e) => setFeatures(e.target.value)} placeholder="age, plan, charge" />
            <span className="hint">When the file does not name its inputs, the columns to feed it.</span></label>
        )}
        <label className="field"><span>{kind === "huggingface" ? "Model folder (optional)" : "Model file"}</span>
          {kind === "huggingface"
            ? <input type="file" className="input" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} {...{ webkitdirectory: "", directory: "" }} />
            : <input type="file" className="input" accept={accept} onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />}
          {files.length > 0 && <span className="hint">{files.length} file{files.length > 1 ? "s" : ""}, {size(files.reduce((n, f) => n + f.size, 0))}</span>}
        </label>
        {kind === "sklearn" && (
          <label className="check-row">
            <input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} />
            I trust this file. (scikit-learn files can run code when they are opened; add only files you made or trust.)
          </label>
        )}
      </div>
      <ExtraNote extra={extra} onDone={onDone} />
      {error && <div className="notice error">{error}</div>}
      <div className="row" style={{ gap: 8, marginTop: 12 }}>
        <button className="btn primary" onClick={() => void submit()} disabled={busy || (kind !== "huggingface" && !files.length) || (kind === "huggingface" && !hfId && !files.length)}>
          {busy ? <LoaderCircle size={15} className="spin" /> : <Plus size={15} />} Add model
        </button>
      </div>
    </div>
  );
}

function Models({ items, tasks, reload }: { items: LibraryModel[]; tasks: string[]; reload: () => void }) {
  const [adding, setAdding] = useState(false);
  const [extras, setExtras] = useState<Extra[]>([]);
  const [error, setError] = useState<string | null>(null);
  const loadExtras = () => void api.extras().then((r) => setExtras(r.extras)).catch(() => undefined);
  useEffect(loadExtras, []);
  return (
    <div className="stack">
      <div className="data-bar">
        <p className="faint" style={{ margin: 0, fontSize: 12.5 }}>
          Models you trained here, and models from anywhere (Hugging Face, ONNX, scikit-learn). In an automation: the{" "}
          <strong>Vixana Model</strong> node. In a notebook: <code>vixana.predict("id", df)</code>.
        </p>
        <span className="spacer" />
        <button className="btn primary" onClick={() => setAdding(true)}><Upload size={15} /> Add a model</button>
      </div>
      {adding && <UploadModel tasks={tasks} extras={extras} onClose={() => setAdding(false)} onDone={() => { setAdding(false); reload(); loadExtras(); }} />}
      {error && <div className="notice error">{error}</div>}
      {!items.length ? <div className="panel empty"><Box size={26} strokeWidth={1.4} /><strong>No models yet</strong><span>Train one in <Link to="/automl">Experiments</Link>, or add one from anywhere (Hugging Face, ONNX, scikit-learn).</span></div> : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Kind</th><th>From</th><th>Task</th><th>Uses</th><th className="num">Score</th><th /></tr></thead>
              <tbody>
                {items.map((m) => (
                  <tr key={m.id}>
                    <td>{m.source === "trained" ? <Link to={`/automl/${m.id}`} className="row" style={{ display: "inline-flex" }}><Box size={14} /> {m.name}</Link>
                      : <span className="row"><Box size={14} /> {m.name}</span>}
                      <div className="faint mono" style={{ fontSize: 11.5 }}>{m.id}</div></td>
                    <td>{KINDS[m.kind] ?? m.kind}</td>
                    <td><span className={`badge${m.source === "trained" ? " ok" : ""}`}><span className="dot" />{m.source === "trained" ? "Trained here" : "Uploaded"}</span></td>
                    <td className="faint">{m.task ? String(m.task).toLowerCase() : ""}{m.target ? ` · ${m.target}` : ""}</td>
                    <td className="faint" style={{ maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {m.kind === "huggingface" ? (m.hf_id || "folder") + (m.text_column ? ` · text in ${m.text_column}` : "")
                        : m.features?.length ? `${m.features.length} columns: ${m.features.slice(0, 4).join(", ")}${m.features.length > 4 ? " …" : ""}`
                        : m.inputs?.length ? m.inputs.map((i) => i.name).join(", ") : ""}
                    </td>
                    <td className="num">{m.score != null ? `${METRIC_LABELS[m.metric ?? ""] ?? m.metric} ${fmt(m.score)}` : ""}</td>
                    <td>
                      {m.source === "uploaded" && (
                        <button className="icon-btn" title="Delete" aria-label={`Delete ${m.name}`}
                          onClick={() => void askConfirm({
                            title: "Delete model?",
                            message: `Delete the model "${m.name}"? This cannot be undone.`,
                            confirmLabel: "Delete",
                            danger: true,
                          }).then((ok) => { if (ok) void api.deleteModel(m.id).then(reload).catch((exc) => setError(message(exc))); })}>
                          <Trash2 size={15} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ notebooks
function NotebookTable({ items }: { items: NotebookEntry[] }) {
  return (
    <div className="panel flush"><div className="table-wrap"><table className="table">
      <thead><tr><th>Name</th><th>Where</th><th className="num">Changed</th></tr></thead>
      <tbody>{items.map((n) => (
        <tr key={n.path}><td><Link to={`/notebooks/${encodePath(n.path)}`} className="row" style={{ display: "inline-flex" }}><NotebookPen size={14} /> {n.name}</Link></td>
          <td className="faint">{n.area === "jobs" ? `Experiment ${n.folder.split("/")[0]}` : n.folder || "My notebooks"}</td>
          <td className="num faint">{when(n.modified)}</td></tr>
      ))}</tbody>
    </table></div></div>
  );
}

function Notebooks({ items }: { items: NotebookEntry[] | null }) {
  const mine = (items ?? []).filter((n) => n.area === "notebooks");
  const fromExperiments = (items ?? []).filter((n) => n.area === "jobs");
  return (
    <div className="stack">
      <div className="data-bar">
        <p className="faint" style={{ margin: 0, fontSize: 12.5 }}>
          Every notebook: the ones you made or uploaded (from Kaggle, Colab or GitHub), and the setup notebook each experiment wrote.
        </p>
        <span className="spacer" />
        <Link className="btn" to="/notebooks">Open Notebooks</Link>
      </div>
      {!items ? <p className="muted">Loading…</p> : !items.length ? <div className="panel empty"><strong>No notebooks yet</strong><span>Make one in <Link to="/notebooks?new=1">Notebooks</Link>, or finish an experiment.</span></div> : (
        <>
          <section className="stack" style={{ gap: 10 }}>
            <h2 className="data-sub">Your notebooks <span className="faint">{mine.length}</span></h2>
            {mine.length ? <NotebookTable items={mine} /> : <div className="panel empty">None of your own yet.</div>}
          </section>
          <section className="stack" style={{ gap: 10 }}>
            <h2 className="data-sub">From experiments <span className="faint">{fromExperiments.length}</span></h2>
            {fromExperiments.length ? <NotebookTable items={fromExperiments} /> : <div className="panel empty">Finished experiments write one here.</div>}
          </section>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ automations
function Automations({ enabled }: { enabled: boolean }) {
  const [items, setItems] = useState<StoredWorkflow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    api.n8nWorkflows().then((r) => setItems(r.workflows)).catch((exc) => { setItems([]); setError(message(exc)); });
  }, [enabled]);
  const stamp = (v: string) => (v ? new Date(v.includes("T") ? v : `${v.replace(" ", "T")}Z`).toLocaleString() : "—");
  return (
    <div className="stack">
      <div className="data-bar">
        <p className="faint" style={{ margin: 0, fontSize: 12.5 }}>
          Your automations run on n8n, with your models and data in them: the <strong>Vixana Model</strong> and <strong>Vixana Data</strong> nodes.
        </p>
        <span className="spacer" />
        {enabled && <Link className="btn primary" to="/automations/workflow/new"><Plus size={15} /> New automation</Link>}
      </div>
      {error && <div className="notice error">{error}</div>}
      {!enabled ? (
        <div className="panel empty"><strong>Automations are part of the desktop app</strong><span>Open Vixana on your computer to build and run them.</span></div>
      ) : !items ? <p className="muted">Loading…</p> : !items.length ? (
        <div className="panel empty">
          <Workflow size={26} strokeWidth={1.4} />
          <strong>No automations yet</strong>
          <span>Describe one to the assistant, or build it step by step.</span>
          <div><Link className="btn primary" to="/automations"><Workflow size={15} /> Open Automations</Link></div>
        </div>
      ) : (
        <div className="panel flush"><div className="table-wrap"><table className="table">
          <thead><tr><th>Name</th><th>State</th><th className="num">Steps</th><th className="num">Changed</th><th /></tr></thead>
          <tbody>{items.map((w) => (
            <tr key={w.id}>
              <td><Link to={`/automations/workflow/${encodeURIComponent(w.id)}`} className="row" style={{ display: "inline-flex" }}><Workflow size={14} /> {w.name}</Link></td>
              <td><span className={`badge${w.active ? " ok" : ""}`}><span className="dot" />{w.active ? "On" : "Off"}</span></td>
              <td className="num">{w.nodes}</td>
              <td className="num faint">{stamp(w.updated)}</td>
              <td style={{ textAlign: "right" }}><Link className="btn small" to={`/automations/workflow/${encodeURIComponent(w.id)}`}>Open</Link></td>
            </tr>
          ))}</tbody>
        </table></div></div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the page
export function Data() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) || "datasets";
  const [datasets, setDatasets] = useState<LibraryDataset[] | null>(null);
  const [models, setModels] = useState<LibraryModel[] | null>(null);
  const [tasks, setTasks] = useState<string[]>([]);
  const [notebooks, setNotebooks] = useState<NotebookEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const desktopTools = useAutomationsEnabled();
  const loadDatasets = () => void api.datasets().then((r) => setDatasets(r.datasets)).catch((exc) => setError(message(exc)));
  const loadModels = () => void api.libraryModels().then((r) => { setModels(r.models); setTasks(r.hf_tasks); }).catch((exc) => setError(message(exc)));
  useEffect(() => {
    loadDatasets();
    loadModels();
    void api.notebooks().then((r) => setNotebooks(r.notebooks)).catch(() => setNotebooks([]));
  }, []);
  const space = useMemo(() => (datasets ?? []).filter((d) => d.kept).reduce((n, d) => n + (d.size || 0), 0)
    + (models ?? []).reduce((n, m) => n + (m.size || 0), 0), [datasets, models]);

  const tabs: { key: Tab; label: string; count?: number; icon: typeof Database }[] = [
    { key: "datasets", label: "Data Center", count: datasets?.length, icon: Database },
    { key: "models", label: "Models", count: models?.length, icon: Box },
    { key: "notebooks", label: "Notebooks", count: notebooks?.length, icon: BookOpen },
    { key: "automations", label: "Automations", icon: Workflow },
    ...(desktopTools ? [{ key: "projects" as Tab, label: "Projects", icon: FolderGit2 }] : []),
  ];
  return (
    <>
      <PageHead
        title="Data"
        subtitle={`Everything Vixana keeps in one place: your data in buckets, models, notebooks, automations${desktopTools ? " and your code projects" : ""}.${space ? ` The library uses ${size(space)}.` : ""}`}
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      <div className="tabs" role="tablist">
        {tabs.map(({ key, label, count, icon: Icon }) => (
          <button key={key} role="tab" aria-selected={tab === key} className={`tab${tab === key ? " active" : ""}`} onClick={() => setParams({ tab: key })}>
            <span className="row" style={{ gap: 7 }}><Icon size={15} /> {label}{count != null && <span className="faint">{count}</span>}</span>
          </button>
        ))}
      </div>
      {tab === "datasets" && <DataCenter onChanged={loadDatasets} />}
      {tab === "models" && (models ? <Models items={models} tasks={tasks} reload={loadModels} /> : <p className="muted">Loading…</p>)}
      {tab === "notebooks" && <Notebooks items={notebooks} />}
      {tab === "automations" && <Automations enabled={desktopTools} />}
      {tab === "projects" && desktopTools && <ProjectsPanel />}
    </>
  );
}
