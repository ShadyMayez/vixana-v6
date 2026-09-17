import { useState, useEffect } from "react";
import { AuthSession } from "../types/workspace";
import { API_BASE } from "../lib/utils";

export function useAuthSession() {
  const [session, setSession] = useState<AuthSession | null>(() => {
    try {
      const stored = localStorage.getItem("vixana.auth");
      return stored
        ? JSON.parse(stored)
        : {
            id: "dev-session",
            email: "admin@vixana.local",
            display_name: "Admin User",
            container_status: "active",
            created_at: new Date().toISOString(),
          };
    } catch {
      return {
        id: "dev-session",
        email: "admin@vixana.local",
        display_name: "Admin User",
        container_status: "active",
        created_at: new Date().toISOString(),
      };
    }
  });

  const saveSession = (newSession: AuthSession | null) => {
    if (newSession) {
      localStorage.setItem("vixana.auth", JSON.stringify(newSession));
    } else {
      localStorage.removeItem("vixana.auth");
    }
    setSession(newSession);
  };

  const login = async (email: string, password?: string) => {
    // Assuming backend returns an AuthSession shape or similar
    const response = await fetch(`${API_BASE}/auth/signin`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, password: password || "" }),
    });
    
    if (!response.ok) throw new Error("Invalid credentials");
    const data = await response.json();
    const newSession: AuthSession = {
      id: "auth-123", // fallback
      email,
      display_name: data.display_name || email.split("@")[0],
      container_id: data.container_id || null,
      container_status: "active",
      workspace_dir: data.workspace_dir || "",
      created_at: new Date().toISOString(),
      ...data,
    };
    saveSession(newSession);
  };

  const signup = async (email: string, displayName: string, password?: string) => {
    const response = await fetch(`${API_BASE}/auth/signup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, display_name: displayName, password: password || "" }),
    });
    
    if (!response.ok) throw new Error("Failed to sign up");
    const data = await response.json();
    const newSession: AuthSession = {
      id: "auth-456",
      email,
      display_name: displayName,
      container_id: data.container_id || null,
      container_status: "active",
      workspace_dir: data.workspace_dir || "",
      created_at: new Date().toISOString(),
      ...data,
    };
    saveSession(newSession);
  };

  const logout = () => saveSession(null);

  return { session, login, signup, logout };
}
