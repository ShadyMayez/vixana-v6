import type { ComparisonRow } from "./lib/api";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SessionProvider } from "./lib/session";
import { inferColumnType, parseCsv } from "./lib/format";
import { Leaderboard, comparisonPlan, finishedEarly, headline } from "./pages/JobDetail";
import { JobsTable } from "./components/JobsTable";
import type { JobDetail, JobSummary } from "./lib/api";
import { appendOutput, applyCarriageReturns, fromDoc, safeHtml, stripAnsi, toDoc } from "./lib/nb";
import { OutputFrame } from "./components/OutputFrame";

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

describe("csv helpers", () => {
  it("parses quoted fields and counts rows", () => {
    const out = parseCsv('a,b\n1,"x, y"\n2,"say ""hi"""\r\n3,z\n');
    expect(out.header).toEqual(["a", "b"]);
    expect(out.rows[0]).toEqual(["1", "x, y"]);
    expect(out.rows[1]).toEqual(["2", 'say "hi"']);
    expect(out.rowCount).toBe(3);
  });

  it("detects column types", () => {
    expect(inferColumnType(["1", "2.5", ""])).toBe("Numerical");
    expect(inferColumnType(["2021-01-02", "2022-03-04"])).toBe("Datetime");
    expect(inferColumnType(["red", "blue"])).toBe("Categorical");
    expect(inferColumnType(["a long free text value", "another long text here"])).toBe("Text");
  });
});

type Route = [string, number, unknown];

/** fetch stub answering by path; unknown paths fail with 404. */
function stubServer(routes: Route[]) {
  const fetchMock = vi.fn(async (url: string) => {
    const hit = routes.find(([path]) => url.startsWith(`/api${path}`));
    if (!hit) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(hit[2]), { status: hit[1] });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const devConfig = { mode: "dev", google: false, browser_signin: false, dev_signin: true, client_ids: [], web_client_id: "", restricted: false };
const qa = { id: "u1", email: "qa@vixana.test", display_name: "QA" };

describe("studio shell", () => {
  it("sends signed-out users to the Google sign-in page", async () => {
    stubServer([["/auth/me", 401, { detail: "Sign in required" }], ["/auth/config", 200, { ...devConfig, mode: "google", dev_signin: false, browser_signin: true, google: true }]]);
    renderAt("/automl");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /Sign in with Google/ })).toBeEnabled());
    expect(screen.queryByRole("button", { name: /Local test sign-in/ })).toBeNull();
  });

  it("disables Google sign-in when the server has no client", async () => {
    stubServer([["/auth/me", 401, {}], ["/auth/config", 200, devConfig]]);
    renderAt("/login");
    await waitFor(() => expect(screen.getByText(/not set up/)).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Sign in with Google/ })).toBeDisabled();
  });

  it("signs in with the local test sign-in and shows the home page", async () => {
    const fetchMock = stubServer([
      ["/auth/me", 401, {}],
      ["/auth/config", 200, devConfig],
      ["/auth/dev", 200, { token: "vx_t", user: qa, expires_at: 0 }],
    ]);
    renderAt("/login");
    await userEvent.click(await screen.findByRole("button", { name: /Local test sign-in/ }));
    await waitFor(() => expect(screen.getByRole("heading", { name: /^Good (morning|afternoon|evening), QA$/ })).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith("/api/auth/dev", expect.objectContaining({ method: "POST", credentials: "include" }));
    expect(screen.getByRole("link", { name: "Notebooks" })).toHaveAttribute("href", "/notebooks");
    expect(screen.getByRole("link", { name: /Start an experiment/ })).toHaveAttribute("href", "/automl/create");
    expect(screen.queryByText(/JupyterLab/)).toBeNull();
  });

  it("restores the session from the server cookie", async () => {
    stubServer([["/auth/me", 200, { user: qa, mode: "google" }]]);
    renderAt("/");
    await waitFor(() => expect(screen.getByRole("heading", { name: /^Good (morning|afternoon|evening), QA$/ })).toBeInTheDocument());
  });

  it("signs in through the desktop bridge", async () => {
    const invoke = vi.fn(async () => ({ id_token: "google-id-token" }));
    (window as unknown as { __TAURI__?: unknown }).__TAURI__ = { core: { invoke } };
    const fetchMock = stubServer([
      ["/auth/me", 401, {}],
      ["/auth/config", 200, { ...devConfig, mode: "google", google: true, dev_signin: false }],
      ["/auth/google", 200, { token: "vx_d", user: qa, expires_at: 0 }],
    ]);
    try {
      renderAt("/login");
      await userEvent.click(await screen.findByRole("button", { name: /Sign in with Google/ }));
      await waitFor(() => expect(screen.getByRole("heading", { name: /^Good (morning|afternoon|evening), QA$/ })).toBeInTheDocument());
      expect(invoke).toHaveBeenCalledWith("google_sign_in");
      const call = fetchMock.mock.calls.find(([u]) => u === "/api/auth/google") as unknown as [string, RequestInit];
      expect(JSON.parse(call[1].body as string)).toEqual({ id_token: "google-id-token", client: "desktop" });
    } finally {
      delete (window as unknown as { __TAURI__?: unknown }).__TAURI__;
    }
  });
});

describe("AutoML views", () => {
  it("renders the leaderboard with weights and skipped candidates", () => {
    render(
      <Leaderboard
        metric="roc_auc"
        rows={[
          { model: "catboost", status: "COMPLETED", cv_score: 0.981, ensemble_weight: 0.6, final_mode: "bag", cv_repeats: 1, seconds: 12, note: "" },
          { model: "lightgbm", status: "COMPLETED", cv_score: 0.975, ensemble_weight: 0.4, final_mode: "bag", cv_repeats: 1, seconds: 4, note: "" },
          { model: "knn", status: "NOT_RUN", cv_score: null, ensemble_weight: 0, final_mode: null, cv_repeats: 0, seconds: 0, note: "SCREEN_SKIPPED" },
        ]}
      />,
    );
    expect(screen.getByText("catboost")).toBeInTheDocument();
    expect(screen.getByText("0.9810")).toBeInTheDocument();
    expect(screen.getByText("Top weight")).toBeInTheDocument();
    expect(screen.getByText(/1 candidate\(s\) skipped/)).toBeInTheDocument();
  });

  it("lists jobs with method and objective", () => {
    const job: JobSummary = {
      run_id: "run_1", name: "churn-test", status: "completed", stage: "completed", architecture: "core_v5_7",
      target: "churn", dataset: "churn.csv", task_type: "BINARY", metric: "roc_auc", score: 0.91234,
      budget_minutes: 5, started_at: 1_700_000_000, elapsed_seconds: 290, error: null, live: true,
    };
    render(<MemoryRouter><JobsTable jobs={[job]} empty="none" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "churn-test" })).toHaveAttribute("href", "/automl/run_1");
    expect(screen.getByText("Core V5.7.1")).toBeInTheDocument();
    expect(screen.getByText("Binary classification")).toBeInTheDocument();
    expect(screen.getByText("4m 50s")).toBeInTheDocument();
  });

  it("explains a run that finished well inside its budget", () => {
    const base = { status: "completed", budget_minutes: 5, elapsed_seconds: 290, core_v5_7: null } as unknown as JobDetail;
    expect(finishedEarly(base)).toBe(false);
    expect(finishedEarly({ ...base, elapsed_seconds: 120 })).toBe(true);
    expect(finishedEarly({ ...base, status: "running", elapsed_seconds: 120 })).toBe(false);
    expect(finishedEarly({ ...base, budget_minutes: null, elapsed_seconds: 120 })).toBe(false);
  });

  it("headlines the cross-validated comparison score, not the in-sample ensemble score", () => {
    const core = { metric_id: "roc_auc", oof_metrics: { roc_auc: 0.95 }, ensemble_selection_score: 0.95 };
    const vix = { system: "core_v5_7", label: "Vixana", status: "COMPLETED", primary: 0.91 } as ComparisonRow;
    const job = { status: "completed", core_v5_7: core, comparison: { folds: 5, results: [vix] } } as unknown as JobDetail;
    expect(headline(job).value).toBe(0.91);
    expect(headline({ ...job, comparison: null }).value).toBe(0.95);
    expect(headline({ ...job, comparison: null }).note).toMatch(/optimistic/);
  });

  it("tells how long a comparison takes and where it is", () => {
    const rows = [
      { system: "core_v5_7", label: "Vixana", status: "COMPLETED" },
      { system: "flaml270", label: "FLAML", status: "RUNNING", progress: "fold 2 of 5" },
    ] as ComparisonRow[];
    const job = { status: "running", budget_minutes: 1, compare_systems: ["flaml270"],
                  comparison: { folds: 5, budget_seconds: 60, results: rows } } as unknown as JobDetail;
    const text = comparisonPlan(job) ?? "";
    expect(text).toContain("11m 0s");
    expect(text).toContain("FLAML, fold 2 of 5");
    expect(comparisonPlan({ ...job, status: "completed" })).toBeNull();
  });
});

describe("AutoML comparison", () => {
  it("select all picks every installed comparator and skips missing ones", async () => {
    const { CompareSystems } = await import("./pages/CreateExperiment");
    const onChange = vi.fn();
    render(
      <CompareSystems
        minutes={5}
        selected={[]}
        onChange={onChange}
        systems={[
          { system: "core_v5_7", label: "Vixana Core V5.7.1", installed: true, license: "Vixana", vixana: true },
          { system: "autogluon163", label: "AutoGluon 1.6.3", installed: true, license: "Apache-2.0", vixana: false },
          { system: "h2o", label: "H2O AutoML 3.46", installed: false, license: "Apache-2.0", vixana: false },
          { system: "flaml270", label: "FLAML 2.7.0", installed: true, license: "MIT", vixana: false },
        ]}
      />,
    );
    expect(screen.getByLabelText("H2O AutoML 3.46")).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Select all" }));
    expect(onChange).toHaveBeenCalledWith(["autogluon163", "flaml270"]);
  });

  it("offers the CPU and GPU engines and explains why the GPU one is unavailable", async () => {
    const { TrainingMethods } = await import("./pages/CreateExperiment");
    const onSelect = vi.fn();
    const { rerender } = render(
      <TrainingMethods
        selected="core_v5_7"
        onSelect={onSelect}
        methods={[
          { architecture: "core_v5_7", selectable: true },
          { architecture: "g_final", selectable: false, reason: "the GPU is in use by another process: pid 42 (900 MiB)" },
        ]}
      />,
    );
    expect(screen.getByText("Vixana Core V5.7.1 · CPU")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /G-final · GPU/ })).toBeDisabled();
    expect(screen.getByTestId("reason-g_final")).toHaveTextContent("the GPU is in use by another process");
    rerender(
      <TrainingMethods
        selected="core_v5_7"
        onSelect={onSelect}
        methods={[
          { architecture: "core_v5_7", selectable: true },
          { architecture: "g_final", selectable: true, reason: "" },
        ]}
      />,
    );
    await userEvent.click(screen.getByRole("radio", { name: /G-final · GPU/ }));
    expect(onSelect).toHaveBeenCalledWith("g_final");
    expect(screen.getByText("Most accurate")).toBeInTheDocument();
  });

  const finishedRows = (vixanaVerdict: "top" | "tied" | "behind", agVerdict: "top" | "tied" | "behind"): ComparisonRow[] => [
    { system: "autogluon163", label: "AutoGluon 1.6.3", status: "COMPLETED" as const, metrics: { log_loss: 0.12, accuracy: 0.97 }, primary: 0.12, seconds: 70, error: "", rank: 2,
      verdict: agVerdict, gap: 0.07, gap_low: agVerdict === "behind" ? 0.02 : -0.01, gap_high: 0.11, own_validation: 0.08 },
    { system: "core_v5_7", label: "Vixana Core V5.7.1", status: "COMPLETED" as const, metrics: { log_loss: 0.05, accuracy: 1 }, primary: 0.05, seconds: 55, error: "", rank: 1,
      verdict: vixanaVerdict, gap: 0, gap_low: 0, gap_high: 0, own_validation: 0.06 },
    { system: "h2o", label: "H2O AutoML 3.46", status: "FAILED" as const, metrics: {} as Record<string, number>, primary: null, seconds: 3, error: "java missing", rank: null },
  ];
  const base = { task_type: "MULTICLASS", metric_id: "log_loss", higher_is_better: false, protocol: "One seeded split",
    train_rows: 142, holdout_rows: 36, budget_seconds: 60 };

  it("ranks systems by the held-out metric and marks the best only when the win is beyond noise", async () => {
    const { ComparisonTable } = await import("./pages/JobDetail");
    render(<ComparisonTable comparison={{ ...base, results: finishedRows("top", "behind"),
      significance: { top: "core_v5_7", winner: "core_v5_7" } }} />);
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Vixana Core V5.7.1");
    expect(rows[0]).toHaveTextContent("Best");
    expect(rows[1]).toHaveTextContent("AutoGluon 1.6.3");
    expect(rows[1]).toHaveTextContent("Behind");
    expect(rows[1]).toHaveTextContent("0.08"); // its own validation on the training rows
    expect(rows[2]).toHaveTextContent("java missing");
    expect(screen.getByText(/wins on these 36 held-out rows/)).toBeInTheDocument();
    expect(screen.getByText(/use a 0.5 cut-off; ROC AUC does not/)).toBeInTheDocument();
  });

  it("says top score, not a clear win, when the top system is tied", async () => {
    const { ComparisonTable } = await import("./pages/JobDetail");
    render(<ComparisonTable comparison={{ ...base, results: finishedRows("top", "tied"),
      significance: { top: "core_v5_7", winner: null, systems: {
        core_v5_7: { gap: 0, low: 0, high: 0, verdict: "top" }, autogluon163: { gap: 0.07, low: -0.01, high: 0.11, verdict: "tied" } },
        labels: { core_v5_7: "Vixana Core V5.7.1", autogluon163: "AutoGluon 1.6.3" } } }} />);
    expect(screen.queryByText("Best")).not.toBeInTheDocument();
    expect(screen.getByText("Top score, not a clear win")).toBeInTheDocument();
    expect(screen.getByText(/No clear winner on these 36 rows: AutoGluon 1.6.3 is within noise/)).toBeInTheDocument();
    expect(screen.getByText("Tied")).toBeInTheDocument();
  });

  it("never shows Best for an old comparison without the noise check", async () => {
    const { ComparisonTable } = await import("./pages/JobDetail");
    const old = finishedRows("top", "behind").map(({ verdict, gap, gap_low, gap_high, own_validation, ...r }) => r);
    render(<ComparisonTable comparison={{ ...base, results: old }} />);
    expect(screen.queryByText("Best")).not.toBeInTheDocument();
    expect(screen.getByText("Top score")).toBeInTheDocument();
    expect(screen.getByText(/made before the noise check; re-run the comparison/)).toBeInTheDocument();
  });
});

describe("AutoML comparison by cross-validation", () => {
  it("names the folds, scores all rows and shows fold progress", async () => {
    const { ComparisonTable } = await import("./pages/JobDetail");
    render(
      <ComparisonTable
        comparison={{
          task_type: "BINARY", metric_id: "roc_auc", higher_is_better: true, folds: 5,
          protocol: "5-fold cross-validation on all 1100 rows", train_rows: 880, holdout_rows: 1100, budget_seconds: 60,
          results: [
            { system: "core_v5_7", label: "Vixana Core V5.7.1", status: "COMPLETED", metrics: { roc_auc: 0.776 }, primary: 0.776, seconds: 40, error: "", rank: 1 },
            { system: "autogluon163", label: "AutoGluon 1.6.3", status: "RUNNING", metrics: {}, primary: null, seconds: null, error: "", rank: null, progress: "fold 2 of 5" },
          ],
        }}
      />,
    );
    expect(screen.getByText(/5-fold ROC AUC/)).toBeInTheDocument();
    expect(screen.getByText("Time per fit")).toBeInTheDocument();
    expect(screen.getByText(/fold 2 of 5/)).toBeInTheDocument();
    expect(screen.queryByText("Best")).not.toBeInTheDocument();
  });
});

describe("AutoML comparison while running", () => {
  it("shows no rank or best badge until every system has finished", async () => {
    const { ComparisonTable } = await import("./pages/JobDetail");
    render(
      <ComparisonTable
        comparison={{
          task_type: "MULTICLASS", metric_id: "log_loss", higher_is_better: false, protocol: "One seeded split",
          train_rows: 40, holdout_rows: 10, budget_seconds: 300,
          results: [
            { system: "core_v5_7", label: "Vixana Core V5.7.1", status: "COMPLETED", metrics: { log_loss: 1.85 }, primary: 1.85, seconds: 86, error: "", rank: 1 },
            { system: "autogluon163", label: "AutoGluon 1.6.3", status: "RUNNING", metrics: {}, primary: null, seconds: null, error: "", rank: null },
            { system: "h2o", label: "H2O AutoML 3.46", status: "PENDING", metrics: {}, primary: null, seconds: null, error: "", rank: null },
          ],
        }}
      />,
    );
    expect(screen.queryByText("Best")).not.toBeInTheDocument();
    expect(screen.getByText(/1 of 3 systems finished/)).toBeInTheDocument();
    expect(screen.getAllByRole("row")[1]).not.toHaveTextContent(/^1/);
  });
});

describe("notebook helpers", () => {
  it("reads nbformat cells and writes them back with ids", () => {
    const doc = {
      nbformat: 4,
      nbformat_minor: 4,
      metadata: { kernelspec: { name: "python3" } },
      cells: [
        { cell_type: "markdown" as const, source: ["# Title\n", "text"], metadata: {} },
        { cell_type: "code" as const, source: "x = 1", metadata: {}, outputs: [{ output_type: "stream" as const, name: "stdout", text: ["a", "b"] }], execution_count: 3 },
      ],
    };
    const cells = fromDoc(doc);
    expect(cells[0].source).toBe("# Title\ntext");
    expect(cells[1].outputs[0].text).toBe("ab");
    const back = toDoc(cells, doc);
    expect(back.nbformat_minor).toBe(5);
    expect(back.cells.every((c) => typeof c.id === "string" && c.id.length > 0)).toBe(true);
    expect(back.cells[0]).not.toHaveProperty("outputs");
    expect(back.cells[1].execution_count).toBe(3);
  });

  it("joins consecutive stream output and cleans terminal codes", () => {
    let outs = appendOutput([], { output_type: "stream", name: "stdout", text: "a" });
    outs = appendOutput(outs, { output_type: "stream", name: "stdout", text: "b" });
    outs = appendOutput(outs, { output_type: "stream", name: "stderr", text: "c" });
    expect(outs.map((o) => o.text)).toEqual(["ab", "c"]);
    expect(stripAnsi("\u001b[31mred\u001b[0m")).toBe("red");
    expect(applyCarriageReturns("10%\r50%\r100%\ndone")).toBe("100%\ndone");
  });

  it("removes scripts from rich output", () => {
    const html = safeHtml('<table><tr><td>1</td></tr></table><script>alert(1)</script><img src=x onerror="alert(1)">');
    expect(html).toContain("<td>1</td>");
    expect(html).not.toContain("script");
    expect(html).not.toContain("onerror");
  });
});

describe("notebooks page", () => {
  it("lists my notebooks and the ones experiments wrote", async () => {
    stubServer([
      ["/auth/me", 200, { user: qa, mode: "google" }],
      ["/studio/notebooks", 200, { notebooks: [
        { path: "notebooks/Churn.ipynb", name: "Churn", area: "notebooks", folder: "", modified: 1, size: 10, kernel: "idle" },
        { path: "jobs/run_1/setup.ipynb", name: "setup", area: "jobs", folder: "run_1", modified: 1, size: 10, kernel: null },
      ] }],
      ["/studio/engines", 200, { engines: [] }],
    ]);
    renderAt("/notebooks");
    expect(await screen.findByRole("link", { name: /Churn/ })).toHaveAttribute("href", "/notebooks/notebooks/Churn.ipynb");
    expect(screen.getByText("From experiments")).toBeInTheDocument();
    expect(screen.getByText("run_1")).toBeInTheDocument();
  });
});

describe("notebook output frame", () => {
  it("renders rich output in a sandbox without same-origin access", () => {
    const { container } = render(<OutputFrame html="<table><tr><td>1</td></tr></table>" />);
    const frame = container.querySelector("iframe")!;
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    expect(frame.getAttribute("srcdoc")).toContain("<td>1</td>");
  });
});
