import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  CodeXml,
  FastForward,
  Play,
  Plus,
  RotateCcw,
  Save,
  Square,
  Trash2,
  Type,
} from "lucide-react";
import { api, notebookSocketUrl, type NbOutput, type NotebookDoc } from "../lib/api";
import { appendOutput, applyCarriageReturns, blankCell, fromDoc, renderMarkdown, safeHtml, stripAnsi, toDoc, type Cell } from "../lib/nb";
import { CodeEditor } from "../components/CodeEditor";

type KernelState = "connecting" | "starting" | "idle" | "busy" | "restarting" | "dead";

const KERNEL_LABEL: Record<KernelState, string> = {
  connecting: "Connecting",
  starting: "Starting Python",
  idle: "Python ready",
  busy: "Running",
  restarting: "Restarting",
  dead: "Python stopped",
};

function Output({ output }: { output: NbOutput }) {
  if (output.output_type === "stream") {
    const text = applyCarriageReturns(stripAnsi(String(output.text ?? "")));
    return <pre className={`out-text${output.name === "stderr" ? " stderr" : ""}`}>{text}</pre>;
  }
  if (output.output_type === "error") {
    return <pre className="out-text err">{stripAnsi((output.traceback ?? [`${output.ename}: ${output.evalue}`]).join("\n"))}</pre>;
  }
  const data = (output.data ?? {}) as Record<string, string>;
  if (data["text/html"]) return <div className="out-html" dangerouslySetInnerHTML={{ __html: safeHtml(data["text/html"]) }} />;
  if (data["image/png"]) return <img className="out-img" alt="Cell output" src={`data:image/png;base64,${data["image/png"].replace(/\n/g, "")}`} />;
  if (data["image/jpeg"]) return <img className="out-img" alt="Cell output" src={`data:image/jpeg;base64,${data["image/jpeg"].replace(/\n/g, "")}`} />;
  if (data["image/svg+xml"]) return <div className="out-html" dangerouslySetInnerHTML={{ __html: safeHtml(data["image/svg+xml"]) }} />;
  if (data["text/markdown"]) return <div className="markdown" dangerouslySetInnerHTML={{ __html: renderMarkdown(data["text/markdown"]) }} />;
  return <pre className="out-text">{stripAnsi(data["text/plain"] ?? "")}</pre>;
}

export function Notebook() {
  const params = useParams();
  const path = params["*"] ?? "";
  const navigate = useNavigate();
  const [doc, setDoc] = useState<NotebookDoc | null>(null);
  const [name, setName] = useState("");
  const [cells, setCells] = useState<Cell[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [kernel, setKernel] = useState<KernelState>("connecting");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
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

  return (
    <div className="nb-shell">
      <div className="nb-bar">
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
        <span className="faint" style={{ fontSize: 12.5, marginRight: 6 }}>{saving ? "Saving…" : dirty ? "Unsaved changes" : "Saved"}</span>
        <button className="btn small" onClick={() => void save()} title="Save (Ctrl+S)"><Save size={14} /> Save</button>
        <button className="btn small" onClick={runAll} disabled={kernel === "dead" || kernel === "connecting"} title="Run every code cell from the top">
          <FastForward size={14} /> Run all
        </button>
        <button className="btn small" onClick={() => send({ op: "interrupt" })} disabled={!busy} title="Stop the running cell"><Square size={13} /> Stop</button>
        <button className="btn small" onClick={() => send({ op: "restart" })} title="Restart Python (clears all variables)"><RotateCcw size={14} /> Restart</button>
        <span className={`nb-kernel ${kernelClass}`} role="status"><span className="dot" />{KERNEL_LABEL[kernel] ?? kernel}</span>
      </div>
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
            const prompt = c.state === "running" ? "[*]" : c.state === "queued" ? "[ ]" : c.type === "code" ? `[${c.count ?? " "}]` : "";
            return (
              <div key={c.id} className={`cell${isSel ? " selected" : ""}`} onMouseDown={() => setSelected(c.id)} data-testid="cell">
                <div className="cell-prompt" aria-hidden>{prompt}</div>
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
                  {c.type === "code" && c.outputs.length > 0 && (
                    <div className="outputs">{c.outputs.map((o, i) => <Output key={i} output={o} />)}</div>
                  )}
                  <div className="cell-tools">
                    {c.type === "code" && (
                      <button className="icon-btn" aria-label="Run cell" title="Run (Shift+Enter)" onClick={() => runCell(c.id)}><Play size={14} /></button>
                    )}
                    <button className="icon-btn" aria-label={c.type === "code" ? "Change to text" : "Change to code"} title={c.type === "code" ? "Change to text" : "Change to code"}
                      onClick={() => update(c.id, { type: c.type === "code" ? "markdown" : "code", outputs: [], count: null })}>
                      {c.type === "code" ? <Type size={14} /> : <CodeXml size={14} />}
                    </button>
                    <button className="icon-btn" aria-label="Move up" onClick={() => move(c.id, -1)}><ArrowUp size={14} /></button>
                    <button className="icon-btn" aria-label="Move down" onClick={() => move(c.id, 1)}><ArrowDown size={14} /></button>
                    <button className="icon-btn" aria-label="Add code below" title="Add code below" onClick={() => insertAfter(c.id)}><Plus size={14} /></button>
                    <button className="icon-btn" aria-label="Delete cell" onClick={() => remove(c.id)}><Trash2 size={14} /></button>
                  </div>
                </div>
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
  );
}
