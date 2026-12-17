import { Suspense, lazy, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { useSession } from "./lib/session";
import { AutoML, Jobs } from "./pages/AutoML";
import { Ai } from "./pages/Ai";
import { N8nAutomations } from "./pages/N8nAutomations";
import { AiSettings } from "./pages/AiSettings";
import { Code } from "./pages/Code";
import { DataEditor } from "./pages/DataEditor";
import { Deploy } from "./pages/Deploy";
import { AutomationSettings } from "./pages/AutomationSettings";
import { CreateExperiment } from "./pages/CreateExperiment";
import { Data } from "./pages/Data";
import { Home } from "./pages/Home";
import { JobDetail } from "./pages/JobDetail";
import { Docs } from "./pages/Docs";
import { Login } from "./pages/Login";
import { ModelDetail, Models } from "./pages/Models";
import { Notebooks } from "./pages/Notebooks";

// The notebook editor (CodeMirror) and the automation editor load only when opened.
const Sheet = lazy(() => import("./pages/Sheet").then((m) => ({ default: m.Sheet })));
const Notebook = lazy(() => import("./pages/Notebook").then((m) => ({ default: m.Notebook })));

function RequireUser({ children }: { children: ReactNode }) {
  const { user } = useSession();
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireUser><Shell /></RequireUser>}>
        <Route index element={<Home />} />
        <Route path="data" element={<Data />} />
        <Route path="data/edit" element={<Suspense fallback={<p className="muted" style={{ padding: 32 }}>Opening spreadsheet…</p>}><Sheet /></Suspense>} />
        <Route path="data/prepare" element={<DataEditor />} />
        <Route path="deploy" element={<Deploy />} />
        <Route path="code" element={<Code />} />
        <Route path="automl" element={<AutoML />} />
        <Route path="automl/create" element={<CreateExperiment />} />
        <Route path="automl/:runId" element={<JobDetail />} />
        <Route path="ai" element={<Ai />} />
        <Route path="jobs" element={<Jobs />} />
        <Route path="models" element={<Models />} />
        <Route path="models/:modelId" element={<ModelDetail />} />
        <Route path="notebooks" element={<Notebooks />} />
        <Route path="automations/*" element={<N8nAutomations />} />
        <Route path="settings/ai" element={<AiSettings />} />
        <Route path="settings/automations" element={<AutomationSettings />} />
        <Route path="docs" element={<Docs />} />
        <Route path="notebooks/*" element={<Suspense fallback={<p className="muted" style={{ padding: 32 }}>Opening notebook…</p>}><Notebook /></Suspense>} />
        <Route path="jupyterlab" element={<Navigate to="/notebooks" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
