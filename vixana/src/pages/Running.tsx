import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { ARCHITECTURES, duration, when } from "../lib/format";
import { PageHead, StatusBadge } from "../components/Shell";

export function Running() {
  const jobs = usePoll(api.jobs, 4000);
  const lab = usePoll(api.jupyter, 4000);
  const active = (jobs.data?.jobs ?? []).filter((j) => ["running", "queued"].includes(j.status));
  const labRunning = lab.data && lab.data.status !== "Stopped";
  return (
    <>
      <PageHead title="Running instances" subtitle="Applications and jobs that are using this machine right now." />
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Name</th><th>Type</th><th>Status</th><th>Started</th><th className="num">Running for</th><th /></tr></thead>
            <tbody>
              {labRunning && (
                <tr>
                  <td><Link to="/jupyterlab">default</Link></td>
                  <td>JupyterLab space</td>
                  <td><StatusBadge status={lab.data!.status} /></td>
                  <td>{when(lab.data!.started_at)}</td>
                  <td className="num">{duration(lab.data!.started_at ? Date.now() / 1000 - lab.data!.started_at : null)}</td>
                  <td style={{ textAlign: "right" }}><button className="btn danger" onClick={async () => { lab.setData(await api.stopJupyter()); }}>Stop</button></td>
                </tr>
              )}
              {active.map((j) => (
                <tr key={j.run_id}>
                  <td><Link to={`/automl/${encodeURIComponent(j.run_id)}`}>{j.name}</Link></td>
                  <td>AutoML job · {ARCHITECTURES[j.architecture]?.short ?? j.architecture}</td>
                  <td><StatusBadge status={j.status} /></td>
                  <td>{when(j.started_at)}</td>
                  <td className="num">{duration(j.elapsed_seconds)}</td>
                  <td style={{ textAlign: "right" }}><button className="btn danger" onClick={() => void api.stopJob(j.run_id)}>Stop</button></td>
                </tr>
              ))}
              {!labRunning && !active.length && <tr><td colSpan={6} className="empty">Nothing is running.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
