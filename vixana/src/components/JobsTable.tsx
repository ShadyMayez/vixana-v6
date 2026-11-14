import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { JobSummary } from "../lib/api";
import { ARCHITECTURES, METRIC_LABELS, TASK_LABELS, duration, fmt, when } from "../lib/format";
import { StatusBadge } from "./Shell";

export function JobsTable({ jobs, empty }: { jobs: JobSummary[]; empty: ReactNode }) {
  if (!jobs.length) return <div className="panel empty">{empty}</div>;
  return (
    <div className="panel flush">
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Status</th>
              <th>Method</th>
              <th>Problem type</th>
              <th>Target</th>
              <th className="num">Objective (out-of-fold)</th>
              <th>Created</th>
              <th className="num">Duration</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => (
              <tr key={job.run_id}>
                <td>
                  <Link to={`/automl/${encodeURIComponent(job.run_id)}`}>{job.name}</Link>
                  {job.name !== job.run_id && <div className="faint mono">{job.run_id}</div>}
                </td>
                <td><StatusBadge status={job.status} /></td>
                <td>{ARCHITECTURES[job.architecture]?.short ?? (job.architecture || "—")}</td>
                <td>{TASK_LABELS[job.task_type] ?? (job.task_type || "Auto")}</td>
                <td className="mono">{job.target || "—"}</td>
                <td className="num">
                  {job.score != null ? `${fmt(job.score)} ` : "—"}
                  {job.score != null && <span className="faint">{METRIC_LABELS[job.metric] ?? job.metric}</span>}
                </td>
                <td>{when(job.started_at)}</td>
                <td className="num">{duration(job.elapsed_seconds)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
