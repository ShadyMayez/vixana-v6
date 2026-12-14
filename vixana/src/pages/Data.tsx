import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  BookOpen, Box, Database, Download, FlaskConical, FolderGit2, LoaderCircle, NotebookPen, Pencil, Plus, Save, Trash2, Upload, Workflow, X,
} from "lucide-react";
import {
  api, encodePath, fetchFile, type DatasetPreview, type Extra, type LibraryDataset, type LibraryModel, type NotebookEntry, type StoredWorkflow,
} from "../lib/api";
import { METRIC_LABELS, fmt, when } from "../lib/format";
import { useSession } from "../lib/session";
import { PageHead, useAutomationsEnabled } from "../components/Shell";
import { askConfirm } from "../components/ConfirmDialog";
import { ProjectsPanel } from "../components/ProjectsPanel";
import { downloadFile } from "../lib/download";

type Tab = "datasets" | "models" | "notebooks" | "automations" | "projects";
const TABLES = ".csv,.tsv,.txt,.parquet,.pq,.feather,.json,.jsonl,.xlsx,.xls";
const SOURCE: Record<string, string> = {
  uploaded: "Uploaded", saved: "Saved", kept: "Kept", prepared: "Prepared", experiment: "Experiment data", prediction: "Predictions",
};
const KINDS: Record<string, string> = { vixana: "Vixana", sklearn: "scikit-learn", onnx: "ONNX", huggingface: "Hugging Face" };
const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

function size(bytes: number | undefined): string {
  if (!bytes) return "";
  const units = ["B", "KB", "MB", "GB"];
  let n = bytes, i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
  return `${n < 10 && i ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}

function notebookFor(datasetName: string, modelId?: string) {
  const code = [
    "# the Data section is `vixana` in every notebook",
    `df = vixana.load(${JSON.stringify(datasetName)})`,
    ...(modelId ? [`scored = vixana.predict(${JSON.stringify(modelId)}, df)`, "scored.head()"] : ["df.head()"]),
  ].join("\n");
  return {
    nbformat: 4, nbformat_minor: 5,
    metadata: { kernelspec: { name: "python3", display_name: "Python 3", language: "python" }, language_info: { name: "python" } },
    cells: [
      { cell_type: "markdown", metadata: {}, source: `# ${datasetName}` , id: "intro" },
      { cell_type: "code", metadata: {}, source: code, outputs: [], execution_count: null, id: "load" },
    ],
  };
}

// ------------------------------------------------------------------------------------------------ datasets
function Preview({ id, onClose }: { id: string; onClose: () => void }) {
  const [data, setData] = useState<DatasetPreview | null>(null);
  const [sheet, setSheet] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setData(null);
    api.datasetPreview(id, sheet).then(setData).catch((exc) => setError(message(exc)));
  }, [id, sheet]);
  return (
    <div className="panel data-preview">
      <div className="section-title">
        <h2>Preview</h2>
        {data && <span className="faint">{data.count.toLocaleString()} rows · {data.columns.length} columns</span>}
        {data && data.sheets.length > 1 && (
          <select className="as-select" value={sheet ?? data.sheets[0]} onChange={(e) => setSheet(e.target.value)} aria-label="Sheet">
            {data.sheets.map((s) => <option key={s}>{s}</option>)}
          </select>
        )}
        <span className="spacer" />
        <button className="icon-btn" aria-label="Close preview" onClick={onClose}><X size={15} /></button>
      </div>
      {error ? <div className="notice error">{error}</div> : !data ? <p className="muted"><LoaderCircle size={14} className="spin" /> Reading…</p> : (
        <>
          <div className="data-cols">
            {data.columns.map((c) => (
              <span key={c.name} className="data-col" title={`${c.type} · ${c.missing} missing${c.unique != null ? ` · ${c.unique} distinct` : ""}`}>
                <strong>{c.name}</strong><span>{c.type}{c.missing ? ` · ${c.missing} missing` : ""}</span>
              </span>
            ))}
          </div>
          <div className="table-wrap" style={{ maxHeight: 380 }}>
            <table className="table">
              <thead><tr>{data.columns.map((c) => <th key={c.name}>{c.name}</th>)}</tr></thead>
              <tbody>{data.rows.slice(0, 50).map((r, i) => (
                <tr key={i}>{data.columns.map((c) => <td key={c.name}>{r[c.name] == null ? "" : String(r[c.name])}</td>)}</tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function Datasets({ items, reload }: { items: LibraryDataset[]; reload: () => void }) {
  const navigate = useNavigate();
  const { stageDataset } = useSession();
  const picker = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "library" | "found">("all");

  async function act(key: string, job: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try {
      await job();
    } catch (exc) {
      setError(message(exc));
    } finally {
      setBusy(null);
    }
  }
  const upload = (files: FileList | null) => files?.length && act("upload", async () => {
    await api.uploadDatasets(Array.from(files));
    reload();
  });
  const train = (d: LibraryDataset) => act(`train:${d.id}`, async () => {
    stageDataset(await fetchFile(api.datasetDownloadUrl(d.id), d.name));
    navigate("/automl/create");
  });
  const notebook = (d: LibraryDataset) => act(`nb:${d.id}`, async () => {
    const kept = d.kept ? d : await api.keepDataset(d.id);
    const made = await api.createNotebook(`Explore ${kept.name.replace(/\.[^.]+$/, "")}`);
    await api.saveNotebook(made.path, notebookFor(kept.name));
    navigate(`/notebooks/${encodePath(made.path)}`);
  });
  const shown = items.filter((d) => filter === "all" || (filter === "library" ? d.kept : !d.kept));

  return (
    <div className="stack">
      <div className="data-bar">
        <span className="seg">
          {(["all", "library", "found"] as const).map((f) => (
            <button key={f} className={filter === f ? "on" : ""} onClick={() => setFilter(f)}>
              {f === "all" ? "All" : f === "library" ? "In the library" : "Found in experiments and predictions"}
            </button>
          ))}
        </span>
        <span className="spacer" />
        <input ref={picker} type="file" multiple accept={TABLES} hidden onChange={(e) => { void upload(e.target.files); e.target.value = ""; }} aria-label="Dataset files" />
        <button className="btn primary" onClick={() => picker.current?.click()} disabled={busy === "upload"}>
          {busy === "upload" ? <LoaderCircle size={15} className="spin" /> : <Upload size={15} />} Upload data
        </button>
      </div>
      <p className="faint" style={{ margin: 0, fontSize: 12.5 }}>
        CSV, Excel, Parquet, JSON. In a notebook: <code>vixana.load("name")</code>. In an automation: the <strong>Vixana Data</strong> node.
      </p>
      {error && <div className="notice error">{error}</div>}
      {!shown.length ? <div className="panel empty"><Database size={26} strokeWidth={1.4} /><strong>No datasets yet</strong><span>Upload a CSV or Excel file to keep it here, ready for experiments, notebooks and automations.</span></div> : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>From</th><th className="num">Rows</th><th className="num">Size</th><th className="num">Changed</th><th /></tr></thead>
              <tbody>
                {shown.map((d) => (
                  <tr key={d.id} className={open === d.id ? "selected" : ""}>
                    <td><button className="link-btn data-name" onClick={() => setOpen(open === d.id ? null : d.id)}><Database size={14} /> {d.name}</button>
                      {d.origin && !d.kept && <div className="faint mono" style={{ fontSize: 11.5 }}>{d.origin}</div>}</td>
                    <td><span className={`badge${d.kept ? " ok" : ""}`}><span className="dot" />{SOURCE[d.source] ?? d.source}</span></td>
                    <td className="num">{d.rows != null ? d.rows.toLocaleString() : ""}</td>
                    <td className="num faint">{size(d.size)}</td>
                    <td className="num faint">{when(d.created)}</td>
                    <td>
                      <span className="auto-actions">
                        {!d.kept && <button className="btn small" title="Copy it into the library" onClick={() => void act(`keep:${d.id}`, async () => { await api.keepDataset(d.id); reload(); })} disabled={busy !== null}><Save size={13} /> Keep</button>}
                        <Link className="icon-btn" title="Edit and prepare it (spreadsheet)" aria-label={`Edit ${d.name}`}
                          to={`/data/edit?id=${encodeURIComponent(d.id)}&name=${encodeURIComponent(d.name)}`}><Pencil size={15} /></Link>
                        <button className="icon-btn" title="Train a model on it" aria-label={`Train on ${d.name}`} onClick={() => void train(d)} disabled={busy !== null}><FlaskConical size={15} /></button>
                        <button className="icon-btn" title="Open in a new notebook" aria-label={`Open ${d.name} in a notebook`} onClick={() => void notebook(d)} disabled={busy !== null}><NotebookPen size={15} /></button>
                        <button className="icon-btn" title="Download" aria-label={`Download ${d.name}`} disabled={busy !== null}
                          onClick={() => void act(`dl:${d.id}`, () => downloadFile(api.datasetDownloadUrl(d.id), d.name))}><Download size={15} /></button>
                        {d.kept && <button className="icon-btn" title="Delete" aria-label={`Delete ${d.name}`} disabled={busy !== null}
                          onClick={() => void askConfirm({
                            title: "Delete dataset?",
                            message: `Delete "${d.name}" from the library? This cannot be undone.`,
                            confirmLabel: "Delete",
                            danger: true,
                          }).then((ok) => { if (ok) void act(`del:${d.id}`, async () => { await api.deleteDataset(d.id); reload(); }); })}><Trash2 size={15} /></button>}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {open && <Preview id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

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
    { key: "datasets", label: "Datasets", count: datasets?.length, icon: Database },
    { key: "models", label: "Models", count: models?.length, icon: Box },
    { key: "notebooks", label: "Notebooks", count: notebooks?.length, icon: BookOpen },
    { key: "automations", label: "Automations", icon: Workflow },
    ...(desktopTools ? [{ key: "projects" as Tab, label: "Projects", icon: FolderGit2 }] : []),
  ];
  return (
    <>
      <PageHead
        title="Data"
        subtitle={`Everything Vixana keeps in one place: datasets, models, notebooks, automations${desktopTools ? " and your code projects" : ""}.${space ? ` The library uses ${size(space)}.` : ""}`}
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      <div className="tabs" role="tablist">
        {tabs.map(({ key, label, count, icon: Icon }) => (
          <button key={key} role="tab" aria-selected={tab === key} className={`tab${tab === key ? " active" : ""}`} onClick={() => setParams({ tab: key })}>
            <span className="row" style={{ gap: 7 }}><Icon size={15} /> {label}{count != null && <span className="faint">{count}</span>}</span>
          </button>
        ))}
      </div>
      {tab === "datasets" && (datasets ? <Datasets items={datasets} reload={loadDatasets} /> : <p className="muted">Loading…</p>)}
      {tab === "models" && (models ? <Models items={models} tasks={tasks} reload={loadModels} /> : <p className="muted">Loading…</p>)}
      {tab === "notebooks" && <Notebooks items={notebooks} />}
      {tab === "automations" && <Automations enabled={desktopTools} />}
      {tab === "projects" && desktopTools && <ProjectsPanel />}
    </>
  );
}
