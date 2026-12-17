import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Download, FileCode2, NotebookPen, Square } from "lucide-react";
import { downloadFile } from "../lib/download";
import { api, downloadUrl, encodePath, type Comparison, type ComparisonRow, type JobDetail as Job, type LeaderboardRow } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { ARCHITECTURES, METRIC_LABELS, TASK_LABELS, duration, fmt, higherIsBetter, when } from "../lib/format";
import { PageHead, StatusBadge } from "../components/Shell";
import { PredictPanel } from "../components/PredictPanel";

const VIXANA_SYSTEMS = ["core_v5_7", "g_final"];

const TABS = ["Overview", "Comparison", "Model leaderboard", "Metrics", "Outputs", "Predict", "Job profile"] as const;
type Tab = (typeof TABS)[number];

export function JobDetail() {
  const { runId = "" } = useParams();
  const [tab, setTab] = useState<Tab>("Overview");
  const [pollActive, setPollActive] = useState(true);
  const { data: job, error } = usePoll(async () => {
    const next = await api.job(runId);
    if (!["running", "queued"].includes(next.status)) setPollActive(false);
    return next;
  }, 2500, pollActive);

  if (error && !job) return <div className="notice error">Could not load job {runId}: {error}</div>;
  if (!job) return <div className="panel empty">Loading job…</div>;
  const core = job.core_v5_7;
  const running = ["running", "queued"].includes(job.status);

  return (
    <>
      <PageHead
        title={job.name}
        subtitle={<><span className="mono">{job.run_id}</span> · {ARCHITECTURES[job.architecture]?.label ?? job.architecture}</>}
        actions={
          <>
            <StatusBadge status={job.status} />
            {running && <button className="btn danger" title="Marks the job stopped. Core V5.7.1 finishes its current fit in the background and G-final's GPU worker is stopped; the result is discarded." onClick={() => void api.stopJob(job.run_id)}><Square size={13} /> Stop</button>}
            {job.notebook_path && <Link className="btn" to={`/notebooks/jobs/${encodePath(job.notebook_path)}`}><NotebookPen size={14} /> Open notebook</Link>}
          </>
        }
      />
      <div className="tabs" role="tablist">
        {TABS.filter((t) => t !== "Comparison" || job.compare_systems.length > 0 || job.comparison).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={`tab${tab === t ? " active" : ""}`} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>
      {tab === "Overview" && <Overview job={job} />}
      {tab === "Comparison" && (job.comparison ? <ComparisonTable comparison={job.comparison} /> : <Pending job={job} what="The comparison" />)}
      {tab === "Model leaderboard" && (core ? <Leaderboard rows={core.leaderboard} metric={core.metric_id} /> : <Pending job={job} what="The leaderboard" />)}
      {tab === "Metrics" && <Metrics job={job} />}
      {tab === "Outputs" && <Outputs job={job} />}
      {tab === "Predict" && (job.registry_model_id ? <PredictPanel modelId={job.registry_model_id} /> : <Pending job={job} what="Prediction" />)}
      {tab === "Job profile" && <Profile job={job} />}
    </>
  );
}

function Pending({ job, what }: { job: Job; what: string }) {
  return <div className="panel empty">{["running", "queued"].includes(job.status) ? `${what} appears when the job completes.` : `${what} is not available for this job.`}</div>;
}

// A completed run that used under 90% of its budget did not stop short: every candidate finished. Filling the
// budget with more search was tested and rejected (docs/research/budget_fill_v1_result.md).
export function finishedEarly(job: Job): boolean {
  const seconds = job.core_v5_7?.fit_seconds ?? job.elapsed_seconds;
  return job.status === "completed" && !!job.budget_minutes && seconds != null && seconds < 0.9 * job.budget_minutes * 60;
}

// The honest headline: with a comparison, Vixana's score on the outer folds (models that never saw those rows,
// the same folds as every other system). Without one, the engine's own out-of-fold score, whose ensemble weights
// were chosen on those same rows, so it reads slightly high.
export function headline(job: Job): { value: number | null; note: string } {
  const core = job.core_v5_7;
  const vix = job.comparison?.results.find((r) => VIXANA_SYSTEMS.includes(r.system));
  if (vix?.primary != null) {
    return { value: vix.primary, note: `${job.comparison?.folds ?? 5}-fold cross-validation, same folds as every system` };
  }
  if (core) {
    return { value: core.oof_metrics[core.metric_id] ?? core.ensemble_selection_score,
             note: "out-of-fold; ensemble chosen on these rows (slightly optimistic)" };
  }
  return { value: job.status === "completed" ? job.score : null, note: "out-of-fold" };
}

// A comparison runs every system once per fold with the full budget, then trains the final model: tell the user
// how long that is, so a "1 min" job that takes half an hour does not look stuck.
export function comparisonPlan(job: Job): string | null {
  const c = job.comparison;
  const systems = job.compare_systems.length || (c ? c.results.length - 1 : 0);
  if (!systems || !["running", "queued"].includes(job.status)) return null;
  const folds = c?.folds ?? 5;
  const budget = c?.budget_seconds ?? (job.budget_minutes ?? 1) * 60;
  const total = ((systems + 1) * folds + 1) * budget;
  const now = c?.results.find((r) => r.status === "RUNNING");
  const done = c?.results.filter((r) => ["COMPLETED", "FAILED", "UNAVAILABLE", "SKIPPED"].includes(r.status)).length ?? 0;
  return `Comparing Vixana with ${systems} system(s): each trains ${folds} times (${duration(budget)} per fit), then the final model is trained — about ${duration(total)} in all. `
    + (now ? `Now: ${now.label}${now.progress ? `, ${now.progress}` : ""} (${done} of ${systems + 1} systems done).` : done ? `${done} of ${systems + 1} systems done; training the final model.` : "Starting…");
}

function Overview({ job }: { job: Job }) {
  const core = job.core_v5_7;
  const best = core?.leaderboard.find((r) => r.ensemble_weight > 0);
  const top = headline(job);
  const metric = core?.metric_id ?? job.comparison?.metric_id ?? job.metric;
  const task = core?.task_type ?? job.comparison?.task_type ?? job.task_type;
  const plan = comparisonPlan(job);
  const running = ["running", "queued"].includes(job.status);
  return (
    <div className="stack">
      {job.error && <div className="notice error">{job.error}</div>}
      {plan && <div className="notice" role="status">{plan}</div>}
      <div className="grid-3">
        <div className="stat"><div className="label">Objective ({METRIC_LABELS[metric] ?? (metric || "—")})</div><div className="value">{top.value != null ? fmt(top.value) : "—"}</div><div className="faint" style={{ fontSize: 12 }}>{top.note}</div></div>
        <div className="stat"><div className="label">Problem type</div><div className="value" style={{ fontSize: 17 }}>{TASK_LABELS[task] ?? (running ? "Detecting…" : "—")}</div><div className="faint" style={{ fontSize: 12 }}>target <span className="mono">{job.target}</span></div></div>
        <div className="stat"><div className="label">{running ? "Elapsed" : "Duration"}</div><div className="value">{duration(job.elapsed_seconds ?? core?.fit_seconds)}</div><div className="faint" style={{ fontSize: 12 }}>budget {job.budget_minutes ?? "—"} min{job.compare_systems.length || job.comparison ? " per fit" : ""}</div></div>
      </div>
      {finishedEarly(job) && (
        <div className="notice">Finished before the time budget: every candidate model finished, and more time would not change the result.</div>
      )}
      {core && (
        <div className="panel">
          <h2>Best model</h2>
          <p style={{ margin: 0 }}>
            Weighted ensemble of {Object.keys(core.ensemble_weights).length} member(s)
            {best && <> — largest member <strong>{best.model}</strong> ({fmt(best.ensemble_weight, 2)})</>}. Route <code>{core.route}</code>.
          </p>
        </div>
      )}
      <div className="panel">
        <h2>Training log</h2>
        <div className="log" aria-live="polite">{job.messages.length ? job.messages.join("\n") : "Waiting for the first update…"}</div>
      </div>
    </div>
  );
}

export function Leaderboard({ rows, metric }: { rows: LeaderboardRow[]; metric: string }) {
  const completed = rows.filter((r) => r.status === "COMPLETED");
  const skipped = rows.filter((r) => r.status !== "COMPLETED");
  const maxWeight = Math.max(0.0001, ...completed.map((r) => r.ensemble_weight));
  return (
    <div className="stack">
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Candidate</th>
                <th className="num">CV {METRIC_LABELS[metric] ?? metric} {higherIsBetter(metric) ? "↑" : "↓"}</th>
                <th className="num">Ensemble weight</th>
                <th>Final model</th>
                <th className="num">CV passes</th>
                <th className="num">Train time</th>
              </tr>
            </thead>
            <tbody>
              {completed.map((r, i) => (
                <tr key={r.model} className={i === 0 ? "best" : ""}>
                  <td className="mono">{r.model}{i === 0 && <span className="badge ok" style={{ marginLeft: 8 }}>Top weight</span>}</td>
                  <td className="num">{fmt(r.cv_score)}</td>
                  <td className="num">
                    <div className="bar-cell">
                      <span className="bar" style={{ width: `${Math.round((60 * r.ensemble_weight) / maxWeight)}px`, opacity: r.ensemble_weight ? 1 : 0.15 }} />
                      {fmt(r.ensemble_weight, 2)}
                    </div>
                  </td>
                  <td>{r.final_mode ?? "—"}</td>
                  <td className="num">{r.cv_repeats || "—"}</td>
                  <td className="num">{duration(r.seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {skipped.length > 0 && (
        <details className="panel">
          <summary className="muted" style={{ cursor: "pointer" }}>{skipped.length} candidate(s) skipped or failed</summary>
          <ul style={{ margin: "10px 0 0", paddingLeft: 18 }}>
            {skipped.map((r) => <li key={r.model}><span className="mono">{r.model}</span> <span className="faint">— {r.note || r.status}</span></li>)}
          </ul>
        </details>
      )}
    </div>
  );
}

function MetricTable({ title, values, note }: { title: string; values: Record<string, number>; note: string }) {
  const keys = Object.keys(values);
  return (
    <div className="panel">
      <h2>{title}</h2>
      <p className="muted" style={{ marginTop: -4 }}>{note}</p>
      {keys.length ? (
        <table className="table">
          <tbody>{keys.map((k) => <tr key={k}><td>{METRIC_LABELS[k] ?? k}</td><td className="num">{fmt(values[k])}</td></tr>)}</tbody>
        </table>
      ) : <div className="muted">No values.</div>}
    </div>
  );
}

function Metrics({ job }: { job: Job }) {
  const core = job.core_v5_7;
  if (!core && !Object.keys(job.metrics ?? {}).length) return <Pending job={job} what="Metrics" />;
  const cmp = job.comparison;
  const held = cmp?.results.find((r) => VIXANA_SYSTEMS.includes(r.system) && r.status === "COMPLETED");
  const oofNote = cmp?.folds
    ? `The saved model's own cross-validation on all ${cmp.holdout_rows} rows. The Comparison tab cross-validates every system on the same rows with its own ${cmp.folds} folds, so the two agree up to the folds.`
    : cmp
      ? `Cross-validation on the ${cmp.train_rows} training rows. The Comparison tab scores the ${cmp.holdout_rows} held-out rows, so its numbers differ.`
      : "Cross-validated predictions of the final ensemble on rows it did not train on.";
  return (
    <div className="grid-2">
      <MetricTable title="Development (out-of-fold)" values={core?.oof_metrics ?? job.metrics} note={oofNote} />
      {held && Object.keys(held.metrics).length > 0 && (
        <MetricTable title={cmp!.folds ? `Comparison (${cmp!.folds}-fold, all rows)` : "Comparison held-out rows"} values={held.metrics}
          note={cmp!.folds
            ? `Vixana in the comparison: trained ${cmp!.folds} times on the comparison's folds, every one of the ${cmp!.holdout_rows} rows predicted once by a model that never saw it. Accuracy, balanced accuracy and F1 use a 0.5 cut-off.`
            : `The same model scored once on the ${cmp!.holdout_rows} rows kept out for the comparison. Accuracy, balanced accuracy and F1 use a 0.5 cut-off.`} />
      )}
      {core?.test_metrics && Object.keys(core.test_metrics).length > 0 ? (
        <MetricTable title="Test file" values={core.test_metrics} note="Scored once on the test CSV supplied with the experiment." />
      ) : (
        <div className="panel"><h2>Test file</h2><p className="muted">No test file was supplied. Add one when you create an experiment to get untouched test scores.</p></div>
      )}
    </div>
  );
}

function Outputs({ job }: { job: Job }) {
  const keyFiles = [
    { file: "model/vixana_core_v5_7_model.pkl", label: "Model", hint: "VixanaCoreV57Model.load(path)" },
    { file: "vixana_core_v5_7_setup.ipynb", label: "Setup notebook", hint: "Settings, results and reproduction code" },
    { file: "leaderboard.csv", label: "Leaderboard", hint: "All candidates" },
    { file: "metrics.json", label: "Metrics", hint: "Out-of-fold and test" },
    { file: "model_bundle/deployable.joblib", label: "Deployable bundle", hint: "Registry format" },
  ].filter((f) => job.files.includes(f.file));
  return (
    <div className="stack">
      {keyFiles.length > 0 && (
        <div className="grid-3">
          {keyFiles.map((f) => (
            <div key={f.file} className="panel">
              <h3><FileCode2 size={14} style={{ verticalAlign: -2 }} /> {f.label}</h3>
              <div className="faint mono" style={{ fontSize: 12, marginBottom: 10 }}>{f.file}</div>
              <div className="row">
                <button className="btn" onClick={() => void downloadFile(downloadUrl(job.run_id, f.file), f.file.split("/").pop() ?? f.file)}><Download size={14} /> Download</button>
                {f.file.endsWith(".ipynb") && <Link className="btn" to={`/notebooks/jobs/${encodePath(`${job.run_id}/${f.file}`)}`}>Open notebook</Link>}
              </div>
              <div className="faint" style={{ fontSize: 12, marginTop: 8 }}>{f.hint}</div>
            </div>
          ))}
        </div>
      )}
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>All files in the job folder</th><th /></tr></thead>
            <tbody>
              {job.files.length ? job.files.map((f) => (
                <tr key={f}><td className="mono">{f}</td><td style={{ textAlign: "right" }}><button className="link-btn" onClick={() => void downloadFile(downloadUrl(job.run_id, f), f.split("/").pop() ?? f)}>Download</button></td></tr>
              )) : <tr><td className="muted">No files yet.</td><td /></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function Profile({ job }: { job: Job }) {
  const core = job.core_v5_7;
  const contract = job.architecture_contract as Record<string, string> | null;
  return (
    <div className="grid-2">
      <div className="panel">
        <h2>Job settings</h2>
        <dl className="kv">
          <dt>Job ID</dt><dd className="mono">{job.run_id}</dd>
          <dt>Dataset</dt><dd>{job.dataset || "—"}</dd>
          <dt>Target</dt><dd className="mono">{job.target}</dd>
          <dt>Created</dt><dd>{when(job.started_at)}</dd>
          <dt>Time budget</dt><dd>{job.budget_minutes ?? "—"} min</dd>
          {core && <><dt>Seed / threads</dt><dd>{core.seed} / {core.threads} CPU</dd></>}
          {core && <><dt>Core identity</dt><dd className="mono">{core.core_identity}</dd></>}
          {core && <><dt>Execution class</dt><dd className="mono">{core.execution_class}</dd></>}
          {core?.positive_class && <><dt>Positive class</dt><dd className="mono">{core.positive_class}</dd></>}
        </dl>
      </div>
      <div className="panel">
        <h2>Gate 5 admission</h2>
        {contract ? (
          <dl className="kv">
            <dt>Requested</dt><dd className="mono">{contract.requested}</dd>
            <dt>Admitted</dt><dd className="mono">{contract.admitted}</dd>
            <dt>Executed</dt><dd className="mono">{contract.executed ?? "—"}</dd>
            <dt>Decision</dt><dd>{contract.admission_decision}</dd>
            <dt>Adapter</dt><dd className="mono">{contract.adapter_identity}</dd>
            <dt>Receipt</dt><dd className="mono" style={{ fontSize: 11.5 }}>{contract.admission_receipt_identity}</dd>
          </dl>
        ) : <p className="muted">Admission details are kept only while the backend runs this job.</p>}
      </div>
      {core && (
        <div className="panel" style={{ gridColumn: "1 / -1" }}>
          <h2>Data preparation and notes</h2>
          <dl className="kv">
            {Object.entries(core.prep_report).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd className="mono">{v.length ? v.join(", ") : "—"}</dd></Fragment>)}
          </dl>
          <ul style={{ marginBottom: 0 }}>{core.notes.map((n, i) => <li key={i} className="muted">{n}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

const STATUS_LABEL: Record<string, string> = {
  PENDING: "waiting", RUNNING: "running", COMPLETED: "completed", FAILED: "failed", UNAVAILABLE: "not installed", SKIPPED: "skipped",
};

export function ComparisonTable({ comparison }: { comparison: Comparison }) {
  const metric = comparison.metric_id;
  const extra = ["accuracy", "balanced_accuracy", "f1", "f1_macro", "log_loss", "roc_auc", "rmse", "r2"].filter(
    (k) => k !== metric && comparison.results.some((r) => r.metrics[k] != null),
  );
  const active = comparison.results.filter((r) => r.status === "PENDING" || r.status === "RUNNING").length;
  const finished = active === 0;
  // The ranking is final only when every system has finished; before that, keep the run order.
  const rows = finished ? [...comparison.results].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)) : comparison.results;
  const scores = rows.map((r) => r.primary).filter((v): v is number => v != null && Number.isFinite(v));
  const best = scores.length ? (comparison.higher_is_better ? Math.max(...scores) : Math.min(...scores)) : null;
  const worst = scores.length ? (comparison.higher_is_better ? Math.min(...scores) : Math.max(...scores)) : null;
  const barWidth = (v: number | null) => {
    if (v == null || best == null || worst == null || best === worst) return v == null ? 0 : 80;
    return Math.round(20 + 60 * (1 - Math.abs(best - v) / Math.abs(best - worst)));
  };
  // "Best" only when the noise check says the top system's lead is real (every other system behind it)
  const sig = comparison.significance && !comparison.significance.error ? comparison.significance : null;
  const label = (system: string) => sig?.labels?.[system] ?? comparison.results.find((r) => r.system === system)?.label ?? system;
  const tied = sig ? Object.entries(sig.systems ?? {}).filter(([, v]) => v.verdict === "tied").map(([k]) => label(k)) : [];
  const thresholdMetrics = extra.some((k) => ["accuracy", "balanced_accuracy", "f1", "f1_macro"].includes(k));
  const gapText = (r: ComparisonRow) => {
    if (r.verdict === "top") return "top";
    if (r.gap == null || r.gap_low == null || r.gap_high == null) return "—";
    return `${fmt(r.gap)} [${fmt(r.gap_low)}, ${fmt(r.gap_high)}]`;
  };
  return (
    <div className="stack">
      <div className="notice">{comparison.protocol}. {METRIC_LABELS[metric] ?? metric}: {comparison.higher_is_better ? "higher" : "lower"} is better.</div>
      {finished && sig?.winner && (
        <div className="notice">{label(sig.winner)} wins on these {comparison.holdout_rows} {comparison.folds ? "rows" : "held-out rows"}: every other system is behind it beyond noise.</div>
      )}
      {finished && sig && !sig.winner && sig.top && (
        <div className="notice">
          No clear winner on these {comparison.holdout_rows} rows: {tied.join(" and ")} {tied.length === 1 ? "is" : "are"} within noise of the top score.
        </div>
      )}
      {finished && !sig && (
        <div className="notice">This run was made before the noise check; re-run the comparison to see whether the lead is real.</div>
      )}
      {!finished && (
        <div className="notice">
          {comparison.results.length - active} of {comparison.results.length} systems finished. The ranking and the best
          system are shown when all of them are done.
        </div>
      )}
      {comparison.holdout_rows < 200 && (
        <div className="notice">
          Only {comparison.holdout_rows} {comparison.folds ? "rows" : "held-out rows"}: small differences between systems are likely noise. Use more data for a
          reliable ranking.
        </div>
      )}
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th className="num">Rank</th>
                <th>System</th>
                <th className="num">{comparison.folds ? `${comparison.folds}-fold` : "Held-out"} {METRIC_LABELS[metric] ?? metric} {comparison.higher_is_better ? "↑" : "↓"}</th>
                <th className="num">Gap to top (95% interval)</th>
                <th className="num" title="Each system's own estimate on its training rows. It is optimistic for every system and is not the comparison.">
                  Own validation (training rows)
                </th>
                {extra.map((k) => <th key={k} className="num">{METRIC_LABELS[k] ?? k}</th>)}
                <th className="num" title="One fit and predict (the budget each fit gets), timed inside each system's own process">{comparison.folds ? "Time per fit" : "Train time"}</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.system} className={VIXANA_SYSTEMS.includes(r.system) ? "best" : ""}>
                  <td className="num">{finished ? (r.rank ?? "—") : "—"}</td>
                  <td>
                    <strong>{r.label}</strong>
                    {finished && r.rank === 1 && (sig?.winner === r.system
                      ? <span className="badge ok" style={{ marginLeft: 8 }}>Best</span>
                      : <span className="badge" style={{ marginLeft: 8 }}>{sig ? "Top score, not a clear win" : "Top score"}</span>)}
                  </td>
                  <td className="num">
                    <div className="bar-cell">
                      {r.primary != null && <span className="bar" style={{ width: `${barWidth(r.primary)}px`, background: VIXANA_SYSTEMS.includes(r.system) ? "var(--automl)" : "var(--accent)" }} />}
                      {fmt(r.primary)}
                    </div>
                  </td>
                  <td className="num">
                    {gapText(r)}
                    {r.verdict === "tied" && <span className="badge" style={{ marginLeft: 6 }}>Tied</span>}
                    {r.verdict === "behind" && <span className="badge bad" style={{ marginLeft: 6 }}>Behind</span>}
                  </td>
                  <td className="num">{r.own_validation != null ? fmt(r.own_validation) : "—"}</td>
                  {extra.map((k) => <td key={k} className="num">{fmt(r.metrics[k])}</td>)}
                  <td className="num">{duration(r.seconds)}</td>
                  <td>
                    <span className={`badge ${r.status === "COMPLETED" ? "ok" : r.status === "RUNNING" || r.status === "PENDING" ? "run" : r.status === "FAILED" ? "bad" : ""}`}>
                      <span className="dot" />{STATUS_LABEL[r.status] ?? r.status}{r.status === "RUNNING" && r.progress ? ` · ${r.progress}` : ""}
                    </span>
                    {r.error && <div className="faint" style={{ fontSize: 12, marginTop: 4, maxWidth: 320 }}>{r.error}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {thresholdMetrics && <p className="faint" style={{ fontSize: 12.5, margin: 0 }}>Accuracy, balanced accuracy and F1 use a 0.5 cut-off; ROC AUC does not.</p>}
      <p className="faint" style={{ fontSize: 12.5, margin: 0 }}>
        Own validation is each system's own estimate on its training rows: optimistic for every system, and not the comparison.
        {comparison.folds ? "Every system's out-of-fold prediction for every row" : "The held-out rows and every system's predictions"} {comparison.folds ? "is" : "are"} in <code>holdout_predictions.csv</code> in the run folder.
      </p>
    </div>
  );
}
