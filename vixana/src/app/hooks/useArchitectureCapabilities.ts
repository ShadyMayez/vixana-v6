import { useEffect, useState } from "react";
import { API_BASE } from "../lib/utils";
import { ArchitectureCapabilities } from "../types/workspace";

export function useArchitectureCapabilities() {
  const [capabilities, setCapabilities] = useState<ArchitectureCapabilities | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      try {
        const response = await fetch(`${API_BASE}/architecture/capabilities`);
        if (!response.ok) throw new Error(`Capabilities request failed: ${response.status}`);
        const payload = (await response.json()) as ArchitectureCapabilities;
        if (!cancelled) {
          setCapabilities(payload);
          setError(null);
        }
      } catch (cause) {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : "Capabilities request failed");
        }
      }
    };

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  return { capabilities, error };
}
