"""Run outputs for a Core V5.7.1 AutoML job (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED).

Like an Autopilot job, a finished run leaves in its output folder:

- ``model/vixana_core_v5_7_model.pkl`` — the fitted model (``vixana_engines.load_model``; V5.7.1 or G-final);
- ``model_bundle/deployable.joblib`` — the same model in the registry's deployable format;
- ``leaderboard.json`` / ``leaderboard.csv`` — every candidate with its CV score and ensemble weight;
- ``metrics.json`` — out-of-fold metrics (and test metrics when a test file was given);
- ``vixana_core_v5_7_setup.ipynb`` — the setup Vixana used (frozen settings, data, budget, seed), the results,
  and code that reproduces the run or loads the saved model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .vixana_core_v5_7 import EXECUTION_CLASS, REPO_ROOT, frozen_routes

NOTEBOOK_NAME = "vixana_core_v5_7_setup.ipynb"
MODEL_FILE = Path("model") / "vixana_core_v5_7_model.pkl"
DEPLOYABLE_FILE = Path("model_bundle") / "deployable.joblib"


def _guard_markdown(summary: dict[str, Any]) -> str:
    guard = summary.get("small_data_guard")
    if not guard:
        return ("### V5.7.1 small-data guard\n\nNot applied: the guard is for classification with fewer than 400 "
                "training rows, so this run used the V5.7 settings unchanged.\n\n")
    n, s = guard["train_rows"], guard["prior_rows"]
    return ("### V5.7.1 small-data guard (applied)\n\n"
            f"Classification with {n} training rows (fewer than 400): `calibrate` and `member_temperature` were off, "
            f"and every predicted probability is shrunk towards the training class frequencies with {s:g} pseudo-row: "
            f"p = ({n} p + {s:g} pi) / ({n} + {s:g}).\n\n```json\n" + json.dumps(guard["class_prior"], indent=1) + "\n```\n\n")


def write_outputs(run_dir: Path, model: Any, *, dataset_path: Path, target_col: str,
                  run_id: str, test_metrics: dict[str, float] | None = None,
                  comparison: dict[str, Any] | None = None) -> dict[str, str]:
    import cloudpickle

    run_dir.mkdir(parents=True, exist_ok=True)
    model_path = model.save(run_dir / MODEL_FILE)
    deployable = {
        "model": model,
        "raw_feature_columns": list(model.feature_names),
        "target_classes": list(model.class_order),
        "task_type": "regression" if model.task_type == "REGRESSION" else "classification",
        "system": model.summary()["system"],
        "execution_class": EXECUTION_CLASS,
    }
    deployable_path = run_dir / DEPLOYABLE_FILE
    deployable_path.parent.mkdir(parents=True, exist_ok=True)
    with deployable_path.open("wb") as handle:
        cloudpickle.dump(deployable, handle)
    (deployable_path.parent / "artifact.json").write_text(json.dumps(
        {k: v for k, v in deployable.items() if k != "model"}, indent=2), encoding="utf-8")

    board = model.leaderboard()
    (run_dir / "leaderboard.json").write_text(json.dumps(board, indent=2), encoding="utf-8")
    pd.DataFrame(board).to_csv(run_dir / "leaderboard.csv", index=False)
    summary = model.summary()
    metrics = {"provenance": "development_out_of_fold", "oof": model.oof_metrics,
               "objective": {"metric": model.metric_id, "ensemble_selection_score": summary["ensemble_selection_score"]}}
    if test_metrics:
        metrics["test"] = test_metrics
    if comparison:
        vix = next((r for r in comparison["results"] if r["system"] == "core_v5_7"), None)
        metrics["comparison_holdout"] = vix["metrics"] if vix else {}
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (run_dir / "core_v5_7_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    notebook_path = write_setup_notebook(run_dir, model, dataset_path=dataset_path, target_col=target_col,
                                         run_id=run_id, metrics=metrics, comparison=comparison)
    return {
        "model_path": str(model_path),
        "model_bundle_dir": str(deployable_path.parent),
        "deployable_path": str(deployable_path),
        "leaderboard_path": str(run_dir / "leaderboard.json"),
        "leaderboard_csv_path": str(run_dir / "leaderboard.csv"),
        "metrics_path": str(run_dir / "metrics.json"),
        "core_summary_path": str(run_dir / "core_v5_7_summary.json"),
        "notebook_path": str(notebook_path),
    }


def _markdown_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    def cell(v: Any) -> str:
        if isinstance(v, float):
            return f"{v:.5g}"
        return "" if v is None else str(v).replace("|", "/")
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(r.get(c)) for c in columns) + " |" for r in rows]
    return "\n".join(lines)


def _comparison_markdown(comparison: dict[str, Any]) -> str:
    metric = comparison["metric_id"]
    rows = sorted(comparison["results"], key=lambda r: (r["rank"] is None, r["rank"] or 0))
    table = _markdown_table([{"rank": r["rank"], "system": r["label"], metric: r["primary"], "seconds": r["seconds"],
                              "status": r["status"]} for r in rows], ["rank", "system", metric, "seconds", "status"])
    return ("### Comparison with other AutoML systems\n\n" + comparison["protocol"] + ". "
            + ("Higher is better." if comparison["higher_is_better"] else "Lower is better.")
            + " The saved Vixana model is the one trained on the comparison's training rows.\n\n" + table)


def write_setup_notebook(run_dir: Path, model: Any, *, dataset_path: Path, target_col: str,
                         run_id: str, metrics: dict[str, Any], comparison: dict[str, Any] | None = None) -> Path:
    import nbformat
    from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

    summary = model.summary()
    engine = summary.get("engine", "cpu")
    if engine == "gpu":
        from .vixana_core_g_final import OPTIONS_KEY as options_key, g_final_options
        routes = g_final_options()["core_g1"]
    else:
        routes, options_key = frozen_routes(), "vixana_core_v5_7_1"
    system = summary["system"]
    board = [r for r in model.leaderboard() if r["status"] == "COMPLETED"]
    oof = metrics.get("oof", {})
    test = metrics.get("test") or {}
    budget = summary["budget_seconds"]
    route_key = "regression" if model.task_type == "REGRESSION" else "classification"
    prep_options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if model.task_type == "REGRESSION" else {})}
    cells = [
        new_markdown_cell(
            f"# {system} — setup and results for run `{run_id}`\n\n"
            f"**{EXECUTION_CLASS}.** This notebook records how Vixana built the model in this folder and lets you "
            "reproduce it. It makes no production or Gate 6 claim.\n\n"
            f"- Dataset: `{dataset_path.name}` — target column `{target_col}`\n"
            f"- Task: **{model.task_type}**, objective **{model.metric_id}**"
            + (f", positive class `{model.positive_class}`" if model.positive_class else "") + "\n"
            f"- Route: `{summary['route']}` ({summary['core_identity']})\n"
            f"- Time budget: {budget:.0f} s (frozen soft limit 1.2×), seed {summary['seed']}, {summary['threads']} CPU thread(s), "
            + ("GPU lane (Kumo-Tabular) in the GPU venv" if engine == "gpu" else "CPU only") + "\n"
            f"- Frozen settings: `{summary['freeze_record']}` (options key `{options_key}` of `vs_autogluon_v2_options.json`)"),
        new_markdown_cell("## 1. Results\n\n"
                          "Scores are **out-of-fold** (development cross-validation), not an untouched test set."
                          + ("" if not test else " A test file was supplied; its scores are below.") + "\n\n"
                          + _markdown_table([{"metric": k, "out_of_fold": v, "test": test.get(k)} for k, v in oof.items()],
                                            ["metric", "out_of_fold", "test"])),
        new_markdown_cell("### Leaderboard (completed candidates)\n\n"
                          + _markdown_table(board, ["model", "cv_score", "ensemble_weight", "final_mode", "cv_repeats", "seconds"])
                          + f"\n\nCV score = {model.metric_id} on out-of-fold rows"
                          + (" (higher is better)." if model.metric_id == "roc_auc" else " (lower is better).")),
        *([new_markdown_cell(_comparison_markdown(comparison))] if comparison else []),
        new_markdown_cell("## 2. Setup Vixana used\n\n"
                          "### Table preparation (V5.6 prep, fitted on the training rows only)\n\n```json\n"
                          + json.dumps(prep_options, indent=1) + "\n```\n\nWhat it did on this dataset:\n\n```json\n"
                          + json.dumps(summary["prep_report"], indent=1) + "\n```\n\n"
                          f"### Core options (`{route_key}` route, frozen)\n\n```json\n"
                          + json.dumps({**routes[route_key], **routes.get("gpu", {})}, indent=1) + "\n```\n\n"
                          + _guard_markdown(summary) + "### Core notes\n\n"
                          + "\n".join(f"- {n}" for n in summary["notes"])),
        new_markdown_cell("## 3. Load the saved model and predict"),
        new_code_cell(
            "import sys, pathlib\n"
            f"REPO = pathlib.Path({str(REPO_ROOT)!r})\n"
            "sys.path.insert(0, str(REPO))\n"
            "import pandas as pd\n"
            "from backend.automl.vixana_engines import get_engine, load_model\n\n"
            f"RUN_DIR = pathlib.Path({str(run_dir)!r})\n"
            f"model = load_model(RUN_DIR / {str(MODEL_FILE)!r})\n"
            f"df = pd.read_csv(RUN_DIR / {dataset_path.name!r})\n"
            f"X = df.drop(columns=[{target_col!r}])\n"
            "pd.DataFrame({'prediction': model.predict(X.head(10))})"),
        new_code_cell("pd.DataFrame(model.leaderboard())"),
        new_markdown_cell("## 4. Reproduce the training run\n\n"
                          "This retrains with the same frozen settings, budget and seed. Results can differ slightly "
                          "because the core stops on wall-clock time limits."),
        new_code_cell(
            f"retrained = get_engine({engine!r}).fit(\n"
            f"    df, {target_col!r}, {model.task_type.lower() if model.task_type == 'REGRESSION' else 'classification'!r},\n"
            f"    {budget!r}, seed={summary['seed']}, threads={summary['threads']}, progress=print)\n"
            "retrained.oof_metrics"),
    ]
    nb = new_notebook(cells=cells, metadata={
        "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
        "vixana": {"run_id": run_id, "execution_class": EXECUTION_CLASS, "freeze_record": summary["freeze_record"],
                   "engine": engine},
    })
    path = run_dir / NOTEBOOK_NAME
    nbformat.write(nb, str(path))
    return path
