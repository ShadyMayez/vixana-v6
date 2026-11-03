---
type: object
universe: live
status: verified
verified: 2026-11-03
branch: main
---

# Workspace UI — Vixana Studio in `vixana/`

The Vixana user interface is Vixana Studio, a React/Vite web app laid out like a cloud ML studio.

## Why this shape

One browser workspace holds the JupyterLab space, AutoML jobs, the model registry and predictions, so the
backend stays the single runtime boundary and JupyterLab is served through the same origin.

## Shape

- Routes live in `vixana/src/App.tsx`; the top bar and navigation pane in `vixana/src/components/Shell.tsx`.
- Backend calls go through `vixana/src/lib/api.ts` (`/api` → backend, `/jupyter/` → JupyterLab; `vixana/vite.config.ts`).
- AutoML runs start with `POST /run` (Gate 5); job pages read `/studio/jobs/{id}` from `backend/studio_api.py`.

## Connected to

- Consumes the backend's auth, `/run`, `/studio/*`, registry and download endpoints.
- Embeds the local JupyterLab space started by `backend/studio_api.py`.

## If you change this

- Hits: `vixana/src/studio.test.tsx`, Vite build, `/studio/*` payload shapes.
- Does not hit: Core V5.7 training internals when the job payload stays stable.

## See

- `vixana/src/App.tsx`
- `vixana/src/components/Shell.tsx`
- `backend/studio_api.py`
