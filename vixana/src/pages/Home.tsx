import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, FlaskConical, NotebookPen } from "lucide-react";
import { AppIcon, PageHead } from "../components/Shell";

export function Home() {
  const [tab, setTab] = useState<"overview" | "start">("overview");
  return (
    <>
      <PageHead title="Home" subtitle="Launch workflows, manage notebooks and AutoML jobs, and pick up where you left off." />
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === "overview"} className={`tab${tab === "overview" ? " active" : ""}`} onClick={() => setTab("overview")}>Overview</button>
        <button role="tab" aria-selected={tab === "start"} className={`tab${tab === "start" ? " active" : ""}`} onClick={() => setTab("start")}>Getting started</button>
      </div>
      {tab === "overview" ? <Overview /> : <GettingStarted />}
    </>
  );
}

function Overview() {
  return (
    <div className="stack" style={{ gap: 26 }}>
      <section>
        <h2>Overview</h2>
        <p className="muted" style={{ marginTop: -4 }}>Start a new ML workflow or jump back into your work.</p>
        <div className="hero-cards">
          <div className="app-card">
            <div className="art jupyter"><NotebookPen size={54} strokeWidth={1.4} /></div>
            <div className="body-text">
              <h3>JupyterLab</h3>
              <p>Open-source JupyterLab 4 in your workspace. Every AutoML job folder, model and generated notebook is here.</p>
            </div>
            <div className="foot"><Link to="/jupyterlab">Open JupyterLab space <ChevronRight size={13} style={{ verticalAlign: -2 }} /></Link></div>
          </div>
          <div className="app-card">
            <div className="art automl"><FlaskConical size={54} strokeWidth={1.4} /></div>
            <div className="body-text">
              <h3>AutoML</h3>
              <p>Upload a table, choose the target and a time budget. Vixana (V5.7.1 on the CPU or G-final on the GPU) builds, tunes and ensembles the models.</p>
            </div>
            <div className="foot"><Link to="/automl">View AutoML experiments <ChevronRight size={13} style={{ verticalAlign: -2 }} /></Link></div>
          </div>
        </div>
      </section>
      <section className="panel">
        <h2>Prebuilt and automated solutions</h2>
        <div className="grid-2">
          <Link className="solution" to="/automl/create">
            <AppIcon kind="automl" />
            <div>
              <div style={{ fontWeight: 600 }}>Create an AutoML experiment</div>
              <div className="muted" style={{ fontSize: 13 }}>Binary, multiclass or regression on a CSV file.</div>
            </div>
          </Link>
          <Link className="solution" to="/data">
            <AppIcon kind="data" />
            <div>
              <div style={{ fontWeight: 600 }}>Explore a dataset</div>
              <div className="muted" style={{ fontSize: 13 }}>Preview columns and types before training.</div>
            </div>
          </Link>
        </div>
      </section>
      <section>
        <h2>Workflows and tasks</h2>
        <div className="grid-3 links">
          <div>
            <h3>Prepare data</h3>
            <ul>
              <li><Link to="/data">Upload and preview a CSV</Link></li>
              <li><Link to="/jupyterlab">Explore data in a notebook</Link></li>
            </ul>
          </div>
          <div>
            <h3>Build, train, tune models</h3>
            <ul>
              <li><Link to="/automl/create">Create an AutoML experiment</Link></li>
              <li><Link to="/jobs">View all jobs</Link></li>
              <li><Link to="/models">Catalog models in the registry</Link></li>
            </ul>
          </div>
          <div>
            <h3>Use models</h3>
            <ul>
              <li><Link to="/deployments">Run batch predictions</Link></li>
              <li><Link to="/running">See running instances</Link></li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}

function GettingStarted() {
  return (
    <div className="grid-2">
      <div className="panel">
        <h2>Train your first model</h2>
        <ol style={{ paddingLeft: 18, margin: 0, lineHeight: 1.8 }}>
          <li>Open <Link to="/automl/create">Create an AutoML experiment</Link> and upload a CSV.</li>
          <li>Pick the target column. The problem type is detected for you.</li>
          <li>Pick <strong>Vixana G-final · GPU</strong> (or <strong>Core V5.7.1 · CPU</strong> without a GPU) and set the time budget (5 minutes is a good start).</li>
          <li>When the job finishes, read the leaderboard, download the model, or open the setup notebook in JupyterLab.</li>
          <li>Use <Link to="/deployments">Deployments</Link> to score a new CSV with the model.</li>
        </ol>
      </div>
      <div className="panel">
        <h2>About this build</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Vixana G-final (GPU) and Core V5.7.1 (CPU) are research code (<code>RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED</code>).
          In the v2 benchmark (30 unseen OpenML tables, 300 s, 2 CPUs and a 4 GB GPU) G-final beat AutoGluon 1.6.3, FLAML,
          H2O, LightAutoML and MLJAR; V5.7.1 was more accurate than the last four but did not beat AutoGluon. No production
          or security qualification is claimed. Runs go through the Gate 5 admission check like every other architecture.
        </p>
        <p className="muted" style={{ marginBottom: 0 }}>
          Every job writes its model, leaderboard, metrics and a setup notebook to its output folder.
        </p>
      </div>
    </div>
  );
}
