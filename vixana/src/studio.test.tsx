import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SessionProvider } from "./lib/session";
import { inferColumnType, parseCsv } from "./lib/format";
import { Leaderboard } from "./pages/JobDetail";
import { JobsTable } from "./components/JobsTable";
import type { JobSummary } from "./lib/api";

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

describe("studio shell", () => {
  it("sends signed-out users to the login page", () => {
    renderAt("/automl");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in and shows the home page with applications and workflows", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: "u1", email: "qa@vixana.test", display_name: "QA" })));
    vi.stubGlobal("fetch", fetchMock);
    renderAt("/login");
    await userEvent.type(screen.getByLabelText("Email"), "qa@vixana.test");
    await userEvent.type(screen.getByLabelText("Password"), "secret-pass");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Home" })).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith("/api/auth/signin", expect.objectContaining({ method: "POST" }));
    expect(screen.getAllByRole("link", { name: /JupyterLab/ })[0]).toHaveAttribute("href", "/jupyterlab");
    expect(screen.getByText("Prebuilt and automated solutions")).toBeInTheDocument();
    expect(screen.getByText("Workflows and tasks")).toBeInTheDocument();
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
    expect(screen.getByText("Core V5.7")).toBeInTheDocument();
    expect(screen.getByText("Binary classification")).toBeInTheDocument();
    expect(screen.getByText("4m 50s")).toBeInTheDocument();
  });
});
