import { Minus, Square, X } from "lucide-react";
import { desktopWindow } from "../lib/desktop";

/**
 * The desktop app's title bar. The window has no system title bar (tauri.conf.json, decorations: false), so the
 * Studio draws this one: drag it to move the window, double-click it to maximize, and the three buttons on the right.
 * It is shown only inside the desktop app.
 */
export function TitleBar() {
  const win = () => desktopWindow();
  return (
    <div className="titlebar" data-tauri-drag-region>
      <span className="titlebar-name" data-tauri-drag-region>Vixana</span>
      <div className="titlebar-buttons">
        <button type="button" aria-label="Minimize" title="Minimize" onClick={() => win()?.minimize()}>
          <Minus size={14} strokeWidth={1.5} />
        </button>
        <button type="button" aria-label="Maximize" title="Maximize" onClick={() => win()?.toggleMaximize()}>
          <Square size={11} strokeWidth={1.5} />
        </button>
        <button type="button" className="close" aria-label="Close" title="Close" onClick={() => win()?.close()}>
          <X size={15} strokeWidth={1.5} />
        </button>
      </div>
    </div>
  );
}
