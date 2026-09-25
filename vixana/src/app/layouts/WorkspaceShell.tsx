import { useEffect, useMemo, useState } from "react";
import { Link, Outlet, useNavigate, useSearchParams } from "react-router-dom";
import {
  Activity,
  ArrowUpDown,
  Bot,
  ChevronRight,
  Cpu,
  FlaskConical,
  FolderOpen,
  Gauge,
  Globe,
  ListTodo,
  Minus,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Search,
  Settings,
  Square,
  Terminal,
  X,
} from "lucide-react";
import { useAuthSession } from "../hooks/useAuthSession";
import { useHealth } from "../hooks/useHealth";
import { useWorkspaceSessions, WorkspaceSessionsProvider } from "../context/WorkspaceSessionsContext";
import { VixanaLogoMotion } from "../components/brand/VixanaLogoMotion";
import { BrowserAgentPanel } from "../components/browser/BrowserAgentPanel";
import { LiveBrowserView } from "../components/browser/LiveBrowserView";

type WorkspaceView = "workspace" | "terminal" | "files" | "browser";

function formatScore(value: unknown) {
  const score = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(score) || score <= 0) return "—";
  return `${(score <= 1 ? score * 100 : score).toFixed(1)}%`;
}

function statusLabel(status?: string) {
  if (!status || status === "idle") return "Ready";
  return status.charAt(0).toUpperCase() + status.slice(1);
}

function architectureLabel(mode?: string) {
  if (mode === "v4_pipeline") return "V4 pipeline";
  if (mode === "v5_pipeline") return "V5 pipeline";
  if (mode === "v6_pipeline") return "V6 pipeline";
  return mode ? mode.replace(/_/g, " ") : "Architecture pending";
}

function WorkspaceShellInner() {
  const { session } = useAuthSession();
  const { health } = useHealth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { sessions, createDraftSession, addSession } = useWorkspaceSessions();
  const sidebarCollapsed = false;
  const [activeView, setActiveView] = useState<WorkspaceView>("workspace");

  // Right side panel state (Browser Agent drawer)
  const [rightPanelOpen, setRightPanelOpen] = useState(true);
  const [rightTab, setRightTab] = useState<"agent" | "live">("agent");

  const activeSessionId = searchParams.get("session") || sessions[0]?.id;
  const activeSession = sessions.find((item) => item.id === activeSessionId);

  const queuedSessions = sessions.filter((item) => item.status === "idle").length;
  const activeWork = sessions.filter((item) => item.status === "running").length;
  const bestScore =
    activeSession?.runStatus?.raw_best_score ??
    activeSession?.runResults?.raw_best_score ??
    (activeSession?.runResults?.metrics ? activeSession.runResults.metrics.accuracy : undefined);
  const hypothesis = activeSession?.runStatus?.current_family || activeSession?.runStatus?.best_model_name || "Awaiting a task";
  const runtime = useMemo(() => health?.active_model || "Local runtime", [health?.active_model]);
  const browserResearch = (activeSession?.runStatus?.cloud_research || {}) as Record<string, unknown>;

  // Automatically unfold right panel when an agent becomes active
  useEffect(() => {
    if (activeWork > 0 || (browserResearch && browserResearch.status && browserResearch.status !== "idle")) {
      setRightPanelOpen(true);
    }
  }, [activeWork, browserResearch?.status]);

  const handleNewSession = () => {
    const draft = createDraftSession();
    addSession(draft);
    navigate(`/workspace?session=${draft.id}`);
    setActiveView("workspace");
  };

  const desktopWindow = typeof window === "undefined" ? undefined : window.vixanaDesktop;

  const viewButton = (view: WorkspaceView, label: string, Icon: typeof Bot) => (
    <button
      key={view}
      type="button"
      onClick={() => setActiveView(view)}
      aria-pressed={activeView === view}
      className={`flex min-h-9 w-full items-center gap-2 rounded-lg px-2.5 text-left text-xs transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-white focus-visible:outline-offset-2 ${
        activeView === view ? "bg-white/[0.12] text-white" : "text-white/55 hover:bg-white/[0.06] hover:text-white"
      } ${sidebarCollapsed ? "justify-center px-0" : ""}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {!sidebarCollapsed && <span>{label}</span>}
    </button>
  );

  return (
    <div className="vixana-shell min-h-screen overflow-hidden bg-[#0b0b0c] text-white grayscale">
      <header
        className="vixana-titlebar flex h-10 items-center border-b border-white/[0.09] bg-[#101011] px-3 text-xs select-none"
        onDoubleClick={() => desktopWindow?.toggleMaximize()}
      >
        <div className="flex min-w-0 flex-1 items-center gap-4">
          <Link to={activeSessionId ? `/workspace?session=${activeSessionId}` : "/workspace"} className="vixana-no-drag flex items-center gap-2 text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-white">
            <VixanaLogoMotion size="compact" />
            <span className="font-semibold tracking-[0.16em]">VIXANA</span>
          </Link>
          <nav aria-label="Application menu" className="vixana-no-drag hidden items-center gap-3 text-[11px] text-white/55 sm:flex">
            <span>File</span>
            <span>Edit</span>
            <span>View</span>
            <span>Help</span>
          </nav>
        </div>
        <div className="min-w-0 px-4 text-center text-[11px] text-white/40">
          <span className="truncate">{activeSession?.label || "Vixana desktop"}</span>
        </div>
        <div className="flex flex-1 items-center justify-end gap-2 text-[10px] uppercase tracking-[0.14em] text-white/42">
          <span className="hidden sm:inline">Linux · Local</span>
          <span className="h-2 w-2 rounded-full border border-white/45" aria-hidden="true" />
          <div className="vixana-no-drag -mr-3 ml-2 flex h-10 items-center">
            <button type="button" onClick={() => desktopWindow?.minimize()} aria-label="Minimize Vixana" className="grid h-10 w-10 place-items-center text-white/62 transition-colors hover:bg-white/[0.08] hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"><Minus className="h-3.5 w-3.5" aria-hidden="true" /></button>
            <button type="button" onClick={() => desktopWindow?.toggleMaximize()} aria-label="Maximize Vixana" className="grid h-10 w-10 place-items-center text-white/62 transition-colors hover:bg-white/[0.08] hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"><Square className="h-3 w-3" aria-hidden="true" /></button>
            <button type="button" onClick={() => desktopWindow?.close()} aria-label="Close Vixana" className="grid h-10 w-10 place-items-center text-white/62 transition-colors hover:bg-white/20 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"><X className="h-3.5 w-3.5" aria-hidden="true" /></button>
          </div>
        </div>
      </header>

      <div className="grid h-[calc(100vh-2.5rem)] min-h-[40rem] overflow-hidden" style={{ gridTemplateColumns: sidebarCollapsed ? "64px minmax(0, 1fr)" : "288px minmax(0, 1fr)" }}>
        <aside className="flex min-w-0 flex-col border-r border-white/[0.09] bg-[#101011]">
          <div className="flex items-center gap-2 border-b border-white/[0.09] p-3">
            <button
              type="button"
              onClick={handleNewSession}
              className={`flex min-h-10 flex-1 items-center gap-2 rounded-lg border border-white/15 bg-white/[0.09] px-3 text-xs font-medium text-white transition-colors hover:bg-white/[0.16] focus-visible:outline focus-visible:outline-2 focus-visible:outline-white focus-visible:outline-offset-2 ${sidebarCollapsed ? "justify-center px-0" : ""}`}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {!sidebarCollapsed && <span>New workspace</span>}
            </button>
          </div>

          <nav aria-label="Workspace views" className="space-y-1 border-b border-white/[0.09] p-3">
            {viewButton("workspace", "Workspace", Bot)}
            {viewButton("files", "Files", FolderOpen)}
            {viewButton("terminal", "Terminal", Terminal)}
          </nav>

          <div className="min-h-0 flex-1 overflow-y-auto p-3">
            {!sidebarCollapsed && (
              <>
              <section aria-labelledby="agent-dashboard-heading" className="mb-6">
                <div className="mb-2 flex items-center justify-between px-1">
                  <h2 id="agent-dashboard-heading" className="text-[10px] font-medium uppercase tracking-[0.16em] text-white/38">Agent dashboard</h2>
                  <Search className="h-3.5 w-3.5 text-white/35" aria-hidden="true" />
                </div>
                <div className="overflow-hidden rounded-xl border border-white/[0.1] bg-white/[0.035]">
                  <div className="grid grid-cols-2 divide-x divide-white/[0.08] border-b border-white/[0.08]">
                    <div className="p-3">
                      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.1em] text-white/42"><Gauge className="h-3 w-3" aria-hidden="true" />Accuracy</div>
                      <p className="mt-2 font-mono text-lg font-medium tabular-nums text-white">{formatScore(bestScore)}</p>
                    </div>
                    <div className="p-3">
                      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.1em] text-white/42"><ListTodo className="h-3 w-3" aria-hidden="true" />Queue</div>
                      <p className="mt-2 font-mono text-lg font-medium tabular-nums text-white">{queuedSessions}</p>
                    </div>
                  </div>
                  <div className="space-y-3 p-3">
                    <div>
                      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.1em] text-white/42"><Activity className="h-3 w-3" aria-hidden="true" />Working now</div>
                      <p className="mt-1 text-xs text-white/78">{activeWork ? `${activeWork} agent ${activeWork === 1 ? "running" : "running"}` : "No active agents"}</p>
                    </div>
                    <div>
                      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.1em] text-white/42"><FlaskConical className="h-3 w-3" aria-hidden="true" />Hypothesis</div>
                      <p className="mt-1 truncate text-xs text-white/78" title={hypothesis}>{hypothesis}</p>
                    </div>
                  </div>
                </div>
              </section>
              </>
            )}

            <section aria-labelledby="sessions-heading">
              {!sidebarCollapsed && <div className="mb-2 flex items-center justify-between px-1"><h2 id="sessions-heading" className="text-[10px] font-medium uppercase tracking-[0.16em] text-white/38">Sessions</h2><ArrowUpDown className="h-3.5 w-3.5 text-white/35" aria-label="Sessions sorted by recent activity" /></div>}
              <div className="space-y-1">
                {sessions.slice(0, 12).map((item) => (
                  <Link
                    key={item.id}
                    to={`/workspace?session=${item.id}`}
                    aria-current={activeSessionId === item.id ? "page" : undefined}
                    className={`flex min-h-10 items-center gap-2 rounded-lg px-2.5 text-xs transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-white focus-visible:outline-offset-2 ${activeSessionId === item.id ? "bg-white/[0.12] text-white" : "text-white/58 hover:bg-white/[0.06] hover:text-white"} ${sidebarCollapsed ? "justify-center px-0" : ""}`}
                  >
                    <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${item.status === "running" ? "bg-white animate-pulse" : item.status === "completed" ? "bg-white/70" : "bg-white/28"}`} aria-hidden="true" />
                    {!sidebarCollapsed && <span className="min-w-0 flex-1 truncate">{item.label}</span>}
                    {!sidebarCollapsed && activeSessionId === item.id && <ChevronRight className="h-3.5 w-3.5 text-white/55" aria-hidden="true" />}
                  </Link>
                ))}
              </div>
            </section>
          </div>

          <footer className="border-t border-white/[0.09] p-3">
            {!sidebarCollapsed && <div className="mb-3 rounded-lg border border-white/[0.09] bg-white/[0.03] p-2.5"><div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-white/42"><Cpu className="h-3 w-3" aria-hidden="true" />Runtime</div><p className="mt-1 truncate text-xs text-white/75" title={runtime}>{runtime}</p></div>}
            <div className={`flex items-center ${sidebarCollapsed ? "justify-center" : "justify-between"} gap-2`}>
              {!sidebarCollapsed && <span className="min-w-0 truncate text-xs text-white/48">{session?.display_name || session?.email || "Local user"}</span>}
              <Link to="/settings" aria-label="Open settings" className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-white/55 transition-colors hover:bg-white/[0.07] hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"><Settings className="h-4 w-4" aria-hidden="true" /></Link>
            </div>
          </footer>
        </aside>

        <main className="flex min-w-0 flex-1 flex-col bg-[#0b0b0c]">
          <div className="flex min-h-12 items-center justify-between gap-4 border-b border-white/[0.09] px-4 sm:px-5">
            <div className="min-w-0"><p className="text-[10px] font-medium uppercase tracking-[0.16em] text-white/38">{activeView === "workspace" ? "Workspace Cockpit" : activeView}</p><p className="truncate text-xs text-white/68">{activeSession?.dataset?.name || "No dataset attached"}</p></div>
            <div className="flex items-center gap-3 text-[11px]">
              <span className="rounded-md border border-white/[0.13] bg-white/[0.04] px-2 py-1 text-white/65">{statusLabel(activeSession?.status)}</span>
              <span className="hidden rounded-md border border-white/[0.1] px-2 py-1 text-white/48 sm:inline">{architectureLabel(activeSession?.architectureMode)}</span>
              
              {/* Right Side Browser Panel Fold/Unfold Toggle Button */}
              <button
                type="button"
                onClick={() => setRightPanelOpen(v => !v)}
                className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors font-medium ${
                  rightPanelOpen
                    ? "border-purple-500/30 bg-purple-500/10 text-purple-300"
                    : "border-white/[0.12] bg-white/[0.04] text-white/70 hover:bg-white/[0.08]"
                }`}
              >
                <Globe className="h-3.5 w-3.5 text-purple-400" />
                <span>Browser</span>
                {rightPanelOpen ? <PanelRightClose className="h-3.5 w-3.5 ml-0.5 opacity-70" /> : <PanelRightOpen className="h-3.5 w-3.5 ml-0.5 opacity-70" />}
              </button>
            </div>
          </div>

          <div className="flex flex-1 min-h-0 overflow-hidden">
            <div className="flex-1 min-w-0 overflow-y-auto">
              {activeView === "terminal" ? (
                <section aria-label="Vixana terminal" className="m-4 min-h-0 flex-1 overflow-auto rounded-xl border border-white/[0.1] bg-black p-4 font-mono text-xs leading-6 text-white/72"><p className="text-white/42">Vixana local terminal · backend process</p><p>$ python3 -m uvicorn backend.main:app --port 8765</p><p className="text-white/55">INFO: Runtime ready. Waiting for a task.</p></section>
              ) : activeView === "files" ? (
                <section aria-label="Workspace files" className="m-4 grid min-h-0 flex-1 content-start gap-2 rounded-xl border border-white/[0.1] bg-white/[0.025] p-4 sm:grid-cols-3">{[["Dataset", activeSession?.dataset?.name || "No dataset"], ["Model", activeSession?.runStatus?.best_model_name || "No model yet"], ["Report", activeSession?.summaryMarkdown ? "Summary available" : "No report yet"]].map(([label, value]) => <div key={label} className="rounded-lg border border-white/[0.09] bg-black/20 p-3"><p className="text-[10px] uppercase tracking-[0.13em] text-white/42">{label}</p><p className="mt-1 truncate text-xs text-white/78">{value}</p></div>)}</section>
              ) : (
                <Outlet />
              )}
            </div>

            {/* Foldable Right Side Browser Panel */}
            {rightPanelOpen && (
              <aside aria-label="Browser agent panel" className="w-[380px] shrink-0 border-l border-white/[0.09] bg-[#101011] flex flex-col min-h-0 overflow-hidden">
                <div className="flex items-center justify-between border-b border-white/[0.09] px-3 h-10 shrink-0 bg-[#141416]">
                  <div className="flex items-center gap-1 bg-black/40 p-0.5 rounded-lg border border-white/10">
                    <button
                      type="button"
                      onClick={() => setRightTab("agent")}
                      className={`px-2.5 py-1 text-[11px] font-medium rounded-md transition ${rightTab === "agent" ? "bg-white/15 text-white" : "text-white/50 hover:text-white"}`}
                    >
                      Browser Agent
                    </button>
                    <button
                      type="button"
                      onClick={() => setRightTab("live")}
                      className={`px-2.5 py-1 text-[11px] font-medium rounded-md transition ${rightTab === "live" ? "bg-white/15 text-white" : "text-white/50 hover:text-white"}`}
                    >
                      Live View
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => setRightPanelOpen(false)}
                    className="p-1 text-white/40 hover:text-white rounded hover:bg-white/10"
                    title="Fold right panel"
                  >
                    <PanelRightClose className="h-4 w-4" />
                  </button>
                </div>

                <div className="flex-1 min-h-0 overflow-y-auto p-3">
                  {rightTab === "agent" ? (
                    <BrowserAgentPanel research={browserResearch} runId={activeSession?.runId} />
                  ) : (
                    <LiveBrowserView onClose={() => setRightPanelOpen(false)} />
                  )}
                </div>
              </aside>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

export function WorkspaceShell() {
  const { session } = useAuthSession();
  return <WorkspaceSessionsProvider userId={session?.id || "default"}><WorkspaceShellInner /></WorkspaceSessionsProvider>;
}
