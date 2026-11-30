// Bridge to the Vixana desktop app (Tauri). The desktop shell sets `withGlobalTauri`, so its command API is on
// `window.__TAURI__`; in a normal browser none of this exists and the Studio uses the server's browser sign-in.

type TauriWindow = { minimize: () => Promise<void>; toggleMaximize: () => Promise<void>; close: () => Promise<void> };
type TauriGlobal = {
  core: { invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T> };
  window?: { getCurrentWindow: () => TauriWindow };
};

function tauri(): TauriGlobal | null {
  const w = window as unknown as { __TAURI__?: TauriGlobal };
  return w.__TAURI__?.core?.invoke ? w.__TAURI__ : null;
}

export const isDesktop = (): boolean => tauri() !== null;

/** Opens Google in the system browser (loopback + PKCE, done by the desktop shell) and returns the ID token. */
export async function desktopGoogleSignIn(): Promise<string> {
  const t = tauri();
  if (!t) throw new Error("Not running in the Vixana desktop app");
  const result = await t.core.invoke<{ id_token: string }>("google_sign_in");
  if (!result?.id_token) throw new Error("Google returned no ID token");
  return result.id_token;
}

/** The desktop window's own buttons (the app draws its title bar; the system one is turned off). */
export function desktopWindow(): TauriWindow | null {
  return tauri()?.window?.getCurrentWindow() ?? null;
}
