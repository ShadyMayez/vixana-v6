import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SessionProvider } from "./lib/session";

// ------------------------------------------------------------------------------------------------ pages
type Route = [string, number, unknown];

function stubServer(routes: Route[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const hit = routes.find(([path]) => {
      const [method, p] = path.includes(" ") ? path.split(" ") : ["GET", path];
      return String(url).split("?")[0] === `/api${p}` && (init?.method ?? "GET") === method;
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


  it("sets n8n up by itself, then shows it with Vixana's tabs (no install button, one app)", async () => {
    const base = { version: null, wanted: "2.49.9", node: "/usr/bin/node", running: false, starting: false, path: "/n8n/", error: null, home: "/h" };
    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/n8n/status", 200, { ...base, installed: false, job: { id: "j1", action: "install", status: "running", lines: ["added 2248 packages"] } }]]);
    const { unmount } = renderAt("/automations");
    expect(await screen.findByRole("heading", { name: "Setting up automations…" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Install/ })).toBeNull();
    expect(await screen.findByText(/added 2248 packages/)).toBeInTheDocument();
    unmount();

    stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["/studio/n8n/status", 200, { ...base, installed: true, version: "2.49.9", running: true, job: null }],
      ["POST /studio/n8n/session", 200, { ok: true, path: "/n8n/" }]]);
    renderAt("/automations/workflow/abc");
    const frame = await screen.findByTitle("Automations (n8n)");
    expect(frame).toHaveAttribute("src", "/n8n/workflow/abc");
    const tabs = screen.getByRole("tablist", { name: "Automations" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Workflows", "Templates"]);
    // the assistant sits beside the editor, not on a tab of its own
    expect(screen.getByRole("button", { name: /Assistant/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTitle("Assistant (n8n)")).toHaveAttribute("src", "/n8n/assistant");
    expect(screen.getByRole("link", { name: "Automation settings" })).toHaveAttribute("href", "/settings/automations");
  });
});

describe("the Data page", () => {
  const obj = (o: Record<string, unknown>) => ({
    folder: "", path: String(o.name), size: 2048, created: 0, updated: 0, tags: [], note: "", protected: false, version: 1, versions: 1,
    quality: null, origin: null, ...o,
  });
  const overview = {
    buckets: [{ id: "main", name: "Library", description: "", created: 0, folders: [], agents: null, objects: 1, size: 2048, virtual: false }],
    tree: [{ bucket: "main", folders: [] }],
    usage: { objects: 1, size: 2048, current_size: 2048, version_size: 0, found: 0, by_type: [{ type: "xlsx", objects: 1, size: 2048, rows: 120 }], by_bucket: [] },
    agents: ["claude"], share_hours: [1, 24, 0], event_kinds: ["created", "version"], lifecycle_sources: {}, main: "main", found: "found",
  };

  it("lists Data Center objects and models (trained and uploaded)", async () => {
    stubServer([...signedIn,
      ["/studio/library/center/overview", 200, overview],
      ["/studio/library/center/objects", 200, { objects: [
        obj({ id: "sales-1a2b3c", name: "sales.xlsx", bucket: "main", format: "xlsx", rows: 120, source: "uploaded", kept: true }),
        obj({ id: "found:run_a/customers.csv", name: "customers.csv", bucket: "found", folder: "run_a", path: "found/run_a/customers.csv", format: "csv", size: 900, source: "experiment", kept: false }),
      ] }],
      ["/studio/library/datasets", 200, { datasets: [] }],
      ["/studio/library/models", 200, { hf_tasks: ["text-classification"], models: [
        { id: "review-9f", name: "review sentiment", kind: "huggingface", source: "uploaded", hf_id: "distilbert/x", text_column: "review" },
        { id: "run_a", name: "Churn", kind: "vixana", source: "trained", task: "BINARY", target: "churned", metric: "roc_auc", score: 0.83 },
      ] }],
      ["/studio/notebooks", 200, { notebooks: [] }],
      ["/studio/library/extras", 200, { extras: [] }]]);
    renderAt("/data");
    const row = (await screen.findByRole("button", { name: "sales.xlsx" })).closest("tr")!;
    expect(row).toHaveTextContent("120");
    expect(screen.getByRole("button", { name: "customers.csv" }).closest("tr")).toHaveTextContent("found/run_a/customers.csv");
    await userEvent.click(screen.getByRole("tab", { name: /Models/ }));
    expect(await screen.findByText("review sentiment")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Churn/ })).toHaveAttribute("href", "/automl/run_a");
    await userEvent.click(screen.getByRole("button", { name: /Add a model/ }));
    expect(screen.getByLabelText("Kind")).toBeInTheDocument();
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
    const picker = await screen.findByRole("button", { name: "Agent" });
    await waitFor(() => expect(picker).toHaveTextContent("Antigravity")); // the first one that is ready
    await userEvent.click(picker);
    const menu = screen.getByRole("menu");
    expect(within(menu).getByRole("menuitemradio", { name: /Antigravity/ })).toBeChecked();
    expect(within(menu).queryByRole("menuitemradio", { name: /Codex/ })).toBeNull();
    expect(within(menu).getByRole("menuitemradio", { name: /OpenRouter/ })).toBeInTheDocument();
    expect(within(menu).getByRole("menuitem", { name: /Agents and accounts/ })).toHaveAttribute("href", "/settings/ai");
    expect(screen.getByRole("heading", { name: "What should we work on?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Improve the score" })).toBeInTheDocument();
  });
});

describe("data editor", () => {
  it("records edits as steps and saves a new version", async () => {
    const page = { rows: [{ age: 30, plan: "Basic" }, { age: 41, plan: "Premium" }], count: 2, offset: 0,
      columns: [{ name: "age", type: "int64", missing: 0, unique: 2 }, { name: "plan", type: "object", missing: 0, unique: 2 }] };
    const fetchMock = stubServer([...signedIn,
      ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }],
      ["POST /studio/library/datasets/prepare", 200, page],
      ["POST /studio/library/datasets/prepare/save", 200, { id: "new", name: "customers prepared.csv" }],
      ["/studio/library/datasets", 200, { datasets: [] }]]);
    renderAt("/data/prepare?id=d1&name=customers.csv");
    expect(await screen.findByText("Premium")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save as new version/ })).toBeDisabled();
    await userEvent.dblClick(screen.getByText("Basic"));
    const input = screen.getByLabelText("plan, row 1");
    await userEvent.clear(input);
    await userEvent.type(input, "Gold{Enter}");
    expect(await screen.findByText("Row 1: plan = Gold")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Select row 2" }));
    await userEvent.click(screen.getByRole("button", { name: /Delete selected/ }));
    expect(await screen.findByText("Delete 1 row(s)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.queryByText("Delete 1 row(s)")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Save as new version/ }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) => url === "/api/studio/library/datasets/prepare/save");
      expect(JSON.parse(String(call![1]!.body))).toMatchObject({ id: "d1", name: "customers prepared", format: "csv",
        steps: [{ op: "set_cell", row: 0, column: "plan", value: "Gold" }] });
    });
  });
});
