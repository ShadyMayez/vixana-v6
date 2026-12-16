import { useCallback, useEffect, useState } from "react";
import { CircleAlert, Download, LoaderCircle, RefreshCw, Trash2 } from "lucide-react";
import { api, type SkillPack } from "../lib/api";

/** Skill packs: collections of skills every Vixana agent can read, installed from GitHub when the user clicks. */
export function SkillPacks() {
  const [packs, setPacks] = useState<SkillPack[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const load = useCallback(() => {
    api.skillPacks().then((r) => setPacks(r.packs)).catch((exc) => { setPacks([]); setError(exc instanceof Error ? exc.message : String(exc)); });
  }, []);
  useEffect(load, [load]);
  const running = packs?.some((p) => p.job?.status === "running");
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(load, 1500);
    return () => window.clearInterval(id);
  }, [running, load]);
  const act = (job: Promise<unknown>) => {
    setError(null);
    job.then(load).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  };
  const addCustom = () => {
    const m = custom.trim().match(/github\.com\/([\w.-]+)\/([\w.-]+?)(\.git)?\/?$/);
    if (!m) return setError("Give a GitHub address like https://github.com/owner/name");
    act(api.installSkillPack(`${m[1]}-${m[2]}`.toLowerCase().replace(/[^a-z0-9-]+/g, "-").slice(0, 40), custom.trim()).then(() => setCustom("")));
  };
  return (
    <section className="panel" style={{ marginTop: 18 }}>
      <h2>Skill packs</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Skills are instructions your agents read and follow (planning, tests, design, diagrams). Every Vixana agent finds the ones installed
        here and in your own agent folders. A pack is downloaded from GitHub only when you press Install; install packs you trust.
      </p>
      {error && <div className="notice error" style={{ marginBottom: 10 }}><CircleAlert size={13} /> {error}</div>}
      {packs === null && <p className="faint">Looking…</p>}
      <div className="stack" style={{ gap: 0 }}>
        {packs?.map((p) => (
          <div key={p.id} className="pack-row">
            <div style={{ minWidth: 0 }}>
              <strong>{p.label}</strong>
              <div className="faint" style={{ fontSize: 12.5 }}>
                {p.note}{p.installed ? ` · ${p.skills} skill${p.skills === 1 ? "" : "s"} found` : ""}
              </div>
              {p.job?.status === "error" && <pre className="ai-log">{p.job.lines.join("\n")}</pre>}
            </div>
            <span className="spacer" />
            {p.job?.status === "running" ? <span className="muted"><LoaderCircle size={14} className="spin" /> Working…</span>
              : p.installed ? (
                <>
                  <button className="btn small" onClick={() => act(api.updateSkillPack(p.id))}><RefreshCw size={13} /> Update</button>
                  <button className="icon-btn" aria-label={`Remove ${p.label}`} title="Remove" onClick={() => window.confirm(`Remove ${p.label}?`) && act(api.removeSkillPack(p.id))}><Trash2 size={15} /></button>
                </>
              ) : <button className="btn small primary" onClick={() => act(api.installSkillPack(p.id))}><Download size={13} /> Install</button>}
          </div>
        ))}
      </div>
      <form className="row" style={{ gap: 8, marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); addCustom(); }}>
        <input className="input" style={{ flex: 1 }} aria-label="GitHub address of a skill pack" placeholder="https://github.com/owner/skills" value={custom} onChange={(e) => setCustom(e.target.value)} />
        <button className="btn small" disabled={!custom.trim()}>Add a pack</button>
      </form>
    </section>
  );
}
