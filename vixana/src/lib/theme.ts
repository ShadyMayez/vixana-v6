// The frame (rail, title bar) is soft black; the page panel is always light. There is no dark theme (owner,
// 2026-12-03). An old stored "dark" choice is cleared on load.
const KEY = "vixana.theme.panel";

export function applyLightTheme(): void {
  delete document.documentElement.dataset.theme;
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: nothing to clear */
  }
}
