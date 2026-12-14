import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ExternalLink, FolderInput, NotebookPen, Pencil, Plus, Square, Trash2, Upload } from "lucide-react";
import { api, encodePath, type NotebookEntry } from "../lib/api";
import { when } from "../lib/format";
import { usePoll } from "../lib/usePoll";
import { askConfirm, askPrompt } from "../components/ConfirmDialog";
import { RowMenu } from "../components/RowMenu";
import { PageHead } from "../components/Shell";

function NotebookRows({
  rows,
  editable = false,
  onStop,
  onRename,
  onMove,
  onTrash,
}: {
  rows: NotebookEntry[];
  editable?: boolean;
  onStop: (n: NotebookEntry) => void;
  onRename?: (n: NotebookEntry) => void;
  onMove?: (n: NotebookEntry) => void;
  onTrash?: (n: NotebookEntry) => void;
}) {
  const navigate = useNavigate();
  return (
    <div className="panel flush">
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Folder</th>
              <th>Python</th>
              <th className="num">Changed</th>
              <th style={{ width: 44 }} />
            </tr>
          </thead>
          <tbody>
            {rows.map((n) => (
              <tr key={n.path}>
                <td>
                  <Link to={`/notebooks/${encodePath(n.path)}`} className="row" style={{ display: "inline-flex" }}>
                    <NotebookPen size={15} strokeWidth={1.6} /> {n.name}
                  </Link>
                </td>
                <td className="faint mono">{n.folder || "—"}</td>
                <td>{n.kernel ? <span className="badge ok"><span className="dot" />Running</span> : <span className="faint">—</span>}</td>
                <td className="num faint">{when(n.modified)}</td>
                <td style={{ textAlign: "right" }}>
                  <RowMenu
                    label={`Actions for ${n.name}`}
                    items={[
                      ...(n.kernel ? [{ label: "Stop kernel", icon: <Square size={13} />, danger: true, onSelect: () => onStop(n) }] : []),
                      { label: "Open notebook", icon: <ExternalLink size={13} />, onSelect: () => navigate(`/notebooks/${encodePath(n.path)}`) },
                      ...(editable && onRename ? [{ label: "Rename", icon: <Pencil size={13} />, onSelect: () => onRename(n) }] : []),
                      ...(editable && onMove ? [{ label: "Move to folder", icon: <FolderInput size={13} />, onSelect: () => onMove(n) }] : []),
                      ...(editable && onTrash ? [{ kind: "divider" as const }, { label: "Move to trash", icon: <Trash2 size={13} />, danger: true, onSelect: () => onTrash(n) }] : []),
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

  const stop = async (n: NotebookEntry) => {
    try {
      await api.stopKernel(n.path);
      refresh();
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const rename = async (n: NotebookEntry) => {
    const next = (await askPrompt({ title: "Rename notebook", defaultValue: n.name, confirmLabel: "Rename" }))?.trim();
    if (!next || next === n.name) return;
    try {
      await api.renameNotebook(n.path, next);
      refresh();
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const move = async (n: NotebookEntry) => {
    const next = await askPrompt({
      title: "Move notebook",
      message: "Enter a folder path inside your notebooks directory, or leave blank for root.",
      defaultValue: n.folder || "",
      placeholder: "e.g. analysis",
      confirmLabel: "Move",
    });
    if (next === null) return;
    try {
      await api.moveNotebook(n.path, next.trim());
      refresh();
    } catch (exc) {
      setProblem(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const trash = async (n: NotebookEntry) => {
    const ok = await askConfirm({
      title: "Move notebook to trash?",
      message: `Move "${n.name}" to the trash folder? You can restore it from .trash in your notebooks folder.`,
      confirmLabel: "Move to trash",
      danger: true,
    });
    if (!ok) return;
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
          {mine.length ? (
            <NotebookRows
              rows={mine}
              editable
              onStop={(n) => void stop(n)}
              onRename={(n) => void rename(n)}
              onMove={(n) => void move(n)}
              onTrash={(n) => void trash(n)}
            />
          ) : (
            <p className="muted">{loading && !data ? "Loading…" : "No notebooks yet. Start one with New notebook."}</p>
          )}
        </section>
        {jobs.length > 0 && (
          <section>
            <div className="section-title"><h2>From experiments</h2><span className="faint">Written by AutoML jobs into their output folders</span></div>
            <NotebookRows rows={jobs} onStop={(n) => void stop(n)} />
          </section>
        )}
      </div>
    </>
  );
}
