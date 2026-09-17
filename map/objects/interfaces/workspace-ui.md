---
type: object
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# Workspace UI — `vixana/`

The canonical Vixana user interface is the React/Vite application under `vixana/`.

## Why this shape

The workspace separates routing, session context, backend adapters, polling hooks, domain panels, and reusable UI primitives while remaining buildable as a Vite application and embeddable by Electron.

## Shape

- React mounts `AppRouter` in `vixana/src/main.tsx:3-8`.
- Browser/file routing and workspace routes live in `vixana/src/app/router/AppRouter.tsx:24-49`.
- Backend requests use the configured or proxied base from `vixana/src/app/lib/utils.ts:16-18`.

## Connected to

- Consumes the backend service's auth, run, status, results, artifacts, and proposal endpoints.
- Built and tested through scripts in `vixana/package.json` and the root `package.json`.
- Hosted in development by Vite and in desktop mode by the Electron scaffold.

## If you change this

- Hits: component and hook tests, Vite build, route behavior, and backend payload adapters.
- Does not hit: V5 training algorithms when API contracts remain stable.

## Surfaces

Written by frontend developers; used by local desktop/web users and UI tests.

## See

- `vixana/src/main.tsx:3`
- `vixana/src/app/router/AppRouter.tsx:24`
- `vixana/src/app/lib/utils.ts:16`
