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

## Vixana Studio (web app)

The app is **Vixana Studio** in `vixana/`: a SageMaker-Studio-style workspace with sign-in, a Home launcher,
a JupyterLab space (open-source JupyterLab 4, embedded), AutoML experiments, jobs, a model registry and batch
predictions. The old `frontend/` scaffold and the Electron desktop shell were removed on 2026-11-03.

The backend runs on Python 3.14 (Fedora 45's `python3` is 3.15 and has none of the project packages):

```bash
python3.14 -m venv --system-site-packages backend/.venv-jupyter
backend/.venv-jupyter/bin/pip install "jupyterlab==4.4.*" ipykernel
python3.14 -m uvicorn backend.main:app --port 8765
```

```bash
cd vixana && npm install && npm run dev
```

Open **http://localhost:5173**. Vite proxies `/api` to the backend and `/jupyter/` to the JupyterLab space.

AutoML experiments run one of two Vixana engines (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED; `backend/automl/vixana_engines.py`):
**Vixana Core V5.7.1** on the CPU (`core_v5_7`, the default) or **Vixana G-final** on the GPU (`g_final`; needs the GPU venv
and the Kumo-Tabular weights, set with `VIXANA_GPU_PYTHON` and `VIXANA_MODELS_DIR`; it needs the GPU to predict too). Runs are admitted
through Gate 5 like every architecture; V5 stays selectable as a fallback. A finished job writes to
`backend/outputs/<run_id>/`: `model/vixana_core_v5_7_model.pkl`, `model_bundle/deployable.joblib` (registry),
`leaderboard.json/.csv`, `metrics.json` and `vixana_core_v5_7_setup.ipynb` (the setup Vixana used, the results,
and code to load the model or reproduce the run). **Compare with other AutoML systems:** in the wizard's Training method step, tick AutoGluon 1.6.3, H2O AutoML,
FLAML, LightAutoML and mljar (or "Select all"). Every system trains on the same 80% of the rows with the same
budget and CPU threads and is scored on the same held-out 20%; the job's Comparison tab ranks them and
`comparison.json/.csv` keep the results. Each comparator runs with its frozen benchmark options in its own Python
environment under `VIXANA_COMPARATOR_VENVS` (default `artifacts/venvs/<autogluon163|h2o|flaml270|lightautoml|mljar>`;
H2O also needs Java). The comparator list is bound into the Gate 5 admission. TabICL needs its checkpoint at
`artifacts/models/tabicl/tabicl-classifier-v2-20260212.ckpt`; without it the run continues without TabICL.

Checks:

```bash
cd vixana && npm test && npm run build
```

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
