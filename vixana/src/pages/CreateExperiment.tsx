import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check } from "lucide-react";
import { api, type Capabilities, type EngineInfo, type SystemInfo } from "../lib/api";
import { ARCHITECTURES, inferColumnType, parseCsv } from "../lib/format";
import { useSession } from "../lib/session";
import { PageHead } from "../components/Shell";
import { DatasetPicker } from "../components/DatasetPicker";

const VIXANA_METHODS = ["core_v5_7", "g_final"];
const STEPS = ["Experiment and data details", "Target and features", "Training method", "Review and create"];
const PROBLEM_TYPES = [
  { value: "auto", label: "Auto", hint: "Detect from the target column" },
  { value: "classification", label: "Classification", hint: "Binary or multiclass" },
  { value: "regression", label: "Regression", hint: "Numeric target" },
];

type Preview = { header: string[]; rows: string[][]; rowCount: number };

const TARGET_NAMES = ["target", "label", "class", "y", "outcome"];

function guessTarget(header: string[]): string {
  return header.find((h) => TARGET_NAMES.includes(h.trim().toLowerCase())) ?? header[header.length - 1] ?? "";
}

async function readPreview(file: File): Promise<Preview> {
  const head = await file.slice(0, 512 * 1024).text();
  return parseCsv(head, 200);
}

export function CreateExperiment() {
  const navigate = useNavigate();
  const { stagedDataset, stageDataset } = useSession();
  const [step, setStep] = useState(0);
  const [name, setName] = useState(`automl-${new Date().toISOString().slice(0, 10)}`);
  const [file, setFile] = useState<File | null>(stagedDataset);
  const [testFile, setTestFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [target, setTarget] = useState("");
  const [problem, setProblem] = useState("auto");
  const [architecture, setArchitecture] = useState("core_v5_7");
  const [minutes, setMinutes] = useState(5);
  const [goal, setGoal] = useState(0.9);
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [systems, setSystems] = useState<SystemInfo[]>([]);
  const [compare, setCompare] = useState<string[]>([]);
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.capabilities().then(setCaps).catch(() => setCaps(null));
    api.systems().then((r) => setSystems(r.systems)).catch(() => setSystems([]));
    api.engines().then((r) => setEngines(r.engines)).catch(() => setEngines([]));
  }, []);
  useEffect(() => {
    if (stagedDataset) stageDataset(null);
  }, [stagedDataset, stageDataset]);
  useEffect(() => {
    if (!file) {
      setPreview(null);
      return;
    }
    readPreview(file).then((p) => {
      setPreview(p);
      setTarget((t) => (t && p.header.includes(t) ? t : guessTarget(p.header)));
    });
  }, [file]);

  const columnTypes = useMemo(() => {
    if (!preview) return {} as Record<string, string>;
    return Object.fromEntries(preview.header.map((h, i) => [h, inferColumnType(preview.rows.map((r) => r[i] ?? ""))]));
  }, [preview]);

  const methods = useMemo(() => {
    // Release 6.0 offers the two frozen engines only; the older research pipelines stay out of the product.
    const fallback = [
      { architecture: "core_v5_7", selectable: true, supported_task_types: ["auto", "classification", "regression"] },
      { architecture: "g_final", selectable: true, supported_task_types: ["auto", "classification", "regression"] },
    ];
    const listed = (caps?.architectures ?? fallback).filter((m) => VIXANA_METHODS.includes(m.architecture));
    const order = VIXANA_METHODS;
    const gpu = engines.find((e) => e.engine === "gpu");
    return [...listed]
      .sort((a, b) => order.indexOf(a.architecture) - order.indexOf(b.architecture))
      .map((m) => (m.architecture === "g_final" && m.selectable
        ? { ...m, selectable: !!gpu?.available, reason: gpu ? gpu.reason : "Checking the GPU…" }
        : { ...m, reason: "" }));
  }, [caps, engines]);
  const vixana = VIXANA_METHODS.includes(architecture);
  const vixanaName = ARCHITECTURES[architecture]?.short ?? "Vixana";
  useEffect(() => {
    if (architecture === "g_final" && !methods.find((m) => m.architecture === "g_final")?.selectable) setArchitecture("core_v5_7");
  }, [architecture, methods]);

  const nameOk = /^[A-Za-z0-9-]{1,63}$/.test(name);
  const canNext = [nameOk && !!file, !!target, minutes >= 1, true][step];

  const create = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("target_col", target);
      form.append("goal_metric", String(goal));
      form.append("max_minutes", String(minutes));
      form.append("architecture_mode", architecture);
      if (problem !== "auto") form.append("task_type", problem);
      if (testFile) form.append("final_test_file", testFile);
      if (vixana && compare.length) form.append("compare_systems", compare.join(","));
      const started = await api.startRun(form);
      await api.nameJob(started.run_id, name).catch(() => undefined);
      navigate(`/automl/${encodeURIComponent(started.run_id)}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };

  return (
    <>
      <PageHead title="New experiment" subtitle="Vixana trains, tunes and ensembles models on your table within the time budget." />
      <div className="wizard">
        <nav className="panel steps" aria-label="Steps">
          {STEPS.map((label, i) => (
            <div key={label} className={`step${i === step ? " active" : ""}${i < step ? " done" : ""}`}>
              <span className="num">{i < step ? <Check size={12} /> : i + 1}</span>
              {label}
            </div>
          ))}
        </nav>
        <section className="panel">
          {step === 0 && (
            <>
              <h2>Experiment and data details</h2>
              <div className="field">
                <label htmlFor="exp-name">Experiment name</label>
                <input id="exp-name" className="input" value={name} onChange={(e) => setName(e.target.value)} />
                <span className="hint">Up to 63 letters, digits and hyphens.{!nameOk && name && " This name is not valid."}</span>
              </div>
              <div className="field">
                <label>Input data</label>
                <DatasetPicker file={file} onFile={setFile} />
                {preview && <span className="hint">{preview.rowCount.toLocaleString()} rows · {preview.header.length} columns (from the first 512 KB)</span>}
              </div>
              <div className="field">
                <label>Test data (optional)</label>
                <DatasetPicker file={testFile} onFile={setTestFile} label="Optional CSV with the same columns, scored once after training" />
              </div>
            </>
          )}
          {step === 1 && preview && (
            <>
              <h2>Target and features</h2>
              <div className="field">
                <label htmlFor="target">Target</label>
                <select id="target" className="input" value={target} onChange={(e) => setTarget(e.target.value)}>
                  {preview.header.map((h) => <option key={h} value={h}>{h}</option>)}
                </select>
                <span className="hint">The column the model learns to predict. All other columns are features.</span>
              </div>
              <div className="field">
                <label>Machine learning problem type</label>
                <div className="grid-3">
                  {PROBLEM_TYPES.map((p) => (
                    <label key={p.value} className={`choice${problem === p.value ? " selected" : ""}`}>
                      <input type="radio" name="problem" checked={problem === p.value} onChange={() => setProblem(p.value)} />
                      <span><strong>{p.label}</strong><br /><span className="muted" style={{ fontSize: 12.5 }}>{p.hint}</span></span>
                    </label>
                  ))}
                </div>
              </div>
              <div className="panel flush">
                <div className="table-wrap" style={{ maxHeight: 320 }}>
                  <table className="table">
                    <thead><tr><th>Column</th><th>Detected type</th><th>Sample values</th><th>Role</th></tr></thead>
                    <tbody>
                      {preview.header.map((h, i) => (
                        <tr key={h} className={h === target ? "best" : ""}>
                          <td className="mono">{h}</td>
                          <td>{columnTypes[h]}</td>
                          <td className="muted">{preview.rows.slice(0, 3).map((r) => r[i]).join(", ")}</td>
                          <td>{h === target ? <span className="badge run">Target</span> : "Feature"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
          {step === 2 && (
            <>
              <h2>Training method</h2>
              <TrainingMethods methods={methods} selected={architecture} onSelect={setArchitecture} />
              {vixana && (
                <CompareSystems systems={systems} selected={compare} onChange={setCompare} minutes={minutes}
                  onSystems={setSystems}
                  vixanaLabel={ARCHITECTURES[architecture]?.short ?? "Vixana"} />
              )}
              <div className="grid-2" style={{ marginTop: 10 }}>
                <div className="field">
                  <label htmlFor="minutes">Maximum runtime (minutes)</label>
                  <input id="minutes" className="input" type="number" min={1} max={240} value={minutes} onChange={(e) => setMinutes(Math.max(1, Number(e.target.value) || 1))} />
                  <span className="hint">{vixanaName} plans its search to fit this budget (frozen soft limit 1.2×; 1 minute minimum).</span>
                </div>
                {!vixana && (
                  <div className="field">
                    <label htmlFor="goal">Target score (V5/V4 only)</label>
                    <input id="goal" className="input" type="number" step={0.01} min={0} max={1} value={goal} onChange={(e) => setGoal(Number(e.target.value))} />
                  </div>
                )}
              </div>
            </>
          )}
          {step === 3 && (
            <>
              <h2>Review and create</h2>
              <dl className="kv">
                <dt>Experiment name</dt><dd>{name}</dd>
                <dt>Input data</dt><dd>{file?.name} {preview && <span className="faint">({preview.rowCount.toLocaleString()} rows)</span>}</dd>
                <dt>Test data</dt><dd>{testFile?.name ?? "None"}</dd>
                <dt>Target</dt><dd className="mono">{target}</dd>
                <dt>Problem type</dt><dd>{PROBLEM_TYPES.find((p) => p.value === problem)?.label}</dd>
                <dt>Training method</dt><dd>{ARCHITECTURES[architecture]?.label ?? architecture}</dd>
                <dt>Maximum runtime</dt><dd>{minutes} min{vixana && compare.length > 0 && ` per system · about ${minutes * (compare.length + 1)} min in total`}</dd>
                {vixana && (
                  <><dt>Compare with</dt><dd>{compare.length ? compare.map((c) => systems.find((s) => s.system === c)?.label ?? c).join(", ") : "None (Vixana only)"}</dd></>
                )}
                <dt>Outputs</dt><dd>Model, leaderboard, metrics and a setup notebook in the job folder</dd>
              </dl>
              {vixana && (
                <div className="notice" style={{ marginTop: 14 }}>
                  {vixanaName} is research code (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED). The run is admitted through Gate 5 like every architecture.
                  {architecture === "g_final" && " It trains and predicts on the GPU; predictions with this model need the GPU too."}
                </div>
              )}
            </>
          )}
          {error && <div className="notice error" role="alert" style={{ marginTop: 14 }}>{error}</div>}
          <div className="row" style={{ marginTop: 18 }}>
            {step > 0 && <button className="btn" onClick={() => setStep(step - 1)} disabled={busy}>Previous</button>}
            <span className="spacer" />
            <button className="btn" onClick={() => navigate("/automl")} disabled={busy}>Cancel</button>
            {step < STEPS.length - 1 ? (
              <button className="btn primary" onClick={() => setStep(step + 1)} disabled={!canNext}>Next: {STEPS[step + 1]}</button>
            ) : (
              <button className="btn primary" onClick={create} disabled={busy || !file}>{busy ? "Creating…" : "Create experiment"}</button>
            )}
          </div>
        </section>
      </div>
    </>
  );
}

export type MethodOption = { architecture: string; selectable: boolean; reason?: string };

export function TrainingMethods({ methods, selected, onSelect }: {
  methods: MethodOption[];
  selected: string;
  onSelect: (architecture: string) => void;
}) {
  return (
    <>
      {methods.map((m) => {
        const info = ARCHITECTURES[m.architecture] ?? { label: m.architecture, description: "" };
        return (
          <label key={m.architecture} className={`choice${selected === m.architecture ? " selected" : ""}`} style={{ opacity: m.selectable ? 1 : 0.55 }}>
            <input type="radio" name="method" disabled={!m.selectable} checked={selected === m.architecture} onChange={() => onSelect(m.architecture)} />
            <span>
              <strong>{info.label}</strong>
              {m.architecture === "g_final" && m.selectable && <span className="badge ok" style={{ marginLeft: 8 }}>Most accurate</span>}
              {m.architecture === "core_v5_7" && <span className="badge" style={{ marginLeft: 8 }}>No GPU needed</span>}
              {!m.selectable && <span className="badge" style={{ marginLeft: 8 }}>Unavailable</span>}
              <br />
              <span className="muted" style={{ fontSize: 13 }}>{info.description}</span>
              {!m.selectable && m.reason && <><br /><span className="muted" style={{ fontSize: 12.5 }} data-testid={`reason-${m.architecture}`}>Not available: {m.reason}</span></>}
            </span>
          </label>
        );
      })}
    </>
  );
}

export function CompareSystems({ systems, selected, onChange, minutes, vixanaLabel = "Core V5.7.1", onSystems }: {
  systems: SystemInfo[];
  selected: string[];
  onChange: (next: string[]) => void;
  minutes: number;
  vixanaLabel?: string;
  onSystems?: (next: SystemInfo[]) => void;
}) {
  const others = systems.filter((s) => !s.vixana);
  const installed = others.filter((s) => s.installed).map((s) => s.system);
  const allOn = installed.length > 0 && installed.every((s) => selected.includes(s));
  const toggle = (name: string) => onChange(selected.includes(name) ? selected.filter((s) => s !== name) : [...selected, name]);
  const [error, setError] = useState<string | null>(null);
  const installing = others.some((s) => s.install?.state === "installing");
  // while something installs, refresh the list every 2 s so its progress and the finished state show
  useEffect(() => {
    if (!installing || !onSystems) return;
    const t = window.setInterval(() => void api.systems().then((r) => onSystems(r.systems)).catch(() => undefined), 2000);
    return () => window.clearInterval(t);
  }, [installing, onSystems]);
  const install = async (name: string) => {
    setError(null);
    try {
      await api.installSystem(name);
      const r = await api.systems();
      onSystems?.(r.systems);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };
  return (
    <div className="panel" style={{ marginTop: 6 }}>
      <div className="row" style={{ marginBottom: 8 }}>
        <h3 style={{ margin: 0 }}>Compare with other AutoML systems</h3>
        <span className="spacer" />
        <button type="button" className="btn" onClick={() => onChange(allOn ? [] : installed)} disabled={!installed.length}>
          {allOn ? "Clear all" : "Select all"}
        </button>
      </div>
      <p className="muted" style={{ margin: "0 0 10px", fontSize: 13 }}>
        Vixana {vixanaLabel} always runs. Every selected system trains on the same 80% of the rows with the same budget
        and CPU threads, and all are scored on the same held-out 20%. They run one after another
        {selected.length > 0 && <> (about {minutes * (selected.length + 1)} min in total)</>}. A system that is not
        installed yet can be added here; each is downloaded once into its own environment.
      </p>
      {error && <div className="notice error" style={{ marginBottom: 10 }}>{error}</div>}
      <div className="grid-3">
        <label className="choice selected" style={{ cursor: "default" }}>
          <input type="checkbox" checked disabled />
          <span><strong>Vixana {vixanaLabel}</strong><br /><span className="muted" style={{ fontSize: 12.5 }}>always included</span></span>
        </label>
        {others.map((s) => {
          const job = s.install?.state === "installing" ? s.install : null;
          return (
            <label key={s.system} className={`choice${selected.includes(s.system) ? " selected" : ""}`}>
              <input type="checkbox" aria-label={s.label} disabled={!s.installed} checked={selected.includes(s.system)} onChange={() => toggle(s.system)} />
              <span style={{ minWidth: 0 }}>
                <strong>{s.label}</strong><br />
                {s.installed ? (
                  <span className="muted" style={{ fontSize: 12.5 }}>{s.license} · installed</span>
                ) : job ? (
                  <span className="muted" style={{ fontSize: 12.5 }}>Installing… {job.log[job.log.length - 1] ?? ""}</span>
                ) : s.needs ? (
                  <span className="muted" style={{ fontSize: 12.5 }}>{s.needs}</span>
                ) : (
                  <>
                    {s.install?.state === "failed" && <span style={{ fontSize: 12.5, color: "var(--bad)" }}>Install failed: {s.install.log[s.install.log.length - 1]}<br /></span>}
                    <button type="button" className="btn small" style={{ marginTop: 6 }}
                      onClick={(e) => { e.preventDefault(); void install(s.system); }}>
                      Install{s.size_gb ? ` (≈ ${s.size_gb} GB)` : ""}
                    </button>
                  </>
                )}
              </span>
            </label>
          );
        })}
      </div>
    </div>
  );
}
