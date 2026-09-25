import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { ArchitectureMode, WorkspaceSession } from "../types/workspace";

type WorkspaceSessionsContextValue = {
  sessions: WorkspaceSession[];
  setSessions: React.Dispatch<React.SetStateAction<WorkspaceSession[]>>;
  addSession: (session: WorkspaceSession) => void;
  updateSession: (id: string, updates: Partial<WorkspaceSession>) => void;
  createDraftSession: (label?: string) => WorkspaceSession;
};

const WorkspaceSessionsContext = createContext<WorkspaceSessionsContextValue | null>(null);

export function normalizeArchitectureMode(value: unknown): ArchitectureMode {
  if (value === "v4_pipeline" || value === "v4") return "v4_pipeline";
  if (value === "v5_pipeline" || value === "v5") return "v5_pipeline";
  if (value === "v6_pipeline" || value === "v6") return "v6_pipeline";
  if (typeof value === "string" && value.trim()) return value;
  return "v5_pipeline";
}

function normalizeSession(session: WorkspaceSession): WorkspaceSession {
  const runStatus = session.runStatus
    ? {
        ...session.runStatus,
        architecture_mode: normalizeArchitectureMode(session.runStatus.architecture_mode),
      }
    : session.runStatus;

  return {
    ...session,
    architectureMode: normalizeArchitectureMode(session.architectureMode),
    runStatus,
  };
}

export function WorkspaceSessionsProvider({
  userId,
  children,
}: {
  userId: string;
  children: ReactNode;
}) {
  const key = `vixana.sessions.${userId}`;
  const [sessions, setSessions] = useState<WorkspaceSession[]>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored ? (JSON.parse(stored) as WorkspaceSession[]).map(normalizeSession) : [];
    } catch {
      return [];
    }
  });

  useEffect(() => {
    if (sessions.length > 0) {
      localStorage.setItem(key, JSON.stringify(sessions));
    } else {
      localStorage.removeItem(key);
    }
  }, [sessions, key]);

  const createDraftSession = (label = "New session"): WorkspaceSession => ({
    id: `session-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    label,
    status: "idle",
    architectureMode: "v5_pipeline",
    goalAccuracy: 90,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    runStatus: null,
    runResults: null,
    summaryMarkdown: "",
    nodeDocuments: {},
  });

  const addSession = (session: WorkspaceSession) => {
    setSessions((prev) => [session, ...prev]);
  };

  const updateSession = (id: string, updates: Partial<WorkspaceSession>) => {
    setSessions((prev) =>
      prev.map((session) =>
        session.id === id
          ? normalizeSession({ ...session, ...updates, updatedAt: new Date().toISOString() } as WorkspaceSession)
          : session
      )
    );
  };

  return (
    <WorkspaceSessionsContext.Provider
      value={{ sessions, setSessions, addSession, updateSession, createDraftSession }}
    >
      {children}
    </WorkspaceSessionsContext.Provider>
  );
}

export function useWorkspaceSessions() {
  const context = useContext(WorkspaceSessionsContext);
  if (!context) {
    throw new Error("useWorkspaceSessions must be used within WorkspaceSessionsProvider");
  }
  return context;
}
