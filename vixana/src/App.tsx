import { Suspense, lazy, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { useSession } from "./lib/session";
import { AutoML, Jobs } from "./pages/AutoML";
import { Automations } from "./pages/Automations";
import { AiSettings } from "./pages/AiSettings";
import { CreateExperiment } from "./pages/CreateExperiment";
import { Data } from "./pages/Data";
import { Home } from "./pages/Home";
import { JobDetail } from "./pages/JobDetail";
import { Docs } from "./pages/Docs";
import { Login } from "./pages/Login";
import { ModelDetail, Models } from "./pages/Models";
import { Notebooks } from "./pages/Notebooks";
import { Running } from "./pages/Running";

// The notebook editor (CodeMirror) and the automation editor load only when opened.
const AutomationEditor = lazy(() => import("./pages/AutomationEditor").then((m) => ({ default: m.AutomationEditor })));
const Notebook = lazy(() => import("./pages/Notebook").then((m) => ({ default: m.Notebook })));

function RequireUser({ children }: { children: ReactNode }) {
  const { user } = useSession();
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireUser><Shell /></RequireUser>}>
        <Route index element={<Home />} />
        <Route path="running" element={<Running />} />
        <Route path="data" element={<Data />} />
        <Route path="automl" element={<AutoML />} />
        <Route path="automl/create" element={<CreateExperiment />} />
        <Route path="automl/:runId" element={<JobDetail />} />
        <Route path="jobs" element={<Jobs />} />
        <Route path="models" element={<Models />} />
        <Route path="models/:modelId" element={<ModelDetail />} />
        <Route path="deployments" element={<Models deployments />} />
        <Route path="notebooks" element={<Notebooks />} />
        <Route path="automations" element={<Automations />} />
        <Route path="settings/ai" element={<AiSettings />} />
        <Route path="automations/:automationId" element={<Suspense fallback={<p className="muted" style={{ padding: 32 }}>Opening automation…</p>}><AutomationEditor /></Suspense>} />
        <Route path="docs" element={<Docs />} />
        <Route path="notebooks/*" element={<Suspense fallback={<p className="muted" style={{ padding: 32 }}>Opening notebook…</p>}><Notebook /></Suspense>} />
        <Route path="jupyterlab" element={<Navigate to="/notebooks" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
