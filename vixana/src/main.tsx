import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { TitleBar } from "./components/TitleBar";
import { isDesktop } from "./lib/desktop";
import { RailProvider } from "./lib/rail";
import { SessionProvider } from "./lib/session";
import "./styles.css";
import { applyTheme, readTheme } from "./lib/theme";
import { api } from "./lib/api";

applyTheme(readTheme());
const desktop = isDesktop();
if (desktop) document.documentElement.classList.add("desktop");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {desktop && <TitleBar />}
    <SessionProvider>
      <BrowserRouter>
        <RailProvider>
          <App />
        </RailProvider>
      </BrowserRouter>
    </SessionProvider>
  </StrictMode>,
);

// The desktop window has no tabs: a link meant for a new one opens in the computer's browser.
if ("__TAURI__" in window) {
  document.addEventListener("click", (event) => {
    const link = (event.target as Element | null)?.closest?.('a[target="_blank"]') as HTMLAnchorElement | null;
    if (!link || !/^https?:/.test(link.href)) return;
    event.preventDefault();
    void api.openUrl(link.href);
  });
}
