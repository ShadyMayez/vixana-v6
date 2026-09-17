import { useState, useEffect } from "react";
import { HealthState } from "../types/workspace";
import { API_BASE } from "../lib/utils";

export function useHealth() {
  const [health, setHealth] = useState<HealthState>(null);
  const [healthError, setHealthError] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function loadHealth() {
      try {
        const response = await fetch(`${API_BASE}/health`);
        if (!response.ok) throw new Error(`Health request failed: ${response.status}`);
        const payload = (await response.json()) as HealthState;
        if (!cancelled) {
          setHealth(payload);
          setHealthError("");
        }
      } catch (error) {
        if (!cancelled) {
          setHealthError(error instanceof Error ? error.message : "Backend unavailable");
        }
      }
    }

    loadHealth();
    const interval = window.setInterval(loadHealth, 10000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  return { health, healthError };
}
