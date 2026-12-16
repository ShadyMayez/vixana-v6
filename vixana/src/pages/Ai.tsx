import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowUp, Ban, BookOpen, Bot, Check, ChevronDown, ChevronRight, CircleAlert, Code2, Compass, Database,
  FileText, FlaskConical, FolderOpen, History, LoaderCircle, NotebookPen, Paperclip, Plug, Plus, Rocket,
  Settings2, Sparkles, Square, Workflow, X,
} from "lucide-react";
import {
  api, streamAssistant, type AssistantAgent, type AssistantEvent, type AssistantMessage,
  type AssistantProvider, type AssistantThreadInfo, type LibraryDataset, type Project,
} from "../lib/api";
import { renderMarkdown } from "../lib/nb";
import { AgentRow } from "../components/AgentRow";
import { applyEvent } from "../components/AssistantPanel";
import { FolderPicker } from "../components/FolderPicker";

type ToolEvent = Extract<AssistantEvent, { type: "tool" }>;
type ApprovalEvent = Extract<AssistantEvent, { type: "approval" }>;
type Part =
  | { k: "text"; text: string }
  | { k: "thinking"; text: string }
  | { k: "info"; text: string }
  | { k: "tool"; ev: ToolEvent }
  | { k: "approval"; ev: ApprovalEvent; decided?: string };
type Item =
  | { kind: "user"; text: string }
  | { kind: "turn"; parts: Part[]; status: "running" | "ok" | "error" | "cancelled"; error?: string; tools?: AssistantMessage["tools"] };

type AttachedFile = { name: string; size: number; content: string; truncated: boolean };
type ConnectorInfo = { id: string; label: string; ready: boolean; detail: string };
type SkillInfo = { name: string; description: string; path: string };
type PluginInfo = { name: string; type: string; source: string };
type PlusTab = "root" | "datasets" | "folders" | "skills" | "plugins";

const read = (key: string, fallback: string) => {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
};
const write = (key: string, value: string) => {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable */
  }
};

function fromMessages(messages: AssistantMessage[]): Item[] {
  return messages.map((m) =>
    m.role === "user"
      ? { kind: "user", text: m.text }
      : { kind: "turn", parts: m.text ? [{ k: "text", text: m.text }] : [], status: (m.status as "ok") ?? "ok", error: m.error ?? undefined, tools: m.tools },
  );
}

const SUGGESTIONS: { label: string; icon: ReactNode; prompt: string }[] = [
  {
    label: "Review experiments",
    icon: <FlaskConical size={13} />,
    prompt: "Give me an overview of my Vixana workspace: recent experiments, best model scores, datasets, notebooks, automations, and deploy status.",
  },
  {
    label: "Explore datasets",
    icon: <Database size={13} />,
    prompt: "List my datasets and preview the latest one: columns, missing values, and what target makes sense to model.",
  },
  {
    label: "Improve a notebook",
    icon: <NotebookPen size={13} />,
    prompt: "List my notebooks, inspect the most recent experiment notebook, and suggest concrete ways to improve the cross-validated score.",
  },
  {
    label: "Build an automation",
    icon: <Workflow size={13} />,
    prompt: "Check my n8n automations and help me build a workflow that scores a dataset with my best Vixana model.",
  },
  {
    label: "Inspect code & GitHub",
    icon: <Code2 size={13} />,
    prompt: "Check my attached project repository (git status, structure) and list my accessible GitHub repositories.",
  },
  {
    label: "Check deployments",
    icon: <Rocket size={13} />,
    prompt: "Check my Coolify deploy connection, list my deployed applications, and tell me their current status.",
  },
];

const DIFF_TOOLS = new Set(["edit_file", "write_file"]);

function DiffView({ text }: { text: string }) {
  const lines = text.split("\n");
  const head = lines[0] && !lines[0].startsWith("---") ? lines[0] : "";
  const body = head ? lines.slice(1) : lines;
  return (
    <div className="as-diff">
      {head && <div className="as-diff-head">{head}</div>}
      <pre>
        {body.map((l, i) => (
          <span key={i} className={l.startsWith("+++") || l.startsWith("---") ? "meta" : l.startsWith("@@") ? "hunk" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : ""}>{l || " "}{"\n"}</span>
        ))}
      </pre>
    </div>
  );
}

function ToolCard({ ev }: { ev: ToolEvent }) {
  const diff = DIFF_TOOLS.has(ev.name) && ev.state === "done" && Boolean(ev.result);
  const command = ev.name === "run_command" ? String(ev.input?.command ?? "") : "";
  const [open, setOpen] = useState(diff);
  const icon = ev.state === "running" ? <LoaderCircle size={13} className="spin" />
    : ev.state === "done" ? <Check size={13} /> : ev.state === "denied" ? <Ban size={13} /> : <CircleAlert size={13} />;
  return (
    <div className={`as-tool ${ev.state}`}>
      <button className="as-tool-head" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span className="as-tool-icon">{icon}</span>
        <span className="as-tool-title">{ev.title}</span>
        <span className="mono faint">{ev.name}</span>
        <ChevronDown size={13} className={open ? "turned" : ""} />
      </button>
      {open && (
        <div className="as-tool-body">
          {diff ? <DiffView text={ev.result ?? ""} /> : (
            <>
              {command ? <pre className="as-cmd">$ {command}</pre> : Object.keys(ev.input ?? {}).length > 0 && <pre>{JSON.stringify(ev.input, null, 1)}</pre>}
              {ev.result && <pre>{ev.result}</pre>}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Thinking({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="as-thinking">
      <button onClick={() => setOpen((v) => !v)} aria-expanded={open}>Thinking <ChevronDown size={12} className={open ? "turned" : ""} /></button>
      {open && <p>{text}</p>}
    </div>
  );
}

export function Ai() {
  const navigate = useNavigate();
  const [agents, setAgents] = useState<AssistantAgent[]>([]);
  const [providers, setProviders] = useState<AssistantProvider[]>([]);
  const [agent, setAgent] = useState(() => read("vixana.assistant.agent", ""));
  const [model, setModel] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [mode, setMode] = useState(() => read("vixana.assistant.mode", "ask"));
  const [planMode, setPlanMode] = useState(() => read("vixana.ai.plan", "0") === "1");
  const [projects, setProjects] = useState<Project[]>([]);
  const [datasets, setDatasets] = useState<LibraryDataset[]>([]);
  const [connectors, setConnectors] = useState<ConnectorInfo[]>([]);
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [folder, setFolder] = useState(() => read("vixana.ai.folder", ""));
  const [attachedFiles, setAttachedFiles] = useState<AttachedFile[]>([]);
  const [attachedDatasets, setAttachedDatasets] = useState<LibraryDataset[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<SkillInfo[]>([]);
  const [selectedPlugins, setSelectedPlugins] = useState<string[]>([]);
  const [showPlusMenu, setShowPlusMenu] = useState(false);
  const [plusTab, setPlusTab] = useState<PlusTab>("root");
  const [browsing, setBrowsing] = useState(false);
  const [threads, setThreads] = useState<AssistantThreadInfo[]>([]);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showThreads, setShowThreads] = useState(false);
  const [setup, setSetup] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController | null>(null);
  const seq = useRef(0);
  const plusRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const busy = runId !== null;
  const target = folder || "default";

  const loadAgents = useCallback(() => {
    api.assistantAgents().then((r) => {
      setAgents(r.agents);
      setProviders(r.providers);
      const programs = r.agents.filter((a) => a.available).map((a) => a.id);
      const apis = r.providers.filter((p) => p.ready).map((p) => `api:${p.id}`);
      const all = [...programs, ...apis];
      const preferred = all.find((id) => id === "claude-code" || id === "api:anthropic") ?? all[0] ?? "";
      setAgent((current) => (all.includes(current) ? current : preferred));
    }).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  }, []);

  useEffect(() => {
    loadAgents();
    api.vscodeProjects().then((r) => {
      const existing = (r.projects ?? []).filter((p) => p.exists);
      setProjects(existing);
      if (!folder && existing[0]) {
        setFolder(existing[0].path);
        write("vixana.ai.folder", existing[0].path);
      }
    }).catch(() => undefined);
    api.datasets().then((r) => setDatasets(r.datasets ?? [])).catch(() => undefined);
  }, [loadAgents]);

  useEffect(() => {
    api.assistantCapabilities(folder).then((r) => {
      setConnectors(r.connectors ?? []);
      setSkills(r.skills ?? []);
      setPlugins(r.plugins ?? []);
    }).catch(() => undefined);
  }, [folder]);

  useEffect(() => {
    if (!showPlusMenu) return;
    const onDown = (e: MouseEvent) => {
      if (plusRef.current && !plusRef.current.contains(e.target as Node)) {
        setShowPlusMenu(false);
        setPlusTab("root");
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setShowPlusMenu(false);
        setPlusTab("root");
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [showPlusMenu]);

  useEffect(() => {
    if (!agent) return;
    write("vixana.assistant.agent", agent);
    const provider = agent.startsWith("api:") ? providers.find((p) => `api:${p.id}` === agent) : undefined;
    const saved = read(`vixana.assistant.model.${agent}`, "");
    setModel(saved || provider?.model || "");
    setModels([]);
  }, [agent, providers]);

  useEffect(() => write("vixana.assistant.mode", mode), [mode]);
  useEffect(() => write("vixana.ai.plan", planMode ? "1" : "0"), [planMode]);
  useEffect(() => {
    if (agent) write(`vixana.assistant.model.${agent}`, model);
  }, [agent, model]);

  const follow = useCallback(async (run: string, after = 0) => {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setRunId(run);
    seq.current = after;
    try {
      for (let attempt = 0; attempt < 5 && !controller.signal.aborted; attempt += 1) {
        let finished = false;
        try {
          await streamAssistant(run, seq.current, (e) => {
            seq.current = e.seq + 1;
            setItems((cur) => applyEvent(cur, e));
            if (e.type === "navigate") navigate(e.to);
            if (e.type === "done") finished = true;
          }, controller.signal);
        } catch (exc) {
          if (controller.signal.aborted) return;
          if (attempt === 4) throw exc;
        }
        if (finished) break;
        await new Promise((r) => window.setTimeout(r, 800));
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      if (abort.current === controller) {
        setRunId(null);
        api.assistantThreads("studio", target).then((r) => setThreads(r.threads)).catch(() => undefined);
      }
    }
  }, [target, navigate]);

  const openThread = useCallback(async (id: string | null) => {
    abort.current?.abort();
    setRunId(null);
    setError(null);
    setShowThreads(false);
    if (!id) {
      setThreadId(null);
      setItems([]);
      return;
    }
    try {
      const t = await api.assistantThread("studio", id, target);
      setThreadId(t.id);
      setItems(fromMessages(t.messages));
      if (t.running) {
        setItems((cur) => [...cur, { kind: "turn", parts: [], status: "running" }]);
        void follow(t.running);
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }, [target, follow]);

  useEffect(() => {
    api.assistantThreads("studio", target).then((r) => setThreads(r.threads)).catch(() => setThreads([]));
    return () => abort.current?.abort();
  }, [target]);

  useEffect(() => {
    const box = scroller.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [items]);

  const loadModels = async () => {
    if (!agent.startsWith("api:")) return;
    try {
      const r = await api.providerModels(agent.slice(4));
      setModels(r.models);
    } catch {
      /* provider may not list models */
    }
  };

  const attachLocalFiles = async (fileList: FileList | null) => {
    if (!fileList?.length) return;
    const added: AttachedFile[] = [];
    for (const file of Array.from(fileList).slice(0, 5)) {
      try {
        const raw = await file.text();
        const limit = 24000;
        added.push({
          name: file.name,
          size: file.size,
          content: raw.slice(0, limit),
          truncated: raw.length > limit,
        });
      } catch {
        /* unreadable binary file */
      }
    }
    if (added.length) {
      setAttachedFiles((cur) => [...cur.filter((f) => !added.some((a) => a.name === f.name)), ...added]);
    }
    setShowPlusMenu(false);
    setPlusTab("root");
  };

  const toggleDataset = (d: LibraryDataset) => {
    setAttachedDatasets((cur) => (cur.some((x) => x.id === d.id) ? cur.filter((x) => x.id !== d.id) : [...cur, d]));
  };

  const toggleSkill = (s: SkillInfo) => {
    setSelectedSkills((cur) => (cur.some((x) => x.name === s.name) ? cur.filter((x) => x.name !== s.name) : [...cur, s]));
  };

  const togglePlugin = (name: string) => {
    setSelectedPlugins((cur) => (cur.includes(name) ? cur.filter((x) => x !== name) : [...cur, name]));
  };

  const composePrompt = (body: string): string => {
    const prefixes: string[] = [];
    if (planMode) {
      prefixes.push(
        "[PLANNING MODE] Before making any edits, running notebook cells, executing commands, or deploying, inspect the relevant context first and present a clear step-by-step plan for my approval.",
      );
    }
    if (selectedSkills.length) {
      prefixes.push(
        `[ACTIVE SKILLS] Follow these workspace skills when relevant: ${selectedSkills.map((s) => `${s.name} (${s.path})`).join(", ")}`,
      );
    }
    if (selectedPlugins.length) {
      prefixes.push(`[CONNECTORS / PLUGINS FOCUS] Prioritize using: ${selectedPlugins.join(", ")}`);
    }
    if (attachedDatasets.length) {
      prefixes.push(
        `[ATTACHED DATASETS] ${attachedDatasets.map((d) => `${d.name} (id: ${d.id}${d.rows != null ? `, ${d.rows} rows` : ""})`).join("; ")}`,
      );
    }
    if (attachedFiles.length) {
      const blocks = attachedFiles.map(
        (f) => `<attached_file name="${f.name}"${f.truncated ? " truncated=\"true\"" : ""}>\n${f.content}\n</attached_file>`,
      );
      prefixes.push(blocks.join("\n"));
    }
    return prefixes.length ? `${prefixes.join("\n\n")}\n\n${body}` : body;
  };

  const send = async (override?: string) => {
    const raw = (override ?? text).trim();
    if (!raw || busy || !agent) return;
    const payloadText = composePrompt(raw);
    setText("");
    setError(null);
    setShowPlusMenu(false);
    setPlusTab("root");
    setAttachedFiles([]);
    setItems((cur) => [...cur, { kind: "user", text: raw }, { kind: "turn", parts: [], status: "running" }]);
    try {
      const started = await api.assistantChat({
        kind: "studio",
        target,
        text: payloadText,
        agent,
        model: model.trim(),
        mode,
        thread_id: threadId,
      });
      setThreadId(started.thread_id);
      void follow(started.run_id);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setItems((cur) => cur.slice(0, -1));
    }
  };

  const decide = async (callId: string, decision: "allow" | "always" | "deny") => {
    if (!runId) return;
    try {
      await api.assistantDecide(runId, callId, decision);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const pickFolder = (path: string) => {
    setFolder(path);
    write("vixana.ai.folder", path);
    setShowPlusMenu(false);
    setPlusTab("root");
    setBrowsing(false);
  };

  const choices = useMemo(() => ({
    programs: agents.filter((a) => a.available),
    apis: providers.filter((p) => p.ready),
  }), [agents, providers]);
  const nothing = agents.length > 0 && choices.programs.length === 0 && choices.apis.length === 0;
  const isEmpty = items.length === 0 && !nothing && !setup;
  const folderName = folder ? folder.split(/[\\/]/).filter(Boolean).pop() ?? folder : "";
  const hasContextPills = planMode || Boolean(folderName) || attachedFiles.length > 0 || attachedDatasets.length > 0 || selectedSkills.length > 0 || selectedPlugins.length > 0;

  const plusMenu = showPlusMenu && (
    <div className="ai-popover smart" role="menu">
      {plusTab === "root" && (
        <>
          <button type="button" className="ai-popover-item" onClick={() => fileInputRef.current?.click()}>
            <Paperclip size={14} />
            <span className="ai-pop-copy">
              <strong>Attach file</strong>
              <span className="faint">Code, CSV, JSON, logs, notes</span>
            </span>
          </button>
          <button type="button" className="ai-popover-item" onClick={() => setPlusTab("datasets")}>
            <Database size={14} />
            <span className="ai-pop-copy">
              <strong>Attach dataset</strong>
              <span className="faint">{datasets.length} in Data Library</span>
            </span>
            <ChevronRight size={13} className="faint" />
          </button>
          <button type="button" className="ai-popover-item" onClick={() => setPlusTab("folders")}>
            <FolderOpen size={14} />
            <span className="ai-pop-copy">
              <strong>Project / repo folder</strong>
              <span className="faint">{folderName || "Attach workspace"}</span>
            </span>
            <ChevronRight size={13} className="faint" />
          </button>
          <hr className="ai-pop-sep" />
          <button
            type="button"
            className={`ai-popover-item${planMode ? " active" : ""}`}
            onClick={() => { setPlanMode((v) => !v); setShowPlusMenu(false); }}
          >
            <Compass size={14} />
            <span className="ai-pop-copy">
              <strong>Planning mode</strong>
              <span className="faint">Draft a plan before editing or deploying</span>
            </span>
            <span className={`ai-toggle-pill${planMode ? " on" : ""}`}>{planMode ? "ON" : "OFF"}</span>
          </button>
          <button type="button" className="ai-popover-item" onClick={() => setPlusTab("skills")}>
            <BookOpen size={14} />
            <span className="ai-pop-copy">
              <strong>Skills</strong>
              <span className="faint">{skills.length ? `${skills.length} available` : "Workspace skills"}</span>
            </span>
            <ChevronRight size={13} className="faint" />
          </button>
          <button type="button" className="ai-popover-item" onClick={() => setPlusTab("plugins")}>
            <Plug size={14} />
            <span className="ai-pop-copy">
              <strong>Plugins & connectors</strong>
              <span className="faint">{connectors.filter((c) => c.ready).length}/{connectors.length || 6} connected</span>
            </span>
            <ChevronRight size={13} className="faint" />
          </button>
        </>
      )}

      {plusTab === "datasets" && (
        <>
          <div className="ai-popover-head">
            <button type="button" className="ai-back-btn" onClick={() => setPlusTab("root")}>← Datasets</button>
            {attachedDatasets.length > 0 && (
              <button type="button" className="ai-link-btn" onClick={() => setAttachedDatasets([])}>Clear</button>
            )}
          </div>
          <div className="ai-popover-scroll">
            {datasets.length ? datasets.map((d) => {
              const on = attachedDatasets.some((x) => x.id === d.id);
              return (
                <button key={d.id} type="button" className={`ai-popover-item${on ? " active" : ""}`} onClick={() => toggleDataset(d)}>
                  <Database size={13} />
                  <span className="ai-pop-copy">
                    <strong>{d.name}</strong>
                    <span className="faint">{d.rows != null ? `${d.rows.toLocaleString()} rows` : d.source}</span>
                  </span>
                  {on && <Check size={13} />}
                </button>
              );
            }) : <p className="ai-pop-empty">No datasets in Data Library yet.</p>}
          </div>
        </>
      )}

      {plusTab === "folders" && (
        <>
          <div className="ai-popover-head">
            <button type="button" className="ai-back-btn" onClick={() => setPlusTab("root")}>← Project folder</button>
            {folder && <button type="button" className="ai-link-btn" onClick={() => pickFolder("")}>Clear</button>}
          </div>
          <div className="ai-popover-scroll">
            {projects.map((p) => (
              <button key={p.path} type="button" className={`ai-popover-item${folder === p.path ? " active" : ""}`} onClick={() => pickFolder(p.path)}>
                <FolderOpen size={13} />
                <span className="ai-pop-copy">
                  <strong>{p.name}</strong>
                  <span className="faint mono">{p.branch || p.path}</span>
                </span>
                {folder === p.path && <Check size={13} />}
              </button>
            ))}
          </div>
          <button type="button" className="ai-popover-item browse" onClick={() => { setShowPlusMenu(false); setPlusTab("root"); setBrowsing(true); }}>
            <Plus size={13} />
            <span>Choose another folder…</span>
          </button>
        </>
      )}

      {plusTab === "skills" && (
        <>
          <div className="ai-popover-head">
            <button type="button" className="ai-back-btn" onClick={() => setPlusTab("root")}>← Skills</button>
            {selectedSkills.length > 0 && (
              <button type="button" className="ai-link-btn" onClick={() => setSelectedSkills([])}>Clear</button>
            )}
          </div>
          <div className="ai-popover-scroll">
            {skills.length ? skills.map((s) => {
              const on = selectedSkills.some((x) => x.name === s.name);
              return (
                <button key={s.name} type="button" className={`ai-popover-item${on ? " active" : ""}`} onClick={() => toggleSkill(s)}>
                  <BookOpen size={13} />
                  <span className="ai-pop-copy">
                    <strong>{s.name}</strong>
                    {s.description && <span className="faint">{s.description}</span>}
                  </span>
                  {on && <Check size={13} />}
                </button>
              );
            }) : <p className="ai-pop-empty">No SKILL.md files found in this project.</p>}
          </div>
        </>
      )}

      {plusTab === "plugins" && (
        <>
          <div className="ai-popover-head">
            <button type="button" className="ai-back-btn" onClick={() => setPlusTab("root")}>← Plugins & connectors</button>
          </div>
          <div className="ai-popover-scroll">
            {connectors.map((c) => {
              const on = selectedPlugins.includes(c.label);
              return (
                <button key={c.id} type="button" className={`ai-popover-item${on ? " active" : ""}`} onClick={() => togglePlugin(c.label)}>
                  <span className={`ai-conn-dot${c.ready ? " on" : ""}`} />
                  <span className="ai-pop-copy">
                    <strong>{c.label}</strong>
                    <span className="faint">{c.detail}</span>
                  </span>
                  {on && <Check size={13} />}
                </button>
              );
            })}
            {plugins.length > 0 && (
              <>
                <hr className="ai-pop-sep" />
                <div className="ai-popover-sublabel">MCP Plugins</div>
                {plugins.map((p) => {
                  const on = selectedPlugins.includes(p.name);
                  return (
                    <button key={p.name} type="button" className={`ai-popover-item${on ? " active" : ""}`} onClick={() => togglePlugin(p.name)}>
                      <Plug size={13} />
                      <span className="ai-pop-copy">
                        <strong>{p.name}</strong>
                        <span className="faint mono">{p.type} · {p.source}</span>
                      </span>
                      {on && <Check size={13} />}
                    </button>
                  );
                })}
              </>
            )}
          </div>
        </>
      )}
    </div>
  );

  const composer = (
    <div className="ai-composer">
      <input
        ref={fileInputRef}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          void attachLocalFiles(e.target.files);
          e.target.value = "";
        }}
      />
      {hasContextPills && (
        <div className="ai-context-pills">
          {planMode && (
            <span className="ai-pill accent">
              <Compass size={11} />
              <span>Plan mode</span>
              <button type="button" aria-label="Disable plan mode" onClick={() => setPlanMode(false)}><X size={11} /></button>
            </span>
          )}
          {folderName && (
            <span className="ai-pill" title={folder}>
              <FolderOpen size={11} />
              <span>{folderName}</span>
              <button type="button" aria-label="Detach folder" onClick={() => pickFolder("")}><X size={11} /></button>
            </span>
          )}
          {attachedFiles.map((f) => (
            <span key={f.name} className="ai-pill" title={`${f.name} (${f.size} bytes)`}>
              <FileText size={11} />
              <span>{f.name}</span>
              <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setAttachedFiles((cur) => cur.filter((x) => x.name !== f.name))}><X size={11} /></button>
            </span>
          ))}
          {attachedDatasets.map((d) => (
            <span key={d.id} className="ai-pill">
              <Database size={11} />
              <span>{d.name}</span>
              <button type="button" aria-label={`Detach ${d.name}`} onClick={() => toggleDataset(d)}><X size={11} /></button>
            </span>
          ))}
          {selectedSkills.map((s) => (
            <span key={s.name} className="ai-pill">
              <BookOpen size={11} />
              <span>/{s.name}</span>
              <button type="button" aria-label={`Remove skill ${s.name}`} onClick={() => toggleSkill(s)}><X size={11} /></button>
            </span>
          ))}
          {selectedPlugins.map((p) => (
            <span key={p} className="ai-pill">
              <Plug size={11} />
              <span>{p}</span>
              <button type="button" aria-label={`Remove ${p}`} onClick={() => togglePlugin(p)}><X size={11} /></button>
            </span>
          ))}
        </div>
      )}
      <textarea
        rows={isEmpty ? 3 : 2}
        value={text}
        placeholder={
          planMode
            ? "Describe what you want to plan across experiments, notebooks, automations, code or deploy…"
            : "Ask anything across AutoML experiments, datasets, notebooks, automations, GitHub or deploy…"
        }
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void send();
          }
        }}
        aria-label="Ask Vixana AI"
      />
      <div className="ai-composer-bar">
        <div className="ai-attach-wrap" ref={plusRef}>
          <button
            type="button"
            className={`ai-icon-circle${showPlusMenu ? " on" : ""}`}
            title="Attach files, datasets, planning mode, skills & connectors"
            aria-label="Add context, skills or tools"
            aria-expanded={showPlusMenu}
            aria-haspopup="menu"
            onClick={() => {
              setPlusTab("root");
              setShowPlusMenu((v) => !v);
            }}
          >
            <Plus size={16} />
          </button>
          {plusMenu}
        </div>
        <select className="as-select ai-select" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent" disabled={busy}>
          {!agent && <option value="">Choose an agent</option>}
          {choices.programs.length > 0 && (
            <optgroup label="On this computer">{choices.programs.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}</optgroup>
          )}
          {choices.apis.length > 0 && (
            <optgroup label="API">{choices.apis.map((p) => <option key={p.id} value={`api:${p.id}`}>{p.label}</option>)}</optgroup>
          )}
        </select>
        <input
          className="as-model ai-model"
          list="ai-models"
          value={model}
          onChange={(e) => setModel(e.target.value)}
          onFocus={() => void loadModels()}
          placeholder={agent.startsWith("api:") ? "model" : "default model"}
          aria-label="Model"
          disabled={busy}
          spellCheck={false}
        />
        <datalist id="ai-models">{models.map((m) => <option key={m} value={m} />)}</datalist>
        <button
          type="button"
          className={`as-mode${mode === "auto" ? " on" : ""}`}
          onClick={() => setMode((m) => (m === "ask" ? "auto" : "ask"))}
          title={mode === "ask" ? "Ask before running commands, code, predictions or deploys" : "Run without asking"}
          disabled={busy}
        >
          {mode === "ask" ? "Ask" : "Auto"}
        </button>
        <span className="spacer" />
        {busy
          ? <button type="button" className="ai-send stop" aria-label="Stop" title="Stop" onClick={() => runId && void api.assistantCancel(runId)}><Square size={12} /></button>
          : <button type="button" className="ai-send" aria-label="Send" title="Send (Enter)" onClick={() => void send()} disabled={!text.trim() || !agent}><ArrowUp size={16} /></button>}
      </div>
    </div>
  );

  return (
    <div className="ai-page">
      <header className="ai-head">
        <div className="ai-head-brand">
          <Sparkles size={16} />
          <strong>Assistant</strong>
          <span className="ai-cap-tag">AutoML · Data · Notebooks · Automations · Code · Deploy</span>
        </div>
        <span className="spacer" />
        <button type="button" className={`ai-head-btn${showThreads ? " on" : ""}`} onClick={() => setShowThreads((v) => !v)}>
          <History size={14} />
          <span>Chat history</span>
        </button>
        <button type="button" className="ai-head-btn" onClick={() => void openThread(null)} disabled={busy}>
          <Plus size={14} />
          <span>New chat</span>
        </button>
        <button type="button" className={`icon-btn${setup ? " on" : ""}`} title="Choose assistant" aria-label="Choose assistant" onClick={() => setSetup((v) => !v)}>
          <Bot size={15} />
        </button>
        <Link className="icon-btn" title="AI agents and keys" aria-label="AI agents settings" to="/settings/ai">
          <Settings2 size={15} />
        </Link>
      </header>

      <div className="ai-body">
        {showThreads && (
          <aside className="ai-history" aria-label="Chat history">
            <div className="ai-history-head">
              <strong>Chat history</strong>
              <button type="button" className="icon-btn" aria-label="Close history" onClick={() => setShowThreads(false)}><X size={14} /></button>
            </div>
            <div className="ai-history-list">
              {threads.length ? threads.map((t) => (
                <button key={t.id} type="button" className={t.id === threadId ? "active" : ""} onClick={() => void openThread(t.id)}>
                  <span>{t.title}</span>
                  <span className="faint">{new Date(t.updated * 1000).toLocaleString()}</span>
                </button>
              )) : <p className="faint">No conversations yet.</p>}
            </div>
          </aside>
        )}

        <div className={`ai-main${isEmpty ? " empty" : ""}`}>
          {(nothing || setup) && (
            <div className="ai-setup-wrap">
              <div className="as-agents">
                <h3>Connect your AI assistant</h3>
                <p>Use an installed agent (Claude Code, Codex, Antigravity) or an API key (Anthropic, OpenRouter, OpenAI, xAI, Ollama). One assistant works across experiments, data, notebooks, automations, GitHub, and deploy.</p>
                {agents.filter((a) => a.can_install || a.available).map((a) => <AgentRow key={a.id} agent={a} onInstalled={loadAgents} />)}
                <p className="faint">Or configure API providers in <Link to="/settings/ai">AI agents settings</Link>.</p>
                {!nothing && <button type="button" className="btn small" onClick={() => { setSetup(false); loadAgents(); }}>Done</button>}
              </div>
            </div>
          )}

          {isEmpty && (
            <div className="ai-hero">
              <h1 className="ai-hero-title">
                <Sparkles size={22} className="ai-hero-mark" />
                <span>What do you want to build?</span>
              </h1>
              {error && <div className="as-error"><CircleAlert size={13} /> {error}</div>}
              {composer}
              <div className="ai-suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s.label} type="button" className="ai-chip" title={s.prompt} onClick={() => void send(s.prompt)} disabled={!agent || busy}>
                    {s.icon}
                    <span>{s.label}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {!isEmpty && !nothing && !setup && (
            <>
              <div className="ai-scroll" ref={scroller}>
                <div className="ai-thread">
                  {items.map((item, i) => item.kind === "user" ? (
                    <div key={i} className="as-user">{item.text}</div>
                  ) : (
                    <div key={i} className="as-turn">
                      {item.parts.map((p, j) => {
                        if (p.k === "text") return <div key={j} className="as-text" dangerouslySetInnerHTML={{ __html: renderMarkdown(p.text) }} />;
                        if (p.k === "thinking") return <Thinking key={j} text={p.text} />;
                        if (p.k === "info") return <div key={j} className="as-info">{p.text}</div>;
                        if (p.k === "tool") return <ToolCard key={j} ev={p.ev} />;
                        return (
                          <div key={j} className={`as-approval${p.decided ? " decided" : ""}`}>
                            <span>{p.decided ? (p.decided === "deny" ? "Declined: " : "Allowed: ") : "Allow? "}<strong>{p.ev.title}</strong></span>
                            {p.ev.name === "run_command"
                              ? <pre className="as-cmd">$ {String(p.ev.input?.command ?? "")}</pre>
                              : Object.keys(p.ev.input ?? {}).length > 0 && <pre>{JSON.stringify(p.ev.input, null, 1).slice(0, 1200)}</pre>}
                            {!p.decided && (
                              <div className="row" style={{ gap: 6 }}>
                                <button type="button" className="btn small primary" onClick={() => void decide(p.ev.id, "allow")}>Allow</button>
                                <button type="button" className="btn small" onClick={() => void decide(p.ev.id, "always")}>Always in this chat</button>
                                <button type="button" className="btn small quiet" onClick={() => void decide(p.ev.id, "deny")}>Deny</button>
                              </div>
                            )}
                          </div>
                        );
                      })}
                      {item.tools && item.tools.length > 0 && (
                        <div className="as-info">{item.tools.length} step{item.tools.length > 1 ? "s" : ""}: {item.tools.map((tool) => tool.title).slice(0, 6).join(" · ")}</div>
                      )}
                      {item.status === "running" && <div className="as-working"><LoaderCircle size={13} className="spin" /> Working…</div>}
                      {item.error && <div className="as-error"><CircleAlert size={13} /> {item.error}</div>}
                      {item.status === "cancelled" && <div className="as-info">Stopped.</div>}
                    </div>
                  ))}
                </div>
              </div>
              <div className="ai-dock">
                {error && <div className="as-error"><CircleAlert size={13} /> {error}</div>}
                {composer}
              </div>
            </>
          )}
        </div>
      </div>

      {browsing && <FolderPicker onPick={pickFolder} onClose={() => setBrowsing(false)} />}
    </div>
  );
}
