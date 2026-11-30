import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, api, setSessionToken, SIGNED_OUT_EVENT, type AuthConfig, type User } from "./api";

const KEY = "vixana.studio.user";

function readUser(): User | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

function writeUser(user: User | null): void {
  try {
    if (user) localStorage.setItem(KEY, JSON.stringify(user));
    else localStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: the session lasts for this tab only */
  }
}

type Session = {
  user: User | null;
  /** Sign-in mode reported by the server ("off": no sign-in needed). Null until the server answered. */
  mode: AuthConfig["mode"] | null;
  signIn: (user: User, token?: string) => void;
  signOut: () => Promise<void>;
  /** A dataset picked on the Data page, handed to the AutoML wizard. */
  stagedDataset: File | null;
  stageDataset: (file: File | null) => void;
};

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(readUser);
  const [mode, setMode] = useState<AuthConfig["mode"] | null>(null);
  const [stagedDataset, stageDataset] = useState<File | null>(null);

  const signIn = useCallback((next: User, token?: string) => {
    if (token) setSessionToken(token);
    setUser(next);
    writeUser(next);
  }, []);

  const forget = useCallback(() => {
    setSessionToken(null);
    setUser(null);
    writeUser(null);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* the server may be gone; the local session is cleared anyway */
    }
    forget();
  }, [forget]);

  // Ask the server who we are: it knows about the session cookie, which the page cannot read.
  // Only a 401 means signed out; while the server is starting or unreachable, keep the user and ask again.
  useEffect(() => {
    let live = true;
    let timer: number | undefined;
    const ask = (delay: number) => {
      api
        .me()
        .then((me) => {
          if (!live) return;
          setMode(me.mode);
          setUser(me.user);
          writeUser(me.user);
        })
        .catch((exc) => {
          if (!live) return;
          if (exc instanceof ApiError && exc.status === 401) forget();
          else timer = window.setTimeout(() => ask(Math.min(delay * 2, 10000)), delay);
        });
    };
    ask(1000);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [forget]);

  useEffect(() => {
    window.addEventListener(SIGNED_OUT_EVENT, forget);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, forget);
  }, [forget]);

  const value = useMemo(
    () => ({ user, mode, signIn, signOut, stagedDataset, stageDataset }),
    [user, mode, signIn, signOut, stagedDataset],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}
