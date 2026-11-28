import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SessionProvider } from "./lib/session";
import type { Automation, ExperimentModel, FlowEdge, FlowNode, NodeSpec } from "./lib/api";
import { TEMPLATES, bestExperiment, connect, edgePath, makeNode, removeNode, visible, wouldLoop, type Specs } from "./lib/flow";
import catalog from "./fixtures/automation-catalog.json";

// The node catalog as the backend serves it (written from backend/automations/nodes.py; test_automations.py checks it).
const NODES = catalog.nodes as unknown as NodeSpec[];
const SPECS: Specs = Object.fromEntries(NODES.map((s) => [s.type, s]));

const exp = (run_id: string, target: string, score: number, metric = "roc_auc"): ExperimentModel => ({
  run_id, name: run_id, dataset: "d.csv", target, task_type: "BINARY", metric, score,
  higher_is_better: metric === "roc_auc", system: "Vixana Core V5.7.1", class_order: ["No", "Yes"], finished_at: 0,
});
const MODELS = [exp("run_new", "churned", 0.71), exp("run_best", "churned", 0.83), exp("run_other", "spend", 4.1, "mae")];

const node = (id: string, type: string, x = 0): FlowNode => ({ id, type, name: id, x, y: 0, params: {} });

describe("flow graph helpers", () => {
  const nodes = [node("t", "trigger.manual"), node("r", "data.read", 260), node("m", "model.predict", 520), node("w", "output.write", 780)];
  const chain: FlowEdge[] = [
    { id: "1", source: "t", port: "main", target: "r" },
    { id: "2", source: "r", port: "main", target: "m" },
  ];

  it("connects, ignores duplicates and refuses loops and inputs that do not exist", () => {
    const added = connect(chain, nodes, SPECS, "m", "main", "w");
    expect("edges" in added && added.edges).toHaveLength(3);
    const again = connect("edges" in added ? added.edges : [], nodes, SPECS, "m", "main", "w");
    expect("edges" in again && again.edges).toHaveLength(3);
    expect(connect(chain, nodes, SPECS, "m", "main", "r")).toEqual({ error: expect.stringMatching(/loop/) });
    expect(connect(chain, nodes, SPECS, "r", "main", "t")).toEqual({ error: expect.stringMatching(/takes no input/) });
    expect(connect(chain, nodes, SPECS, "r", "true", "w")).toEqual({ error: expect.stringMatching(/output/) });
    expect(wouldLoop(chain, "m", "t")).toBe(true);
    expect(wouldLoop(chain, "t", "m")).toBe(false);
  });

  it("keeps the merge node's two inputs apart", () => {
    const merge = [...nodes, node("g", "transform.merge", 900)];
    const a = connect([], merge, SPECS, "m", "main", "g", "a");
    const b = connect("edges" in a ? a.edges : [], merge, SPECS, "r", "main", "g", "b");
    expect("edges" in b && b.edges.map((e) => e.target_port)).toEqual(["a", "b"]);
    const body1 = connect([], merge, SPECS, "m", "main", "g");  // dropped on the card: a, then the free b
    const body2 = connect("edges" in body1 ? body1.edges : [], merge, SPECS, "r", "main", "g");
    expect("edges" in body2 && body2.edges.map((e) => e.target_port)).toEqual(["a", "b"]);
  });

  it("removes a node with its connections", () => {
    const out = removeNode(nodes, chain, "r");
    expect(out.nodes.map((n) => n.id)).toEqual(["t", "m", "w"]);
    expect(out.edges).toEqual([]);
  });

  it("picks the best experiment by its own metric for a target", () => {
    expect(bestExperiment(MODELS)?.run_id).toBe("run_best");
    expect(bestExperiment([exp("a", "spend", 4, "mae"), exp("b", "spend", 3, "mae")], "spend")?.run_id).toBe("b");
    expect(makeNode(SPECS["model.predict"], [], { x: 0, y: 0 }, MODELS).params.run_id).toBe("run_best");
    expect(bestExperiment([])).toBeUndefined();
  });

  it("shows a parameter only when its condition holds", () => {
    const spec = SPECS["trigger.schedule"];
    const at = spec.params.find((p) => p.key === "at")!;
    expect(visible(at, {}, spec)).toBe(false);
    expect(visible(at, { mode: "daily" }, spec)).toBe(true);
  });

  it("draws a curve between two points", () => {
    expect(edgePath({ x: 0, y: 0 }, { x: 200, y: 50 })).toBe("M 0 0 C 100 0, 100 50, 200 50");
  });

  it("builds every starter with one trigger and valid connections", () => {
    for (const t of TEMPLATES) {
      const g = t.build(SPECS, MODELS);
      const ids = new Set(g.nodes.map((n) => n.id));
      expect(g.nodes.filter((n) => n.type.startsWith("trigger.")), t.key).toHaveLength(1);
      expect(ids.size).toBe(g.nodes.length);
      for (const e of g.edges) {
        expect(ids.has(e.source) && ids.has(e.target), t.key).toBe(true);
        expect(wouldLoop(g.edges.filter((x) => x !== e), e.source, e.target)).toBe(false);
      }
    }
    const two = TEMPLATES.find((t) => t.key === "two-models")!.build(SPECS, MODELS);
    const runs = two.nodes.filter((n) => n.type === "model.predict").map((n) => n.params.run_id);
    expect(new Set(runs).size).toBe(2);
  });
});

// ------------------------------------------------------------------------------------------------ pages
type Route = [string, number, unknown];

function stubServer(routes: Route[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const hit = routes.find(([path]) => {
      const [method, p] = path.includes(" ") ? path.split(" ") : ["GET", path];
      return url === `/api${p}` && (init?.method ?? "GET") === method;
    });
    if (!hit) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(hit[2]), { status: hit[1] });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const qa = { id: "u1", email: "qa@vixana.test", display_name: "QA" };
const signedIn: Route[] = [["/auth/me", 200, { user: qa, mode: "dev" }], ["/studio/engines", 200, { engines: [] }]];

const renderAt = (path: string) =>
  render(
    <SessionProvider>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </SessionProvider>,
  );

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const FLOW: Automation = {
  id: "wabc", name: "Score churn", description: "", active: false, secret: "s3cret", created_at: "", updated_at: "",
  trigger_type: "trigger.manual", running: false,
  nodes: [
    { id: "t", type: "trigger.manual", name: "Manual", x: 0, y: 0, params: {} },
    { id: "m", type: "model.predict", name: "Churn", x: 260, y: 0, params: { run_id: "run_new" } },
  ],
  edges: [{ id: "e", source: "t", port: "main", target: "m", target_port: null }],
};

describe("automations in the Studio", () => {
  it("shows Automations in the navigation only when the backend has them on", async () => {
    stubServer([...signedIn, ["/studio/automations/status", 200, { enabled: false, files_dir: null }]]);
    const { unmount } = renderAt("/");
    await screen.findByRole("link", { name: "Experiments" });
    await waitFor(() => expect(screen.queryByRole("link", { name: "Automations" })).toBeNull());
    unmount();
    stubServer([...signedIn, ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }]]);
    renderAt("/");
    expect(await screen.findByRole("link", { name: "Automations" })).toHaveAttribute("href", "/automations");
  });

  it("lists automations with their trigger, state and last run", async () => {
    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/automations", 200, { automations: [{
        id: "wabc", name: "Score churn", description: "", active: true, updated_at: new Date().toISOString(),
        trigger_type: "trigger.schedule", running: false, nodes: 4,
        last_run: { id: "r1", trigger: "schedule", status: "success", started_at: new Date().toISOString(), finished_at: null, error: null, source_file: null },
      }] }]]);
    renderAt("/automations");
    const row = (await screen.findByRole("link", { name: "Score churn" })).closest("tr")!;
    expect(row).toHaveTextContent("Schedule");
    expect(within(row).getByRole("switch", { name: "Score churn active" })).toHaveAttribute("aria-checked", "true");
    expect(within(row).getByText(/Completed|Finished|Done/i)).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Run Score churn now" })).toBeEnabled();
    await userEvent.click(within(row).getByRole("button", { name: "Delete Score churn" }));
    expect(within(row).getByRole("button", { name: "Delete" })).toBeInTheDocument();
  });

  it("asks only to create a workflow on the first visit", async () => {
    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/automations", 200, { automations: [] }]]);
    renderAt("/automations");
    expect(await screen.findByRole("heading", { name: "Automate with your models" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create workflow/ })).toBeInTheDocument();
    expect(screen.queryByText(/Start from/)).toBeNull();
  });

  it("opens the editor; a model step offers the experiments, best first marked", async () => {
    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/automations/catalog", 200, catalog],
      ["/studio/automations/models", 200, { models: MODELS }],
      ["/studio/automations/wabc", 200, FLOW],
      ["/studio/automations/wabc/runs", 200, { runs: [], running: false }]]);
    renderAt("/automations/wabc");
    expect(await screen.findByDisplayValue("Score churn")).toBeInTheDocument();
    const step = document.querySelector<HTMLElement>('[data-node="m"]')!;
    expect(step.closest(".fn-wrap")).toHaveTextContent("Churn");
    expect(step.closest(".fn-wrap")).toHaveTextContent("predict: churned");
    await userEvent.dblClick(step);
    expect(await screen.findByRole("dialog", { name: "Churn details" })).toHaveTextContent("Input");
    const picker = await screen.findByLabelText("Experiment");
    expect(within(picker).getByRole("option", { name: /★ run_best/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Use the best \(run_best\)/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Use the best/ }));
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
  });
});

describe("automation editor: adding steps", () => {
  it("starts an empty automation with the trigger list on the right, then offers what comes next", async () => {
    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/automations/catalog", 200, catalog],
      ["/studio/automations/models", 200, { models: MODELS }],
      ["/studio/automations/wempty", 200, { ...FLOW, id: "wempty", name: "Empty", nodes: [], edges: [] }],
      ["/studio/automations/wempty/runs", 200, { runs: [], running: false }]]);
    renderAt("/automations/wempty");
    const panel = await screen.findByRole("complementary", { name: "Add a step" });
    expect(within(panel).getByRole("heading", { name: "What triggers this workflow?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Add first step/ })).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: /When clicking Execute workflow/ }));
    expect(document.querySelector('[data-node]')).not.toBeNull();
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    // a trigger without parameters does not open its panel; ask for the next step
    expect(screen.queryByRole("button", { name: /Back to canvas/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Add the next step" }));
    const next = await screen.findByRole("complementary", { name: "Add a step" });
    expect(within(next).getByRole("heading", { name: "What happens next?" })).toBeInTheDocument();
    await userEvent.type(within(next).getByLabelText("Search nodes"), "switch");
    expect(within(next).getByRole("button", { name: /Switch/ })).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------------------------------------ assistant
import { applyEvent, AssistantPanel } from "./components/AssistantPanel";

describe("assistant panel", () => {
  it("builds a turn from streamed events", () => {
    let items: Parameters<typeof applyEvent>[0] = [{ kind: "user", text: "hi" }];
    const ev = (e: Record<string, unknown>, seq: number) => ({ seq, ...e }) as Parameters<typeof applyEvent>[1];
    items = applyEvent(items, ev({ type: "info", text: "Antigravity" }, 0));
    items = applyEvent(items, ev({ type: "text", delta: "Hel" }, 1));
    items = applyEvent(items, ev({ type: "text", delta: "lo" }, 2));
    items = applyEvent(items, ev({ type: "tool", id: "t1", name: "run_cells", title: "Ran 1 cell(s)", input: {}, risk: "run", state: "running" }, 3));
    items = applyEvent(items, ev({ type: "approval", id: "t1", name: "run_cells", title: "Run 1 cell(s)", input: {} }, 4));
    items = applyEvent(items, ev({ type: "decision", id: "t1", decision: "allow" }, 5));
    items = applyEvent(items, ev({ type: "tool", id: "t1", name: "run_cells", title: "Ran 1 cell(s)", input: {}, risk: "run", state: "done", result: "ok" }, 6));
    items = applyEvent(items, ev({ type: "done", status: "ok" }, 7));
    const turn = items[1];
    expect(turn.kind).toBe("turn");
    if (turn.kind !== "turn") return;
    expect(turn.status).toBe("ok");
    expect(turn.parts.map((p) => p.k)).toEqual(["info", "text", "tool", "approval"]);
    expect(turn.parts[1]).toEqual({ k: "text", text: "Hello" });
    expect(turn.parts[2]).toMatchObject({ k: "tool", ev: { state: "done" } });
    expect(turn.parts[3]).toMatchObject({ k: "approval", decided: "allow" });
  });

  it("offers the agents found and the providers that are set up", async () => {
    stubServer([...signedIn,
      ["/studio/assistant/agents", 200, {
        agents: [{ id: "antigravity", label: "Antigravity", kind: "acp", available: true, path: "/x/agy", note: "" },
                 { id: "codex", label: "Codex", kind: "codex", available: false, path: null, note: "" }],
        providers: [{ id: "openrouter", label: "OpenRouter", kind: "openai", base_url: "", model: "", needs_key: true, key_set: true,
                      key_tail: "1234", key_hint: "", keys_url: "", custom_url: false, ready: true }],
      }],
      ["/studio/assistant/threads?kind=notebook&target=notebooks%2Fa.ipynb", 200, { threads: [] }]]);
    render(<MemoryRouter><AssistantPanel kind="notebook" target="notebooks/a.ipynb" /></MemoryRouter>);
    const picker = await screen.findByLabelText("Agent");
    await waitFor(() => expect(within(picker).getByRole("option", { name: "Antigravity" })).toBeInTheDocument());
    expect(within(picker).queryByRole("option", { name: "Codex" })).toBeNull();
    expect(within(picker).getByRole("option", { name: "OpenRouter" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What should we work on?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Improve the score" })).toBeInTheDocument();
  });
});
