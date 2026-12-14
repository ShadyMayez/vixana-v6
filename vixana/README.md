# Vixana Studio

React 18 + Vite + TypeScript web app for Vixana, laid out like a cloud ML studio:

- **Top bar** — brand, breadcrumbs, research badge, notifications, user menu (sign out).
- **Navigation pane** — Applications grid (JupyterLab, AutoML, Data) and workflows: Home, Running instances,
  Data, AutoML, Jobs, Models, Deployments. Collapsible.
- **Content pane** — the current page.

| Route | Page | Backend |
|---|---|---|
| `/login` | Sign in / create account | `POST /auth/signin`, `/auth/signup` |
| `/` | Home: Overview (app cards, solutions, workflows) and Getting started | — |
| `/jupyterlab` | JupyterLab space: run/stop, embedded JupyterLab (`?path=` opens a file) | `/studio/jupyter*`, `/jupyter/` proxy |
| `/data` | CSV preview, column types, start an experiment | — |
| `/automl`, `/jobs` | AutoML experiments / all jobs | `GET /studio/jobs` |
| `/automl/create` | 4-step wizard: data, target, training method + budget + systems to compare, review | `POST /run` (Gate 5), `GET /studio/systems` |
| `/automl/:runId` | Job: overview/log, comparison, leaderboard, metrics, outputs, predict, profile | `GET /studio/jobs/{id}`, `/download/...` |
| `/models`, `/models/:id` | Registry and model detail with batch prediction | `/studio/models`, `/registry/models/...` |
| `/deployments` | Batch predictions with any registered model | `/registry/models/{id}/batch-predict` |
| `/automations`, `/automations/:id` | Automations (desktop app only): list and starters, then the canvas editor with run history | `/studio/automations/*` (`backend/automations/`) |

Source: `src/App.tsx` (routes), `src/components/Shell.tsx` (layout), `src/pages/*`, `src/lib/api.ts` (client),
`src/styles.css` (tokens and components). Tests: `src/studio.test.tsx` (`npm test`).


## Studio overhaul (December 2026)

- **Navigation** closes and reopens (the button in the rail or in the bar over Automations, Code and Deploy, or Ctrl/Cmd+B); the
  choice is remembered. Predictions and Activity are gone: predict from a model in *Models* (or an experiment's *Predict* tab);
  what is training, with Stop, is on *Home*.
- **Downloads** (`src/lib/download.ts`): fetched with the session and saved as a file; in the desktop window the backend keeps the
  file in the Downloads folder (`POST /studio/downloads/save`, `VIXANA_DOWNLOADS_DIR` overrides the folder).
- **Data** lists datasets, models, notebooks (yours and the experiments'), automations (n8n workflows, read from n8n's database) and
  **Projects** (code folders opened in Code, added, or cloned from GitHub; `backend/vscode/projects.py`).
- **Automations**: n8n with Vixana's bar and one assistant chat, in the panel at the right. n8n's own AI buttons open or focus it
  and never start a second chat (`src/pages/N8nAutomations.tsx`).
- **Code**: the editor in Vixana's colours (light or dark with the app, `backend/vscode/runtime.py`), a project switcher, and a coding
  agent beside it (`kind="code"` in the assistant: read, search, edit with diffs, run commands you approve;
  `backend/assistant/workspace_ops.py`).
