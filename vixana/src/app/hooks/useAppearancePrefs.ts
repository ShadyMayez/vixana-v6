import { useState, useEffect } from "react";
import { WorkspacePreferences } from "../types/workspace";

const defaultPrefs: WorkspacePreferences = {
  taskDefault: "classification",
  layout: "comfortable",
  motionIntensity: "full",
  glowIntensity: "high",
};

export function useAppearancePrefs(userId: string) {
  const key = `vixana.preferences.${userId}`;

  const [prefs, setPrefs] = useState<WorkspacePreferences>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored ? { ...defaultPrefs, ...JSON.parse(stored) } : defaultPrefs;
    } catch {
      return defaultPrefs;
    }
  });

  useEffect(() => {
    localStorage.setItem(key, JSON.stringify(prefs));
  }, [prefs, key]);

  const updatePrefs = (updates: Partial<WorkspacePreferences>) => {
    setPrefs(prev => ({ ...prev, ...updates }));
  };

  const isReducedMotion = () => {
    return prefs.motionIntensity === "reduced" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  };

  return { prefs, updatePrefs, isReducedMotion };
}
