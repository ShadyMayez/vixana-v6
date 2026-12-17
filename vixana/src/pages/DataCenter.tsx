import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { FileSpreadsheet, FolderPlus, Info, LoaderCircle, Pin, Plus, Search, Settings2, Tag, Trash2, Upload } from "lucide-react";
import { api, type Bucket, type BulkAction, type CenterObject, type CenterOverview } from "../lib/api";
import { bytes, when } from "../lib/format";
import { toast } from "../lib/download";
import { askConfirm, askPrompt } from "../components/ConfirmDialog";
import { BucketDialog, MoveDialog, ObjectDrawer } from "../components/ObjectDrawer";

const TABLES = ".csv,.tsv,.txt,.parquet,.pq,.feather,.json,.jsonl,.xlsx,.xls";
const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

type Dropped = { file: File; path: string };

type EntryLike = {
  isFile: boolean; isDirectory: boolean; name: string; fullPath: string;
  file?: (ok: (f: File) => void, fail: (e: unknown) => void) => void;
  createReader?: () => { readEntries: (ok: (e: EntryLike[]) => void, fail: (e: unknown) => void) => void };
};

/** Files from a drop, with folders opened (the path keeps the folder names). */
async function collect(event: DragEvent): Promise<Dropped[]> {
  const items = Array.from(event.dataTransfer.items ?? []);
  const entries = items.map((i) => (i as DataTransferItem & { webkitGetAsEntry?: () => EntryLike | null }).webkitGetAsEntry?.() ?? null);
  if (!entries.length || entries.some((e) => !e)) return Array.from(event.dataTransfer.files).map((file) => ({ file, path: file.name }));
  const out: Dropped[] = [];
  async function walk(entry: EntryLike): Promise<void> {
    if (entry.isFile && entry.file) {
      const file = await new Promise<File>((ok, fail) => entry.file!(ok, fail));
      out.push({ file, path: entry.fullPath.replace(/^\//, "") });
    } else if (entry.isDirectory && entry.createReader) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise<EntryLike[]>((ok, fail) => reader.readEntries(ok, fail));
        if (!batch.length) break;
        for (const child of batch) await walk(child);
      }
    }
  }
  for (const entry of entries) await walk(entry as EntryLike);
  return out;
}

export function DataCenter({ onChanged }: { onChanged: () => void }) {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<CenterOverview | null>(null);
  const [where, setWhere] = useState(""); // "" = every file, "bucket", or "bucket|folder"
  const [items, setItems] = useState<CenterObject[] | null>(null);
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [details, setDetails] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [move, setMove] = useState<"move" | "copy" | "keep" | null>(null);
  const [bucketEdit, setBucketEdit] = useState<Bucket | "new" | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [bucket, folder = ""] = where.split("|");

  const reloadOverview = useCallback(() => api.center().then(setOverview).catch((exc) => setError(message(exc))), []);
  const reloadItems = useCallback(() => {
    const query = q.trim();
    const job = query
      ? api.centerSearch(query).then((r) => r.results)
      : api.centerObjects({ bucket: bucket || undefined, folder: bucket ? folder : undefined, type }).then((r) => r.objects);
    return job.then(setItems).catch((exc) => { setItems([]); setError(message(exc)); });
  }, [q, bucket, folder, type]);
  const refresh = useCallback(() => { void reloadOverview(); void reloadItems(); onChanged(); }, [reloadOverview, reloadItems, onChanged]);

  useEffect(() => { void reloadOverview(); }, [reloadOverview]);
  useEffect(() => { void reloadItems(); setSelected(new Set()); }, [reloadItems]);

  const searching = q.trim().length > 0;
  const shown = useMemo(() => (items ?? []).filter((o) => !searching || !type || o.format === type), [items, searching, type]);
  const types = useMemo(() => Array.from(new Set((overview?.usage.by_type ?? []).map((t) => t.type))), [overview]);
  const current = overview?.buckets.find((b) => b.id === bucket);
  const readOnly = !bucket || !!current?.virtual;
  const allSelected = shown.length > 0 && shown.every((o) => selected.has(o.id));
  const picked = shown.filter((o) => selected.has(o.id));
  const places = useMemo(() => (overview?.buckets ?? []).flatMap((b) => [
    { value: b.id, label: b.name },
    ...(b.virtual ? [] : overview?.tree.find((t) => t.bucket === b.id)?.folders ?? []).map((f) => ({ value: `${b.id}|${f.path}`, label: `${b.name} / ${f.path.replace(/\//g, " / ")}` })),
  ]), [overview]);

  async function act(key: string, job: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try { await job(); } catch (exc) { setError(message(exc)); } finally { setBusy(null); }
  }

  const upload = (list: Dropped[]) => (list.length ? act("upload", async () => {
    const r = await api.centerUpload(list, readOnly ? overview?.main ?? "main" : bucket, readOnly ? "" : folder);
    const again = r.added.filter((o) => o.versioned).length;
    toast({ text: `${r.added.length} file${r.added.length > 1 ? "s" : ""} added${again ? `, ${again} as a new version` : ""}`, tone: "ok" });
    refresh();
  }) : Promise.resolve());

  async function bulk(action: BulkAction, extra: { bucket?: string; folder?: string; tags?: string[] } = {}) {
    await act(`bulk:${action}`, async () => {
      const r = await api.bulk({ ids: picked.map((o) => o.id), action, ...extra });
      if (r.failed.length) setError(r.failed.map((f) => f.error).filter(Boolean).slice(0, 3).join(" · "));
      else toast({ text: `${r.done} file${r.done > 1 ? "s" : ""} updated`, tone: "ok" });
      setSelected(new Set());
      refresh();
    });
  }

  async function newFolder() {
    const path = await askPrompt({ title: "New folder", message: `Folder name in ${current?.name ?? "the bucket"}. Use / for a folder inside a folder.`, confirmLabel: "Create" });
    if (path?.trim()) await act("folder", async () => { await api.createFolder(bucket, folder ? `${folder}/${path.trim()}` : path.trim()); await reloadOverview(); });
  }

  const open = (o: CenterObject) => navigate(`/data/edit?id=${encodeURIComponent(o.id)}`);

  return (
    <div className="stack" style={{ gap: 14 }}>
      <div className="data-bar">
        <label className="dc-search"><Search size={14} />
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search file names, tags, notes and column names" aria-label="Search" />
        </label>
        <select className="input" value={where} onChange={(e) => { setQ(""); setWhere(e.target.value); }} aria-label="Location">
          <option value="">All files</option>
          {places.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </select>
        <select className="input" value={type} onChange={(e) => setType(e.target.value)} aria-label="File type">
          <option value="">All types</option>{types.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        {current && !current.virtual && <>
          <button className="icon-btn" aria-label="New folder" title="New folder in this bucket" onClick={() => void newFolder()}><FolderPlus size={16} /></button>
          <button className="icon-btn" aria-label={`Settings for ${current.name}`} title="Bucket settings and agent access" onClick={() => setBucketEdit(current)}><Settings2 size={16} /></button>
        </>}
        <button className="btn" onClick={() => setBucketEdit("new")}><Plus size={15} /> New bucket</button>
        <input ref={picker} type="file" multiple accept={TABLES} hidden aria-label="Dataset files"
          onChange={(e) => { void upload(Array.from(e.target.files ?? []).map((file) => ({ file, path: file.name }))); e.target.value = ""; }} />
        <button className="btn primary" onClick={() => picker.current?.click()} disabled={busy === "upload"}>
          {busy === "upload" ? <LoaderCircle size={15} className="spin" /> : <Upload size={15} />} Upload data
        </button>
      </div>
      {error && <div className="notice error" role="alert">{error} <button className="link-btn" onClick={() => setError(null)}>Dismiss</button></div>}

      <div className={`dc-layout${details ? " with-drawer" : ""} dc-flat`}>
        <section className={`dc-main${over ? " over" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={(e) => { if (e.currentTarget === e.target) setOver(false); }}
          onDrop={(e) => { e.preventDefault(); setOver(false); void collect(e).then(upload).catch((exc) => setError(message(exc))); }}
          aria-label="Files">
          {picked.length > 0 && (
            <div className="dc-bulk" role="toolbar" aria-label="Actions on the selection">
              <strong>{picked.length} selected</strong>
              {picked.every((o) => o.kept) && <>
                <button className="btn small" onClick={() => setMove("move")}>Move to…</button>
                <button className="btn small" onClick={() => setMove("copy")}>Copy to…</button>
                <button className="btn small" onClick={async () => { const t = await askPrompt({ title: "Add tags", message: "Tags, separated by commas.", confirmLabel: "Add" }); if (t) void bulk("tag", { tags: t.split(",") }); }}><Tag size={13} /> Tag</button>
                <button className="btn small" onClick={() => void bulk("protect")}><Pin size={13} /> Keep forever</button>
                <button className="btn small danger" onClick={() => void askConfirm({ title: "Delete files?", message: `Delete ${picked.length} file${picked.length > 1 ? "s" : ""}, with their earlier versions? This cannot be undone. Files marked keep forever are skipped.`, confirmLabel: "Delete", danger: true }).then((ok) => { if (ok) void bulk("delete"); })}><Trash2 size={13} /> Delete</button>
              </>}
              {picked.every((o) => !o.kept) && <button className="btn small" onClick={() => setMove("keep")}>Keep in a bucket…</button>}
              <span className="spacer" />
              <button className="btn small quiet" onClick={() => setSelected(new Set())}>Clear</button>
            </div>
          )}
          {!items || !overview ? <p className="muted">Loading…</p> : !shown.length ? (
            <div className="panel empty dc-empty">
              <FileSpreadsheet size={26} strokeWidth={1.4} />
              <strong>{searching ? "Nothing matches" : "No files here yet"}</strong>
              <span>{searching ? "File names, tags, notes and column names were searched." : "Drop files anywhere on this page, or press Upload data. CSV, Excel, Parquet and JSON open in a spreadsheet."}</span>
            </div>
          ) : (
            <div className="panel flush">
              <div className="table-wrap">
                <table className="table dc-table">
                  <thead><tr>
                    <th className="dc-check"><input type="checkbox" aria-label="Select all" checked={allSelected}
                      onChange={() => setSelected(allSelected ? new Set() : new Set(shown.map((o) => o.id)))} /></th>
                    <th>Name</th><th>Tags</th><th className="num">Rows</th><th className="num">Size</th><th className="num">Changed</th><th />
                  </tr></thead>
                  <tbody>
                    {shown.map((o) => (
                      <tr key={o.id} className={details === o.id ? "selected" : ""}>
                        <td className="dc-check"><input type="checkbox" aria-label={`Select ${o.name}`} checked={selected.has(o.id)}
                          onChange={() => setSelected((x) => { const n = new Set(x); if (n.has(o.id)) n.delete(o.id); else n.add(o.id); return n; })} /></td>
                        <td>
                          <button className="link-btn data-name" onClick={() => open(o)} title="Open in the spreadsheet"><FileSpreadsheet size={14} /> {o.name}</button>
                          {o.protected && <Pin size={11} className="faint" aria-label="Kept forever" />}
                          <div className="faint dc-sub">{!bucket || searching || o.bucket === overview.found ? o.path : o.version > 1 ? `version ${o.version}` : ""}
                            {o.matches?.map((m) => <span key={m.in + m.text} className="dc-match"> · {m.in}: {m.text}</span>)}
                          </div>
                        </td>
                        <td>{o.tags.slice(0, 3).map((t) => <span key={t} className="tag dc-tag">{t}</span>)}{o.tags.length > 3 && <span className="faint"> +{o.tags.length - 3}</span>}</td>
                        <td className="num">{o.rows != null ? o.rows.toLocaleString() : ""}</td>
                        <td className="num faint">{bytes(o.size)}</td>
                        <td className="num faint">{when(o.updated ?? o.created)}</td>
                        <td style={{ textAlign: "right" }}>
                          <button className="icon-btn" aria-label={`Details of ${o.name}`} title="Tags, versions, quality, sharing" onClick={() => setDetails(details === o.id ? null : o.id)}><Info size={15} /></button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          <p className="faint dc-hint">
            Open a file to edit it like a spreadsheet. In a notebook: <code>vixana.load("name")</code>. In an automation: the <strong>Vixana Data</strong> node.
            {overview ? ` ${overview.usage.objects} files · ${bytes(overview.usage.size) || "0 B"}.` : ""}
          </p>
          {over && <div className="dc-drop" aria-hidden="true"><Upload size={22} /><strong>Drop to add to {readOnly ? "Library" : current?.name ?? bucket}{folder && !readOnly ? ` / ${folder}` : ""}</strong></div>}
        </section>
        {details && overview && <ObjectDrawer id={details} overview={overview} onClose={() => setDetails(null)} onChanged={() => refresh()} onGone={() => { setDetails(null); refresh(); }} />}
      </div>
      {move && overview && (
        <MoveDialog mode={move} overview={overview} count={picked.length} initialBucket={!bucket || bucket === overview.found ? overview.main : bucket}
          onClose={() => setMove(null)} onDone={(b, f) => { const m = move; setMove(null); void bulk(m, { bucket: b, folder: f }); }} />
      )}
      {bucketEdit && overview && (
        <BucketDialog overview={overview} bucket={bucketEdit === "new" ? null : bucketEdit} onClose={() => setBucketEdit(null)}
          onDone={(id) => { setBucketEdit(null); if (id) setWhere(id); refresh(); }} />
      )}
    </div>
  );
}
