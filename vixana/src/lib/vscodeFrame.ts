/** The editor (VS Code) runs in a frame of the same address, so Vixana can tidy it from outside. Vixana already has a
 *  project switcher above it, so VS Code's own ways to open another folder or workspace are hidden, and the folder
 *  picker VS Code would show anyway closes when the person clicks away from it (VS Code keeps it open on purpose). */
const OWN = new Set([
  "Open Folder...", "Open Workspace from File...", "Open Recent", "Add Folder to Workspace...", "Save Workspace As...",
  "Duplicate Workspace", "Close Folder", "New Window", "New Window with Profile",
]);

export function hookEditor(win: Window | null): void {
  if (!win) return;
  let doc: Document;
  try { doc = win.document; } catch { return; }
  if ((doc as Document & { __vixanaHooked?: boolean }).__vixanaHooked) return;
  (doc as Document & { __vixanaHooked?: boolean }).__vixanaHooked = true;

  const hideOwn = () => {
    doc.querySelectorAll<HTMLElement>(".monaco-menu .action-item").forEach((item) => {
      const label = item.querySelector(".action-label")?.textContent?.trim() ?? "";
      if (OWN.has(label)) item.style.display = "none";
    });
  };
  new MutationObserver(hideOwn).observe(doc.documentElement, { childList: true, subtree: true });
  hideOwn();

  // the folder picker stays open when focus leaves it; clicking anywhere in Vixana should close it
  win.addEventListener("blur", () => {
    const box = doc.querySelector<HTMLElement>(".quick-input-widget");
    if (!box || box.style.display === "none") return;
    const title = box.querySelector(".quick-input-title")?.textContent ?? "";
    const hint = box.querySelector<HTMLInputElement>(".quick-input-box input")?.placeholder ?? "";
    if (/open folder|open file|open workspace|add folder/i.test(`${title} ${hint}`)) {
      (doc.activeElement ?? doc.body).dispatchEvent(new (win as unknown as typeof globalThis).KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true }));
    }
  });
}
