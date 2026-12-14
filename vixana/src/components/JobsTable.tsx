import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ExternalLink, Pencil, Square, Trash2 } from "lucide-react";
import { api, type JobSummary } from "../lib/api";
import { ARCHITECTURES, METRIC_LABELS, TASK_LABELS, duration, fmt, when } from "../lib/format";
import { askConfirm, askPrompt } from "./ConfirmDialog";
import { RowMenu } from "./RowMenu";
import { StatusBadge } from "./Shell";

export function JobsTable({ jobs, empty, onChanged }: { jobs: JobSummary[]; empty: ReactNode; onChanged?: () => void }) {
  const navigate = useNavigate();
  if (!jobs.length) return <div className="panel empty">{empty}</div>;

  const rename = async (job: JobSummary) => {
    const next = (await askPrompt({ title: "Rename experiment", defaultValue: job.name, confirmLabel: "Rename" }))?.trim();
    if (!next || next === job.name) return;
    await api.nameJob(job.run_id, next);
    onChanged?.();
  };

  const remove = async (job: JobSummary) => {
    const ok = await askConfirm({
      title: "Delete experiment?",
      message: `Move "${job.name}" and its outputs to trash?`,
      confirmLabel: "Delete",
      danger: true,
    });
    if (!ok) return;
    await api.deleteJob(job.run_id);
    onChanged?.();
  };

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
              <th style={{ width: 42 }} />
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
                <td style={{ textAlign: "right" }}>
                  <RowMenu
                    label={`Actions for ${job.name}`}
                    items={[
                      ...(job.status === "running"
                        ? [{ label: "Stop experiment", icon: <Square size={13} />, danger: true, onSelect: () => api.stopJob(job.run_id).then(() => onChanged?.()) }]
                        : []),
                      { label: "Open experiment", icon: <ExternalLink size={13} />, onSelect: () => navigate(`/automl/${encodeURIComponent(job.run_id)}`) },
                      { label: "Rename", icon: <Pencil size={13} />, onSelect: () => rename(job) },
                      { kind: "divider" },
                      { label: "Delete", icon: <Trash2 size={13} />, danger: true, onSelect: () => remove(job) },
                    ]}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
