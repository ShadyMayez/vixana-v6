import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { TitleBar } from "./components/TitleBar";
import { isDesktop } from "./lib/desktop";
import { SessionProvider } from "./lib/session";
import "./styles.css";
import { applyTheme, readTheme } from "./lib/theme";

applyTheme(readTheme());
const desktop = isDesktop();
if (desktop) document.documentElement.classList.add("desktop");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {desktop && <TitleBar />}
    <SessionProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </SessionProvider>
  </StrictMode>,
);
