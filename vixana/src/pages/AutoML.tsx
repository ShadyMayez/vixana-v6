import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { api } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { PageHead } from "../components/Shell";
import { JobsTable } from "../components/JobsTable";

export function AutoML({ title = "AutoML", subtitle }: { title?: string; subtitle?: string }) {
  const { data, error, loading } = usePoll(api.jobs, 5000);
  const jobs = data?.jobs ?? [];
  return (
    <>
      <PageHead
        title={title}
        subtitle={subtitle ?? "Automatically build, train and tune models on tabular data. Each experiment is one AutoML job."}
        actions={<Link className="btn primary" to="/automl/create"><Plus size={15} /> Create an AutoML experiment</Link>}
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>Could not load jobs: {error}</div>}
      {loading && !data ? (
        <div className="panel empty">Loading experiments…</div>
      ) : (
        <JobsTable
          jobs={jobs}
          empty={<>No experiments yet. <Link to="/automl/create">Create an AutoML experiment</Link> to train your first model.</>}
        />
      )}
    </>
  );
}

export function Jobs() {
  return <AutoML title="Jobs" subtitle="All AutoML training jobs started in this Studio, newest first." />;
}
