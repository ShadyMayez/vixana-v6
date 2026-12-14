// The frame (rail, title bar) is always soft black. The page panel is light by default, or dark on request.
// The choice is kept per browser; the key changed in 6.3, when the light panel became the default.
export type Theme = "dark" | "light";
const KEY = "vixana.theme.panel";
export const THEME_EVENT = "vixana:theme";

export function readTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  window.dispatchEvent(new Event(THEME_EVENT)); // the embedded editor follows
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* storage unavailable: the theme lasts for this page */
  }
}
