import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.VIXANA_BACKEND_URL ?? "http://127.0.0.1:8765";

// /api/* (HTTP and the notebook websockets) goes to the FastAPI backend.
const proxy = {
  "/api": { target: backend, changeOrigin: true, ws: true, rewrite: (path: string) => path.replace(/^\/api/, "") },
};

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 700 }, // the notebook editor chunk (CodeMirror) loads on demand
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
  test: { environment: "jsdom", setupFiles: ["./src/test-setup.ts"], globals: true },
});
