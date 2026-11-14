import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { useSession } from "./lib/session";
import { AutoML, Jobs } from "./pages/AutoML";
import { CreateExperiment } from "./pages/CreateExperiment";
import { Data } from "./pages/Data";
import { Home } from "./pages/Home";
import { JobDetail } from "./pages/JobDetail";
import { JupyterLab } from "./pages/JupyterLab";
import { Login } from "./pages/Login";
import { ModelDetail, Models } from "./pages/Models";
import { Running } from "./pages/Running";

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
        <Route path="jupyterlab" element={<JupyterLab />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
