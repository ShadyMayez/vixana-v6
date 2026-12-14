import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { BookOpen, Bot, Boxes, Code2, Database, FlaskConical, Home, LogOut, Menu, Moon, NotebookPen, PanelLeftClose, PanelLeftOpen, Rocket, Settings2, Sparkles, Sun, Workflow } from "lucide-react";
import { api, pictureUrl, type EngineInfo } from "../lib/api";
import { statusLabel, statusTone } from "../lib/format";
import { useSession } from "../lib/session";
import { applyTheme, readTheme, type Theme } from "../lib/theme";
import { useRail } from "../lib/rail";
import { Wordmark } from "./Brand";
import { ConfirmHost } from "./ConfirmDialog";
import { Toaster } from "./Toaster";

const NAV = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/automl", label: "Experiments", icon: FlaskConical },
  { to: "/ai", label: "AI", icon: Sparkles },
  { to: "/notebooks", label: "Notebooks", icon: NotebookPen },
  { to: "/data", label: "Data", icon: Database },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/automations", label: "Automations", icon: Workflow, desktop: true },
  { to: "/code", label: "Code", icon: Code2, desktop: true },
  { to: "/deploy", label: "Deploy", icon: Rocket, desktop: true },
  { to: "/docs", label: "Docs", icon: BookOpen },
];

const CRUMBS: Record<string, string> = {
  data: "Data",
  automl: "Experiments",
  create: "New experiment",
  jobs: "Experiments",
  models: "Models",
  code: "Code",
  deploy: "Deploy",
  automations: "Automations",
  settings: "Settings",
  ai: "AI agents",
  notebooks: "Notebooks",
  docs: "Docs",
};

const ENGINE_NAMES: Record<string, string> = { cpu: "CPU engine", gpu: "GPU engine" };

function EngineStatus() {
  const [engines, setEngines] = useState<EngineInfo[] | null>(null);
  useEffect(() => {
    let live = true;
    api.engines().then((r) => live && setEngines(r.engines)).catch(() => live && setEngines([]));
    return () => {
      live = false;
    };
  }, []);
  if (!engines?.length) return null;
  return (
    <div>
      {engines.map((e) => (
        <div key={e.engine} className={`engine-line${e.available ? " ready" : ""}`} title={e.available ? e.system : e.reason}>
          <span className="dot" />
          {ENGINE_NAMES[e.engine] ?? e.engine} {e.available ? "ready" : "unavailable"}
        </div>
      ))}
    </div>
  );
}

function Account({ desktopTools }: { desktopTools: boolean }) {
  const { user, signOut } = useSession();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const initial = (user?.display_name || user?.email || "?").trim().charAt(0).toUpperCase();
  const [picture, setPicture] = useState<string | null>(null);
  useEffect(() => {
    if (!user?.picture) return;
    let url: string | null = null;
    let live = true;
    void pictureUrl().then((u) => {
      url = u;
      if (live) setPicture(u);
    });
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [user?.picture]);
  return (
    <div className="account">
      <button className="account-btn" aria-label="Account" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="avatar">
          {picture ? <img src={picture} alt="" onError={() => setPicture(null)} /> : initial}
        </span>
        <span className="account-name">
          <div>{user?.display_name || "Signed in"}</div>
          <div className="faint">{user?.email}</div>
        </span>
      </button>
      {open && (
        <div className="menu" role="menu" onMouseLeave={() => setOpen(false)}>
          <button
            className="item"
            role="menuitem"
            onClick={() => {
              const next = theme === "dark" ? "light" : "dark";
              applyTheme(next);
              setTheme(next);
            }}
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </button>
          {desktopTools && (
            <button className="item" role="menuitem" onClick={() => { setOpen(false); navigate("/settings/ai"); }}>
              <Bot size={15} />
              AI agents
            </button>
          )}
          {desktopTools && (
            <button className="item" role="menuitem" onClick={() => { setOpen(false); navigate("/settings/automations"); }}>
              <Settings2 size={15} />
              Automation settings
            </button>
          )}
          <hr />
          <button className="item" role="menuitem" onClick={() => void signOut().then(() => navigate("/login"))}>
            <LogOut size={15} />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

/** Automations are on only in the desktop app (the backend says so); elsewhere their page is hidden. */
export function useAutomationsEnabled(): boolean {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    let live = true;
    api.automationStatus().then((s) => live && setEnabled(s.enabled)).catch(() => live && setEnabled(false));
    return () => {
      live = false;
    };
  }, []);
  return enabled;
}

const FOCUS_WORKSPACE = /^\/(notebooks\/.+|automations(\/.*)?$|code$|deploy$)/;

export function Shell() {
  const { pathname } = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const { collapsed, toggle, setAutoCollapsed, hasOwnToggle } = useRail();
  const automations = useAutomationsEnabled();
  useEffect(() => setNavOpen(false), [pathname]);
  // Auto-fold the left sidebar when opening an individual Notebook, Automations, Code, or Deploy;
  // restore the user's saved state when navigating back to standard pages.
  useEffect(() => {
    setAutoCollapsed(FOCUS_WORKSPACE.test(pathname) ? true : null);
  }, [pathname, setAutoCollapsed]);
  const fullBleed = /^\/($|ai$|notebooks\/.+|automations(\/.*)?$|settings\/automations$|data\/edit$|code$|deploy$)/.test(pathname);
  // Always show exactly one sidebar toggle: sidebar's own button when open, or one reveal button when folded.
  const showFloatingReveal = collapsed && !hasOwnToggle;

  return (
    <div className={`shell${navOpen ? " nav-open" : ""}${collapsed ? " rail-hidden" : ""}`}>
      <div className="mobile-bar">
        <button className="icon-btn" aria-label="Open navigation" onClick={() => setNavOpen((v) => !v)}>
          <Menu size={18} />
        </button>
        <Wordmark className="wordmark" />
      </div>
      <aside className="rail" aria-label="Navigation" hidden={collapsed}>
        <div className="rail-top">
          <Link to="/" className="rail-brand" aria-label="Vixana home">
            <Wordmark />
          </Link>
          <button className="icon-btn rail-toggle" onClick={toggle} aria-label="Hide navigation" title="Hide navigation (Ctrl+B)">
            <PanelLeftClose size={16} />
          </button>
        </div>
        <ul className="nav-list">
          {NAV.filter((item) => !item.desktop || automations).map(({ to, label, icon: Icon, end }) => (
            <li key={to}>
              <NavLink to={to} end={end} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
                <Icon size={17} strokeWidth={1.6} />
                <span>{label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="rail-foot">
          <EngineStatus />
          <Account desktopTools={automations} />
        </div>
      </aside>
      <main className="content">
        {showFloatingReveal && (
          <button className="icon-btn rail-reveal" onClick={toggle} aria-label="Show navigation" title="Show navigation (Ctrl+B)">
            <PanelLeftOpen size={17} />
          </button>
        )}
        <div className={fullBleed ? "page full" : "page"}>
          <Outlet />
        </div>
      </main>
      <Toaster />
      <ConfirmHost />
    </div>
  );
}

function Breadcrumbs() {
  const { pathname } = useLocation();
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length < 2) return null;
  const items: ReactNode[] = [];
  parts.slice(0, -1).forEach((part, i) => {
    const to = "/" + parts.slice(0, i + 1).join("/");
    if (i > 0) items.push(<span key={`s${i}`} aria-hidden>/</span>);
    items.push(<Link key={to} to={to}>{CRUMBS[part] ?? decodeURIComponent(part)}</Link>);
  });
  return <nav className="crumbs" aria-label="Breadcrumbs">{items}</nav>;
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge ${statusTone(status)}`}>
      <span className="dot" />
      {statusLabel(status)}
    </span>
  );
}

export function PageHead({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <>
      <Breadcrumbs />
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <span className="spacer" />
        {actions && <div className="row">{actions}</div>}
      </div>
    </>
  );
}
