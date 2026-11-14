import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  Boxes,
  BrainCircuit,
  ChevronsLeft,
  ChevronsRight,
  Database,
  FlaskConical,
  Home,
  LayoutGrid,
  ListChecks,
  Menu,
  NotebookPen,
  Rocket,
  UserCircle2,
} from "lucide-react";
import { statusLabel, statusTone } from "../lib/format";
import { useSession } from "../lib/session";

const NAV = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/running", label: "Running instances", icon: Activity },
  { to: "/data", label: "Data", icon: Database },
  { to: "/automl", label: "AutoML", icon: BrainCircuit },
  { to: "/jobs", label: "Jobs", icon: ListChecks },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/deployments", label: "Deployments", icon: Rocket },
];

const CRUMBS: Record<string, string> = {
  running: "Running instances",
  data: "Data",
  automl: "AutoML",
  create: "Create experiment",
  jobs: "Jobs",
  models: "Models",
  deployments: "Deployments",
  jupyterlab: "JupyterLab",
};

export function AppIcon({ kind, size = 18 }: { kind: "jupyter" | "automl" | "data"; size?: number }) {
  const style = { background: kind === "jupyter" ? "var(--jupyter)" : kind === "automl" ? "var(--automl)" : "var(--accent-strong)" };
  const Icon = kind === "jupyter" ? NotebookPen : kind === "automl" ? FlaskConical : Database;
  return (
    <span className="app-icon" style={style} aria-hidden>
      <Icon size={size} />
    </span>
  );
}

function Breadcrumbs() {
  const { pathname } = useLocation();
  const parts = pathname.split("/").filter(Boolean);
  const items: ReactNode[] = [<Link key="home" to="/">Home</Link>];
  parts.forEach((part, i) => {
    const to = "/" + parts.slice(0, i + 1).join("/");
    const label = CRUMBS[part] ?? decodeURIComponent(part);
    items.push(<span key={`s${i}`}>/</span>);
    items.push(i === parts.length - 1 ? <span key={to} style={{ color: "var(--text)" }}>{label}</span> : <Link key={to} to={to}>{label}</Link>);
  });
  return <nav className="crumbs" aria-label="Breadcrumbs">{items}</nav>;
}

export function Shell() {
  const { user, signOut } = useSession();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMobileOpen(false), [pathname]);
  const fullBleed = pathname.startsWith("/jupyterlab");

  return (
    <div className="shell">
      <header className="topbar">
        <button className="icon-btn mobile-only" aria-label="Open navigation" onClick={() => setMobileOpen((v) => !v)}>
          <Menu size={18} />
        </button>
        <Link to="/" className="brand" style={{ color: "var(--text)" }}>
          <span className="brand-mark">V</span>
          Vixana Studio
        </Link>
        <Breadcrumbs />
        <span className="spacer" />
        <span className="badge warn" title="Research build: no production or Gate 6 claim">Research</span>
        <button className="icon-btn" aria-label="Notifications" title="No new notifications">
          <Bell size={17} />
        </button>
        <div className="user-menu">
          <button className="icon-btn" aria-label="User options" aria-expanded={menuOpen} onClick={() => setMenuOpen((v) => !v)}>
            <UserCircle2 size={20} />
          </button>
          {menuOpen && (
            <div className="menu" role="menu" onMouseLeave={() => setMenuOpen(false)}>
              <div style={{ padding: "8px 10px" }}>
                <div style={{ fontWeight: 600 }}>{user?.display_name || "Signed in"}</div>
                <div className="muted" style={{ fontSize: 12 }}>{user?.email}</div>
              </div>
              <button
                className="item"
                role="menuitem"
                onClick={() => {
                  signOut();
                  navigate("/login");
                }}
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      </header>
      <div className={`body${collapsed ? " collapsed" : ""}${mobileOpen ? " nav-open" : ""}`}>
        <aside className="nav" aria-label="Navigation pane">
          <div className="apps">
            <div className="apps-title">
              <LayoutGrid size={13} />
              <span>Applications (3)</span>
            </div>
            <div className="app-grid">
              <Link className="app-tile" to="/jupyterlab" title="JupyterLab">
                <AppIcon kind="jupyter" />
                <span>JupyterLab</span>
              </Link>
              <Link className="app-tile" to="/automl" title="AutoML">
                <AppIcon kind="automl" />
                <span>AutoML</span>
              </Link>
              <Link className="app-tile" to="/data" title="Data">
                <AppIcon kind="data" />
                <span>Data</span>
              </Link>
            </div>
          </div>
          <ul className="nav-list">
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <li key={to}>
                <NavLink to={to} end={end} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`} title={label}>
                  <Icon size={17} />
                  <span className="nav-label">{label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
          <div className="nav-foot">
            <button className="nav-link icon-btn" aria-label={collapsed ? "Expand menu" : "Collapse menu"} style={{ width: "100%", justifyContent: "flex-start" }} onClick={() => setCollapsed((v) => !v)}>
              {collapsed ? <ChevronsRight size={17} /> : <ChevronsLeft size={17} />}
              <span className="nav-label">{collapsed ? "Expand" : "Collapse menu"}</span>
            </button>
          </div>
        </aside>
        <main className="content">
          <div className={fullBleed ? "page full" : "page"}>
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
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
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      <span className="spacer" />
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}
