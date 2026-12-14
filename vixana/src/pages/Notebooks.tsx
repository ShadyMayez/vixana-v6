import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { NotebookPen, Plus, Trash2, Upload } from "lucide-react";
import { api, encodePath, type NotebookEntry } from "../lib/api";
import { when } from "../lib/format";
import { usePoll } from "../lib/usePoll";
import { PageHead } from "../components/Shell";

function NotebookRows({ rows, onTrash }: { rows: NotebookEntry[]; onTrash?: (n: NotebookEntry) => void }) {
  return (
    <div className="panel flush">
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Name</th><th>Folder</th><th>Python</th><th className="num">Changed</th>{onTrash && <th />}</tr></thead>
          <tbody>
            {rows.map((n) => (
              <tr key={n.path}>
                <td><Link to={`/notebooks/${encodePath(n.path)}`} className="row" style={{ display: "inline-flex" }}><NotebookPen size={15} strokeWidth={1.6} /> {n.name}</Link></td>
                <td className="faint mono">{n.folder || "—"}</td>
                <td>{n.kernel ? <span className="badge ok"><span className="dot" />Running</span> : <span className="faint">—</span>}</td>
                <td className="num faint">{when(n.modified)}</td>
                {onTrash && (
                  <td style={{ textAlign: "right", width: 48 }}>
                    <button className="icon-btn" aria-label={`Move ${n.name} to trash`} onClick={() => onTrash(n)}><Trash2 size={14} /></button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function Notebooks() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { data, error, loading, refresh } = usePoll(api.notebooks, 10000);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const rows = data?.notebooks ?? [];
  const mine = rows.filter((r) => r.area === "notebooks");
  const jobs = rows.filter((r) => r.area === "jobs");

  const create = async () => {
    setBusy(true);
    try {
      const made = await api.createNotebook("Untitled");
      navigate(`/notebooks/${encodePath(made.path)}`);
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };

  useEffect(() => {
    if (params.get("new") === "1") void create();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const picker = useRef<HTMLInputElement>(null);
  const upload = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setProblem(null);
    try {
      const made = await api.uploadNotebook(file);
      navigate(`/notebooks/${encodePath(made.path)}`);
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };

  const trash = async (n: NotebookEntry) => {
    if (!window.confirm(`Move "${n.name}" to the trash folder? You can restore it from .trash in your notebooks folder.`)) return;
    try {
      await api.trashNotebook(n.path);
      refresh();
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
    }
  };

  return (
    <>
      <PageHead
        title="Notebooks"
        subtitle="Python next to your experiments: load data, inspect a trained model, try an idea. Notebooks are standard .ipynb files."
        actions={(
          <span className="row" style={{ gap: 8 }}>
            <input ref={picker} type="file" accept=".ipynb" hidden onChange={(e) => void upload(e.target.files?.[0])} aria-label="Notebook file" />
            <button className="btn" onClick={() => picker.current?.click()} disabled={busy} title="A notebook from Kaggle, Colab, GitHub or your computer">
              <Upload size={15} /> Upload notebook
            </button>
            <button className="btn primary" onClick={() => void create()} disabled={busy}><Plus size={15} /> New notebook</button>
          </span>
        )}
      />
      {(error || problem) && <div className="notice error" style={{ marginBottom: 16 }}>{problem ?? error}</div>}
      <div className="stack" style={{ gap: 36 }}>
        <section>
          <div className="section-title"><h2>My notebooks</h2></div>
          {mine.length ? <NotebookRows rows={mine} onTrash={(n) => void trash(n)} /> : (
            <p className="muted">{loading && !data ? "Loading…" : "No notebooks yet. Start one with New notebook."}</p>
          )}
        </section>
        {jobs.length > 0 && (
          <section>
            <div className="section-title"><h2>From experiments</h2><span className="faint">Written by AutoML jobs into their output folders</span></div>
            <NotebookRows rows={jobs} />
          </section>
        )}
      </div>
    </>
  );
}
