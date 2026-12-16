import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowUp, Ban, Bot, Check, ChevronDown, CircleAlert, History, LoaderCircle, Plus, Settings2, Sparkles, Square, X } from "lucide-react";
import {
  api, streamAssistant, type AssistantAgent, type AssistantEvent, type AssistantMessage, type AssistantProvider,
  type AssistantThreadInfo,
} from "../lib/api";
import { renderMarkdown } from "../lib/nb";
import { AgentRow } from "./AgentRow";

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

const SUGGESTIONS: Record<string, { label: string; prompt: string }[]> = {
  notebook: [
    { label: "Improve the score", prompt: "Improve this model's score. Keep the same cross-validation and metric, and show the score before and after." },
    { label: "Explain the results", prompt: "Explain these results in plain words." },
    { label: "Fix the error", prompt: "Find and fix the error in this notebook." },
  ],
  code: [
    { label: "Explain this project", prompt: "Look through this project and explain what it does and how it is organized, briefly." },
    { label: "Find and fix a bug", prompt: "Run the tests (or the build) and fix what fails. Show me each change." },
    { label: "Add tests", prompt: "Find the least-tested important code and add focused tests for it. Run them." },
    { label: "Review my changes", prompt: "Look at the uncommitted changes (git diff) and review them: bugs, risks, missing tests." },
  ],
  automation: [
    { label: "Score new data", prompt: "Read a dataset from my Vixana data, predict with my best model, and save the scored rows as a new dataset." },
    { label: "Explain it", prompt: "Explain what this workflow does, step by step." },
    { label: "Fix the last run", prompt: "Read the last execution of this workflow and fix what failed." },
    { label: "Add an AI agent", prompt: "Add an AI Agent with a chat model after the last step, to summarize each item. Tell me which credential to add." },
  ],
};
const HEADLINE: Record<string, { title: string; text: string }> = {
  notebook: { title: "What should we work on?", text: "The assistant reads the cells and their outputs, writes and runs code here, and reports honestly." },
  code: { title: "What should we build?", text: "The agent reads your project, edits files (you see every diff), runs commands you approve, and checks its own work." },
  automation: { title: "What should we build?", text: "Describe it in your own words. The assistant builds the n8n workflow, with your Vixana models and data, and fixes what fails." },
};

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

/** Apply one event to the transcript (the last item is the turn being written). */
export function applyEvent(items: Item[], e: AssistantEvent): Item[] {
  const out = items.slice();
  let turn = out[out.length - 1];
  if (!turn || turn.kind !== "turn" || turn.status !== "running") {
    turn = { kind: "turn", parts: [], status: "running" };
    out.push(turn);
  } else {
    turn = { ...turn, parts: turn.parts.slice() };
    out[out.length - 1] = turn;
  }
  const parts = turn.parts;
  const last = parts[parts.length - 1];
  if (e.type === "text" || e.type === "thinking") {
    const prior = last && last.k === e.type ? last.text : null;
    const part: Part = e.type === "text" ? { k: "text", text: (prior ?? "") + e.delta } : { k: "thinking", text: (prior ?? "") + e.delta };
    if (prior !== null) parts[parts.length - 1] = part;
    else parts.push(part);
  } else if (e.type === "info") {
    parts.push({ k: "info", text: e.text });
  } else if (e.type === "tool") {
    const i = parts.findIndex((p) => p.k === "tool" && p.ev.id === e.id);
    if (i >= 0) parts[i] = { k: "tool", ev: e };
    else parts.push({ k: "tool", ev: e });
  } else if (e.type === "approval") {
    parts.push({ k: "approval", ev: e });
  } else if (e.type === "decision") {
    const i = parts.findIndex((p) => p.k === "approval" && p.ev.id === e.id);
    if (i >= 0) parts[i] = { ...(parts[i] as Extract<Part, { k: "approval" }>), decided: e.decision };
  } else if (e.type === "error") {
    out[out.length - 1] = { ...turn, error: e.text };
  } else if (e.type === "done") {
    const current = out[out.length - 1] as Extract<Item, { kind: "turn" }>;
    out[out.length - 1] = { ...current, status: e.status };
  }
  return out;
}

function fromMessages(messages: AssistantMessage[]): Item[] {
  return messages.map((m) =>
    m.role === "user"
      ? { kind: "user", text: m.text }
      : { kind: "turn", parts: m.text ? [{ k: "text", text: m.text }] : [], status: (m.status as "ok") ?? "ok", error: m.error ?? undefined, tools: m.tools },
  );
}

const DIFF_TOOLS = new Set(["edit_file", "write_file"]);

/** A unified diff, line by line: additions, removals and the hunk marks each in their own tone. */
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

export function AssistantPanel({
  kind, target, onChanged, beforeSend, onBusy, onClose, title,
}: {
  kind: "notebook" | "automation" | "code";
  target: string;
  title?: string;
  onChanged?: (tool: string) => void;
  beforeSend?: () => Promise<void>;
  onBusy?: (busy: boolean) => void;
  onClose?: () => void;
}) {
  const navigate = useNavigate();
  const [agents, setAgents] = useState<AssistantAgent[]>([]);
  const [providers, setProviders] = useState<AssistantProvider[]>([]);
  const [agent, setAgent] = useState(() => read("vixana.assistant.agent", ""));
  const [model, setModel] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [mode, setMode] = useState(() => read("vixana.assistant.mode", "ask"));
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
  const busy = runId !== null;

  useEffect(() => onBusy?.(busy), [busy, onBusy]);

  // the choices: agent programs found on this computer, and API providers that are set up
  const loadAgents = useCallback(() => {
    api.assistantAgents().then((r) => {
      setAgents(r.agents);
      setProviders(r.providers);
      const choices = [...r.agents.filter((a) => a.available).map((a) => a.id), ...r.providers.filter((p) => p.ready).map((p) => `api:${p.id}`)];
      setAgent((current) => (choices.includes(current) ? current : choices[0] ?? ""));
    }).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  }, []);
  useEffect(() => { loadAgents(); }, [loadAgents]);

  useEffect(() => {
    if (!agent) return;
    write("vixana.assistant.agent", agent);
    const provider = agent.startsWith("api:") ? providers.find((p) => `api:${p.id}` === agent) : undefined;
    setModel(read(`vixana.assistant.model.${agent}`, provider?.model ?? ""));
    setModels([]);
  }, [agent, providers]);

  useEffect(() => write("vixana.assistant.mode", mode), [mode]);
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
            if (e.type === "tool" && e.changed) onChanged?.(e.name);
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
        api.assistantThreads(kind, target).then((r) => setThreads(r.threads)).catch(() => undefined);
      }
    }
  }, [kind, target, onChanged, navigate]);

  const openThread = useCallback(async (id: string | null) => {
    abort.current?.abort();
    setRunId(null);
    setShowThreads(false);
    setThreadId(id);
    setItems([]);
    if (!id) return;
    const t = await api.assistantThread(kind, id, target);
    setItems(fromMessages(t.messages));
    if (t.agent_models.length) setModels(t.agent_models);
    if (t.running) void follow(t.running);
  }, [kind, target, follow]);

  useEffect(() => {
    let live = true;
    api.assistantThreads(kind, target).then((r) => {
      if (!live) return;
      setThreads(r.threads);
      if (r.threads[0]) void openThread(r.threads[0].id);
    }).catch(() => undefined);
    return () => {
      live = false;
      abort.current?.abort();
    };
  }, [kind, target, openThread]);

  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [items]);

  async function send(message = text) {
    const body = message.trim();
    if (!body || busy || !agent) return;
    setError(null);
    try {
      await beforeSend?.();
      const started = await api.assistantChat({ kind, target, text: body, agent, model, mode, thread_id: threadId });
      setText("");
      setThreadId(started.thread_id);
      setItems((cur) => [...cur, { kind: "user", text: body }, { kind: "turn", parts: [], status: "running" }]);
      void follow(started.run_id);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  async function decide(call: string, decision: "allow" | "always" | "deny") {
    if (!runId) return;
    try {
      await api.assistantDecide(runId, call, decision);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  async function loadModels() {
    if (models.length || !agent.startsWith("api:")) return;
    try {
      setModels((await api.providerModels(agent.slice(4))).models);
    } catch {
      /* the field still takes any name */
    }
  }

  const choices = useMemo(() => ({
    programs: agents.filter((a) => a.available),
    apis: providers.filter((p) => p.ready),
  }), [agents, providers]);
  const nothing = agents.length + providers.length > 0 && !choices.programs.length && !choices.apis.length;

  return (
    <aside className="assistant" aria-label="Assistant">
      <div className="as-head">
        <strong>{title ?? "Assistant"}</strong>
        <span className="spacer" />
        <button className={`icon-btn${setup ? " on" : ""}`} title="Choose the assistant" aria-label="Choose the assistant" onClick={() => setSetup((v) => !v)}><Bot size={15} /></button>
        <button className="icon-btn" title="Chats" aria-label="Chats" onClick={() => setShowThreads((v) => !v)}><History size={15} /></button>
        <button className="icon-btn" title="New chat" aria-label="New chat" onClick={() => void openThread(null)} disabled={busy}><Plus size={15} /></button>
        <Link className="icon-btn" title="AI agents and keys" aria-label="AI agents settings" to="/settings/ai"><Settings2 size={15} /></Link>
        {onClose && <button className="icon-btn" title="Close" aria-label="Close assistant" onClick={onClose}><X size={15} /></button>}
      </div>
      {showThreads && (
        <div className="as-threads">
          {threads.length ? threads.map((t) => (
            <button key={t.id} className={t.id === threadId ? "active" : ""} onClick={() => void openThread(t.id)}>
              <span>{t.title}</span><span className="faint">{new Date(t.updated * 1000).toLocaleString()}</span>
            </button>
          )) : <p className="faint">No chats yet.</p>}
        </div>
      )}
      <div className="as-scroll" ref={scroller}>
        {(nothing || setup) && (
          <div className="as-agents">
            <h3>Choose your assistant</h3>
            <p>Install one, then sign in with your own account. The same assistant works in notebooks, automations and code.</p>
            {agents.filter((a) => a.can_install || a.available).map((a) => <AgentRow key={a.id} agent={a} onInstalled={loadAgents} />)}
            <p className="faint">Or use an API key (OpenRouter, xAI, OpenAI, Anthropic and others) in <Link to="/settings/ai">AI agents</Link>.</p>
            {!nothing && <button className="btn small" onClick={() => { setSetup(false); loadAgents(); }}>Done</button>}
          </div>
        )}
        {!items.length && !nothing && !setup && (
          <div className="as-empty">
            <Sparkles size={22} className="as-empty-mark" />
            <h3>{HEADLINE[kind].title}</h3>
            <p>{HEADLINE[kind].text}</p>
            <div className="as-chips">
              {SUGGESTIONS[kind].map((s) => <button key={s.label} className="as-chip" title={s.prompt} onClick={() => void send(s.prompt)} disabled={!agent}>{s.label}</button>)}
            </div>
          </div>
        )}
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
                      <button className="btn small primary" onClick={() => void decide(p.ev.id, "allow")}>Allow</button>
                      <button className="btn small" onClick={() => void decide(p.ev.id, "always")}>Always in this chat</button>
                      <button className="btn small quiet" onClick={() => void decide(p.ev.id, "deny")}>Deny</button>
                    </div>
                  )}
                </div>
              );
            })}
            {item.tools && item.tools.length > 0 && (
              <div className="as-info">{item.tools.length} step{item.tools.length > 1 ? "s" : ""}: {item.tools.map((t) => t.title).slice(0, 6).join(" · ")}</div>
            )}
            {item.status === "running" && <div className="as-working"><LoaderCircle size={13} className="spin" /> Working…</div>}
            {item.error && <div className="as-error"><CircleAlert size={13} /> {item.error}</div>}
            {item.status === "cancelled" && <div className="as-info">Stopped.</div>}
          </div>
        ))}
      </div>
      {error && <div className="as-error" style={{ margin: "0 12px 8px" }}><CircleAlert size={13} /> {error}</div>}
      <div className="as-compose">
        <textarea
          value={text}
          placeholder={kind === "notebook" ? "Ask about this notebook…" : kind === "code" ? "Ask about this project, or tell the agent what to change…" : "What should we build? Describe it, or ask to change a step…"}
          rows={3}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
          aria-label="Message to the assistant"
        />
        <div className="as-controls">
          <select className="as-select" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent" disabled={busy}>
            {!agent && <option value="">Choose an agent</option>}
            {choices.programs.length > 0 && (
              <optgroup label="On this computer">{choices.programs.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}</optgroup>
            )}
            {choices.apis.length > 0 && (
              <optgroup label="API">{choices.apis.map((p) => <option key={p.id} value={`api:${p.id}`}>{p.label}</option>)}</optgroup>
            )}
          </select>
          <input className="as-model" list="as-models" value={model} onChange={(e) => setModel(e.target.value)} onFocus={() => void loadModels()}
            placeholder={agent.startsWith("api:") ? "model" : "default model"} aria-label="Model" disabled={busy} spellCheck={false} />
          <datalist id="as-models">{models.map((m) => <option key={m} value={m} />)}</datalist>
          <button className={`as-mode${mode === "auto" ? " on" : ""}`} onClick={() => setMode((m) => (m === "ask" ? "auto" : "ask"))}
            title={mode === "ask" ? "Ask before running commands, code or workflows" : "Run without asking"} disabled={busy}>
            {mode === "ask" ? "Ask" : "Auto"}
          </button>
          <span className="spacer" />
          {busy
            ? <button className="as-send stop" aria-label="Stop" title="Stop" onClick={() => runId && void api.assistantCancel(runId)}><Square size={12} /></button>
            : <button className="as-send" aria-label="Send" title="Send (Enter)" onClick={() => void send()} disabled={!text.trim() || !agent}><ArrowUp size={15} /></button>}
        </div>
      </div>
    </aside>
  );
}
