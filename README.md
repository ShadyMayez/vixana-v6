# Vixana

Vixana is a local-first multi-agent AutoML desktop application for Project OneWorld. This repository contains a backend-first implementation with FastAPI, local model search and training agents, SQLite-backed run memory, skill-based pipeline recommendations, and a React/Electron desktop scaffold aligned to the planned Vixana UI.

## Repository map

- `backend/` — API, orchestration, agents, and AutoML pipelines.
- `vixana/` — canonical React/Vite application.
- `tests/` — canonical automated tests and fixtures.
- `scripts/` — operator, diagnostic, benchmark, and experiment entry points.
- `docs/` — active architecture, evidence, and preserved legacy material.
- `map/` — ICM system map for orientation and change-impact analysis.

Start with [`CONTEXT.md`](CONTEXT.md) for the source/product boundary or [`map/CLAUDE.md`](map/CLAUDE.md) when planning a change.

## Backend

1. Create a Python 3.11-3.13 environment.
2. Install dependencies:

```bash
cd backend
python3.12 -m venv .venv312   # once, if missing
source .venv312/bin/activate
pip install -r requirements.txt
cd ..
backend/.venv312/bin/uvicorn backend.main:app --reload --port 8765
```

Run uvicorn from the **repo root** as `backend.main:app` (not `main:app` inside `backend/`). `npm run dev` does this and uses `backend/.venv312` (avoid system Python 3.14).

Canonical backend test command:

```bash
backend/.venv312/bin/python -m pytest
```

From the repo root you can also use:

```bash
npm run test:backend
```

3. Open `http://localhost:8765/health` to confirm service health.

Note: the current workspace machine exposes `Python 3.14.4`, and at least `ydata-profiling` in the requested stack is not currently installable on that interpreter. Use Python 3.11-3.13 for backend setup.

## Frontend

The main UI (Figma / workspace, login, SwarmBrain) lives in **`vixana/`**, not the older scaffold in `frontend/`.

```bash
cd vixana
npm install
npm run dev
```

Open **http://localhost:5173** (Vite default). The legacy minimal UI in `frontend/` is only kept as an early scaffold; use `npm run dev:scaffold` if you still need it.

Canonical frontend checks:

```bash
cd vixana
npm test
npm run build
```

From the repo root:

```bash
npm run test:frontend
npm run build:frontend
```

From the repo root, `npm run dev` starts **vixana** + the backend together.

For Electron:

```bash
cd ..
npm install
npm run electron
```

On Linux, `npm run electron` builds the modern `vixana/` UI and launches it as a local desktop window. To point Electron at an already-running Vite server while designing, use `VIXANA_UI_URL=http://127.0.0.1:5173 npm run electron`.

## Output artifacts

Each run writes outputs into `backend/outputs/<run_id>/`, including:

- `model.joblib`
- `validation_metrics.json`
- `training_curve.png`
- `confusion_matrix.png` when applicable
- `shap_summary.png`
- `report.ipynb`
- `report.html`

Run outputs, datasets, model weights, local databases, dependency trees, and cloned reference repositories are intentionally excluded from Git. They are reproducible products, not repository source.
