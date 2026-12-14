import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

const KEY = "vixana.rail.collapsed";

type Rail = { collapsed: boolean; toggle: () => void; set: (collapsed: boolean) => void };
const Ctx = createContext<Rail>({ collapsed: false, toggle: () => undefined, set: () => undefined });

/** Whether the left navigation is closed (remembered). Ctrl/Cmd+B switches it, like a code editor's side bar. */
export function RailProvider({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(KEY) === "1";
    } catch {
      return false;
    }
  });
  const set = useCallback((value: boolean) => {
    setCollapsed(value);
    try {
      localStorage.setItem(KEY, value ? "1" : "0");
    } catch {
      /* storage unavailable */
    }
  }, []);
  const toggle = useCallback(() => set(!collapsed), [collapsed, set]);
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
  const value = useMemo(() => ({ collapsed, toggle, set }), [collapsed, toggle, set]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useRail = () => useContext(Ctx);
