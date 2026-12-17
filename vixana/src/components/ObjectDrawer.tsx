import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Copy, Download, FlaskConical, LoaderCircle, NotebookPen, Pencil, Save, Trash2, X,
} from "lucide-react";
import {
  API, api, encodePath, fetchFile, type Bucket, type CenterDetail, type CenterOverview, type DatasetPreview, type VersionDiff,
} from "../lib/api";
import { bytes, when } from "../lib/format";
import { downloadFile, toast } from "../lib/download";
import { useSession } from "../lib/session";
import { askConfirm, askPrompt } from "./ConfirmDialog";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));
const HOURS: Record<number, string> = { 1: "1 hour", 24: "1 day", 168: "7 days", 720: "30 days", 0: "until I stop it" };

function notebookFor(path: string) {
  return {
    nbformat: 4, nbformat_minor: 5,
    metadata: { kernelspec: { name: "python3", display_name: "Python 3", language: "python" }, language_info: { name: "python" } },
    cells: [
      { cell_type: "markdown", metadata: {}, source: `# ${path}`, id: "intro" },
      { cell_type: "code", metadata: {}, source: ["# the Data Center is `vixana` in every notebook", `df = vixana.load(${JSON.stringify(path)})`, "df.head()"].join("\n"), outputs: [], execution_count: null, id: "load" },
    ],
  };
}

export function Modal({ title, onClose, children, foot }: { title: string; onClose: () => void; children: ReactNode; foot?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h2>{title}</h2><span className="spacer" /><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={15} /></button></div>
        <div className="dc-modal-body">{children}</div>
        {foot && <div className="modal-foot">{foot}</div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ move and copy
export function MoveDialog({ mode, overview, count, initialBucket, onClose, onDone }: {
  mode: "move" | "copy" | "keep"; overview: CenterOverview; count: number; initialBucket: string;
  onClose: () => void; onDone: (bucket: string, folder: string) => void;
}) {
  const writable = overview.buckets.filter((b) => !b.virtual);
  const [bucket, setBucket] = useState(writable.some((b) => b.id === initialBucket) ? initialBucket : overview.main);
  const [folder, setFolder] = useState("");
  const known = overview.tree.find((t) => t.bucket === bucket)?.folders ?? [];
  const verb = mode === "move" ? "Move" : mode === "copy" ? "Copy" : "Keep";
  return (
    <Modal title={`${verb} ${count} object${count > 1 ? "s" : ""}`} onClose={onClose}
      foot={<><span className="spacer" /><button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn primary" onClick={() => onDone(bucket, folder.trim())}>{verb} here</button></>}>
      <label className="field"><span>Bucket</span>
        <select className="input" value={bucket} onChange={(e) => { setBucket(e.target.value); setFolder(""); }}>
          {writable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select></label>
      <label className="field"><span>Folder (optional)</span>
        <input className="input mono" value={folder} onChange={(e) => setFolder(e.target.value)} list="dc-folders" placeholder="raw/2024" />
        <datalist id="dc-folders">{known.map((f) => <option key={f.path} value={f.path} />)}</datalist>
        <span className="hint">A folder that does not exist yet is made for you.</span></label>
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------ bucket
export function BucketDialog({ overview, bucket, onClose, onDone }: {
  overview: CenterOverview; bucket: Bucket | null; onClose: () => void; onDone: (id?: string) => void;
}) {
  const [name, setName] = useState(bucket?.name ?? "");
  const [description, setDescription] = useState(bucket?.description ?? "");
  const [limited, setLimited] = useState(bucket?.agents != null);
  const [agents, setAgents] = useState<string[]>(bucket?.agents ?? []);
  const [moveTo, setMoveTo] = useState(overview.main);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fixed = bucket?.virtual;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (!bucket) {
        const made = await api.createBucket(name, description);
        onDone(made.id);
        return;
      }
      if (name !== bucket.name || description !== bucket.description) await api.patchBucket(bucket.id, { name, description });
      await api.bucketAccess(bucket.id, limited ? agents : null);
      onDone();
    } catch (exc) { setError(message(exc)); } finally { setBusy(false); }
  }

  async function remove() {
    if (!bucket) return;
    const holds = bucket.objects > 0;
    const ok = await askConfirm({
      title: "Delete bucket?", danger: true, confirmLabel: "Delete",
      message: holds ? `"${bucket.name}" holds ${bucket.objects} object${bucket.objects > 1 ? "s" : ""}. They move to "${overview.buckets.find((b) => b.id === moveTo)?.name}"; the bucket is deleted.` : `Delete the empty bucket "${bucket.name}"?`,
    });
    if (!ok) return;
    try { await api.deleteBucket(bucket.id, holds ? moveTo : undefined); onDone(overview.main); } catch (exc) { setError(message(exc)); }
  }

  return (
    <Modal title={bucket ? `Bucket: ${bucket.name}` : "New bucket"} onClose={onClose}
      foot={<>{bucket && !fixed && bucket.id !== overview.main && <button className="btn danger small" onClick={() => void remove()}><Trash2 size={13} /> Delete bucket</button>}
        <span className="spacer" /><button className="btn" onClick={onClose}>Cancel</button>
        {!fixed && <button className="btn primary" onClick={() => void save()} disabled={busy || !name.trim()}>{bucket ? "Save" : "Create bucket"}</button>}</>}>
      {fixed ? <p className="muted">This bucket lists what Vixana wrote itself (experiment data and predictions). It is read only.</p> : (
        <>
          <label className="field"><span>Name</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Patients" autoFocus /></label>
          <label className="field"><span>Description</span><input className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What belongs here" /></label>
          {bucket && (
            <fieldset className="dc-access">
              <legend>Which agents may read this bucket</legend>
              <label className="check-row"><input type="radio" name="dc-access" checked={!limited} onChange={() => setLimited(false)} /> Every agent</label>
              <label className="check-row"><input type="radio" name="dc-access" checked={limited} onChange={() => setLimited(true)} /> Only the agents I tick</label>
              {limited && (
                <div className="dc-agents">
                  {overview.agents.map((a) => (
                    <label key={a} className="check-row"><input type="checkbox" checked={agents.includes(a)}
                      onChange={() => setAgents((s) => s.includes(a) ? s.filter((x) => x !== a) : [...s, a])} /> {a}</label>
                  ))}
                  <span className="hint faint">You can always read it. An agent that is not ticked does not see these objects.</span>
                </div>
              )}
            </fieldset>
          )}
          {bucket && bucket.objects > 0 && bucket.id !== overview.main && (
            <label className="field"><span>If the bucket is deleted, its objects go to</span>
              <select className="input" value={moveTo} onChange={(e) => setMoveTo(e.target.value)}>
                {overview.buckets.filter((b) => !b.virtual && b.id !== bucket.id).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select></label>
          )}
        </>
      )}
      {error && <div className="notice error">{error}</div>}
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------ drawer
type Tab = "details" | "versions" | "share";

function DiffView({ diff }: { diff: VersionDiff }) {
  const { rows, columns, values } = diff;
  return (
    <div className="dc-diff" aria-label={`Changes from version ${diff.old} to version ${diff.new}`}>
      <strong>Version {diff.old} → {diff.new}</strong>
      <div>Rows: {rows.old.toLocaleString()} → {rows.new.toLocaleString()} ({rows.change >= 0 ? "+" : ""}{rows.change.toLocaleString()})</div>
      <div>Columns: {columns.old} → {columns.new}</div>
      {columns.added.length > 0 && <div>Added: {columns.added.map((c) => <code key={c}>{c}</code>)}</div>}
      {columns.removed.length > 0 && <div>Removed: {columns.removed.map((c) => <code key={c}>{c}</code>)}</div>}
      {columns.retyped.map((c) => <div key={c.name}>Type of <code>{c.name}</code>: {c.old} → {c.new}</div>)}
      {values && (values.identical ? <div>The rows are identical on the {values.on_columns} shared columns.</div>
        : <div>{values.rows_only_in_old.toLocaleString()} rows only in version {diff.old}, {values.rows_only_in_new.toLocaleString()} only in version {diff.new} (compared on {values.on_columns} shared columns).</div>)}
      {!columns.added.length && !columns.removed.length && !columns.retyped.length && !values && <div className="faint">Same columns.</div>}
    </div>
  );
}

export function ObjectDrawer({ id, overview, onClose, onChanged, onGone }: {
  id: string; overview: CenterOverview; onClose: () => void; onChanged: () => void; onGone: () => void;
}) {
  const navigate = useNavigate();
  const { stageDataset } = useSession();
  const [d, setD] = useState<CenterDetail | null>(null);
  const [tab, setTab] = useState<Tab>("details");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [newTag, setNewTag] = useState("");
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [diff, setDiff] = useState<VersionDiff | null>(null);
  const [hours, setHours] = useState(24);
  const [link, setLink] = useState<string | null>(null);

  const load = () => api.centerObject(id).then((r) => { setD(r); setNote(r.note); }).catch((exc) => setError(message(exc)));
  useEffect(() => { setD(null); setPreview(null); setDiff(null); setLink(null); setError(null); setTab("details"); void load(); /* eslint-disable-next-line */ }, [id]);

  async function act(key: string, job: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try { await job(); } catch (exc) { setError(message(exc)); } finally { setBusy(null); }
  }
  const patch = (body: Parameters<typeof api.patchObject>[1]) => act("patch", async () => { await api.patchObject(id, body); await load(); onChanged(); });

  if (!d) return <aside className="dc-drawer panel" aria-label="Details">{error ? <div className="notice error">{error}</div> : <p className="muted"><LoaderCircle size={14} className="spin" /> Reading…</p>}</aside>;
  const kept = d.kept;
  const path = d.path;

  const train = () => act("train", async () => { stageDataset(await fetchFile(api.datasetDownloadUrl(d.id), d.name)); navigate("/automl/create"); });
  const notebook = () => act("nb", async () => {
    const made = await api.createNotebook(`Explore ${d.name.replace(/\.[^.]+$/, "")}`);
    await api.saveNotebook(made.path, notebookFor(d.bucket === overview.main && !d.folder ? d.name : path));
    navigate(`/notebooks/${encodePath(made.path)}`);
  });

  return (
    <aside className="dc-drawer panel" role="complementary" aria-label={`Details for ${d.name}`}>
      <div className="dc-drawer-head">
        <div style={{ minWidth: 0 }}>
          <h2 className="dc-title">{d.name}</h2>
          <div className="faint mono dc-sub">{path}</div>
        </div>
        <span className="spacer" />
        {kept && <button className="icon-btn" aria-label="Rename" title="Rename" onClick={async () => { const n = await askPrompt({ title: "Rename", defaultValue: d.name, confirmLabel: "Rename" }); if (n && n !== d.name) void patch({ name: n }); }}><Pencil size={15} /></button>}
        <button className="icon-btn" aria-label="Close details" onClick={onClose}><X size={15} /></button>
      </div>
      <span className="seg dc-tabs" role="tablist">
        {(["details", "versions", "share"] as const).filter((t) => kept || t === "details").map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
            {t === "details" ? "Details" : t === "versions" ? `Versions ${d.versions}` : "Share"}
          </button>
        ))}
      </span>
      {error && <div className="notice error" role="alert">{error}</div>}

      {tab === "details" && (
        <div className="dc-section">
          <div className="dc-actions">
            {!kept && <button className="btn small primary" disabled={!!busy} onClick={() => void act("keep", async () => { await api.bulk({ ids: [d.id], action: "keep", bucket: overview.main }); toast({ text: "Kept in the Library bucket", tone: "ok" }); onGone(); })}><Save size={13} /> Keep</button>}
            <Link className="btn small primary" to={`/data/edit?id=${encodeURIComponent(d.id)}`}><Pencil size={13} /> Open</Link>
            <button className="btn small" disabled={!!busy} onClick={() => void train()} aria-label={`Train on ${d.name}`}><FlaskConical size={13} /> Train</button>
            {kept && <button className="btn small" disabled={!!busy} onClick={() => void notebook()} aria-label={`Open ${d.name} in a notebook`}><NotebookPen size={13} /> Notebook</button>}
            <button className="btn small" disabled={!!busy} onClick={() => void act("dl", () => downloadFile(api.datasetDownloadUrl(d.id), d.name))} aria-label={`Download ${d.name}`}><Download size={13} /> Download</button>
            {kept && <button className="btn small danger" disabled={!!busy} aria-label={`Delete ${d.name}`}
              onClick={() => void askConfirm({ title: "Delete object?", message: `Delete "${d.name}" and its ${d.versions - 1} earlier version${d.versions === 2 ? "" : "s"}? This cannot be undone.`, confirmLabel: "Delete", danger: true })
                .then((ok) => { if (ok) void act("del", async () => { await api.deleteDataset(d.id); onGone(); }); })}><Trash2 size={13} /> Delete</button>}
          </div>

          {kept && (
            <>
              <div className="dc-field"><span className="dc-label">Tags</span>
                <div className="dc-chips">
                  {d.tags.map((t) => <span key={t} className="tag dc-tag">{t}<button aria-label={`Remove tag ${t}`} onClick={() => void patch({ tags: d.tags.filter((x) => x !== t) })}><X size={11} /></button></span>)}
                  <input className="input dc-taginput" value={newTag} placeholder="Add a tag" aria-label="Add a tag" onChange={(e) => setNewTag(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && newTag.trim()) { void patch({ tags: [...d.tags, newTag.trim()] }); setNewTag(""); } }} />
                </div>
              </div>
              <div className="dc-field"><label className="dc-label" htmlFor="dc-note">Note</label>
                <textarea id="dc-note" className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Where it came from, what to watch for" />
                {note !== d.note && <div><button className="btn small" onClick={() => void patch({ note })}>Save note</button></div>}
              </div>
              <label className="check-row"><input type="checkbox" checked={d.protected} onChange={(e) => void patch({ protected: e.target.checked })} />
                Keep forever (lifecycle rules never clear it)</label>
            </>
          )}

          <div className="dc-field"><span className="dc-label">Quality</span>
            <dl className="dc-stats">
              <div><dt>Rows</dt><dd>{d.profile.rows.toLocaleString()}</dd></div>
              <div><dt>Columns</dt><dd>{d.profile.columns_count}</dd></div>
              <div><dt>Filled</dt><dd>{d.profile.complete_pct}%</dd></div>
              <div><dt>Duplicates</dt><dd>{d.profile.duplicates ?? "—"}</dd></div>
            </dl>
            {d.profile.warnings.length ? <ul className="dc-warn">{d.profile.warnings.map((w) => <li key={w}>{w}</li>)}</ul> : <p className="faint" style={{ margin: 0 }}>No problems found.</p>}
            <div className="table-wrap" style={{ maxHeight: 260 }}>
              <table className="table dc-cols">
                <thead><tr><th>Column</th><th>Type</th><th className="num">Missing</th><th className="num">Distinct</th></tr></thead>
                <tbody>{d.profile.columns.map((c) => (
                  <tr key={c.name}><td>{c.name}{c.constant && <span className="faint"> · constant</span>}</td><td className="faint">{c.kind}</td>
                    <td className="num">{c.missing_pct ? `${c.missing_pct}%` : "—"}</td><td className="num faint">{c.unique ?? "—"}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>

          <div className="dc-field">
            <div className="row"><span className="dc-label">Preview</span>
              {!preview && <button className="btn small" onClick={() => void act("prev", async () => setPreview(await api.datasetPreview(d.id)))}>Show rows</button>}</div>
            {preview && (
              <div className="table-wrap" style={{ maxHeight: 260 }}>
                <table className="table dc-cols">
                  <thead><tr>{preview.columns.map((c) => <th key={c.name}>{c.name}</th>)}</tr></thead>
                  <tbody>{preview.rows.slice(0, 20).map((r, i) => <tr key={i}>{preview.columns.map((c) => <td key={c.name}>{r[c.name] == null ? "" : String(r[c.name])}</td>)}</tr>)}</tbody>
                </table>
              </div>
            )}
          </div>
          <p className="faint dc-sub">{d.source}{d.origin ? ` · ${d.origin}` : ""} · {bytes(d.size)} · changed {when(d.updated ?? d.created)}</p>
        </div>
      )}

      {tab === "versions" && kept && (
        <div className="dc-section">
          <p className="faint" style={{ margin: 0 }}>Every save of this table keeps the one before it. Restoring makes the old one the newest; nothing is lost.</p>
          <ul className="dc-versions">
            {d.version_list.map((v) => (
              <li key={v.n}>
                <div className="row"><strong>Version {v.n}</strong>{v.current && <span className="badge ok"><span className="dot" />Current</span>}<span className="spacer" />
                  <span className="faint">{v.rows?.toLocaleString() ?? "?"} rows · {v.columns} columns · {bytes(v.size)}</span></div>
                <div className="faint dc-sub">{when(v.created)}{v.label ? ` · ${v.label}` : ""}</div>
                {!v.current && (
                  <div className="dc-actions">
                    <button className="btn small" disabled={!!busy} onClick={() => void act("diff", async () => setDiff(await api.versionDiff(d.id, v.n)))} aria-label={`Compare version ${v.n} with the current one`}>Compare with current</button>
                    <button className="btn small" disabled={!!busy} onClick={() => void askConfirm({ title: "Restore version?", message: `Make version ${v.n} the newest. The current one stays as a version.`, confirmLabel: "Restore" })
                      .then((ok) => { if (ok) void act("restore", async () => { await api.restoreVersion(d.id, v.n); setDiff(null); await load(); onChanged(); }); })} aria-label={`Restore version ${v.n}`}>Restore</button>
                    <button className="btn small" disabled={!!busy} onClick={() => void act("dlv", () => downloadFile(api.versionDownloadUrl(d.id, v.n), `v${v.n}-${d.name}`))}>Download</button>
                    <button className="icon-btn" aria-label={`Delete version ${v.n}`} onClick={() => void askConfirm({ title: "Delete version?", message: `Delete version ${v.n}? This cannot be undone.`, confirmLabel: "Delete", danger: true })
                      .then((ok) => { if (ok) void act("delv", async () => { await api.deleteVersion(d.id, v.n); await load(); onChanged(); }); })}><Trash2 size={14} /></button>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {diff && <DiffView diff={diff} />}
        </div>
      )}

      {tab === "share" && kept && (
        <div className="dc-section">
          <p className="faint" style={{ margin: 0 }}>A read-only link. It opens only on this computer, needs no sign-in, and cannot change anything.</p>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label className="row" style={{ gap: 8 }}><span>Lasts</span>
              <select className="input" value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="How long the link lasts">
                {overview.share_hours.map((h) => <option key={h} value={h}>{HOURS[h] ?? `${h} h`}</option>)}
              </select></label>
            <button className="btn" disabled={!!busy} onClick={() => void act("share", async () => { const r = await api.createShare({ id: d.id, hours }); setLink(`${API.startsWith("http") ? API.replace(/\/api\/?$/, "") : window.location.origin}${r.path}`); await load(); })}>Make a link</button>
          </div>
          {link && (
            <div className="dc-link">
              <input className="input mono" readOnly value={link} aria-label="Share link" onFocus={(e) => e.currentTarget.select()} />
              <button className="btn small" onClick={() => void navigator.clipboard?.writeText(link).then(() => toast({ text: "Link copied", tone: "ok" }))}><Copy size={13} /> Copy</button>
              <span className="hint faint">Shown once. Open it in a browser on this computer; add <code>?view=json</code> to read the first rows.</span>
            </div>
          )}
          {d.shares.length > 0 && (
            <ul className="dc-versions">
              {d.shares.map((s) => (
                <li key={s.key}><div className="row"><span>{s.version ? `Version ${s.version}` : "Latest"}</span><span className="spacer" />
                  <span className="faint">{s.expires ? `until ${when(s.expires)}` : "until stopped"} · opened {s.uses}×</span>
                  <button className="btn small" onClick={() => void act("revoke", async () => { await api.revokeShare(s.key); await load(); })}>Stop</button></div></li>
              ))}
            </ul>
          )}
        </div>
      )}
    </aside>
  );
}
