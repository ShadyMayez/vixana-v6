import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { User } from "./api";

const KEY = "vixana.studio.user";

function readUser(): User | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

type Session = {
  user: User | null;
  signIn: (user: User) => void;
  signOut: () => void;
  /** A dataset picked on the Data page, handed to the AutoML wizard. */
  stagedDataset: File | null;
  stageDataset: (file: File | null) => void;
};

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(readUser);
  const [stagedDataset, stageDataset] = useState<File | null>(null);
  const signIn = useCallback((next: User) => {
    setUser(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* storage unavailable: the session lasts for this tab only */
    }
  }, []);
  const signOut = useCallback(() => {
    setUser(null);
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* ignore */
    }
  }, []);
  const value = useMemo(
    () => ({ user, signIn, signOut, stagedDataset, stageDataset }),
    [user, signIn, signOut, stagedDataset],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}
