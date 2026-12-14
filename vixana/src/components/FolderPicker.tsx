import { useCallback, useEffect, useState } from "react";
import { ArrowUp, CircleAlert, Folder, GitBranch, Home, LoaderCircle, X } from "lucide-react";
import { api, type FolderListing } from "../lib/api";

/** Pick a folder on this computer (the browser cannot show its own picker for a folder path the backend can use). */
export function FolderPicker({ start, onPick, onClose }: { start?: string; onPick: (path: string) => void; onClose: () => void }) {
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const go = useCallback((path: string) => {
    setError(null);
    api.browseFolders(path).then(setListing).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  }, []);
  useEffect(() => go(start ?? ""), [go, start]);
  useEffect(() => {
    const on = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [onClose]);
  return (
    <div className="modal-back" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal folder-picker" role="dialog" aria-modal="true" aria-label="Choose a folder">
        <div className="modal-head">
          <h2>Choose a project folder</h2>
          <span className="spacer" />
          <button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16} /></button>
        </div>
        <div className="fp-path">
          <button className="icon-btn" aria-label="Home folder" title="Home folder" onClick={() => go("")}><Home size={15} /></button>
          <button className="icon-btn" aria-label="Up one folder" title="Up one folder" disabled={!listing?.parent} onClick={() => listing?.parent && go(listing.parent)}><ArrowUp size={15} /></button>
          <code>{listing?.path ?? "…"}</code>
        </div>
        <div className="fp-list" role="list">
          {!listing && !error && <p className="muted"><LoaderCircle size={14} className="spin" /> Reading…</p>}
          {listing && !listing.folders.length && <p className="faint" style={{ padding: "10px 14px" }}>No folders here.</p>}
          {listing?.folders.map((f) => (
            <button key={f.path} role="listitem" className="fp-item" onClick={() => go(f.path)}>
              <Folder size={15} /> <span>{f.name}</span>
              {f.git && <span className="tag"><GitBranch size={11} /> git</span>}
            </button>
          ))}
        </div>
        {error && <div className="notice error"><CircleAlert size={13} /> {error}</div>}
        <div className="modal-foot">
          <span className="faint">Only this folder and what is inside it is shared with Code and the coding agent.</span>
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={!listing} onClick={() => listing && onPick(listing.path)}>Use this folder</button>
        </div>
      </div>
    </div>
  );
}
