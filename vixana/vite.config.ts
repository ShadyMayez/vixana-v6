import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.VIXANA_BACKEND_URL ?? "http://127.0.0.1:8765";
const jupyter = process.env.VIXANA_JUPYTER_URL ?? "http://127.0.0.1:8890";

// /api/* goes to the FastAPI backend; /jupyter/* (HTTP and kernel websockets) to the local JupyterLab space,
// so JupyterLab is served from the Studio's own origin and can be embedded.
const proxy = {
  "/api": { target: backend, changeOrigin: true, rewrite: (path: string) => path.replace(/^\/api/, "") },
  "^/jupyter/": { target: jupyter, ws: true },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
  test: { environment: "jsdom", setupFiles: ["./src/test-setup.ts"], globals: true },
});
