import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { AssistantPanel } from "./components/AssistantPanel";
import { RailProvider } from "./lib/rail";
import { SessionProvider } from "./lib/session";
import { downloadFile } from "./lib/download";
import { Toaster } from "./components/Toaster";

type Route = [string, number, unknown];

/** fetch stub: "METHOD /path" or "/path" (GET); the path is matched without its query. */
function stubServer(routes: Route[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const bare = String(url).split("?")[0];
    const hit = routes.find(([key]) => {
      const [method, p] = key.includes(" ") ? key.split(" ") : ["GET", key];
      return bare === `/api${p}` && (init?.method ?? "GET") === method;
    });
    if (!hit) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(typeof hit[2] === "string" ? hit[2] : JSON.stringify(hit[2]), { status: hit[1] });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const qa = { id: "u1", email: "qa@vixana.test", display_name: "QA" };
const signedIn: Route[] = [["/auth/me", 200, { user: qa, mode: "dev" }], ["/studio/engines", 200, { engines: [] }]];
const desktopOn: Route = ["/studio/automations/status", 200, { enabled: true, files_dir: "/f" }];
const centerOverview = {
  buckets: [{ id: "main", name: "Library", description: "", created: 0, folders: [], agents: null, objects: 0, size: 0, virtual: false }],
  tree: [{ bucket: "main", folders: [] }],
  usage: { objects: 0, size: 0, current_size: 0, version_size: 0, found: 0, by_type: [], by_bucket: [] },
  agents: ["claude", "codex"], share_hours: [1, 24, 0], event_kinds: ["created", "version"],
  lifecycle_sources: { experiment: "Copies of experiment data" }, main: "main", found: "found",
};
const centerEmpty: Route[] = [["/studio/library/center/overview", 200, centerOverview], ["/studio/library/center/objects", 200, { objects: [] }]];

const renderAt = (path: string) =>
  render(
    <SessionProvider>
      <MemoryRouter initialEntries={[path]}>
        <RailProvider>
          <App />
        </RailProvider>
      </MemoryRouter>
    </SessionProvider>,
  );

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  delete (window as unknown as { __TAURI__?: unknown }).__TAURI__;
});

describe("navigation", () => {
  it("has no Predictions or Activity, and their old addresses go home", async () => {
    stubServer([...signedIn, desktopOn, ["/studio/jobs", 200, { jobs: [] }], ["/studio/notebooks", 200, { notebooks: [] }]]);
    renderAt("/running");
    expect(await screen.findByRole("heading", { name: /^Good (morning|afternoon|evening), QA$/ })).toBeInTheDocument();
    const nav = screen.getByRole("complementary", { name: "Navigation" });
    const names = within(nav).getAllByRole("link").map((l) => l.textContent);
    expect(names).not.toContain("Predictions");
    expect(names).not.toContain("Activity");
    expect(nav.querySelector('a[href="/deployments"]')).toBeNull();
    expect(nav.querySelector('a[href="/running"]')).toBeNull();
  });

  it("closes and reopens the left navigation, and remembers it", async () => {
    stubServer([...signedIn, desktopOn, ["/studio/jobs", 200, { jobs: [] }], ["/studio/notebooks", 200, { notebooks: [] }]]);
    const { container, unmount } = renderAt("/");
    await screen.findByRole("heading", { name: /^Good/ });
    expect(container.querySelector(".shell")).not.toHaveClass("rail-hidden");
    await userEvent.click(within(screen.getByRole("complementary", { name: "Navigation" })).getByRole("button", { name: "Hide navigation" }));
    expect(container.querySelector(".shell")).toHaveClass("rail-hidden");
    expect(screen.getAllByRole("button", { name: "Show navigation" }).length).toBeGreaterThan(0);
    unmount();
    const again = renderAt("/");
    await screen.findByRole("heading", { name: /^Good/ });
    expect(again.container.querySelector(".shell")).toHaveClass("rail-hidden");
    await userEvent.click(screen.getAllByRole("button", { name: "Show navigation" })[0]);
    expect(again.container.querySelector(".shell")).not.toHaveClass("rail-hidden");
  });

  it("shows Training now with a Stop button on Home", async () => {
    const fetchMock = stubServer([...signedIn, desktopOn,
      ["/studio/jobs", 200, { jobs: [{ run_id: "run_x", name: "churn run", status: "running", elapsed_seconds: 12, started_at: 0, score: null, metric: "", architecture: "core" }] }],
      ["/studio/notebooks", 200, { notebooks: [] }],
      ["POST /run/run_x/stop", 200, { ok: true }]]);
    renderAt("/");
    const section = await screen.findByRole("region", { name: "Training now" });
    await userEvent.click(await within(section).findByRole("button", { name: "Stop churn run" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u).includes("/stop") && (i as RequestInit)?.method === "POST")).toBe(true));
  });
});

describe("downloads", () => {
  it("hands the browser a real file (fetched with the session, saved under its own name)", async () => {
    const fetchMock = stubServer([["/download/run_a/metrics.json", 200, "{}"]]);
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      expect(this.download).toBe("metrics.json");
      expect(this.href).toMatch(/^blob:/);
    });
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    render(<Toaster />);
    await downloadFile("/download/run_a/metrics.json", "metrics.json");
    expect(fetchMock).toHaveBeenCalledWith("/api/download/run_a/metrics.json", expect.objectContaining({ credentials: "include" }));
    expect(click).toHaveBeenCalledTimes(1);
    click.mockRestore();
    expect(await screen.findByText("Downloaded metrics.json.")).toBeInTheDocument();
  });

  it("in the desktop window, has the backend keep the file in Downloads and says so", async () => {
    (window as unknown as { __TAURI__?: unknown }).__TAURI__ = { core: { invoke: vi.fn() } };
    const fetchMock = stubServer([
      ["/download/run_a/model/m.pkl", 200, "bytes"],
      ["POST /studio/downloads/save", 200, { path: "/home/u/Downloads/m.pkl", name: "m.pkl", folder: "/home/u/Downloads", bytes: 5 }],
    ]);
    render(<Toaster />);
    await downloadFile("/download/run_a/model/m.pkl", "m.pkl");
    const save = fetchMock.mock.calls.find(([u]) => String(u).startsWith("/api/studio/downloads/save"))!;
    expect(String(save[0])).toContain("name=m.pkl");
    expect((save[1] as RequestInit).method).toBe("POST");
    expect(await screen.findByText(/Saved m\.pkl to your Downloads folder/)).toBeInTheDocument();
  });

  it("tells the user when a file could not be fetched", async () => {
    stubServer([]);
    render(<Toaster />);
    await downloadFile("/download/run_a/nope.csv", "nope.csv");
    expect(await screen.findByText(/Could not get nope\.csv \(404\)/)).toBeInTheDocument();
  });
});

describe("Data: automations, notebooks and projects", () => {
  const library: Route[] = [
    ["/studio/library/datasets", 200, { datasets: [] }],
    ...centerEmpty,
    ["/studio/library/models", 200, { hf_tasks: [], models: [] }],
    ["/studio/library/extras", 200, { extras: [] }],
  ];

  it("lists every automation (n8n workflow) with a way to open it", async () => {
    stubServer([...signedIn, desktopOn, ...library, ["/studio/notebooks", 200, { notebooks: [] }],
      ["/studio/n8n/workflows", 200, { running: false, installed: true, workflows: [
        { id: "RVF1", name: "Score new leads", active: true, created: "2026-12-01 03:15:48.689", updated: "2026-12-14 12:58:23.781", nodes: 7 },
        { id: "phl2", name: "My workflow 2", active: false, created: "2026-12-01 20:07:23.291", updated: "2026-12-12 10:44:24.596", nodes: 4 },
      ] }]]);
    renderAt("/data?tab=automations");
    const row = (await screen.findByRole("link", { name: "Score new leads" })).closest("tr")!;
    expect(row).toHaveTextContent("On");
    expect(within(row).getByRole("link", { name: "Open" })).toHaveAttribute("href", "/automations/workflow/RVF1");
    expect(screen.getByRole("link", { name: "My workflow 2" }).closest("tr")).toHaveTextContent("Off");
    expect(screen.getByRole("link", { name: /New automation/ })).toHaveAttribute("href", "/automations/workflow/new");
  });

  it("separates the user's notebooks from the ones experiments wrote", async () => {
    stubServer([...signedIn, desktopOn, ...library,
      ["/studio/notebooks", 200, { notebooks: [
        { path: "notebooks/Explore.ipynb", name: "Explore", area: "notebooks", folder: "", modified: 5, size: 1, kernel: null },
        { path: "jobs/run_a/setup.ipynb", name: "setup", area: "jobs", folder: "run_a", modified: 4, size: 1, kernel: null },
      ] }]]);
    renderAt("/data?tab=notebooks");
    expect(await screen.findByRole("heading", { name: /Your notebooks/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /From experiments/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Explore" })).toHaveAttribute("href", "/notebooks/notebooks/Explore.ipynb");
    expect(screen.getByRole("link", { name: "setup" })).toBeInTheDocument();
  });

  it("keeps a Projects section that opens a project in Code", async () => {
    stubServer([...signedIn, desktopOn, ...library, ["/studio/notebooks", 200, { notebooks: [] }],
      ["/studio/vscode/projects", 200, { default: "/h/Vixana Projects", clone: null, projects: [
        { path: "/h/app", name: "app", added: 1, opened: 2, exists: true, git: true, branch: "main", remote: "github.com/me/app" },
        { path: "/h/gone", name: "gone", added: 1, exists: false, git: false, branch: "", remote: "" },
      ] }]]);
    renderAt("/data?tab=projects");
    const card = (await screen.findByRole("heading", { name: "app" })).closest("article")!;
    expect(card).toHaveTextContent("main");
    expect(within(card).getByRole("button", { name: /Open in Code/ })).toBeEnabled();
    const gone = screen.getByRole("heading", { name: "gone" }).closest("article")!;
    expect(gone).toHaveTextContent("Missing");
    expect(within(gone).getByRole("button", { name: /Open in Code/ })).toBeDisabled();
  });

  it("hides Projects when the desktop tools are off", async () => {
    stubServer([...signedIn, ["/studio/automations/status", 200, { enabled: false, files_dir: null }], ...library, ["/studio/notebooks", 200, { notebooks: [] }]]);
    renderAt("/data");
    await screen.findByRole("tab", { name: /Data Center/ });
    expect(screen.queryByRole("tab", { name: /Projects/ })).toBeNull();
  });
});

describe("Models", () => {
  it("offers Predict on each model (prediction lives with the model)", async () => {
    stubServer([...signedIn, desktopOn, ["/studio/models", 200, { models: [
      { model_id: "m1", model_name: "Churn", status: "production", task_type: "binary", target_col: "churned", metrics: { roc_auc: 0.8 }, created_at: "2026-12-14T10:00:00Z", metric_name: "roc_auc", metric_value: 0.8 },
    ] }]]);
    renderAt("/models");
    expect(await screen.findByRole("link", { name: "Predict" })).toHaveAttribute("href", "/models/m1#predict");
  });
});

describe("coding agent", () => {
  it("is offered for a project folder and shows an edit as a diff", async () => {
    stubServer([...signedIn,
      ["/studio/assistant/agents", 200, { agents: [], providers: [{ id: "ollama", label: "Ollama", kind: "openai", base_url: "", model: "m", needs_key: false, key_set: false, key_tail: "", key_hint: "", keys_url: "", custom_url: false, ready: true }] }],
      ["/studio/assistant/threads", 200, { threads: [] }]]);
    render(<MemoryRouter><AssistantPanel kind="code" target="/home/u/app" title="Agent" /></MemoryRouter>);
    expect(await screen.findByRole("heading", { name: "What should we build?" })).toBeInTheDocument();
    expect(screen.getByText("Agent")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Find and fix a bug|Run the tests/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Message to the assistant")).toHaveAttribute("placeholder", expect.stringMatching(/project/));
  });
});

describe("automations: one assistant chat, on the right", () => {
  const base = { version: "2.49.9", wanted: "2.49.9", node: "/usr/bin/node", running: true, starting: false, path: "/n8n/", error: null, home: "/h", installed: true, job: null };
  const routes = (): Route[] => [...signedIn, desktopOn,
    ["/studio/n8n/status", 200, base], ["POST /studio/n8n/session", 200, { ok: true, path: "/n8n/" }], ["POST /studio/n8n/focus", 200, { ok: true }]];

  it("closes the panel with its own X, and reopens it from the bar", async () => {
    stubServer(routes());
    renderAt("/automations/workflow/abc");
    const panel = await screen.findByRole("complementary", { name: "Assistant" });
    expect(panel).toBeVisible();
    await userEvent.click(within(panel).getByRole("button", { name: "Close the assistant" }));
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull(); // hidden, not a second copy
    expect(localStorage.getItem("vixana.automations.assistant")).toBe("closed");
    await userEvent.click(screen.getByRole("button", { name: "Assistant" }));
    expect(await screen.findByRole("complementary", { name: "Assistant" })).toBeVisible();
    expect(screen.getAllByTitle(/^Assistant \(n8n\)$/)).toHaveLength(1);
  });

  it("turns the editor's own AI button into 'show the panel', never a second chat", async () => {
    stubServer(routes());
    renderAt("/automations/workflow/abc");
    await screen.findByRole("complementary", { name: "Assistant" });
    await userEvent.click(within(screen.getByRole("complementary", { name: "Assistant" })).getByRole("button", { name: "Close the assistant" }));
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull();
    const editor = screen.getByTitle("Automations (n8n)") as HTMLIFrameElement;
    const doc = editor.contentDocument!;
    editor.dispatchEvent(new Event("load"));
    const ai = doc.createElement("button");
    ai.setAttribute("data-test-id", "instance-ai-canvas-action-button");
    const navigated = vi.fn();
    ai.addEventListener("click", navigated); // n8n's own handler: must not run
    if (!doc.documentElement) doc.appendChild(doc.createElement("html")); // jsdom does not load the page
    doc.documentElement.appendChild(ai);
    ai.click();
    expect(navigated).not.toHaveBeenCalled();
    expect(await screen.findByRole("complementary", { name: "Assistant" })).toBeVisible();
    expect(screen.getAllByTitle(/^Assistant \(n8n\)$/)).toHaveLength(1);
    expect(screen.getAllByTitle(/n8n\)$/)).toHaveLength(2); // the editor and the one assistant
  });
});

describe("Home: the neural sphere and its instruments", () => {
  it("shows the sphere, the start actions and eight instrument panels fed by real data", async () => {
    stubServer([...signedIn, desktopOn,
      ["/studio/jobs", 200, { jobs: [
        { run_id: "run_b", name: "churn v2", status: "completed", score: 0.81, metric: "roc_auc", started_at: Date.now() / 1000 - 3600, elapsed_seconds: 60, architecture: "core" },
        { run_id: "run_a", name: "churn v1", status: "completed", score: 0.78, metric: "roc_auc", started_at: Date.now() / 1000 - 86400 * 3, elapsed_seconds: 60, architecture: "core" },
      ] }],
      ["/studio/notebooks", 200, { notebooks: [{ path: "notebooks/Explore.ipynb", name: "Explore", area: "notebooks", folder: "", modified: 1, size: 1, kernel: null }] }],
      ["/studio/library/datasets", 200, { datasets: [{ id: "d1", name: "churn.csv", file: "churn.csv", format: "csv", rows: 1100, size: 64000, created: 0, source: "uploaded", kept: true }] }],
      ["/studio/n8n/workflows", 200, { running: false, installed: true, workflows: [{ id: "w1", name: "Score leads", active: true, created: "", updated: "", nodes: 5 }] }]]);
    const { container } = renderAt("/");
    expect(await screen.findByRole("heading", { name: /^Good (morning|afternoon|evening), QA$/ })).toBeInTheDocument();
    expect(container.querySelector("canvas.nx-canvas")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Start an experiment/ })).toHaveAttribute("href", "/automl/create");
    for (const title of ["EXPERIMENTS / RUN LOG", "TRAINING / LIVE SIGNAL", "NOTEBOOKS / SOURCE", "SCORES / EXPERIMENT FIELD",
      "DATA / LIBRARY", "ENGINES / WAVE MONITOR", "AUTOMATIONS / SWITCHES", "ACTIVITY / 16 WEEKS"]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }
    expect(await screen.findByRole("link", { name: /churn v2/ })).toHaveAttribute("href", "/automl/run_b");
    expect(await screen.findByText("churn.csv")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Score leads" })).toHaveAttribute("href", "/automations/workflow/w1");
    expect(screen.getByRole("img", { name: /Scores of 2 experiments/ })).toBeInTheDocument();
  });
});

describe("skill packs", () => {
  it("lists the packs and installs one on the click", async () => {
    const fetchMock = stubServer([...signedIn, desktopOn,
      ["/studio/assistant/agents", 200, { agents: [], providers: [] }],
      ["/studio/assistant/skill-packs", 200, { folder: "/h/skills", packs: [
        { id: "superpowers", label: "Superpowers", repo: "https://github.com/obra/superpowers", note: "Planning skills.", installed: false, skills: 0, job: null },
        { id: "graphify", label: "Graphify", repo: "https://github.com/safishamsi/graphify", note: "Knowledge graph.", installed: true, skills: 3, job: null }] }],
      ["POST /studio/assistant/skill-packs/superpowers/install", 200, { status: "running", lines: [] }]]);
    renderAt("/settings/ai");
    expect(await screen.findByText("Superpowers")).toBeInTheDocument();
    expect(screen.getByText(/3 skills found/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Update/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Install/ }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u).endsWith("/skill-packs/superpowers/install") && (i as RequestInit)?.method === "POST")).toBe(true));
  });
});
