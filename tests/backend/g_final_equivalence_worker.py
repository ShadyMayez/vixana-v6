"""Helper for ``test_g_final_app.py``; runs in the GPU venv, in two processes.

    python g_final_equivalence_worker.py app <task> <rows> <work_dir>   # this checkout: app G-final
    python g_final_equivalence_worker.py ref <work_dir>                 # PYTHONPATH = research root: frozen arm

``app`` fits ``VixanaGFinalModel`` on a synthetic table (seed 7; a 3,600 s budget that never binds, since the
frozen lane cannot run without one), predicts the held-out rows and
writes the research bundle built from the same inputs; ``ref`` runs ``tools.research.systems.run_vixana_g1_2`` on
that bundle with the frozen ``vixana_g1_2@final`` options. The neural candidate is off on both sides (as in
``test_core_v5_7_app``) to keep the run short.
"""

from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np

BUDGET = 3600.0


def table(task: str, n: int):
    import pandas as pd
    rng = np.random.default_rng(11)
    df = pd.DataFrame({"x1": rng.normal(size=n), "x 2": rng.normal(size=n), "city": rng.choice(["a", "b", "c"], n),
                       "when": pd.date_range("2021-01-01", periods=n, freq="D").strftime("%Y-%m-%d")})
    s = df["x1"] - df["x 2"] + (df["city"] == "a") + rng.normal(scale=0.4, size=n)
    if task == "regression":
        df["target"] = s * 10 + 50
    elif task == "binary":
        df["target"] = np.where(s > 0.6, "yes", "no")
    else:
        df["target"] = np.asarray(["lo", "mid", "hi"], dtype=object)[np.digitize(s, [-0.5, 0.8])]
    cut = int(0.8 * n)
    return df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)


def no_neural(options: dict) -> dict:
    options = json.loads(json.dumps(options))
    for route in ("classification", "regression"):
        options["core_g1"][route]["neural"] = False
    return options


def app(task: str, n: int, work: Path) -> None:
    from backend.automl import vixana_core_g_final as G
    from backend.automl.vixana_core_v5_7 import _column_dict

    frozen = G.g_final_options
    G.g_final_options = lambda: no_neural(frozen())
    train, evals = table(task, n)
    model = G.VixanaGFinalModel().fit(train, "target", budget_seconds=BUDGET, seed=7, threads=2,
                                      n_eval_hint=len(evals))
    features = evals.drop(columns=["target"])
    pred = model.predict_proba(features) if model.task_type != "REGRESSION" else model.predict(features)[:, None]
    targets = (train["target"].astype(float).tolist() if model.task_type == "REGRESSION"
               else train["target"].astype(str).tolist())
    bundle = {**no_neural(frozen()), "task_type": model.task_type, "metric_id": model.metric_id,
              "class_order": list(model.class_order), "positive_class": model.positive_class, "seed": 7, "threads": 2,
              "framework_budget_seconds": BUDGET,
              "train_features": _column_dict(train, model.feature_names), "train_targets": targets,
              "train_row_ids": [str(i) for i in range(len(train))],
              "eval_features": _column_dict(features, model.feature_names),
              "eval_row_ids": [f"e{i}" for i in range(len(features))]}
    (work / "bundle.pkl").write_bytes(pickle.dumps(bundle))
    report = model.fit_report
    (work / "app.json").write_text(json.dumps({
        "route": model.route, "predictions": np.asarray(pred, dtype=float).tolist(),
        "weights": report.ensemble_weights, "candidates": [c.learner for c in report.candidates],
        "scores": [c.score for c in report.candidates], "notes": report.notes}))


def ref(work: Path) -> None:
    from tools.research.systems import run_vixana_g1_2

    out = run_vixana_g1_2(pickle.loads((work / "bundle.pkl").read_bytes()))
    (work / "ref.json").write_text(json.dumps({
        "route": out["route"], "predictions": out["predictions"], "weights": out["ensemble_weights"],
        "candidates": [c["learner"] for c in out["candidates"]], "scores": [c["score"] for c in out["candidates"]],
        "notes": out["notes"]}))


if __name__ == "__main__":
    if sys.argv[1] == "app":
        app(sys.argv[2], int(sys.argv[3]), Path(sys.argv[4]))
    else:
        ref(Path(sys.argv[2]))
