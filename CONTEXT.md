# Vixana V6 repository contract

One job: keep the source tree navigable while separating durable source from generated AutoML products.

## Source shelves

- `backend/` — FastAPI service, orchestration, AutoML pipelines, agents, and runtime support.
- `vixana/` — Vixana Studio, the React/Vite web app (JupyterLab space, AutoML jobs, models, predictions).
- `tests/` — canonical automated test suite and fixtures.
- `scripts/` — operator, benchmark, diagnostic, and retained experiment scripts.
- `.agents/` — agent skills. Old skill packs, audit tests and the bootstrap script are in `docs/legacy/root-material/`.
- `docs/` — current contracts, evidence, architecture, and historical material.
- `map/` — ICM system map for cold-start orientation and change-impact lookup.

## Products, not source

Model weights, run outputs, downloaded datasets, caches, virtual environments, local databases, benchmark work directories, and cloned reference repositories are generated locally and ignored by Git. Recreate them from source and dependency manifests.

## Human check

Before committing, verify `git status --ignored` contains no secrets, weights, datasets, dependency trees, or run outputs in the tracked set.
