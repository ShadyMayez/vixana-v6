import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useSession } from "../lib/session";

export function Login() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = mode === "signin" ? await api.signIn(email, password) : await api.signUp(email, password, name || email);
      if (!user) throw new Error("The server did not return a user");
      signIn(user);
      navigate("/");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <form className="login-card" onSubmit={submit} aria-label={mode === "signin" ? "Sign in" : "Create account"}>
        <div className="brand">
          <span className="brand-mark">V</span>
          Vixana Studio
        </div>
        <h2>{mode === "signin" ? "Sign in" : "Create your account"}</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Notebooks, AutoML jobs and models in one local workspace.
        </p>
        {mode === "signup" && (
          <div className="field">
            <label htmlFor="name">Display name</label>
            <input id="name" className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
          </div>
        )}
        <div className="field">
          <label htmlFor="email">Email</label>
          <input id="email" className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            className="input"
            type="password"
            required
            minLength={mode === "signup" ? 8 : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "signin" ? "current-password" : "new-password"}
          />
        </div>
        {error && <div className="notice error" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
        <button className="btn primary" type="submit" disabled={busy} style={{ width: "100%", justifyContent: "center" }}>
          {busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
        </button>
        <p className="muted" style={{ textAlign: "center", marginBottom: 0 }}>
          {mode === "signin" ? "New to Vixana? " : "Already have an account? "}
          <a href="#" onClick={(e) => { e.preventDefault(); setMode(mode === "signin" ? "signup" : "signin"); setError(null); }}>
            {mode === "signin" ? "Create an account" : "Sign in"}
          </a>
        </p>
      </form>
    </div>
  );
}
