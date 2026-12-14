import { Link } from "react-router-dom";
import { FlaskConical, Plus } from "lucide-react";
import { api } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { PageHead } from "../components/Shell";
import { JobsTable } from "../components/JobsTable";

export function AutoML({ title = "Experiments", subtitle }: { title?: string; subtitle?: string }) {
  const { data, error, loading, refresh } = usePoll(api.jobs, 5000);
  const jobs = data?.jobs ?? [];
  return (
    <>
      <PageHead
        title={title}
        subtitle={subtitle ?? "Each experiment trains, tests and blends many models on one table, then keeps the best."}
        actions={<Link className="btn primary" to="/automl/create"><Plus size={15} /> New experiment</Link>}
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>Could not load jobs: {error}</div>}
      {loading && !data ? (
        <div className="panel empty">Loading experiments…</div>
      ) : (
        <JobsTable
          jobs={jobs}
          onChanged={refresh}
          empty={
            <NoExperiments />
          }
        />
      )}
    </>
  );
}

function NoExperiments() {
  return (
    <>
      <FlaskConical size={26} strokeWidth={1.4} />
      <strong>No experiments yet</strong>
      <span>Give Vixana a table and the column to predict. It trains many models and keeps the best one.</span>
      <div className="empty-action"><Link className="btn primary" to="/automl/create"><Plus size={15} /> Start your first experiment</Link></div>
    </>
  );
}

export function Jobs() {
  return <AutoML title="Jobs" subtitle="All AutoML training jobs started in this Studio, newest first." />;
}
