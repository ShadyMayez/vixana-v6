import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  CodeXml,
  FastForward,
  PanelLeftOpen,
  Play,
  Plus,
  RotateCcw,
  Save,
  Sparkles,
  Square,
  Trash2,
  Type,
} from "lucide-react";
import { api, notebookSocketUrl, type NbOutput, type NotebookDoc } from "../lib/api";
import { appendOutput, applyCarriageReturns, blankCell, fromDoc, renderMarkdown, safeHtml, stripAnsi, toDoc, type Cell } from "../lib/nb";
import { CodeEditor } from "../components/CodeEditor";
import { OutputFrame } from "../components/OutputFrame";
import { AssistantPanel } from "../components/AssistantPanel";
import { useAutomationsEnabled } from "../components/Shell";
import { useOwnRailToggle, useRail } from "../lib/rail";

type KernelState = "connecting" | "starting" | "idle" | "busy" | "restarting" | "dead";

const KERNEL_LABEL: Record<KernelState, string> = {
  connecting: "Connecting",
  starting: "Starting",
  idle: "Idle",
  busy: "Busy",
  restarting: "Restarting",
  dead: "Stopped",
};

function Output({ output }: { output: NbOutput }) {
  if (output.output_type === "stream") {
    const text = applyCarriageReturns(stripAnsi(String(output.text ?? "")));
    return <pre className={`out-text${output.name === "stderr" ? " stderr" : ""}`}>{text}</pre>;
  }
  if (output.output_type === "error") {
    return <pre className="out-text err" role="alert">{stripAnsi((output.traceback ?? [`${output.ename}: ${output.evalue}`]).join("\n"))}</pre>;
  }
  const data = (output.data ?? {}) as Record<string, string>;
  if (data["text/html"]) return <OutputFrame html={safeHtml(data["text/html"])} />;
  if (data["image/png"]) return <img className="out-img" alt="Cell output" src={`data:image/png;base64,${data["image/png"].replace(/\n/g, "")}`} />;
  if (data["image/jpeg"]) return <img className="out-img" alt="Cell output" src={`data:image/jpeg;base64,${data["image/jpeg"].replace(/\n/g, "")}`} />;
  if (data["image/svg+xml"]) return <OutputFrame html={safeHtml(data["image/svg+xml"])} />;
  if (data["text/markdown"]) return <OutputFrame html={renderMarkdown(data["text/markdown"])} />;
  return <pre className="out-text">{stripAnsi(data["text/plain"] ?? "")}</pre>;
}

export function Notebook() {
  const params = useParams();
  const path = params["*"] ?? "";
  const navigate = useNavigate();
  const { collapsed, toggle } = useRail();
  const [doc, setDoc] = useState<NotebookDoc | null>(null);
  const [name, setName] = useState("");
  const [cells, setCells] = useState<Cell[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [kernel, setKernel] = useState<KernelState>("connecting");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useOwnRailToggle(Boolean(doc || error));
  const [assistant, setAssistant] = useState(() => {
    try {
      return localStorage.getItem("vixana.assistant.notebook") === "open";
    } catch {
      return false;
    }
  });
  const [agentBusy, setAgentBusy] = useState(false);
  const desktopTools = useAutomationsEnabled();
  const socket = useRef<WebSocket | null>(null);
  const cellsRef = useRef(cells);
  cellsRef.current = cells;

  // ---------------------------------------------------------------- load and save
  useEffect(() => {
    let live = true;
    api
      .notebook(path)
      .then((f) => {
        if (!live) return;
        const loaded = fromDoc(f.content);
        setDoc(f.content);
        setName(f.name);
        setCells(loaded.length ? loaded : [blankCell()]);
        setSelected(loaded[0]?.id ?? null);
      })
      .catch((exc) => live && setError(exc instanceof Error ? exc.message : String(exc)));
    return () => {
      live = false;
    };
  }, [path]);

  const save = useCallback(async () => {
    if (!doc) return;
    setSaving(true);
    try {
      await api.saveNotebook(path, toDoc(cellsRef.current, doc));
      setDirty(false);
      setError(null);
    } catch (exc) {
      setError(`Not saved: ${exc instanceof Error ? exc.message : String(exc)}`);
    } finally {
      setSaving(false);
    }
  }, [doc, path]);

  // Save two seconds after the last edit.
  useEffect(() => {
    if (!dirty) return;
    const t = window.setTimeout(() => void save(), 2000);
    return () => window.clearTimeout(t);
  }, [dirty, cells, save]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "i" && desktopTools) {
        e.preventDefault();
        setAssistant((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [desktopTools]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // ---------------------------------------------------------------- kernel connection
  useEffect(() => {
    let closed = false;
    let retry = 0;
    let timer: number | undefined;
    const connect = () => {
      const ws = new WebSocket(notebookSocketUrl(path));
      socket.current = ws;
      setKernel("connecting");
      ws.onopen = () => {
        retry = 0;
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "cells") {
          // the assistant changed the notebook (it saved the file first): show its version, keep running marks
          const next = fromDoc(msg.content as NotebookDoc);
          setDoc(msg.content as NotebookDoc);
          setCells((cs) => next.map((c) => ({ ...c, state: cs.find((o) => o.id === c.id)?.state ?? "idle" })));
          setDirty(false);
          return;
        }
        if (msg.type === "status") {
          setKernel(msg.state as KernelState);
          if (msg.state === "dead" && msg.detail) setError(`${msg.detail} Run a cell to start Python again.`);
          if (msg.state === "idle") setError((e) => (e && e.includes("Run a cell to start Python again") ? null : e));
          if (msg.state === "restarting" || msg.state === "dead") setCells((cs) => cs.map((c) => ({ ...c, state: "idle" })));
          return;
        }
        const id = msg.cell_id as string;
        setCells((cs) =>
          cs.map((c) => {
            if (c.id !== id) return c;
            if (msg.type === "execute_input") return { ...c, state: "running", count: msg.execution_count };
            if (msg.type === "output") {
              const out = msg.output as NbOutput;
              return { ...c, outputs: appendOutput(c.clearPending ? [] : c.outputs, out), clearPending: false };
            }
            if (msg.type === "clear") return msg.wait ? { ...c, clearPending: true } : { ...c, outputs: [] };
            if (msg.type === "done") return { ...c, state: "idle" };
            return c;
          }),
        );
        if (msg.type === "done") setDirty(true);
      };
      ws.onclose = () => {
        if (closed) return;
        setKernel("connecting");
        retry = Math.min(retry + 1, 5);
        timer = window.setTimeout(connect, 600 * retry);
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      socket.current?.close();
    };
  }, [path]);

  const send = (msg: Record<string, unknown>) => {
    const ws = socket.current;
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
    else setError("Not connected to Python yet. Try again in a moment.");
  };

  // ---------------------------------------------------------------- cell operations
  const update = (id: string, patch: Partial<Cell>) => {
    setCells((cs) => cs.map((c) => (c.id === id ? { ...c, ...patch } : c)));
    setDirty(true);
  };

  const runCell = (id: string) => {
    const cell = cellsRef.current.find((c) => c.id === id);
    if (!cell) return;
    if (cell.type !== "code") {
      setEditing(null);
      return;
    }
    if (!cell.source.trim()) return;
    setCells((cs) => cs.map((c) => (c.id === id ? { ...c, outputs: [], state: "queued" } : c)));
    send({ op: "execute", cell_id: id, code: cell.source });
  };

  const insertAfter = (id: string | null, type: Cell["type"] = "code") => {
    const fresh = blankCell(type);
    setCells((cs) => {
      const i = id ? cs.findIndex((c) => c.id === id) : cs.length - 1;
      return [...cs.slice(0, i + 1), fresh, ...cs.slice(i + 1)];
    });
    setSelected(fresh.id);
    setEditing(fresh.id);
    setDirty(true);
  };

  const runAndAdvance = (id: string) => {
    runCell(id);
    const cs = cellsRef.current;
    const i = cs.findIndex((c) => c.id === id);
    if (i === cs.length - 1) insertAfter(id);
    else {
      setSelected(cs[i + 1].id);
      setEditing(cs[i + 1].type === "code" ? cs[i + 1].id : null);
    }
  };

  const move = (id: string, by: -1 | 1) => {
    setCells((cs) => {
      const i = cs.findIndex((c) => c.id === id);
      const j = i + by;
      if (i < 0 || j < 0 || j >= cs.length) return cs;
      const next = [...cs];
      [next[i], next[j]] = [next[j], next[i]];
      return next;
    });
    setDirty(true);
  };

  const remove = (id: string) => {
    setCells((cs) => {
      const next = cs.filter((c) => c.id !== id);
      return next.length ? next : [blankCell()];
    });
    setDirty(true);
  };

  const selectedCell = cells.find((c) => c.id === selected) ?? null;
  const moveSelected = (by: -1 | 1) => selected && move(selected, by);

  const runAll = () => cellsRef.current.filter((c) => c.type === "code").forEach((c) => runCell(c.id));

  const rename = async () => {
    const clean = name.trim();
    if (!clean || path.split("/").pop() === `${clean}.ipynb`) return;
    try {
      await save();
      const r = await api.renameNotebook(path, clean);
      navigate(`/notebooks/${r.path.split("/").map(encodeURIComponent).join("/")}`, { replace: true });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const busy = kernel === "busy" || cells.some((c) => c.state !== "idle");
  const kernelClass = kernel === "idle" ? "idle" : kernel === "dead" ? "dead" : "busy";
  const location = useMemo(() => (path.startsWith("jobs/") ? `Experiment ${path.split("/")[1]}` : "My notebooks"), [path]);

  if (!doc && !error) return <div className="page"><p className="muted">Opening notebook…</p></div>;

  const toggleAssistant = () => {
    setAssistant((v) => {
      try {
        localStorage.setItem("vixana.assistant.notebook", v ? "closed" : "open");
      } catch {
        /* storage unavailable */
      }
      return !v;
    });
  };

  return (
    <div className={`nb-frame${assistant && desktopTools ? " with-assistant" : ""}`}>
    <div className="nb-shell">
      <div className="nb-bar">
        {collapsed && (
          <button
            className="icon-btn"
            onClick={toggle}
            aria-label="Show navigation"
            title="Show navigation (Ctrl+B)"
          >
            <PanelLeftOpen size={16} />
          </button>
        )}
        <Link className="icon-btn" to="/notebooks" aria-label="All notebooks"><ArrowLeft size={17} /></Link>
        <input
          className="nb-title"
          aria-label="Notebook name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => void rename()}
          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        />
        <span className="faint" style={{ fontSize: 12.5 }}>{location}</span>
        <span className="spacer" />
        <span className="faint nb-saved">{saving ? "Saving…" : dirty ? "Unsaved changes" : "Saved"}</span>
        <span className={`nb-kernel ${kernelClass}`} role="status" title={`Python 3: ${KERNEL_LABEL[kernel] ?? kernel}`}>
          Python 3 <span className="dot" aria-hidden />
        </span>
      </div>
      <div className="nb-tools" role="toolbar" aria-label="Notebook">
        <button className="tool" onClick={() => void save()} title="Save (Ctrl+S)" aria-label="Save"><Save size={15} /></button>
        <span className="tool-sep" />
        <button className="tool" onClick={() => insertAfter(selected, "code")} title="Insert a code cell below" aria-label="Insert cell"><Plus size={16} /></button>
        <button className="tool" onClick={() => selected && moveSelected(-1)} disabled={!selected} title="Move cell up" aria-label="Move cell up"><ArrowUp size={15} /></button>
        <button className="tool" onClick={() => selected && moveSelected(1)} disabled={!selected} title="Move cell down" aria-label="Move cell down"><ArrowDown size={15} /></button>
        <span className="tool-sep" />
        <button className="tool" onClick={() => selected && runAndAdvance(selected)} disabled={!selected || kernel === "connecting" || kernel === "dead"}
          title="Run this cell and select the next (Shift+Enter)" aria-label="Run cell"><Play size={15} /><span>Run</span></button>
        <button className="tool" onClick={() => send({ op: "interrupt" })} disabled={!busy} title="Stop the running cell" aria-label="Stop"><Square size={13} /></button>
        <button className="tool" onClick={() => send({ op: "restart" })} title="Restart Python (clears all variables)" aria-label="Restart"><RotateCcw size={15} /></button>
        <button className="tool" onClick={runAll} disabled={kernel === "dead" || kernel === "connecting"} title="Run every code cell from the top" aria-label="Run all">
          <FastForward size={15} /><span>Run all</span>
        </button>
        <span className="tool-sep" />
        <select className="tool-select" aria-label="Cell type" disabled={!selectedCell}
          value={selectedCell?.type ?? "code"}
          onChange={(e) => selectedCell && update(selectedCell.id, { type: e.target.value as Cell["type"], outputs: [], count: null })}>
          <option value="code">Code</option>
          <option value="markdown">Markdown</option>
        </select>
        {desktopTools && (
          <>
            <span className="spacer" />
            <button className={`tool${assistant ? " on" : ""}`} onClick={toggleAssistant} title="Assistant (Ctrl+I)" aria-label="Assistant" aria-pressed={assistant}>
              <Sparkles size={15} /><span>Assistant</span>
            </button>
          </>
        )}
      </div>
      {agentBusy && <div className="nb-agent-bar"><Sparkles size={13} /> The assistant is working in this notebook. Its edits and runs appear here as it makes them.</div>}
      <div className="nb-scroll" onKeyDown={(e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === "s") {
          e.preventDefault();
          void save();
        }
      }}>
        {error && <div className="notice error" role="alert" style={{ maxWidth: 980, margin: "0 auto 12px" }}>{error}</div>}
        <div className="nb-cells">
          {cells.map((c) => {
            const isSel = selected === c.id;
            const isEditing = editing === c.id || (c.type === "code");
            const count = c.state === "running" ? "*" : c.state === "queued" ? " " : (c.count ?? " ");
            const hasResult = c.outputs.some((o) => o.output_type === "execute_result");
            return (
              <div key={c.id} className={`cell ${c.type}${isSel ? " selected" : ""}${c.state === "running" ? " running" : ""}`}
                onMouseDown={() => setSelected(c.id)} data-testid="cell">
                <div className="cell-prompt" aria-hidden>{c.type === "code" ? `In [${count}]:` : ""}</div>
                <div className="cell-body">
                  {c.type === "markdown" && editing !== c.id ? (
                    <div
                      className="markdown"
                      onDoubleClick={() => setEditing(c.id)}
                      dangerouslySetInnerHTML={{ __html: c.source.trim() ? renderMarkdown(c.source) : '<p class="faint">Double-click to write text</p>' }}
                    />
                  ) : (
                    isEditing && (
                      <CodeEditor
                        value={c.source}
                        language={c.type === "code" ? "python" : "markdown"}
                        onChange={(v) => update(c.id, { source: v })}
                        autoFocus={editing === c.id}
                        placeholder={c.type === "code" ? "Python. Shift+Enter runs the cell." : "Text in Markdown. Shift+Enter shows it."}
                        keys={{
                          onRun: () => runCell(c.id),
                          onRunAdvance: () => runAndAdvance(c.id),
                          onSave: () => void save(),
                          onEscape: () => setEditing(null),
                        }}
                      />
                    )
                  )}
                </div>
                <div className="cell-tools" onMouseDown={(e) => e.stopPropagation()}>
                  {c.type === "code" && (
                    <button className="icon-btn" aria-label="Run cell" title="Run (Shift+Enter)" onClick={() => runCell(c.id)}><Play size={13} /></button>
                  )}
                  <button className="icon-btn" aria-label={c.type === "code" ? "Change to text" : "Change to code"} title={c.type === "code" ? "Change to text" : "Change to code"}
                    onClick={() => update(c.id, { type: c.type === "code" ? "markdown" : "code", outputs: [], count: null })}>
                    {c.type === "code" ? <Type size={13} /> : <CodeXml size={13} />}
                  </button>
                  <button className="icon-btn" aria-label="Move up" title="Move up" onClick={() => move(c.id, -1)}><ArrowUp size={13} /></button>
                  <button className="icon-btn" aria-label="Move down" title="Move down" onClick={() => move(c.id, 1)}><ArrowDown size={13} /></button>
                  <button className="icon-btn" aria-label="Add code below" title="Add code below" onClick={() => insertAfter(c.id)}><Plus size={13} /></button>
                  <button className="icon-btn" aria-label="Delete cell" title="Delete" onClick={() => remove(c.id)}><Trash2 size={13} /></button>
                </div>
                {c.type === "code" && c.outputs.length > 0 && (
                  <>
                    <div className="cell-prompt out" aria-hidden>{hasResult ? `Out[${c.count ?? " "}]:` : ""}</div>
                    <div className="outputs">{c.outputs.map((o, i) => <Output key={i} output={o} />)}</div>
                  </>
                )}
              </div>
            );
          })}
          <div className="add-cell">
            <button className="btn small quiet" onClick={() => insertAfter(null, "code")}><Plus size={14} /> Code</button>
            <button className="btn small quiet" onClick={() => insertAfter(null, "markdown")}><Plus size={14} /> Text</button>
          </div>
        </div>
      </div>
    </div>
    {assistant && desktopTools && (
      <AssistantPanel kind="notebook" target={path} onBusy={setAgentBusy} onClose={toggleAssistant}
        beforeSend={async () => {
          if (dirty) await save();
        }} />
    )}
    </div>
  );
}
