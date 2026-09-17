import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { WorkspaceShell } from "./src/app/layouts/WorkspaceShell";
import { WorkspacePage } from "./src/app/pages/WorkspacePage";

vi.mock("./src/app/hooks/useAuthSession", () => ({
  useAuthSession: () => ({
    session: {
      id: "user-1",
      email: "test@vixana.dev",
      display_name: "Vixana Test",
      container_id: null,
      container_status: "active",
      workspace_dir: "",
      created_at: "2026-07-08T00:00:00Z",
    },
  }),
}));

vi.mock("./src/app/hooks/useHealth", () => ({
  useHealth: () => ({
    health: {
      active_model: "qwen3:4b-q4_K_M",
      session_container_enabled: false,
      docker_available: false,
    },
    healthError: "",
  }),
}));

vi.mock("./src/app/components/brand/VixanaLogoMotion", () => ({
  VixanaLogoMotion: () => <div>Logo</div>,
}));

describe("WorkspaceShell", () => {
  it("renders the monochrome desktop workspace with the current hook-based auth model", () => {
    render(
      <MemoryRouter initialEntries={["/workspace?session=session-1"]}>
        <Routes>
          <Route path="/workspace" element={<WorkspaceShell />}>
            <Route index element={<WorkspacePage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("Workspace Cockpit")).toBeInTheDocument();
    expect(screen.getByText("New workspace")).toBeInTheDocument();
    expect(screen.getByText("Vixana Test")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Agent dashboard" })).toBeInTheDocument();
    expect(screen.getAllByText("Accuracy").length).toBeGreaterThan(0);
    expect(screen.getByText("Development winner accuracy")).toBeInTheDocument();
    expect(screen.getByText(/Primary accuracy:/)).toBeInTheDocument();
    expect(screen.getByText("Linux · Local")).toBeInTheDocument();
  });
});
