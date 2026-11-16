"""Run outputs for a Core V5.7.1 AutoML job (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED).

Like an Autopilot job, a finished run leaves in its output folder:

- ``model/vixana_core_v5_7_model.pkl`` — the fitted model (``vixana_engines.load_model``; V5.7.1 or G-final);
- ``model_bundle/deployable.joblib`` — the same model in the registry's deployable format;
- ``leaderboard.json`` / ``leaderboard.csv`` — every candidate with its CV score and ensemble weight;
- ``metrics.json`` — out-of-fold metrics (and test metrics when a test file was given);
- ``oof_predictions.csv`` — every training row's out-of-fold prediction (from models that never saw the row);
- ``vixana_core_v5_7_setup.ipynb`` — the results notebook: it loads the trained model from this folder, predicts
  with it, and recomputes the reported scores with scikit-learn alone, so Run all ends on the same numbers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .vixana_core_v5_7 import EXECUTION_CLASS, frozen_routes

NOTEBOOK_NAME = "vixana_core_v5_7_setup.ipynb"
OOF_FILE = "oof_predictions.csv"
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
                  comparison: dict[str, Any] | None = None, test_path: Path | None = None) -> dict[str, str]:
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
    # with the run's own facts, so the Studio can list a finished run after a restart (nothing else is on disk)
    saved = {**summary, "target_col": target_col, "dataset": Path(dataset_path).name}
    (run_dir / "core_v5_7_summary.json").write_text(json.dumps(saved, indent=2, default=str), encoding="utf-8")
    oof_written = write_oof_predictions(run_dir, model)
    notebook_path = write_setup_notebook(run_dir, model, dataset_path=dataset_path, target_col=target_col,
                                         run_id=run_id, metrics=metrics, comparison=comparison,
                                         test_path=test_path, oof_written=oof_written)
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


def write_oof_predictions(run_dir: Path, model: Any) -> bool:
    """``oof_predictions.csv``: row, target, prediction, and each class's probability (classification)."""
    table = getattr(model, "oof_table", None)
    if not table:
        return False  # a model saved before 6.2 does not keep them
    pred = pd.DataFrame(table["predictions"])
    frame = pd.DataFrame({"row": table["rows"], "target": table["target"]})
    if model.task_type == "REGRESSION":
        frame["prediction"] = pred.iloc[:, 0].to_numpy()
    else:
        classes = [str(c) for c in model.class_order]
        frame["prediction"] = [classes[i] for i in pred.to_numpy().argmax(axis=1)]
        for i, c in enumerate(classes):
            frame[f"prob_{c}"] = pred.iloc[:, i].to_numpy()
    frame.to_csv(run_dir / OOF_FILE, index=False)
    return True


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


def _relative(path: Path, run_dir: Path) -> str:
    """A path the notebook can use from its own folder (the run folder), else the absolute path."""
    try:
        return path.resolve().relative_to(run_dir.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _score_code(task_type: str, classes: list[str]) -> str:
    """The exact scoring Vixana reports (``compute_task_metrics``), written with scikit-learn only."""
    if task_type == "REGRESSION":
        return (
            "import numpy as np\n"
            "from sklearn import metrics as M\n\n"
            "def vixana_scores(truth, prediction):\n"
            "    y, p = np.asarray(truth, dtype=float), np.asarray(prediction, dtype=float)\n"
            "    return {'mae': M.mean_absolute_error(y, p), 'rmse': float(np.sqrt(M.mean_squared_error(y, p))),\n"
            "            'r2': M.r2_score(y, p)}")
    extra = ("    out['roc_auc'] = M.roc_auc_score(y, p[:, 1])\n    out['f1'] = M.f1_score(y, labels)\n"
             if task_type == "BINARY" else
             "    out['f1_macro'] = M.f1_score(y, labels, average='macro')\n"
             "    try:\n"
             "        out['roc_auc_ovr'] = M.roc_auc_score(y, p, multi_class='ovr', labels=list(range(len(CLASSES))))\n"
             "    except ValueError:\n"
             "        pass\n")
    return (
        "import numpy as np\n"
        "from sklearn import metrics as M\n\n"
        f"CLASSES = {classes!r}\n\n"
        "def vixana_scores(truth, proba):\n"
        "    \"\"\"Probabilities are clipped and renormalised, the label is the most likely class.\"\"\"\n"
        "    index = {c: i for i, c in enumerate(CLASSES)}\n"
        "    truth = np.asarray(truth, dtype=object)\n"
        "    keep = np.array([str(v) in index for v in truth])\n"
        "    y = np.array([index[str(v)] for v in truth[keep]], dtype=int)\n"
        "    p = np.clip(np.asarray(proba, dtype=float)[keep], 1e-15, 1.0)\n"
        "    p = p / p.sum(axis=1, keepdims=True)\n"
        "    labels = p.argmax(axis=1)\n"
        "    out = {'accuracy': M.accuracy_score(y, labels), 'balanced_accuracy': M.balanced_accuracy_score(y, labels),\n"
        "           'log_loss': M.log_loss(y, p, labels=list(range(len(CLASSES))))}\n"
        + extra +
        "    return out")


def write_setup_notebook(run_dir: Path, model: Any, *, dataset_path: Path, target_col: str,
                         run_id: str, metrics: dict[str, Any], comparison: dict[str, Any] | None = None,
                         test_path: Path | None = None, oof_written: bool = False) -> Path:
    """The results notebook. It uses only this folder: the trained model, the data and the saved predictions; it
    never retrains. Run all ends on the scores Vixana reported, recomputed here, with a check that they match."""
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
    regression = model.task_type == "REGRESSION"
    classes = [str(c) for c in model.class_order]
    board = [r for r in model.leaderboard() if r["status"] == "COMPLETED"]
    oof = metrics.get("oof", {})
    test = metrics.get("test") or {}
    primary = model.metric_id
    budget = summary["budget_seconds"]
    lower_better = primary not in ("roc_auc", "accuracy", "balanced_accuracy", "r2", "f1", "f1_macro")
    route_key = "regression" if regression else "classification"
    prep_options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if regression else {})}
    data_file = _relative(dataset_path, run_dir)
    task = {"REGRESSION": "regression", "BINARY": "binary classification"}.get(model.task_type, "multiclass classification")

    cells = [
        new_markdown_cell(
            f"# {system}: results\n\n"
            f"Vixana trained a model to predict **`{target_col}`** from `{dataset_path.name}` "
            f"({task}, judged by **{primary}**). This notebook uses only what is in this folder: it loads the model "
            "Vixana kept, predicts with it, and recomputes the scores Vixana reported, so **Run all** ends on the same "
            "numbers.\n\n"
            f"- Engine: {system} ({'GPU' if engine == 'gpu' else 'CPU'}), time budget {budget:.0f} s, seed {summary['seed']}\n"
            f"- Run: `{run_id}`"),
        new_markdown_cell(
            "## Scores Vixana reported\n\n"
            "**Out-of-fold**: every training row was predicted by models that never trained on it."
            + (" **Test**: the separate test file." if test else "") + "\n\n"
            + _markdown_table([{"metric": k, "out_of_fold": v, **({"test": test.get(k)} if test else {})}
                               for k, v in oof.items() if k not in ("rows_scored", "rows_unseen_class")],
                              ["metric", "out_of_fold"] + (["test"] if test else []))),
        new_markdown_cell("## 1. Load the trained model"),
        new_code_cell(
            "from pathlib import Path\n"
            "import json\n"
            "import pandas as pd\n"
            "from backend.automl.vixana_engines import load_model\n\n"
            "RUN_DIR = Path.cwd()  # this notebook's folder: the experiment's output folder\n"
            f"model = load_model(RUN_DIR / {MODEL_FILE.as_posix()!r})\n"
            "reported = json.loads((RUN_DIR / 'metrics.json').read_text())\n"
            "print(model.summary()['system'], '|', len(model.leaderboard()), 'candidates')"),
        new_markdown_cell("The models that finished, best first. The final model is the weighted blend of the ones with an "
                          f"ensemble weight above zero (CV score = {primary}, "
                          + ("lower is better)." if lower_better else "higher is better).")),
        new_code_cell("board = pd.DataFrame([r for r in model.leaderboard() if r['status'] == 'COMPLETED'])\n"
                      "board[['model', 'cv_score', 'ensemble_weight', 'seconds']]"),
        new_markdown_cell("## 2. Predict\n\nThe model takes rows with the same columns as the training table "
                          f"(without `{target_col}`). Here, the first ten training rows:"),
        new_code_cell(
            f"data = pd.read_csv(RUN_DIR / {data_file!r})\n"
            f"X = data.drop(columns=[{target_col!r}])\n"
            f"pd.DataFrame({{'{target_col}': data[{target_col!r}].head(10), 'prediction': model.predict(X.head(10))}})"),
    ]
    if not regression:
        cells.append(new_code_cell(
            f"pd.DataFrame(model.predict_proba(X.head(5)), columns={classes!r}).round(4)  # class probabilities"))
    cells.append(new_markdown_cell(
        "## 3. Check the reported scores\n\n"
        "The same scoring Vixana uses, written with scikit-learn only."))
    cells.append(new_code_cell(_score_code(model.task_type, classes)))
    checks: list[str] = []
    if oof_written:
        cells.append(new_markdown_cell(
            "**Out-of-fold.** `oof_predictions.csv` holds each training row's prediction from the models that did not "
            "see it, saved when the run finished."))
        if regression:
            cells.append(new_code_cell(
                f"oof = pd.read_csv(RUN_DIR / {OOF_FILE!r})\n"
                "oof_scores = vixana_scores(oof['target'], oof['prediction'])\n"
                "oof_scores"))
        else:
            cells.append(new_code_cell(
                f"oof = pd.read_csv(RUN_DIR / {OOF_FILE!r}, dtype={{'target': str}})\n"
                "oof_scores = vixana_scores(oof['target'], oof[[f'prob_{c}' for c in CLASSES]].to_numpy())\n"
                "oof_scores"))
        checks.append("('out-of-fold', oof_scores, reported['oof'])")
    if test and test_path is not None:
        test_file = _relative(test_path, run_dir)
        labels = ("t = t.astype(float)" if regression else
                  "t = t.map(lambda v: str(int(v)) if isinstance(v, float) and float(v).is_integer() else str(v))")
        cells.append(new_markdown_cell(f"**Test.** The model predicts the test file `{test_path.name}` now."))
        cells.append(new_code_cell(
            f"test = pd.read_csv(RUN_DIR / {test_file!r})\n"
            f"test = test[test[{target_col!r}].notna()].reset_index(drop=True)\n"
            f"t = test[{target_col!r}]\n{labels}\n"
            f"X_test = test.drop(columns=[{target_col!r}])\n"
            + ("test_scores = vixana_scores(t, model.predict(X_test))\n" if regression else
               "test_scores = vixana_scores(t, model.predict_proba(X_test))\n")
            + "test_scores"))
        checks.append("('test', test_scores, reported['test'])")
    if checks:
        cells.append(new_markdown_cell("### Same numbers as Vixana reported?"))
        cells.append(new_code_cell(
            "rows = []\n"
            f"for kind, mine, theirs in [{', '.join(checks)}]:\n"
            "    for metric, value in mine.items():\n"
            "        if metric in theirs:\n"
            "            rows.append({'scores': kind, 'metric': metric, 'recomputed': value, 'reported': theirs[metric],\n"
            "                         'same': abs(float(value) - float(theirs[metric])) < 1e-9})\n"
            "check = pd.DataFrame(rows)\n"
            f"headline = check[check.metric == {primary!r}].iloc[0]\n"
            "print(f\"{headline.metric} ({headline.scores}) = {headline.recomputed:.6f}; Vixana reported \"\n"
            "      f\"{headline.reported:.6f}: {'same' if check.same.all() else 'DIFFERENT'}\")\n"
            "check"))
    else:
        cells.append(new_markdown_cell("This run was saved without its out-of-fold predictions (a model from before "
                                       "Vixana 6.2), so its scores cannot be recomputed here."))
    cells += [
        *([new_markdown_cell(_comparison_markdown(comparison))] if comparison else []),
        new_markdown_cell("## How Vixana built it\n\n"
                          f"- Route: `{summary['route']}` ({summary['core_identity']})\n"
                          f"- Frozen settings: `{summary['freeze_record']}` (options key `{options_key}`)\n\n"
                          "### Table preparation (fitted on the training rows only)\n\n```json\n"
                          + json.dumps(prep_options, indent=1) + "\n```\n\nWhat it did on this dataset:\n\n```json\n"
                          + json.dumps(summary["prep_report"], indent=1) + "\n```\n\n"
                          f"### Core options (`{route_key}` route, frozen)\n\n```json\n"
                          + json.dumps({**routes[route_key], **routes.get("gpu", {})}, indent=1) + "\n```\n\n"
                          + _guard_markdown(summary) + "### Core notes\n\n"
                          + "\n".join(f"- {n}" for n in summary["notes"])
                          + f"\n\n*{EXECUTION_CLASS}: research build; no production claim.*"),
    ]
    nb = new_notebook(cells=cells, metadata={
        "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
        "vixana": {"run_id": run_id, "execution_class": EXECUTION_CLASS, "freeze_record": summary["freeze_record"],
                   "engine": engine},
    })
    path = run_dir / NOTEBOOK_NAME
    nbformat.write(nb, str(path))
    return path
