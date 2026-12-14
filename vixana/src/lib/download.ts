import { API, ApiError, fetchFile, sessionToken } from "./api";
import { isDesktop } from "./desktop";

/** A short message for the whole app (see components/Toaster.tsx). */
export type Toast = { text: string; tone?: "ok" | "error"; action?: { label: string; run: () => void } };
export const TOAST_EVENT = "vixana:toast";
export const toast = (t: Toast) => window.dispatchEvent(new CustomEvent<Toast>(TOAST_EVENT, { detail: t }));

async function authed(path: string, init?: RequestInit): Promise<Response> {
  const token = sessionToken();
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(path.startsWith(API) ? path : `${API}${path}`, { ...init, headers, credentials: "include" });
}

/** Give the user a file from the backend.
 *
 *  A plain `<a href download>` is not enough: the desktop window sends no sign-in token with it and has no download
 *  manager, so the press did nothing. The file is fetched with the session, then either handed to the browser as a
 *  download, or (desktop window) kept in the Downloads folder by the backend and announced. */
export async function downloadFile(path: string, name: string): Promise<void> {
  try {
    const response = await authed(path);
    if (!response.ok) throw new ApiError(`Could not get ${name} (${response.status})`, response.status);
    const blob = await response.blob();
    if (isDesktop()) {
      const saved = await authed(`/studio/downloads/save?name=${encodeURIComponent(name)}`, { method: "POST", body: blob });
      if (!saved.ok) throw new ApiError(`Could not save ${name} (${saved.status})`, saved.status);
      const info = (await saved.json()) as { path: string; name: string; folder: string };
      toast({
        text: `Saved ${info.name} to your Downloads folder.`,
        tone: "ok",
        action: { label: "Show", run: () => void authed("/studio/downloads/reveal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: info.path }) }) },
      });
      return;
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
    toast({ text: `Downloaded ${name}.`, tone: "ok" });
  } catch (exc) {
    toast({ text: exc instanceof Error ? exc.message : String(exc), tone: "error" });
  }
}

export { fetchFile };
