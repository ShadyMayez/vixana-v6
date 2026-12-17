import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, NotebookPen, Plus, Square, Upload } from "lucide-react";
import { api, type JobSummary } from "../lib/api";
import { ARCHITECTURES, METRIC_LABELS, duration, fmt, when } from "../lib/format";
import { isDesktop } from "../lib/desktop";
import { useSession } from "../lib/session";
import { usePoll } from "../lib/usePoll";
import { StatusBadge } from "../components/Shell";

function greeting(): string {
  const h = new Date().getHours();
  return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** The dark card at the top: drop a table (or choose one) to start an experiment. */
function StartCard() {
  const navigate = useNavigate();
  const { stageDataset } = useSession();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const take = (file?: File) => {
    if (!file) return;
    stageDataset(file);
    navigate("/automl/create");
  };
  return (
    <section
      className={`home-start${over ? " over" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        take(e.dataTransfer.files?.[0]);
      }}
    >
      <div className="home-start-main">
        <span className="home-start-label">New experiment</span>
        <h2>Train a model on a table</h2>
        <p>Vixana trains many models, checks each one on rows it has not seen, and joins the best into one predictor.</p>
        <div className="row" style={{ gap: 14, marginTop: 22 }}>
          <button className="btn light" aria-label="Choose a table to train on" onClick={() => input.current?.click()}>
            <Upload size={15} /> Choose a CSV file
          </button>
          <span className="home-start-hint">or drop it on this card</span>
        </div>
        <input ref={input} type="file" accept=".csv,text/csv" hidden data-testid="home-dataset-input" onChange={(e) => take(e.target.files?.[0])} />
      </div>
      <ol className="home-steps">
        <li><span>1</span><div><strong>Add a table</strong>One row per example, one column to predict.</div></li>
        <li><span>2</span><div><strong>Pick the target</strong>And how long Vixana may train.</div></li>
        <li><span>3</span><div><strong>Use the model</strong>Predict new rows, or run it in an automation.</div></li>
      </ol>
    </section>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="home-stat">
      <span className="label">{label}</span>
      <span className="value">{value}</span>
      {note && <span className="note">{note}</span>}
    </div>
  );
}

function latestResult(jobs: JobSummary[]): { value: string; note: string } {
  const done = jobs.find((j) => j.status === "completed" && j.score != null);
  if (!done) return { value: "—", note: "No finished experiment yet" };
  return { value: fmt(done.score, 3), note: `${METRIC_LABELS[done.metric] ?? done.metric} · ${done.name}` };
}

/** Expected seconds for a running job: one fit, or (systems + Vixana) x 5 folds + the final fit in a comparison. */
export function expectedSeconds(job: JobSummary): number | null {
  if (!job.budget_minutes) return null;
  const fit = job.budget_minutes * 60;
  const n = job.compare_count ?? 0;
  return n > 0 ? ((n + 1) * 5 + 1) * fit : fit;
}

/** Jobs training now, with progress against their expected time and a Stop button (the old Activity page). */
function LiveJobs({ jobs }: { jobs: JobSummary[] }) {
  if (!jobs.length) {
    return <p className="muted" style={{ margin: 0 }}>Nothing is training.</p>;
  }
  return (
    <ul className="live-list">
      {jobs.map((j) => {
        const total = expectedSeconds(j);
        const pct = total && j.elapsed_seconds != null ? Math.min(95, Math.max(3, (100 * j.elapsed_seconds) / total)) : 8;
        return (
          <li key={j.run_id} className="live-item">
            <Link to={`/automl/${encodeURIComponent(j.run_id)}`}>{j.name}</Link>
            <button className="btn small danger" onClick={() => void api.stopJob(j.run_id)} aria-label={`Stop ${j.name}`}><Square size={12} /> Stop</button>
            <span className="meta">
              {ARCHITECTURES[j.architecture]?.short ?? j.architecture}
              {j.compare_count ? ` · compared with ${j.compare_count} system(s)` : ""} · {duration(j.elapsed_seconds)}
              {total ? ` of about ${duration(total)}` : ""}
            </span>
            <span />
            <div className="progress" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${pct}%` }} /></div>
          </li>
        );
      })}
    </ul>
  );
}

export function Home() {
  const { user } = useSession();
  const jobs = usePoll(api.jobs, 4000);
  const notebooks = usePoll(api.notebooks, 15000);
  const models = usePoll(api.models, 30000);
  const all = jobs.data?.jobs ?? [];
  const recent = all.slice(0, 6);
  const live = all.filter((j) => ["running", "queued"].includes(j.status));
  const finished = all.filter((j) => j.status === "completed").length;
  const latest = latestResult(all);
  const nbs = notebooks.data?.notebooks ?? [];
  const nModels = models.data?.models.length;
  const first = (user?.display_name || "").split(" ")[0];
  return (
    <>
      <header className="home-head">
        <div>
          <h1>{first ? `${greeting()}, ${first}` : greeting()}</h1>
          <p>{isDesktop() ? "Everything runs on this computer." : "Everything runs on this Vixana server."}</p>
        </div>
        <span className="spacer" />
        <Link className="btn" to="/automl">All experiments</Link>
        <Link className="btn primary" to="/automl/create"><Plus size={15} /> New experiment</Link>
      </header>

      <StartCard />

      <div className="home-stats">
        <Stat label="Experiments" value={jobs.data ? String(all.length) : "—"} note={`${finished} finished`} />
        <Stat label="Training now" value={jobs.data ? String(live.length) : "—"} note={live.length ? "Progress on the right" : "Nothing running"} />
        <Stat label="Latest result" value={latest.value} note={latest.note} />
        <Stat label="Models" value={nModels != null ? String(nModels) : "—"} note="In the registry" />
      </div>

      <div className="home-cols">
        <section className="panel home-card">
          <div className="section-title">
            <h2>Recent experiments</h2>
            <span className="spacer" />
            <Link className="btn quiet small" to="/automl">View all <ArrowRight size={14} /></Link>
          </div>
          {recent.length ? (
            <ul className="quiet-list">
              {recent.map((j) => (
                <li key={j.run_id}>
                  <Link to={`/automl/${encodeURIComponent(j.run_id)}`}>
                    <StatusBadge status={j.status} />
                    <span className="grow">{j.name}</span>
                    <span className="meta">{j.score != null ? `${METRIC_LABELS[j.metric] ?? j.metric} ${fmt(j.score, 3)}` : duration(j.elapsed_seconds)}</span>
                    <span className="meta" style={{ marginLeft: 0, minWidth: 110, textAlign: "right" }}>{when(j.started_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{jobs.loading ? "Loading…" : "No experiments yet. Add a table above to start the first one."}</p>
          )}
        </section>
        <div className="home-side">
          <section className="panel home-card" style={{ paddingBottom: 18 }}>
            <div className="section-title">
              <h2>Training now</h2>
            </div>
            <LiveJobs jobs={live} />
          </section>
          <section className="panel home-card">
            <div className="section-title">
              <h2>Notebooks</h2>
              <span className="spacer" />
              <Link className="btn quiet small" to="/notebooks?new=1"><Plus size={14} /> New</Link>
            </div>
            {nbs.length ? (
              <ul className="quiet-list">
                {nbs.slice(0, 5).map((n) => (
                  <li key={n.path}>
                    <Link to={`/notebooks/${n.path.split("/").map(encodeURIComponent).join("/")}`}>
                      <NotebookPen size={15} strokeWidth={1.6} />
                      <span className="grow">{n.name}</span>
                      <span className="meta">{when(n.modified)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Notebooks let you explore data and models with Python, next to your experiments.</p>
            )}
          </section>
        </div>
      </div>
    </>
  );
}
