import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { RailProvider } from "./lib/rail";
import { SessionProvider } from "./lib/session";

// the spreadsheet (Univer) draws on a canvas; its own tests are in sheet.test.tsx
vi.mock("./lib/spreadsheet", () => ({ openSpreadsheet: vi.fn(async () => ({ read: () => [], dispose: () => undefined })) }));

const L = "/studio/library";
const C = `${L}/center`;

type Handler = (url: URL, init?: RequestInit) => unknown;

/** fetch stub: "METHOD /path" -> handler(url, init). Records every call. */
function stubServer(routes: Record<string, Handler | unknown>) {
  const calls: { method: string; path: string; query: URLSearchParams; body: unknown }[] = [];
  const fetchMock = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://x");
    const method = init?.method ?? "GET";
    const path = url.pathname.replace(/^\/api/, "");
    let body: unknown = null;
    if (typeof init?.body === "string") body = JSON.parse(init.body);
    else if (init?.body instanceof FormData) body = Object.fromEntries(Array.from(init.body.entries()).map(([k, v]) => [k, v instanceof File ? v.name : v]));
    calls.push({ method, path, query: url.searchParams, body });
    const hit = routes[`${method} ${path}`] ?? (method === "GET" ? routes[path] : undefined);
    if (hit === undefined) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    const out = typeof hit === "function" ? (hit as Handler)(url, init) : hit;
    return new Response(JSON.stringify(out), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

const qa = { id: "u1", email: "qa@vixana.test", display_name: "QA" };
const base = {
  "/auth/me": { user: qa, mode: "dev" },
  "/studio/engines": { engines: [] },
  "/studio/automations/status": { enabled: false, files_dir: null },
  [`${L}/datasets`]: { datasets: [] },
  [`${L}/models`]: { hf_tasks: [], models: [] },
  "/studio/notebooks": { notebooks: [] },
};

const usage = {
  objects: 3, size: 6144 + 2048, current_size: 6144, version_size: 2048, found: 1,
  by_type: [{ type: "csv", objects: 2, size: 4096, rows: 300 }, { type: "xlsx", objects: 1, size: 2048, rows: 120 }],
  by_bucket: [{ bucket: "main", name: "Library", objects: 1, size: 2048, rows: 120 }, { bucket: "patients", name: "Patients", objects: 2, size: 4096, rows: 300 }],
};
const overview = {
  buckets: [
    { id: "main", name: "Library", description: "", created: 0, folders: [], agents: null, objects: 1, size: 2048, virtual: false },
    { id: "patients", name: "Patients", description: "ward data", created: 1, folders: ["raw"], agents: ["claude-code"], objects: 2, size: 4096, virtual: false },
    { id: "found", name: "Made by Vixana", description: "", created: 0, folders: [], agents: null, objects: 1, size: 900, virtual: true },
  ],
  tree: [
    { bucket: "main", folders: [] },
    { bucket: "patients", folders: [{ path: "raw", name: "raw", objects: 1 }, { path: "raw/2024", name: "2024", objects: 1 }] },
    { bucket: "found", folders: [{ path: "run_a", name: "run_a", objects: 1 }] },
  ],
  usage, agents: ["claude-code", "codex", "antigravity", "opencode", "api"], share_hours: [1, 24, 0], event_kinds: ["created", "version"],
  lifecycle_sources: { experiment: "Copies of experiment data", prepared: "Prepared tables" }, main: "main", found: "found",
};
const obj = (o: Record<string, unknown>) => ({
  folder: "", size: 2048, created: 1700000000, updated: 1700000000, tags: [], note: "", protected: false, version: 1, versions: 1,
  quality: { complete_pct: 100, duplicates: 0, warnings: 0 }, origin: null, kept: true, source: "uploaded", format: "csv", rows: 100, ...o,
});
const sales = obj({ id: "sales-1", name: "sales.xlsx", bucket: "main", path: "main/sales.xlsx", format: "xlsx", rows: 120 });
const visits = obj({ id: "visits-1", name: "visits.csv", bucket: "patients", folder: "raw", path: "patients/raw/visits.csv", tags: ["ward-3"],
  quality: { complete_pct: 91.5, duplicates: 4, warnings: 2 }, version: 3, versions: 3 });
const lab = obj({ id: "lab-1", name: "lab.csv", bucket: "patients", folder: "raw/2024", path: "patients/raw/2024/lab.csv", rows: 200 });
const found = obj({ id: "found:run_a/customers.csv", name: "customers.csv", bucket: "found", folder: "run_a", path: "found/run_a/customers.csv", size: 900, kept: false, source: "experiment" });

const detail = {
  ...visits, note: "from the ward",
  profile: {
    rows: 100, columns_count: 3, missing_cells: 25, complete_pct: 91.5, duplicates: 4,
    warnings: ["4 duplicate rows.", "1 column misses more than 20% of values: score"],
    columns: [{ name: "id", type: "int64", kind: "number", missing: 0, missing_pct: 0, unique: 100, constant: false },
      { name: "score", type: "float64", kind: "number", missing: 25, missing_pct: 25, unique: 40, constant: false }],
  },
  version_list: [
    { n: 3, rows: 100, columns: 3, size: 2048, created: 1700000300, label: "prepared from x", current: true },
    { n: 2, rows: 98, columns: 3, size: 2000, created: 1700000200, label: "" },
    { n: 1, rows: 90, columns: 2, size: 1800, created: 1700000100, label: "" },
  ],
  shares: [],
};

const server = (extra: Record<string, Handler | unknown> = {}, objects: unknown[] = [sales, visits, lab, found]) => stubServer({
  ...base, [`${C}/overview`]: overview, [`${C}/objects`]: { objects }, ...extra,
});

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
});

describe("Data Center: the object browser", () => {
  it("filters the files by bucket and folder from one location menu", async () => {
    const calls = server();
    renderAt("/data");
    const where = await screen.findByRole("combobox", { name: "Location" });
    expect(await within(where).findByRole("option", { name: "Patients / raw / 2024" })).toBeInTheDocument();
    await userEvent.selectOptions(where, "patients|raw");
    await waitFor(() => expect(calls.some((c) => c.path === `${C}/objects` && c.query.get("bucket") === "patients" && c.query.get("folder") === "raw")).toBe(true));
    expect(screen.queryByRole("tab", { name: "Lifecycle" })).toBeNull(); // no admin tabs: the page is a file list
  });

  it("lists the files with their tags and rows, and opens one in the spreadsheet", async () => {
    server({ [`${L}/center/sheet`]: { ...visits, sheets: [{ name: "visits", rows: [["id"], [1]], formulas: {} }], formulas: false, multi_sheet: false, saves_as: null, truncated: false, editable: true } });
    renderAt("/data");
    const row = (await screen.findByRole("button", { name: "visits.csv" })).closest("tr")!;
    expect(row).toHaveTextContent("ward-3");
    expect(row).toHaveTextContent("100");
    await userEvent.click(within(row).getByRole("button", { name: "visits.csv" }));
    expect(await screen.findByTestId("spreadsheet")).toBeInTheDocument();
  });

  it("searches across every bucket and shows where each word matched", async () => {
    const calls = server({
      [`${C}/search`]: { results: [{ ...visits, matches: [{ in: "column", text: "score" }], score: 2 }] },
    });
    renderAt("/data");
    await screen.findByRole("button", { name: "sales.xlsx" });
    await userEvent.type(screen.getByRole("textbox", { name: "Search" }), "score");
    const hit = await screen.findByText(/column: score/);
    expect(hit.closest("tr")).toHaveTextContent("patients/raw/visits.csv");
    expect(screen.queryByRole("button", { name: "sales.xlsx" })).toBeNull();
    expect(calls.some((c) => c.path === `${C}/search` && c.query.get("q") === "score")).toBe(true);
  });

  it("moves several selected objects to a bucket and folder with one bulk call", async () => {
    const calls = server({ [`POST ${C}/bulk`]: { results: [{ id: "a", ok: true }], done: 2, failed: [] } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Select sales.xlsx" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Select visits.csv" }));
    expect(screen.getByRole("toolbar", { name: "Actions on the selection" })).toHaveTextContent("2 selected");
    await userEvent.click(screen.getByRole("button", { name: "Move to…" }));
    const dialog = await screen.findByRole("dialog", { name: /Move 2 objects/ });
    await userEvent.selectOptions(within(dialog).getByLabelText("Bucket"), "patients");
    await userEvent.type(within(dialog).getByPlaceholderText("raw/2024"), "archive");
    await userEvent.click(within(dialog).getByRole("button", { name: "Move here" }));
    await waitFor(() => expect(calls.find((c) => c.path === `${C}/bulk`)?.body).toEqual({
      ids: ["sales-1", "visits-1"], action: "move", bucket: "patients", folder: "archive",
    }));
  });

  it("offers Keep for found files and no bulk delete on them", async () => {
    server();
    renderAt("/data");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Select customers.csv" }));
    const bar = screen.getByRole("toolbar", { name: "Actions on the selection" });
    expect(within(bar).getByRole("button", { name: /Keep in a bucket/ })).toBeInTheDocument();
    expect(within(bar).queryByRole("button", { name: /Delete/ })).toBeNull();
  });

  it("uploads dropped files into the bucket and folder being viewed", async () => {
    const calls = server({ [`POST ${C}/upload`]: { added: [{ ...lab, versioned: true }] } });
    renderAt("/data");
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Location" }), "patients|raw");
    const file = new File(["a,b\n1,2\n"], "new.csv", { type: "text/csv" });
    const region = screen.getByRole("region", { name: "Files" });
    const dt = { files: [file], items: undefined } as unknown as DataTransfer;
    const drop = new Event("drop", { bubbles: true, cancelable: true });
    Object.assign(drop, { dataTransfer: dt });
    region.dispatchEvent(drop);
    await waitFor(() => expect(calls.some((c) => c.path === `${C}/upload`)).toBe(true));
    const up = calls.find((c) => c.path === `${C}/upload`)!;
    expect(up.body).toMatchObject({ bucket: "patients", folder: "raw", files: "new.csv" });
  });

  it("creates a bucket", async () => {
    const calls = server({ [`POST ${C}/buckets`]: { id: "lab", name: "Lab", description: "", created: 2, folders: [], agents: null, objects: 0, size: 0, virtual: false } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: /New bucket/ }));
    await userEvent.type(await screen.findByPlaceholderText("e.g. Patients"), "Lab");
    await userEvent.click(screen.getByRole("button", { name: "Create bucket" }));
    await waitFor(() => expect(calls.find((c) => c.path === `${C}/buckets`)?.body).toMatchObject({ name: "Lab" }));
  });

  it("limits a bucket to the agents that are ticked", async () => {
    const calls = server({ [`PUT ${C}/buckets/patients/access`]: { id: "patients" }, [`PATCH ${C}/buckets/patients`]: { id: "patients" } });
    renderAt("/data");
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Location" }), "patients");
    await userEvent.click(await screen.findByRole("button", { name: "Settings for Patients" }));
    const dialog = await screen.findByRole("dialog", { name: /Bucket: Patients/ });
    expect(within(dialog).getByRole("checkbox", { name: "claude-code" })).toBeChecked(); // from the bucket's list
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "codex" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.path === `${C}/buckets/patients/access`)?.body).toEqual({ agents: ["claude-code", "codex"] }));
  });
});

describe("Data Center: the detail drawer", () => {
  const withDetail = (extra: Record<string, Handler | unknown> = {}) => server({ [`${C}/object`]: detail, ...extra });

  it("shows the quality profile and warnings of an object", async () => {
    withDetail();
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of visits.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for visits.csv" });
    expect(within(drawer).getByText("4 duplicate rows.")).toBeInTheDocument();
    expect(within(drawer).getByText(/misses more than 20%/)).toBeInTheDocument();
    expect(within(drawer).getByText("91.5%")).toBeInTheDocument();
    const score = within(drawer).getByRole("cell", { name: "score" }).closest("tr")!;
    expect(score).toHaveTextContent("25%");
  });

  it("adds a tag and saves a note", async () => {
    const calls = withDetail({ [`PATCH ${C}/object`]: { ...visits } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of visits.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for visits.csv" });
    await userEvent.type(within(drawer).getByRole("textbox", { name: "Add a tag" }), "clinical{Enter}");
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ tags: ["ward-3", "clinical"] }));
    const note = within(drawer).getByRole("textbox", { name: "Note" });
    await userEvent.clear(note);
    await userEvent.type(note, "checked by Sara");
    await userEvent.click(within(drawer).getByRole("button", { name: "Save note" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH").pop()?.body).toEqual({ note: "checked by Sara" }));
  });

  it("lists versions, compares one with the current, and restores one", async () => {
    const diff = {
      id: "visits-1", old: 1, new: 3, rows: { old: 90, new: 100, change: 10 },
      columns: { added: ["score"], removed: [], retyped: [{ name: "id", old: "int64", new: "float64" }], old: 2, new: 3 },
      values: { on_columns: 2, rows_only_in_old: 3, rows_only_in_new: 13, identical: false },
    };
    const calls = withDetail({ [`${C}/versions/diff`]: diff, [`POST ${C}/versions/restore`]: { ...visits, version: 4 } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of visits.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for visits.csv" });
    await userEvent.click(within(drawer).getByRole("tab", { name: /Versions 3/ }));
    expect(within(drawer).getByText("Version 3").closest("li")).toHaveTextContent("Current");
    await userEvent.click(within(drawer).getByRole("button", { name: "Compare version 1 with the current one" }));
    const shown = await within(drawer).findByLabelText("Changes from version 1 to version 3");
    expect(shown).toHaveTextContent("Rows: 90 → 100 (+10)");
    expect(shown).toHaveTextContent("Added:");
    expect(shown).toHaveTextContent("Type of id: int64 → float64");
    expect(calls.find((c) => c.path === `${C}/versions/diff`)?.query.get("a")).toBe("1");
    await userEvent.click(within(drawer).getByRole("button", { name: "Restore version 2" }));
    await userEvent.click(await screen.findByRole("button", { name: "Restore", hidden: true })); // the confirmation
    await waitFor(() => expect(calls.some((c) => c.path === `${C}/versions/restore` && c.query.get("n") === "2")).toBe(true));
  });

  it("makes a share link that works on this computer only, and stops it", async () => {
    const share = { key: "abcd1234abcd1234", id: "visits-1", name: "visits.csv", version: null, label: "", created: 1700000000, expires: 1700090000, uses: 0 };
    const calls = withDetail({
      [`POST ${C}/shares`]: { token: "tok", path: "/api/studio/library/share/tok", share },
      [`DELETE ${C}/shares/abcd1234abcd1234`]: { revoked: true },
    });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of visits.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for visits.csv" });
    await userEvent.click(within(drawer).getByRole("tab", { name: "Share" }));
    expect(within(drawer).getByText(/opens only on this computer/)).toBeInTheDocument();
    await userEvent.selectOptions(within(drawer).getByLabelText("How long the link lasts"), "1");
    await userEvent.click(within(drawer).getByRole("button", { name: "Make a link" }));
    const link = (await within(drawer).findByLabelText("Share link")) as HTMLInputElement;
    expect(link.value).toMatch(/\/api\/studio\/library\/share\/tok$/);
    expect(calls.find((c) => c.method === "POST" && c.path === `${C}/shares`)?.body).toEqual({ id: "visits-1", hours: 1 });
  });

  it("deletes an object after asking, and never offers it for found files", async () => {
    const calls = withDetail({ [`DELETE ${L}/datasets`]: { deleted: true } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of visits.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for visits.csv" });
    await userEvent.click(within(drawer).getByRole("button", { name: "Delete visits.csv" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete", hidden: true })); // the confirmation (jsdom has no showModal)
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.query.get("id") === "visits-1")).toBe(true));
  });

  it("offers Keep, not Delete, for a file Vixana made", async () => {
    withDetail({ [`${C}/object`]: { ...detail, ...found, version_list: [], shares: [] } });
    renderAt("/data");
    await userEvent.click(await screen.findByRole("button", { name: "Details of customers.csv" }));
    const drawer = await screen.findByRole("complementary", { name: "Details for customers.csv" });
    expect(within(drawer).getByRole("button", { name: /Keep/ })).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: /Delete/ })).toBeNull();
    expect(within(drawer).queryByRole("tab", { name: /Versions/ })).toBeNull();
  });
});
