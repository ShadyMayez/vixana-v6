import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { NotebookPen, Plus } from "lucide-react";
import { api } from "../lib/api";
import { duration, when } from "../lib/format";
import { isDesktop } from "../lib/desktop";
import { useSession } from "../lib/session";
import { usePoll } from "../lib/usePoll";
import { Mark } from "../components/Brand";
import { StatusBadge } from "../components/Shell";

/** Six lines that converge on one point: the mark's idea, drawn once when the page opens. */
function ConvergingLines() {
  const tips = [40, 95, 150, 205, 260, 315];
  return (
    <svg className="hero-lines" viewBox="0 0 520 300" aria-hidden>
      {tips.map((y) => (
        <line key={y} x1={520} y1={y - 20} x2={110} y2={250} />
      ))}
    </svg>
  );
}

function HeroDrop() {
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
    <div
      className={`hero-drop${over ? " over" : ""}`}
      role="button"
      tabIndex={0}
      aria-label="Choose a table to train on"
      onClick={() => input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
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
      <Mark className="mark" />
      <div>
        <strong>Drop a CSV file here, or choose one</strong>
        <span className="muted">Pick the column to predict and a time budget on the next step.</span>
      </div>
      <span className="btn primary">Choose file</span>
      <input ref={input} type="file" accept=".csv,text/csv" hidden data-testid="home-dataset-input" onChange={(e) => take(e.target.files?.[0])} />
    </div>
  );
}

export function Home() {
  const { user } = useSession();
  const jobs = usePoll(api.jobs, 8000);
  const notebooks = usePoll(api.notebooks, 15000);
  const recent = (jobs.data?.jobs ?? []).slice(0, 6);
  const first = (user?.display_name || "").split(" ")[0];
  return (
    <>
      <section className="home-hero">
        <ConvergingLines />
        <h1>{first ? `Welcome back, ${first}.` : "Train a model on a table."}</h1>
        <p>
          Vixana trains many models on your data, checks each one on rows it has not seen, and joins the best into one
          predictor. {isDesktop() ? "Everything runs on this computer." : "Everything runs on this Vixana server."}
        </p>
        <HeroDrop />
      </section>

      <div className="home-cols">
        <section>
          <div className="section-title">
            <h2>Recent experiments</h2>
            <span className="spacer" />
            <Link className="btn quiet small" to="/automl">All experiments</Link>
          </div>
          {recent.length ? (
            <ul className="quiet-list">
              {recent.map((j) => (
                <li key={j.run_id}>
                  <Link to={`/automl/${encodeURIComponent(j.run_id)}`}>
                    <StatusBadge status={j.status} />
                    <span>{j.name}</span>
                    <span className="meta">{duration(j.elapsed_seconds)}</span>
                    <span className="meta" style={{ marginLeft: 0, minWidth: 110, textAlign: "right" }}>{when(j.started_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{jobs.loading ? "Loading…" : "No experiments yet. Drop a table above to start the first one."}</p>
          )}
        </section>
        <section>
          <div className="section-title">
            <h2>Notebooks</h2>
            <span className="spacer" />
            <Link className="btn quiet small" to="/notebooks?new=1"><Plus size={14} /> New</Link>
          </div>
          {(notebooks.data?.notebooks ?? []).length ? (
            <ul className="quiet-list">
              {(notebooks.data?.notebooks ?? []).slice(0, 6).map((n) => (
                <li key={n.path}>
                  <Link to={`/notebooks/${n.path.split("/").map(encodeURIComponent).join("/")}`}>
                    <NotebookPen size={15} strokeWidth={1.6} />
                    <span>{n.name}</span>
                    {n.area === "jobs" && <span className="faint mono" style={{ fontSize: 12 }}>{n.folder}</span>}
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
    </>
  );
}
