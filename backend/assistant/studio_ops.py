"""Unified full-access Studio tools (the ``studio`` assistant context).

Connects the central AI workspace to every capability of Vixana:
- AutoML experiments & runs (inspect runs, leaderboards, metrics, files)
- Data library & models (preview datasets, inspect models, run predictions)
- Notebooks (list, read, edit/insert, run cells across any notebook)
- Deploy & GitHub via Coolify (status, repositories, applications, deploy, redeploy)

Combined with ``automation`` (n8n workflows) and ``code`` (project files, git, shell commands) tools in ``tools.py``.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from .tools import EDIT, READ, RUN, S, Tool, ToolContext, ToolError, obj


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _job_summary(outputs_dir: Path, run_id: str, state: dict[str, Any] | None) -> dict[str, Any]:
    run_dir = outputs_dir / run_id
    core = (state or {}).get("core_v5_7") or _read_json(run_dir / "core_v5_7_summary.json")
    label = _read_json(run_dir / "studio_job.json").get("name") or run_id
    status = str((state or {}).get("status") or ("completed" if core else "unknown"))
    started = (state or {}).get("started_at") or (run_dir.stat().st_mtime if run_dir.exists() else None)
    return {
        "run_id": run_id,
        "name": label,
        "status": status,
        "dataset": Path(str((state or {}).get("source_csv_path") or "")).name or (core or {}).get("dataset", ""),
        "target": (state or {}).get("target_col") or (core or {}).get("target_col", ""),
        "task_type": (core or {}).get("task_type") or (state or {}).get("task_type_override", ""),
        "metric": (core or {}).get("metric_id") or (state or {}).get("primary_metric_name", ""),
        "score": ((core or {}).get("oof_metrics") or {}).get((core or {}).get("metric_id"))
        if core else ((state or {}).get("best_score") if status == "completed" else None),
        "started_at": started,
        "notebook_path": f"jobs/{run_id}/vixana_core_v5_7_setup.ipynb"
        if (run_dir / "vixana_core_v5_7_setup.ipynb").exists() else None,
    }


def _all_experiments(ctx: ToolContext) -> list[dict[str, Any]]:
    outputs_dir = Path(ctx.outputs_dir) if ctx.outputs_dir else None
    if outputs_dir is None:
        return []
    runs = ctx.automl_runs or {}
    found: dict[str, dict[str, Any]] = {rid: _job_summary(outputs_dir, rid, st) for rid, st in runs.items()}
    if outputs_dir.exists():
        for summary_file in outputs_dir.glob("run_*/core_v5_7_summary.json"):
            rid = summary_file.parent.name
            if rid not in found:
                found[rid] = _job_summary(outputs_dir, rid, None)
    return sorted(found.values(), key=lambda j: -(j.get("started_at") or 0))


# ------------------------------------------------------------------------------------------------ overview & AutoML
async def _studio_overview(ctx: ToolContext, _a: dict) -> Any:
    experiments = _all_experiments(ctx)[:12]
    datasets = ctx.library.readable_datasets(ctx.user, ctx.agent)[:20] if ctx.library else []
    models = ctx.library.models(ctx.user)[:20] if ctx.library else []
    notebooks = ctx.notebook_files.listing(ctx.user)[:20] if ctx.notebook_files else []
    deploy = ctx.deploy.status() if ctx.deploy else {"connected": False}
    workflows: Any = []
    if ctx.n8n is not None:
        try:
            workflows = await asyncio.to_thread(ctx.n8n.workflows)
        except Exception:  # noqa: BLE001 - n8n may be stopped
            workflows = "n8n not running"
    return {
        "project_folder": str(ctx.workspace) if ctx.workspace else None,
        "experiments": experiments,
        "datasets": [{k: d.get(k) for k in ("id", "name", "rows", "columns", "source")} for d in datasets],
        "models": [{k: m.get(k) for k in ("id", "name", "kind", "task", "target", "metric", "score")} for m in models],
        "notebooks": [{k: n.get(k) for k in ("path", "name", "area")} for n in notebooks],
        "automations": workflows,
        "deploy": deploy,
    }


async def _list_experiments(ctx: ToolContext, a: dict) -> Any:
    limit = max(1, min(int(a.get("limit") or 25), 100))
    return _all_experiments(ctx)[:limit]


async def _inspect_experiment(ctx: ToolContext, a: dict) -> Any:
    rid = str(a["run_id"]).strip()
    outputs_dir = Path(ctx.outputs_dir) if ctx.outputs_dir else None
    if outputs_dir is None:
        raise ToolError("outputs directory is unavailable")
    run_dir = (outputs_dir / rid).resolve()
    if run_dir.parent != outputs_dir.resolve() or (not run_dir.exists() and rid not in (ctx.automl_runs or {})):
        raise ToolError(f"Experiment {rid!r} not found")
    state = (ctx.automl_runs or {}).get(rid)
    core = (state or {}).get("core_v5_7") or _read_json(run_dir / "core_v5_7_summary.json")
    leaderboard = []
    if (run_dir / "leaderboard.json").exists():
        try:
            leaderboard = json.loads((run_dir / "leaderboard.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            leaderboard = []
    metrics = (state or {}).get("metrics") or _read_json(run_dir / "metrics.json")
    files = sorted(p.name for p in run_dir.iterdir() if p.is_file())[:50] if run_dir.exists() else []
    return {
        **_job_summary(outputs_dir, rid, state),
        "metrics": metrics,
        "leaderboard": leaderboard[:15],
        "summary": core,
        "files": files,
    }


# ------------------------------------------------------------------------------------------------ datasets & models
async def _preview_dataset(ctx: ToolContext, a: dict) -> Any:
    if ctx.library is None:
        raise ToolError("Data library is unavailable")
    ref = str(a["dataset"]).strip()
    rows = max(1, min(int(a.get("rows") or 15), 50))
    try:
        did = ctx.library.find_dataset(ctx.user, ref, agent=ctx.agent or None)
        return await asyncio.to_thread(ctx.library.preview, ctx.user, did, rows)
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc


async def _predict_with_model(ctx: ToolContext, a: dict) -> Any:
    if ctx.library is None:
        raise ToolError("Data library is unavailable")
    model_id = str(a["model_id"]).strip()
    rows = a.get("rows")
    dataset_ref = a.get("dataset")
    if rows is None and dataset_ref:
        did = ctx.library.find_dataset(ctx.user, str(dataset_ref), agent=ctx.agent or None)
        df = await asyncio.to_thread(ctx.library.load, ctx.user, did)
        rows = df.head(50).to_dict(orient="records")
    if not isinstance(rows, list) or not rows:
        raise ToolError("Give either rows (non-empty list of objects) or a dataset id/name")
    try:
        return await asyncio.to_thread(ctx.library.predict, ctx.user, model_id, rows[:50])
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc


# ------------------------------------------------------------------------------------------------ notebooks
def _open_nb(ctx: ToolContext, path: str) -> Any:
    from .notebook_ops import NotebookOpError, NotebookWorkspace

    if ctx.notebook_files is None or ctx.kernel_pool is None:
        raise ToolError("Notebooks are unavailable here")
    try:
        return NotebookWorkspace(ctx.notebook_files, ctx.kernel_pool, ctx.user, path)
    except NotebookOpError as exc:
        raise ToolError(str(exc)) from exc


async def _list_notebooks(ctx: ToolContext, _a: dict) -> Any:
    if ctx.notebook_files is None:
        raise ToolError("Notebooks are unavailable")
    return ctx.notebook_files.listing(ctx.user)[:50]


async def _read_notebook(ctx: ToolContext, a: dict) -> Any:
    ws = _open_nb(ctx, str(a["path"]))
    return {"overview": ws.overview(), "cells": ws.read(a.get("cell_ids") or None)}


async def _edit_notebook_cell(ctx: ToolContext, a: dict) -> Any:
    ws = _open_nb(ctx, str(a["path"]))
    if a.get("cell_id"):
        return await ws.edit(str(a["cell_id"]), str(a["source"]))
    return await ws.insert(str(a["source"]), str(a.get("cell_type") or "code"), a.get("after_cell_id"))


async def _run_notebook_cells(ctx: ToolContext, a: dict) -> Any:
    ws = _open_nb(ctx, str(a["path"]))
    return await ws.run(list(a["cell_ids"]), float(a.get("timeout_seconds") or 300))


# ------------------------------------------------------------------------------------------------ deploy & GitHub
def _deploy(ctx: ToolContext) -> Any:
    from backend.deploy.coolify import DeployError

    if ctx.deploy is None:
        raise ToolError("Deploy is unavailable here")
    return ctx.deploy, DeployError


async def _deploy_call(ctx: ToolContext, fn: str, *args: Any, **kw: Any) -> Any:
    dep, err = _deploy(ctx)
    try:
        return await asyncio.to_thread(getattr(dep, fn), *args, **kw)
    except err as exc:
        raise ToolError(str(exc)) from exc


async def _deploy_status(ctx: ToolContext, _a: dict) -> Any:
    return await _deploy_call(ctx, "status")


async def _list_github_repos(ctx: ToolContext, _a: dict) -> Any:
    return await _deploy_call(ctx, "repositories")


async def _list_deploy_apps(ctx: ToolContext, _a: dict) -> Any:
    return {"applications": await _deploy_call(ctx, "applications"), "targets": await _deploy_call(ctx, "targets")}


async def _deploy_repo(ctx: ToolContext, a: dict) -> Any:
    return await _deploy_call(
        ctx, "deploy",
        repo=str(a["repo"]),
        branch=str(a.get("branch") or "main"),
        server=str(a["server"]),
        project=str(a.get("project") or ""),
        project_name=str(a.get("project_name") or ""),
        github_app=str(a.get("github_app") or ""),
        port=int(a.get("port") or 3000),
        private=bool(a.get("private", False)),
    )


async def _redeploy_app(ctx: ToolContext, a: dict) -> Any:
    return await _deploy_call(ctx, "redeploy", str(a["app_uuid"]))


# ------------------------------------------------------------------------------------------------ tool catalog
STUDIO_TOOLS = [
    Tool("studio_overview",
         "Snapshot of the entire Vixana workspace: recent AutoML experiments, datasets, models, notebooks, n8n "
         "automations, Deploy/Coolify status, and the open code project folder (if any). Call this first.",
         obj({}), "studio", READ, _studio_overview, lambda a: "Looked across Vixana"),
    Tool("list_experiments",
         "List AutoML experiments/runs with status, dataset, target, metric, score, and result notebook path.",
         obj({"limit": {"type": "number"}}), "studio", READ, _list_experiments, lambda a: "Listed experiments"),
    Tool("inspect_experiment",
         "Inspect one AutoML experiment: full OOF/test metrics, model leaderboard, summary, and output files.",
         obj({"run_id": S}, ["run_id"]), "studio", READ, _inspect_experiment,
         lambda a: f"Inspected {a.get('run_id')}"),
    Tool("preview_dataset",
         "Preview a dataset from Vixana's Data library (column types, missing values, unique counts, and sample rows).",
         obj({"dataset": {"type": "string", "description": "Dataset id or name"}, "rows": {"type": "number"}},
             ["dataset"]), "studio", READ, _preview_dataset, lambda a: f"Previewed {a.get('dataset')}"),
    Tool("predict_with_model",
         "Run predictions using a model from Vixana's library on up to 50 rows or a dataset id/name.",
         obj({"model_id": S, "dataset": S, "rows": {"type": "array", "items": {"type": "object"}}}, ["model_id"]),
         "studio", RUN, _predict_with_model, lambda a: f"Predicted with {a.get('model_id')}"),
    Tool("list_notebooks",
         "List all Jupyter notebooks (both user notebooks under notebooks/ and experiment notebooks under jobs/).",
         obj({}), "studio", READ, _list_notebooks, lambda a: "Listed notebooks"),
    Tool("read_notebook",
         "Read a notebook's overview and cell source/outputs by its path (e.g. 'notebooks/work.ipynb' or 'jobs/run_.../vixana_core_v5_7_setup.ipynb').",
         obj({"path": S, "cell_ids": {"type": "array", "items": S}}, ["path"]), "studio", READ, _read_notebook,
         lambda a: f"Read {a.get('path')}"),
    Tool("edit_notebook_cell",
         "Edit an existing cell (pass cell_id) or insert a new cell (omit cell_id) in a notebook.",
         obj({"path": S, "source": S, "cell_id": S, "cell_type": {"type": "string", "enum": ["code", "markdown"]},
              "after_cell_id": S}, ["path", "source"]),
         "studio", EDIT, _edit_notebook_cell, lambda a: f"Updated {a.get('path')}"),
    Tool("run_notebook_cells",
         "Run code cells in order inside a notebook's Python kernel and return outputs.",
         obj({"path": S, "cell_ids": {"type": "array", "items": S}, "timeout_seconds": {"type": "number"}},
             ["path", "cell_ids"]),
         "studio", RUN, _run_notebook_cells, lambda a: f"Ran cells in {a.get('path')}"),
    Tool("deploy_status",
         "Check Coolify and GitHub CLI connection status.",
         obj({}), "studio", READ, _deploy_status, lambda a: "Checked Deploy status"),
    Tool("list_github_repositories",
         "List GitHub repositories accessible via the signed-in GitHub CLI.",
         obj({}), "studio", READ, _list_github_repos, lambda a: "Listed GitHub repos"),
    Tool("list_deploy_applications",
         "List deployed Coolify applications and available servers/projects/GitHub apps.",
         obj({}), "studio", READ, _list_deploy_apps, lambda a: "Listed Deploy apps"),
    Tool("deploy_repository",
         "Deploy a GitHub repository to a Coolify server.",
         obj({"repo": S, "server": S, "branch": S, "project": S, "project_name": S, "github_app": S,
              "port": {"type": "number"}, "private": {"type": "boolean"}}, ["repo", "server"]),
         "studio", RUN, _deploy_repo, lambda a: f"Deployed {a.get('repo')}"),
    Tool("redeploy_application",
         "Trigger a redeploy of an existing Coolify application by UUID.",
         obj({"app_uuid": S}, ["app_uuid"]), "studio", RUN, _redeploy_app,
         lambda a: f"Redeployed {a.get('app_uuid')}"),
]
