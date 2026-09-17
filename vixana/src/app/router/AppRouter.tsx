import { BrowserRouter, HashRouter, Routes, Route, Navigate } from "react-router-dom";
import { LoginPage } from "../pages/LoginPage";
import { WorkspacePage } from "../pages/WorkspacePage";
import { SettingsPage } from "../pages/SettingsPage";
import { WorkspaceShell } from "../layouts/WorkspaceShell";
import { useAuthSession } from "../hooks/useAuthSession";

function AuthGate({ children }: { children: React.ReactElement }) {
  const { session } = useAuthSession();
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function PublicGate({ children }: { children: React.ReactElement }) {
  const { session } = useAuthSession();
  if (session) {
    return <Navigate to="/workspace" replace />;
  }
  return children;
}

export function AppRouter() {
  // BrowserRouter is preferred in Vite development. HashRouter keeps routes
  // inside index.html when Electron opens the production app via file://.
  const Router = typeof window !== "undefined" && window.location.protocol === "file:" ? HashRouter : BrowserRouter;

  return (
    <Router>
      <Routes>
        <Route path="/" element={<Navigate to="/workspace" replace />} />
        
        <Route path="/login" element={
          <PublicGate>
            <LoginPage />
          </PublicGate>
        } />
        
        <Route path="/" element={
          <AuthGate>
            <WorkspaceShell />
          </AuthGate>
        }>
          <Route path="workspace" element={<WorkspacePage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Routes>
    </Router>
  );
}
