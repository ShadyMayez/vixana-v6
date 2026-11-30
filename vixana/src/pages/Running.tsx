import { Link } from "react-router-dom";
import { api, encodePath } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { ARCHITECTURES, duration, when } from "../lib/format";
import { PageHead, StatusBadge } from "../components/Shell";

const KERNEL_STATE: Record<string, string> = { idle: "Ready", busy: "Running a cell", starting: "Starting", restarting: "Restarting" };

export function Running() {
  const jobs = usePoll(api.jobs, 4000);
  const kernels = usePoll(api.kernels, 4000);
  const active = (jobs.data?.jobs ?? []).filter((j) => ["running", "queued"].includes(j.status));
  const live = kernels.data?.kernels ?? [];
  return (
    <>
      <PageHead title="Activity" subtitle="Training jobs and notebook Python sessions using this machine right now." />
      <div className="panel flush">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Name</th><th>Kind</th><th>Status</th><th>Started</th><th className="num">Running for</th><th /></tr></thead>
            <tbody>
              {active.map((j) => (
                <tr key={j.run_id}>
                  <td><Link to={`/automl/${encodeURIComponent(j.run_id)}`}>{j.name}</Link></td>
                  <td>Experiment, {ARCHITECTURES[j.architecture]?.short ?? j.architecture}</td>
                  <td><StatusBadge status={j.status} /></td>
                  <td>{when(j.started_at)}</td>
                  <td className="num">{duration(j.elapsed_seconds)}</td>
                  <td style={{ textAlign: "right" }}><button className="btn small danger" onClick={() => void api.stopJob(j.run_id)}>Stop</button></td>
                </tr>
              ))}
              {live.map((k) => (
                <tr key={k.path}>
                  <td><Link to={`/notebooks/${encodePath(k.path)}`}>{k.path.split("/").pop()?.replace(/\.ipynb$/, "")}</Link></td>
                  <td>Notebook Python</td>
                  <td><span className={`badge ${k.state === "busy" ? "run" : "ok"}`}><span className="dot" />{KERNEL_STATE[k.state] ?? k.state}</span></td>
                  <td className="faint">—</td>
                  <td className="num faint">idle since {when(k.last_used)}</td>
                  <td />
                </tr>
              ))}
              {!active.length && !live.length && <tr><td colSpan={6} className="empty">Nothing is running.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
