import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, ChevronDown, ExternalLink, FolderInput, Pencil, Play, Sparkles, Square, Trash2, X } from "lucide-react";
import { api, encodePath, type EngineInfo, type JobSummary, type LibraryDataset, type NotebookEntry, type StoredWorkflow, type VsCodeStatus } from "../lib/api";
import { duration, fmt } from "../lib/format";
import { useRail } from "../lib/rail";
import { useSession } from "../lib/session";
import { usePoll } from "../lib/usePoll";
import { Wordmark } from "../components/Brand";
import { NeuralSphere } from "../components/NeuralSphere";
import { askConfirm, askPrompt } from "../components/ConfirmDialog";
import { RowMenu } from "../components/RowMenu";
import { useAutomationsEnabled } from "../components/Shell";

function greeting(): string {
  const h = new Date().getHours();
  return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

const pad = (n: number, width = 2) => String(n).padStart(width, "0");
const shortDate = (s: number | null) => {
  if (!s) return "--.--";
  const d = new Date(s * 1000);
  return `${pad(d.getMonth() + 1)}.${pad(d.getDate())}`;
};

/** Turns file/script identifiers like "vixana_core_v5_7_setup" into clean readable names ("Vixana Core v5.7 Setup"). */
function humanName(raw: string): string {
  const cleaned = raw.replace(/\.ipynb$/i, "").trim();
  if (!cleaned) return raw;
  // Convert version sequences like v5_7 -> v5.7, then underscores -> spaces
  const spaced = cleaned.replace(/\bv(\d+)_(\d+)(?=_|\b)/gi, "v$1.$2").replace(/_/g, " ").replace(/\s+/g, " ").trim();
  if (!raw.includes("_")) return spaced;
  return spaced
    .split(" ")
    .map((w) => (/^v\d/i.test(w) ? w.toLowerCase() : w.charAt(0).toUpperCase() + w.slice(1)))
    .join(" ");
}

/** One instrument panel: a mono title "AREA / WHAT", its content, and a footer line. */
function Panel({ title, to, foot, children, label }: { title: string; to?: string; foot?: ReactNode; children: ReactNode; label?: string }) {
  return (
    <section className="nx-panel" aria-label={label}>
      <header className="nx-panel-head">{to ? <Link to={to}>{title}</Link> : <span>{title}</span>}</header>
      <div className="nx-panel-body">{children}</div>
      {foot && <footer className="nx-panel-foot">{foot}</footer>}
    </section>
  );
}

/** A seeded field of dots scaled proportionally to the number of currently running tasks:
 *  near-empty (3 faint slow dots) when idle, adding more dots, larger size, and livelier movement for each active run. */
function ParticleField({ count }: { count: number }) {
  const pool = useMemo(() => {
    let a = 7;
    const r = () => ((a = (a * 16807) % 2147483647) / 2147483647);
    return Array.from({ length: 140 }, () => ({ x: 4 + r() * 92, y: 8 + r() * 84, d: r() * 4, s: 0.65 + r() * 1.15 }));
  }, []);
  const visible = count <= 0 ? 3 : Math.min(pool.length, 3 + count * 18);
  const sizeScale = count <= 0 ? 0.72 : Math.min(1.65, 0.9 + count * 0.14);
  const dur = count <= 0 ? 5.2 : Math.max(0.75, 2.2 - count * 0.24);
  const drift = count <= 0 ? 0.5 : Math.min(4.8, 1.2 + count * 0.6);
  const peak = count <= 0 ? 0.36 : Math.min(0.95, 0.58 + count * 0.08);
  const style = {
    "--nx-dot-dur": `${dur.toFixed(2)}s`,
    "--nx-dot-drift": `${drift.toFixed(2)}px`,
    "--nx-dot-peak": peak.toFixed(2),
  } as CSSProperties;
  return (
    // plain elements, not SVG: the browser animates their opacity and position on the graphics card,
    // where an animated SVG is repainted on the processor every frame
    <div className={`nx-field${count > 0 ? " busy" : ""}`} style={style} aria-hidden="true">
      {pool.slice(0, visible).map((p, i) => (
        <i
          key={i}
          style={{
            left: `${p.x}%`, top: `${p.y}%`,
            width: `${p.s * 0.52 * sizeScale}%`, height: `${((p.s * 0.36 * sizeScale) / 40) * 100}%`,
            animationDelay: `-${p.d}s`,
          }}
        />
      ))}
    </div>
  );
}

/** A moving wave for one engine (flat when the engine is not there). */
function Wave({ amp, period, speed }: { amp: number; period: number; speed: number }) {
  const d = useMemo(() => {
    const pts: string[] = [];
    for (let x = 0; x <= 200; x += 2) pts.push(`${x},${(10 - amp * Math.sin((x / period) * Math.PI * 2) * (0.75 + 0.25 * Math.sin(x / 7))).toFixed(2)}`);
    return `M${pts.join(" L")}`;
  }, [amp, period]);
  return (
    // the moving part is the whole drawing (an element), so it slides on the graphics card instead of being redrawn
    <div className="nx-wave" aria-hidden="true">
      <svg className="nx-wave-run" viewBox="0 0 200 20" preserveAspectRatio="none" style={{ animationDuration: `${speed}s` }}>
        <path d={d} />
      </svg>
    </div>
  );
}

function StartDrop({ children }: { children: (pick: () => void, over: boolean) => ReactNode }) {
  const navigate = useNavigate();
  const { stageDataset } = useSession();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const take = (file?: File) => {
    if (!file) return;
    stageDataset(file);
    navigate("/automl/create");
  };
  return (
    <div
      className={`nx-drop${over ? " over" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files?.[0]); }}
    >
      {children(() => input.current?.click(), over)}
      <input ref={input} type="file" accept=".csv,text/csv" hidden data-testid="home-dataset-input" onChange={(e) => take(e.target.files?.[0])} />
    </div>
  );
}

export function Home() {
  const navigate = useNavigate();
  const { user } = useSession();
  const { collapsed } = useRail();
  const desktopTools = useAutomationsEnabled();
  const jobs = usePoll(api.jobs, 8000);
  const notebooks = usePoll(api.notebooks, 20000);
  const [datasets, setDatasets] = useState<LibraryDataset[] | null>(null);
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [flows, setFlows] = useState<StoredWorkflow[] | null>(null);
  const [codeStatus, setCodeStatus] = useState<VsCodeStatus | null>(null);
  const [scrolled, setScrolled] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const loadFlows = useCallback(() => {
    if (!desktopTools) return;
    api.n8nWorkflows().then((r) => setFlows(r.workflows)).catch(() => setFlows([]));
    api.vscodeStatus().then((s) => setCodeStatus(s)).catch(() => setCodeStatus(null));
  }, [desktopTools]);

  useEffect(() => {
    api.datasets().then((r) => setDatasets(r.datasets)).catch(() => setDatasets([]));
    api.engines().then((r) => setEngines(r.engines)).catch(() => setEngines([]));
  }, []);
  useEffect(() => {
    loadFlows();
    if (!desktopTools) return;
    const id = window.setInterval(loadFlows, 10000);
    return () => window.clearInterval(id);
  }, [loadFlows, desktopTools]);

  // Zero-reflow native scroll: never animate height or hijack wheel events.
  useEffect(() => {
    const scroller = rootRef.current?.closest(".content") as HTMLElement | null;
    if (!scroller) return;
    const onScroll = () => setScrolled(scroller.scrollTop > 24);
    onScroll();
    scroller.addEventListener("scroll", onScroll, { passive: true });
    return () => scroller.removeEventListener("scroll", onScroll);
  }, []);

  const scrollToDashboard = () => {
    const scroller = rootRef.current?.closest(".content") as HTMLElement | null;
    if (scroller) scroller.scrollTo({ top: Math.round(scroller.clientHeight * 0.48), behavior: "smooth" });
  };

  const all: JobSummary[] = jobs.data?.jobs ?? [];
  const running = all.filter((j) => j.status === "running");
  const finished = all.filter((j) => j.status === "completed");
  const scored = finished.filter((j) => j.score != null);
  const nbs = notebooks.data?.notebooks ?? [];
  const runningNbs = nbs.filter((n) => Boolean(n.kernel));
  const activeFlows = (flows ?? []).filter((f) => f.active);
  const codeRunning = Boolean(desktopTools && codeStatus?.running);
  const first = (user?.display_name || "").split(" ")[0];

  const activeItems = [
    ...running.map((j) => ({
      key: `job:${j.run_id}`,
      name: humanName(j.name),
      kind: "Model training",
      meta: duration(j.elapsed_seconds),
      to: `/automl/${encodeURIComponent(j.run_id)}`,
      stopLabel: `Stop ${j.name}`,
      stop: () => api.stopJob(j.run_id).then(jobs.refresh),
    })),
    ...runningNbs.map((n) => ({
      key: `nb:${n.path}`,
      name: humanName(n.name),
      kind: "Notebook",
      meta: "Running",
      to: `/notebooks/${encodePath(n.path)}`,
      stopLabel: `Close ${n.name}`,
      stop: () => api.stopKernel(n.path).then(notebooks.refresh),
    })),
    ...(codeRunning
      ? [{
          key: "code:server",
          name: codeStatus?.folder ? codeStatus.folder.split(/[\\/]/).filter(Boolean).pop() || "Code workspace" : "Code workspace",
          kind: "Project",
          meta: "Running",
          to: "/code",
          stopLabel: "Close Code server",
          stop: () => api.vscodeStop().then(() => loadFlows()),
        }]
      : []),
  ];

  const liveCount = activeItems.length + activeFlows.length;

  const stopAllLive = async () => {
    const tasks: Promise<unknown>[] = [
      ...running.map((j) => api.stopJob(j.run_id).catch(() => undefined)),
      ...runningNbs.map((n) => api.stopKernel(n.path).catch(() => undefined)),
      ...activeFlows.map((f) => api.n8nToggleWorkflow(f.id, false).catch(() => undefined)),
    ];
    if (codeRunning) tasks.push(api.vscodeStop().catch(() => undefined));
    await Promise.all(tasks);
    jobs.refresh();
    notebooks.refresh();
    loadFlows();
  };

  // score field: one column per finished experiment (oldest left), dots up to its score within the range
  const field = useMemo(() => {
    const cols = scored.slice(0, 28).reverse();
    const values = cols.map((j) => j.score as number);
    const lo = Math.min(...values), hi = Math.max(...values);
    return cols.map((j) => ({ id: j.run_id, name: j.name, score: j.score as number, level: hi > lo ? ((j.score as number) - lo) / (hi - lo) : 0.7 }));
  }, [scored]);
  const best = scored.reduce<JobSummary | null>((b, j) => (!b || (j.score ?? 0) > (b.score ?? 0) ? j : b), null);

  // activity: experiments started per day, the last 16 weeks
  const heat = useMemo(() => {
    const days = 16 * 7;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const start = today.getTime() / 1000 - (days - 1) * 86400;
    const counts = new Array(days).fill(0);
    for (const j of all) {
      if (!j.started_at) continue;
      const i = Math.floor((j.started_at - start) / 86400);
      if (i >= 0 && i < days) counts[i] += 1;
    }
    return counts;
  }, [all]);
  const activeDays = heat.filter((c) => c > 0).length;
  const biggest = Math.max(1, ...(datasets ?? []).map((d) => d.size || 0));

  const renameJob = async (j: JobSummary) => {
    const next = (await askPrompt({ title: "Rename experiment", defaultValue: j.name, confirmLabel: "Rename" }))?.trim();
    if (!next || next === j.name) return;
    await api.nameJob(j.run_id, next);
    jobs.refresh();
  };
  const deleteJob = async (j: JobSummary) => {
    const ok = await askConfirm({
      title: "Delete experiment?",
      message: `Move "${humanName(j.name)}" and its outputs to trash?`,
      confirmLabel: "Delete",
      danger: true,
    });
    if (!ok) return;
    await api.deleteJob(j.run_id);
    jobs.refresh();
  };
  const renameNb = async (n: NotebookEntry) => {
    const next = (await askPrompt({ title: "Rename notebook", defaultValue: n.name, confirmLabel: "Rename" }))?.trim();
    if (!next || next === n.name) return;
    await api.renameNotebook(n.path, next);
    notebooks.refresh();
  };
  const moveNb = async (n: NotebookEntry) => {
    const next = await askPrompt({
      title: "Move notebook",
      message: "Enter a folder name inside your notebooks directory, or leave blank for root.",
      defaultValue: n.folder || "",
      placeholder: "e.g. experiments/churn",
      confirmLabel: "Move",
    });
    if (next === null) return;
    await api.moveNotebook(n.path, next.trim());
    notebooks.refresh();
  };
  const trashNb = async (n: NotebookEntry) => {
    const ok = await askConfirm({
      title: "Move notebook to trash?",
      message: `Move "${humanName(n.name)}" to the .trash folder? You can restore it later from your notebooks folder.`,
      confirmLabel: "Move to trash",
      danger: true,
    });
    if (!ok) return;
    await api.trashNotebook(n.path);
    notebooks.refresh();
  };
  const toggleFlow = async (f: StoredWorkflow) => {
    await api.n8nToggleWorkflow(f.id, !f.active).catch(() => undefined);
    loadFlows();
  };
  const deleteFlow = async (f: StoredWorkflow) => {
    const ok = await askConfirm({
      title: "Delete workflow?",
      message: `Permanently delete "${f.name}" from n8n?`,
      confirmLabel: "Delete",
      danger: true,
    });
    if (!ok) return;
    await api.n8nDeleteWorkflow(f.id).catch(() => undefined);
    loadFlows();
  };

  return (
    <div className="nx" ref={rootRef}>
      <StartDrop>
        {(pick, over) => (
          <section className="nx-hero" aria-label="Start">
            <NeuralSphere className="nx-canvas" activity={activeItems.length ? 0.95 : 0.4} />
            <div className={`nx-home-float${collapsed ? " shifted" : ""}`}>Home</div>
            <div className="nx-hero-brand">
              <Wordmark className="nx-hero-wordmark" />
              <h1 className="sr-only">{first ? `${greeting()}, ${first}` : greeting()}</h1>
            </div>
            <div className="nx-copy">
              <div className="nx-copy-actions">
                <Link className="nx-start" to="/automl/create">Start an experiment <ArrowRight size={13} /></Link>
                <Link className="nx-start secondary" to="/ai"><Sparkles size={13} /> Start a conversation with AI</Link>
              </div>
              <button className="sr-only" onClick={pick}>Choose a table to train on</button>
            </div>
            {!scrolled && (
              <button type="button" className="nx-scroll-cue" onClick={scrollToDashboard} aria-label="Scroll to dashboard">
                <span>Dashboard</span>
                <ChevronDown size={13} />
              </button>
            )}
          </section>
        )}
      </StartDrop>

      <div className="nx-grid">
        <Panel title="EXPERIMENTS / RUN LOG" to="/automl" foot={<>{finished.length} finished · {all.length - finished.length - running.length} other</>}>
          {all.length ? (
            <ol className="nx-log">
              {all.slice(0, 9).map((j, i) => (
                <li key={j.run_id}>
                  <Link to={`/automl/${encodeURIComponent(j.run_id)}`}>
                    <span className="n">{pad(i + 1)}</span>
                    <span className="d">{shortDate(j.started_at)}</span>
                    <span className="t">{humanName(j.name)}</span>
                    <span className="nx-kind">{j.status === "running" ? "Model training" : "Experiment"}</span>
                    <span className="v">{j.score != null ? fmt(j.score, 3) : j.status.toUpperCase()}</span>
                  </Link>
                  {j.status === "running" && (
                    <button
                      type="button"
                      className="nx-close-btn"
                      title={`Stop ${j.name}`}
                      aria-label={`Close ${j.name}`}
                      onClick={() => void api.stopJob(j.run_id).then(jobs.refresh)}
                    >
                      <X size={11} />
                    </button>
                  )}
                  <RowMenu
                    compact
                    label={`Actions for ${j.name}`}
                    items={[
                      ...(j.status === "running" ? [{ label: "Stop training", icon: <Square size={12} />, danger: true, onSelect: () => api.stopJob(j.run_id).then(jobs.refresh) }] : []),
                      { label: "Open", icon: <ExternalLink size={12} />, onSelect: () => navigate(`/automl/${encodeURIComponent(j.run_id)}`) },
                      { label: "Rename", icon: <Pencil size={12} />, onSelect: () => renameJob(j) },
                      { kind: "divider" },
                      { label: "Delete", icon: <Trash2 size={12} />, danger: true, onSelect: () => deleteJob(j) },
                    ]}
                  />
                </li>
              ))}
            </ol>
          ) : <p className="nx-empty">{jobs.loading ? "READING…" : "NO RUNS YET. DROP A TABLE ABOVE."}</p>}
        </Panel>

        <Panel title="TRAINING / LIVE SIGNAL" label="Training now" to="/automl" foot={liveCount ? `${liveCount} active` : "idle · nothing running"}>
          <ParticleField count={liveCount} />
          {activeItems.length ? (
            <ul className="nx-run">
              {activeItems.map((item) => (
                <li key={item.key}>
                  <Link to={item.to}>{item.name}</Link>
                  <span className="nx-kind">{item.kind}</span>
                  <span className="nx-run-meta">{item.meta}</span>
                  <button
                    type="button"
                    className="nx-btn tiny"
                    aria-label={item.stopLabel}
                    onClick={() => void item.stop()}
                  >
                    <Square size={9} /> STOP
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="nx-empty">NOTHING RUNNING</p>}
        </Panel>

        <Panel title="NOTEBOOKS / SOURCE" to="/notebooks" foot={<Link to="/notebooks?new=1">+ new notebook</Link>}>
          {nbs.length ? (
            <ol className="nx-code">
              {nbs.slice(0, 9).map((n, i) => (
                <li key={n.path}>
                  <Link to={`/notebooks/${encodePath(n.path)}`}>
                    <span className="n">{pad(i + 1)}</span>
                    <span className="t">{humanName(n.name)}</span>
                    <span className={`nx-kind${n.kernel ? " live" : ""}`}>
                      {n.kernel ? "Running" : n.area === "jobs" ? "Experiment notebook" : "Notebook"}
                    </span>
                  </Link>
                  {n.kernel && (
                    <button
                      type="button"
                      className="nx-close-btn"
                      title={`Close ${humanName(n.name)}`}
                      aria-label={`Close ${n.name}`}
                      onClick={() => void api.stopKernel(n.path).then(notebooks.refresh)}
                    >
                      <X size={11} />
                    </button>
                  )}
                  <RowMenu
                    compact
                    label={`Actions for ${n.name}`}
                    items={[
                      ...(n.kernel ? [{ label: "Stop / close kernel", icon: <Square size={12} />, danger: true, onSelect: () => api.stopKernel(n.path).then(notebooks.refresh) }] : []),
                      { label: "Open", icon: <ExternalLink size={12} />, onSelect: () => navigate(`/notebooks/${encodePath(n.path)}`) },
                      ...(n.area === "notebooks"
                        ? [
                            { label: "Rename", icon: <Pencil size={12} />, onSelect: () => renameNb(n) },
                            { label: "Move to folder", icon: <FolderInput size={12} />, onSelect: () => moveNb(n) },
                            { kind: "divider" as const },
                            { label: "Move to trash", icon: <Trash2 size={12} />, danger: true, onSelect: () => trashNb(n) },
                          ]
                        : []),
                    ]}
                  />
                </li>
              ))}
            </ol>
          ) : <p className="nx-empty">NO NOTEBOOKS YET</p>}
        </Panel>

        <Panel title="SCORES / EXPERIMENT FIELD" to="/models" foot={best ? <>best {fmt(best.score, 3)} · {field.length} runs</> : "no scores yet"}>
          {field.length ? (
            <div className="nx-scores" role="img" aria-label={`Scores of ${field.length} experiments`}>
              {field.map((c) => (
                <span key={c.id} className="col" title={`${humanName(c.name)}: ${fmt(c.score, 3)}`}>
                  {Array.from({ length: 10 }, (_, r) => <i key={r} className={9 - r < Math.round(1 + c.level * 9) ? "on" : ""} />)}
                </span>
              ))}
            </div>
          ) : <p className="nx-empty">FINISHED RUNS PLOT HERE</p>}
        </Panel>

        <Panel title="DATA / LIBRARY" to="/data" foot={`${datasets?.length ?? 0} datasets`}>
          {datasets?.length ? (
            <ul className="nx-bars">
              {datasets.slice(0, 7).map((d) => (
                <li key={d.id}>
                  <span className="t">{d.name}</span>
                  <span className="bar"><i style={{ width: `${Math.max(4, ((d.size || 0) / biggest) * 100)}%` }} /></span>
                  <span className="v">{d.rows != null ? `${d.rows.toLocaleString()} r` : ""}</span>
                </li>
              ))}
            </ul>
          ) : <p className="nx-empty">NO DATASETS KEPT</p>}
        </Panel>

        <Panel
          title="ENGINES / WAVE MONITOR"
          foot={
            liveCount > 0 ? (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>
                <span>{liveCount} running now</span>
                <button
                  type="button"
                  className="nx-btn tiny"
                  aria-label="Stop all running tasks"
                  onClick={() => void stopAllLive()}
                >
                  <Square size={9} /> STOP ALL
                </button>
              </span>
            ) : (
              "0 running · engines idle"
            )
          }
        >
          <ul className="nx-waves">
            {(engines.length ? engines : [{ engine: "cpu", available: false } as EngineInfo]).map((e) => (
              <li key={e.engine}>
                <span className="t">{e.engine.toUpperCase()}</span>
                <Wave amp={e.available ? (liveCount > 0 ? 8 : 3.5) : 0.4} period={e.engine === "cpu" ? 26 : 18} speed={liveCount > 0 ? 2.5 : 6} />
                <span className="v">{e.available ? "READY" : "OFF"}</span>
              </li>
            ))}
            <li>
              <span className="t">ACTIVE</span>
              <Wave amp={liveCount > 0 ? Math.min(9, 3.5 + liveCount * 1.4) : 0.6} period={34} speed={liveCount > 0 ? 3.5 : 10} />
              <span className="v">{pad(liveCount)}</span>
            </li>
          </ul>
        </Panel>

        <Panel title="AUTOMATIONS / SWITCHES" to={desktopTools ? "/data?tab=automations" : undefined}
          foot={desktopTools ? `${activeFlows.length} active · ${flows?.length ?? 0} total` : "desktop app only"}>
          {desktopTools && flows?.length ? (
            <ul className="nx-switch">
              {flows.slice(0, 7).map((f) => (
                <li key={f.id}>
                  <Link to={`/automations/workflow/${encodeURIComponent(f.id)}`} className="t">{f.name}</Link>
                  <span className="nx-kind">Workflow</span>
                  <span className={`chip${f.active ? " on" : ""}`}>{f.active ? "ON" : "OFF"}</span>
                  {f.active && (
                    <button
                      type="button"
                      className="nx-close-btn"
                      title={`Stop ${f.name}`}
                      aria-label={`Close ${f.name}`}
                      onClick={() => void toggleFlow(f)}
                    >
                      <X size={11} />
                    </button>
                  )}
                  <RowMenu
                    compact
                    label={`Actions for ${f.name}`}
                    items={[
                      { label: f.active ? "Stop workflow" : "Start workflow", icon: f.active ? <Square size={12} /> : <Play size={12} />, danger: f.active, onSelect: () => toggleFlow(f) },
                      { label: "Open in editor", icon: <ExternalLink size={12} />, onSelect: () => navigate(`/automations/workflow/${encodeURIComponent(f.id)}`) },
                      { kind: "divider" },
                      { label: "Delete", icon: <Trash2 size={12} />, danger: true, onSelect: () => deleteFlow(f) },
                    ]}
                  />
                </li>
              ))}
            </ul>
          ) : <p className="nx-empty">{desktopTools ? "NO AUTOMATIONS YET" : "OPEN THE DESKTOP APP"}</p>}
        </Panel>

        <Panel title="ACTIVITY / 16 WEEKS" foot={`${activeDays} active days`}>
          <div className="nx-heat" role="img" aria-label={`Experiments started per day over 16 weeks, ${activeDays} active days`}>
            {heat.map((c, i) => <i key={i} className={c ? (c > 2 ? "l3" : c > 1 ? "l2" : "l1") : ""} />)}
          </div>
        </Panel>
      </div>
    </div>
  );
}
