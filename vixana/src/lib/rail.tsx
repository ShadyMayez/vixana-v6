import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

const KEY = "vixana.rail.collapsed";

type Rail = {
  collapsed: boolean;
  toggle: () => void;
  set: (collapsed: boolean) => void;
  setAutoCollapsed: (collapsed: boolean | null) => void;
  hasOwnToggle: boolean;
  registerOwnToggle: () => () => void;
};
const Ctx = createContext<Rail>({
  collapsed: false,
  toggle: () => undefined,
  set: () => undefined,
  setAutoCollapsed: () => undefined,
  hasOwnToggle: false,
  registerOwnToggle: () => () => undefined,
});

/** Whether the left navigation is closed (remembered). Ctrl/Cmd+B switches it, like a code editor's side bar.
 *  Focus workspaces (open Notebook, Automations, Code, Deploy) can temporarily fold the rail via `setAutoCollapsed`
 *  without overwriting the user's saved preference on standard pages. */
export function RailProvider({ children }: { children: ReactNode }) {
  const [saved, setSaved] = useState(() => {
    try {
      return localStorage.getItem(KEY) === "1";
    } catch {
      return false;
    }
  });
  const [override, setOverride] = useState<boolean | null>(null);
  const [ownToggleCount, setOwnToggleCount] = useState(0);
  const collapsed = override ?? saved;

  const set = useCallback((value: boolean) => {
    setOverride(null);
    setSaved(value);
    try {
      localStorage.setItem(KEY, value ? "1" : "0");
    } catch {
      /* storage unavailable */
    }
  }, []);

  const setAutoCollapsed = useCallback((value: boolean | null) => {
    setOverride(value);
  }, []);

  const registerOwnToggle = useCallback(() => {
    setOwnToggleCount((n) => n + 1);
    return () => setOwnToggleCount((n) => Math.max(0, n - 1));
  }, []);

  const toggle = useCallback(() => {
    if (override !== null) {
      setOverride(!override);
      return;
    }
    set(!saved);
  }, [override, saved, set]);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [toggle]);

  const value = useMemo(
    () => ({ collapsed, toggle, set, setAutoCollapsed, hasOwnToggle: ownToggleCount > 0, registerOwnToggle }),
    [collapsed, toggle, set, setAutoCollapsed, ownToggleCount, registerOwnToggle],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useRail = () => useContext(Ctx);

/** Call inside any page toolbar that renders its own inline "Show navigation" button while the sidebar is collapsed.
 *  Automatically unregisters if the page renders a loading/error view without that toolbar so Shell shows its floating reveal. */
export function useOwnRailToggle(active = true) {
  const { registerOwnToggle } = useRail();
  useEffect(() => (active ? registerOwnToggle() : undefined), [active, registerOwnToggle]);
}
