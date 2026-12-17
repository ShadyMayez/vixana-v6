import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { AgentPicker } from "./components/AgentPicker";
import { hookEditor } from "./lib/vscodeFrame";
import { RailProvider } from "./lib/rail";
import { SessionProvider } from "./lib/session";

const agent = (id: string, label: string, available = true) => ({ id, label, kind: "claude" as const, available, path: "/x", note: "" });
const provider = { id: "ollama", label: "Ollama", kind: "openai" as const, base_url: "", model: "llama3", needs_key: false, key_set: false, key_tail: "",
  key_hint: "", keys_url: "", custom_url: false, ready: true };

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe("the agent picker", () => {
  it("is one menu: agents on this computer, API providers, and the settings link", async () => {
    const onChange = vi.fn();
    render(<MemoryRouter><AgentPicker value="codex" onChange={onChange} programs={[agent("claude-code", "Claude Code"), agent("codex", "Codex")]} apis={[provider]} /></MemoryRouter>);
    const button = screen.getByRole("button", { name: "Agent" });
    expect(button).toHaveTextContent("Codex");
    await userEvent.click(button);
    const menu = screen.getByRole("menu");
    expect(within(menu).getByText("On this computer")).toBeInTheDocument();
    expect(within(menu).getByText("API and local models")).toBeInTheDocument();
    expect(within(menu).getByRole("menuitemradio", { name: /Codex/ })).toBeChecked();
    expect(within(menu).getByText("llama3")).toBeInTheDocument();
    // away from Code, an agent with its own interface offers a way to open it there
    expect(within(menu).getByRole("menuitem", { name: /Open Claude Code's own interface in Code/ })).toHaveAttribute("href", "/code?agent=claude-code");
    expect(within(menu).getByRole("menuitem", { name: /Open Codex's own interface in Code/ })).toHaveAttribute("href", "/code?agent=codex");
    await userEvent.click(within(menu).getByRole("menuitemradio", { name: /Ollama/ }));
    expect(onChange).toHaveBeenCalledWith("api:ollama");
    expect(screen.queryByRole("menu")).toBeNull(); // closed after a choice
  });

  it("closes when you click away or press Escape", async () => {
    render(<MemoryRouter><div><span>elsewhere</span><AgentPicker value="" onChange={() => undefined} programs={[agent("codex", "Codex")]} apis={[]} /></div></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "Agent" }));
    expect(screen.getByRole("menu")).toBeInTheDocument();
    await userEvent.click(screen.getByText("elsewhere"));
    expect(screen.queryByRole("menu")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Agent" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
  });
});

describe("tidying the editor frame", () => {
  const frame = () => {
    const iframe = document.createElement("iframe");
    document.body.appendChild(iframe);
    return iframe.contentWindow!;
  };

  it("hides VS Code's own ways to open another folder, and keeps the rest of the menu", async () => {
    const win = frame();
    hookEditor(win);
    const menu = win.document.createElement("div");
    menu.className = "monaco-menu";
    menu.innerHTML = ["New File...", "Open Folder...", "Open Recent", "Close Folder", "Save"].map((t) => `<div class="action-item"><span class="action-label">${t}</span></div>`).join("");
    win.document.body.appendChild(menu);
    await waitFor(() => {
      const shown = Array.from(menu.querySelectorAll<HTMLElement>(".action-item")).filter((i) => i.style.display !== "none").map((i) => i.textContent);
      expect(shown).toEqual(["New File...", "Save"]);
    });
  });

  it("closes a folder picker VS Code left open when the frame loses focus", () => {
    const win = frame();
    hookEditor(win);
    win.document.body.innerHTML = '<div class="quick-input-widget"><div class="quick-input-title">Open Folder</div><div class="quick-input-box"><input placeholder="Name of folder to open"></div></div>';
    const input = win.document.querySelector("input")!;
    input.focus();
    const keys: string[] = [];
    input.addEventListener("keydown", (e) => keys.push((e as KeyboardEvent).key));
    win.dispatchEvent(new Event("blur"));
    expect(keys).toEqual(["Escape"]);
  });

  it("leaves other pickers alone (a command palette stays open)", () => {
    const win = frame();
    hookEditor(win);
    win.document.body.innerHTML = '<div class="quick-input-widget"><div class="quick-input-title"></div><div class="quick-input-box"><input placeholder="Type the name of a command to run."></div></div>';
    const input = win.document.querySelector("input")!;
    const keys: string[] = [];
    input.addEventListener("keydown", (e) => keys.push((e as KeyboardEvent).key));
    win.dispatchEvent(new Event("blur"));
    expect(keys).toEqual([]);
  });
});

// ------------------------------------------------------------------------------------------------ the Code page
type Call = { method: string; path: string; body: unknown };
function server(extra: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  const routes: Record<string, unknown> = {
    "/auth/me": { user: { id: "u", email: "q@v.test", display_name: "Q" }, mode: "dev" },
    "/studio/engines": { engines: [] },
    "/studio/automations/status": { enabled: true, files_dir: "/f" },
    "/studio/vscode/status": { supported: true, installed: true, running: true, version: "1", folder: "/p/app", job: null, error: null },
    "POST /studio/vscode/open": { supported: true, installed: true, running: true, version: "1", folder: "/p/app", job: null, error: null },
    "/studio/vscode/projects": { projects: [], default: "/p", clone: null },
    "/studio/assistant/agents": { agents: [agent("claude-code", "Claude Code"), agent("codex", "Codex"), agent("opencode", "OpenCode")], providers: [] },
    "/studio/assistant/threads": { threads: [] },
    "POST /studio/vscode/agent": { opened: true },
    ...extra,
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://x");
    const method = init?.method ?? "GET";
    const path = url.pathname.replace(/^\/api/, "");
    calls.push({ method, path, body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    const hit = routes[`${method} ${path}`] ?? (method === "GET" ? routes[path] : undefined);
    return hit === undefined ? new Response("{}", { status: 404 }) : new Response(JSON.stringify(hit));
  }));
  return calls;
}
const renderCode = (path = "/code") => render(
  <SessionProvider><MemoryRouter initialEntries={[path]}><RailProvider><App /></RailProvider></MemoryRouter></SessionProvider>,
);

describe("the Code page", () => {
  it("has no menu of account, GitHub and server buttons in its bar: the agent picker is the only control", async () => {
    server();
    renderCode();
    expect(await screen.findByRole("button", { name: "Agent" })).toBeInTheDocument();
    for (const name of [/^More$/, /Stop Code server/, /Connect GitHub/]) expect(screen.queryByRole("button", { name }) ?? screen.queryByText(name)).toBeNull();
  });

  it("opens Claude Code's own interface in the editor, and shows no Vixana panel", async () => {
    const calls = server();
    renderCode("/code?agent=claude-code");
    await screen.findByTitle("Code editor");
    await userEvent.click(screen.getByRole("button", { name: "Agent" }));
    await userEvent.click(screen.getByRole("menuitemradio", { name: /Claude Code/ }));
    await waitFor(() => expect(calls.some((c) => c.path === "/studio/vscode/agent")).toBe(true));
    expect(calls.find((c) => c.path === "/studio/vscode/agent")!.body).toEqual({ agent: "claude-code" });
    expect(screen.queryByText("What should we build?")).toBeNull();
  });

  it("an agent without an interface of its own works in Vixana's panel beside the editor", async () => {
    const calls = server();
    renderCode();
    await screen.findByTitle("Code editor");
    await userEvent.click(await screen.findByRole("button", { name: "Agent" }));
    await userEvent.click(screen.getByRole("menuitemradio", { name: /OpenCode/ }));
    expect(await screen.findByText("What should we build?")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/studio/vscode/agent")).toBe(false);
    expect(screen.getAllByRole("button", { name: "Agent" })).toHaveLength(1); // the panel has no picker of its own
  });
});
