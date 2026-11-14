import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ExternalLink, Play, Square } from "lucide-react";
import { api, jupyterUrl, type JupyterStatus } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { PageHead, StatusBadge } from "../components/Shell";
import { when } from "../lib/format";

/** The JupyterLab space: start/stop it, then work in JupyterLab inside the Studio. */
export function JupyterLab() {
  const [params] = useSearchParams();
  const path = params.get("path") ?? undefined;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data: status, refresh, setData } = usePoll(api.jupyter, 2000);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      setData(await api.startJupyter());
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  // Opening a notebook link starts the space if it is stopped.
  useEffect(() => {
    if (path && status?.status === "Stopped" && status.installed && !busy && !error) void start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, status?.status]);

  if (status?.status === "InService") return <LabFrame status={status} path={path} onStop={async () => { setData(await api.stopJupyter()); }} />;

  return (
    <div className="page" style={{ maxWidth: 1100 }}>
      <PageHead title="JupyterLab" subtitle="Create, manage and run notebooks in your JupyterLab space." />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>Name</th><th>Status</th><th>Application</th><th>Storage</th><th>Last started</th><th /></tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>default</strong> <span className="faint">· private space</span></td>
                <td><StatusBadge status={status?.status ?? "Stopped"} /></td>
                <td>JupyterLab 4</td>
                <td className="mono" title={status?.root_dir}>outputs/</td>
                <td>{when(status?.started_at)}</td>
                <td style={{ textAlign: "right" }}>
                  {status?.status === "Pending" ? (
                    <span className="muted">Starting…</span>
                  ) : (
                    <button className="btn primary" onClick={start} disabled={busy || status?.installed === false}>
                      <Play size={14} /> Run space
                    </button>
                  )}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      {status?.installed === false && (
        <div className="notice" style={{ marginTop: 14 }}>
          JupyterLab is not installed for the backend. Install it with <code>python3 -m venv --system-site-packages backend/.venv-jupyter</code> and{" "}
          <code>backend/.venv-jupyter/bin/pip install jupyterlab ipykernel</code>.
        </div>
      )}
      <p className="muted" style={{ marginTop: 14 }}>
        The space opens in the outputs folder, so each <Link to="/automl">AutoML job</Link> folder with its model and setup notebook is there.{" "}
        <button className="btn" style={{ marginLeft: 6 }} onClick={() => void refresh()}>Refresh</button>
      </p>
    </div>
  );
}

function LabFrame({ status, path, onStop }: { status: JupyterStatus; path?: string; onStop: () => Promise<void> }) {
  const src = jupyterUrl(status, path);
  return (
    <div className="full-col">
      <div className="jupyter-bar">
        <StatusBadge status="InService" />
        <strong>JupyterLab</strong>
        <span className="faint">default space · {path ?? "outputs/"}</span>
        <span className="spacer" />
        <a className="btn" href={src} target="_blank" rel="noreferrer"><ExternalLink size={14} /> New tab</a>
        <button className="btn danger" onClick={() => void onStop()}><Square size={13} /> Stop space</button>
      </div>
      <iframe className="jupyter-frame" title="JupyterLab" src={src} />
    </div>
  );
}
