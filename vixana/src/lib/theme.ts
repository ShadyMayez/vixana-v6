// Dark (the brand's black) by default; light on request. The choice is kept per browser.
export type Theme = "dark" | "light";
const KEY = "vixana.theme";

export function readTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* storage unavailable: the theme lasts for this page */
  }
}
