import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { RailProvider } from "./lib/rail";
import { SessionProvider } from "./lib/session";

// Univer draws the grid on a canvas: it is replaced here, and checked in a real browser
const grid = vi.hoisted(() => ({
  change: () => undefined as void,
  sheets: [] as unknown[],
  opened: [] as unknown[],
  disposed: 0,
}));
vi.mock("./lib/spreadsheet", () => ({
  openSpreadsheet: vi.fn(async (_host: HTMLElement, sheets: unknown[], opts: { onChange: () => void }) => {
    grid.opened.push(sheets);
    grid.change = opts.onChange;
    return { read: () => grid.sheets, dispose: () => { grid.disposed += 1; } };
  }),
}));

const L = "/studio/library/center";
const book = (over: Record<string, unknown> = {}) => ({
  id: "parts-1", name: "parts.csv", bucket: "main", folder: "", path: "main/parts.csv", format: "csv", size: 40, rows: 3, kept: true, source: "uploaded",
  tags: [], note: "", protected: false, version: 1, versions: 1, quality: null, formulas: false, multi_sheet: false, saves_as: null,
  truncated: false, editable: true,
  sheets: [{ name: "parts", rows: [["name", "qty"], ["bolt", 3]], formulas: {} }], ...over,
});

type Call = { method: string; path: string; query: URLSearchParams; body: unknown };
function stub(routes: Record<string, unknown | ((c: Call) => unknown)>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://x");
    const method = init?.method ?? "GET";
    const path = url.pathname.replace(/^\/api/, "");
    const call = { method, path, query: url.searchParams, body: typeof init?.body === "string" ? JSON.parse(init.body) : null };
    calls.push(call);
    const hit = routes[`${method} ${path}`] ?? (method === "GET" ? routes[path] : undefined);
    if (hit === undefined) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(typeof hit === "function" ? (hit as (c: Call) => unknown)(call) : hit), { status: 200 });
  }));
  return calls;
}
const base = {
  "/auth/me": { user: { id: "u1", email: "qa@vixana.test", display_name: "QA" }, mode: "dev" },
  "/studio/engines": { engines: [] }, "/studio/automations/status": { enabled: false, files_dir: null },
};
const renderAt = (path: string) => render(
  <SessionProvider><MemoryRouter initialEntries={[path]}><RailProvider><App /></RailProvider></MemoryRouter></SessionProvider>,
);

beforeEach(() => { grid.sheets = []; grid.opened = []; grid.disposed = 0; });
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe("the spreadsheet page", () => {
  it("opens a file with its sheets, and Save stays off until something is edited", async () => {
    stub({ ...base, [`${L}/sheet`]: book() });
    renderAt("/data/edit?id=parts-1");
    expect(await screen.findByText("parts.csv")).toBeInTheDocument();
    await waitFor(() => expect(grid.opened).toHaveLength(1));
    expect((grid.opened[0] as { name: string }[])[0].name).toBe("parts");
    expect(screen.getByRole("button", { name: /^Save$/ })).toBeDisabled();
    expect(screen.getByText(/formula is saved as its result/)).toBeInTheDocument(); // CSV holds values only
    expect(screen.getByRole("link", { name: "Cleaning steps" })).toHaveAttribute("href", expect.stringContaining("/data/prepare?id=parts-1"));
  });

  it("saves the edited sheets as the next version of the same file", async () => {
    const edited = [{ name: "parts", rows: [["name", "qty"], ["bolt", 4]], formulas: {}, source: "parts" }];
    const calls = stub({ ...base, [`${L}/sheet`]: book(), [`PUT ${L}/sheet`]: { id: "parts-1", name: "parts.csv", version: 2 } });
    renderAt("/data/edit?id=parts-1");
    await waitFor(() => expect(grid.opened).toHaveLength(1));
    grid.sheets = edited;
    grid.change();
    expect(await screen.findByText("Unsaved changes")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Save$/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ sheets: edited, mode: "version", name: "", base_version: 1 });
    await waitFor(() => expect(screen.queryByText("Unsaved changes")).toBeNull());
  });

  it("shows the server's refusal when someone saved a newer version", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
      const path = new URL(String(input), "http://x").pathname.replace(/^\/api/, "");
      if (path === `${L}/sheet` && init?.method === "PUT") return new Response(JSON.stringify({ detail: "someone saved a newer version while this was open" }), { status: 400 });
      if (path === `${L}/sheet`) return new Response(JSON.stringify(book()));
      return new Response(JSON.stringify((base as Record<string, unknown>)[path] ?? {}), { status: (base as Record<string, unknown>)[path] ? 200 : 404 });
    }));
    renderAt("/data/edit?id=parts-1");
    await waitFor(() => expect(grid.opened).toHaveLength(1));
    grid.change();
    await userEvent.click(await screen.findByRole("button", { name: /^Save$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("newer version");
  });

  it("opens a file Vixana wrote read-only: only Save as new file is offered", async () => {
    stub({ ...base, [`${L}/sheet`]: book({ editable: false, kept: false, id: "found:run_a/d.csv", name: "d.csv" }) });
    renderAt("/data/edit?id=found:run_a/d.csv");
    expect(await screen.findByText(/save a copy to edit it/)).toBeInTheDocument();
    grid.change();
    expect(screen.getByRole("button", { name: /^Save$/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save as new file" })).toBeEnabled();
  });

  it("a file too large to hold opens read only with a note", async () => {
    stub({ ...base, [`${L}/sheet`]: book({ truncated: true }) });
    renderAt("/data/edit?id=parts-1");
    expect(await screen.findByText(/larger than the editor holds/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save as new file" })).toBeDisabled();
  });

  it("an old .xls saves as a new .xlsx and shows several sheets", async () => {
    stub({ ...base, [`${L}/sheet`]: book({ format: "xls", name: "old.xls", multi_sheet: true, saves_as: ".xlsx", formulas: false,
      sheets: [{ name: "A", rows: [["x"]], formulas: {} }, { name: "B", rows: [["y"]], formulas: {} }] }) });
    renderAt("/data/edit?id=parts-1");
    await waitFor(() => expect(grid.opened).toHaveLength(1));
    expect(grid.opened[0] as unknown[]).toHaveLength(2);
    grid.change();
    expect(screen.getByRole("button", { name: /^Save$/ })).toBeDisabled(); // an .xls cannot be saved in place
    expect(within(document.body).getByRole("button", { name: "Save as new file" })).toBeEnabled();
  });
});
