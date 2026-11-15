import { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, googleStartUrl, type AuthConfig } from "../lib/api";
import { desktopGoogleSignIn, isDesktop } from "../lib/desktop";
import { useSession } from "../lib/session";

function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.6 5.4 2.7 13.3l7.9 6.1C12.5 13.6 17.8 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.1 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.4c-.5 2.9-2.2 5.3-4.6 6.9l7.4 5.7c4.3-4 6.9-9.9 6.9-17.1z" />
      <path fill="#FBBC05" d="M10.6 28.6c-.5-1.4-.8-3-.8-4.6s.3-3.2.8-4.6l-7.9-6.1C1 16.6 0 20.2 0 24s1 7.4 2.7 10.7l7.9-6.1z" />
      <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.4-5.7c-2.1 1.4-4.8 2.3-8.5 2.3-6.2 0-11.5-4.1-13.4-9.9l-7.9 6.1C6.6 42.6 14.6 48 24 48z" />
    </svg>
  );
}

export function Login() {
  const { user, mode, signIn } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [error, setError] = useState<string | null>(() => new URLSearchParams(location.search).get("error"));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.authConfig().then(setConfig).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  }, []);

  if (user && mode !== null) return <Navigate to={from} replace />;

  const run = async (step: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await step();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  const google = () =>
    run(async () => {
      if (isDesktop()) {
        const idToken = await desktopGoogleSignIn();
        const grant = await api.googleSignIn(idToken, "desktop");
        signIn(grant.user);
        navigate(from, { replace: true });
      } else {
        window.location.assign(googleStartUrl(from));
      }
    });

  const dev = () =>
    run(async () => {
      const grant = await api.devSignIn();
      signIn(grant.user);
      navigate(from, { replace: true });
    });

  const googleAvailable = config ? (isDesktop() ? config.google : config.browser_signin) : false;

  return (
    <div className="login">
      <div className="login-card" role="form" aria-label="Sign in">
        <div className="brand">
          <span className="brand-mark">V</span>
          Vixana Studio
        </div>
        <h2>Sign in</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Use your Google account. Training runs on {isDesktop() ? "this computer" : "this Vixana server"}.
        </p>
        {error && <div className="notice error" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
        <button
          className="btn primary"
          type="button"
          onClick={google}
          disabled={busy || !googleAvailable}
          style={{ width: "100%", justifyContent: "center", gap: 10 }}
        >
          <GoogleMark />
          {busy ? "Waiting for Google…" : "Sign in with Google"}
        </button>
        {config && !googleAvailable && (
          <p className="muted" style={{ fontSize: 13 }}>
            Google sign-in is not set up on this {isDesktop() ? "computer" : "server"} yet.
            {" See docs/release/SETUP_GOOGLE_SIGNIN.md."}
          </p>
        )}
        {config?.dev_signin && (
          <button className="btn" type="button" onClick={dev} disabled={busy} style={{ width: "100%", justifyContent: "center", marginTop: 8 }}>
            Local test sign-in (no Google)
          </button>
        )}
        {config?.restricted && <p className="muted" style={{ fontSize: 12, marginBottom: 0 }}>Only approved accounts can sign in to this server.</p>}
      </div>
    </div>
  );
}
