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
