import { WorkspaceSession } from "../../types/workspace";

export function UserStats({ sessions }: { sessions: WorkspaceSession[] }) {
  const runs = sessions.length;
  const completed = sessions.filter(s => s.status === "completed").length;
  const blocked = sessions.filter(s => s.status === "blocked").length;
  const datasets = new Set(sessions.map(s => s.dataset?.name).filter(Boolean)).size;

  return (
    <div className="grid gap-4 sm:grid-cols-4">
      <div className="rounded-2xl border border-white/10 bg-black/28 p-5">
        <div className="text-[11px] uppercase tracking-[0.26em] text-white/40">Runs created</div>
        <div className="mt-3 text-2xl font-semibold text-white">{runs}</div>
      </div>
      <div className="rounded-2xl border border-white/10 bg-black/28 p-5">
        <div className="text-[11px] uppercase tracking-[0.26em] text-white/40">Models trained</div>
        <div className="mt-3 text-2xl font-semibold text-white">{completed}</div>
      </div>
      <div className="rounded-2xl border border-white/10 bg-black/28 p-5">
        <div className="text-[11px] uppercase tracking-[0.26em] text-white/40">Datasets analyzed</div>
        <div className="mt-3 text-2xl font-semibold text-white">{datasets}</div>
      </div>
      <div className="rounded-2xl border border-red-500/10 bg-red-500/5 p-5">
        <div className="text-[11px] uppercase tracking-[0.26em] text-red-400">Blocked runs</div>
        <div className="mt-3 text-2xl font-semibold text-red-400">{blocked}</div>
      </div>
    </div>
  );
}

export function ModelHistoryTable({ sessions }: { sessions: WorkspaceSession[] }) {
  const history = sessions.filter(s => s.status === "completed" || s.status === "failed");

  if (history.length === 0) {
    return <div className="text-sm text-white/40 p-4">No completed runs yet.</div>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm text-white/70">
        <thead className="border-b border-white/10 text-[11px] uppercase tracking-wider text-white/40">
          <tr>
            <th className="px-4 py-3 font-medium">Session Label</th>
            <th className="px-4 py-3 font-medium">Target</th>
            <th className="px-4 py-3 font-medium">Task</th>
            <th className="px-4 py-3 font-medium">Status</th>
            <th className="px-4 py-3 font-medium">Date</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/5">
          {history.map(s => (
            <tr key={s.id} className="hover:bg-white/5 transition-colors">
              <td className="px-4 py-3 text-white">{s.label}</td>
              <td className="px-4 py-3">{s.targetColumn || "-"}</td>
              <td className="px-4 py-3">{s.taskIntent || "-"}</td>
              <td className="px-4 py-3">
                <span className={`inline-flex px-2 py-0.5 rounded-full text-[10px] ${s.status === "completed" ? "bg-white/10 text-white" : "bg-red-500/10 text-red-400"}`}>
                  {s.status}
                </span>
              </td>
              <td className="px-4 py-3">{new Date(s.createdAt).toLocaleDateString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
