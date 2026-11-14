"""Core V5.7.1 in the app: the fit/predict copy is the frozen V5.7 algorithm, the V5.7.1 small-data guard matches
the reference runner, and the model saves, loads and predicts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.automl import vixana_core_v5_7 as app
from backend.automl.v6 import research_core_v5_5_1 as V551
from backend.automl.v6 import research_core_v5_7 as V57
from backend.automl.v6.app_core_v5_7 import fit_retained
from backend.automl.v6.research_core_v2 import _frame

REPO = Path(__file__).resolve().parents[2]
FROZEN_SOURCES = (
    "backend/automl/v6/research_core_v5_7.py",
    "backend/automl/v6/research_prep_v5_6.py",
    "backend/automl/v6/research_core_v5_5_1.py",
    "backend/automl/v6/research_core_v5_1.py",
    "backend/automl/v6/research_core_v5.py",
    "backend/automl/v6/research_core_v4.py",
    "backend/automl/v6/research_core_v2.py",
    "docs/research/v5_2_portfolio.json",
)


def test_frozen_sources_match_the_freeze_record():
    freeze = json.loads((REPO / "docs/research/core_v5_7_freeze.json").read_text())
    for rel in FROZEN_SOURCES:
        digest = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
        assert digest == freeze["source_sha256"][rel], rel
    assert app.frozen_routes() == freeze["config"]["core_v5_7"]
    assert app.small_data_guard() == (400, 1.0)  # core_v5_7_1_freeze.json, whose V5.7 options are V5.7's
    v2 = json.loads((REPO / "docs/research/vs_autogluon_v2_options.json").read_text())["vixana_core_v5_7_1"]
    final = json.loads((REPO / "docs/research/core_v5_7_1_final_freeze.json").read_text())
    assert v2 == final["options"] == json.loads((REPO / "docs/research/core_v5_7_1_freeze.json").read_text())["options"]
    assert v2["core_v5_7"] == app.frozen_routes() and (v2["small_rows"], v2["small_prior"]) == app.small_data_guard()


def _table(n: int, task: str, seed: int = 0) -> tuple[dict, list, dict, list[str]]:
    rng = np.random.default_rng(seed)
    a, b = rng.normal(size=n), rng.normal(size=n)
    cat = rng.choice(["x", "y", "z"], n)
    score = a + 0.5 * b + (cat == "x") * 0.8 + rng.normal(scale=0.5, size=n)
    feats = {"a": [float(v) for v in a], "b": [None if i % 17 == 0 else float(v) for i, v in enumerate(b)],
             "c": [str(v) for v in cat]}
    if task == "REGRESSION":
        y, classes = [float(v) for v in score], []
    elif task == "BINARY":
        y, classes = ["pos" if v > 0.6 else "neg" for v in score], ["neg", "pos"]
    else:
        y, classes = [("lo", "mid", "hi")[int(np.digitize(v, [-0.4, 0.6]))] for v in score], ["hi", "lo", "mid"]
    return {k: v[: int(0.8 * n)] for k, v in feats.items()}, y[: int(0.8 * n)], \
        {k: v[int(0.8 * n):] for k, v in feats.items()}, classes


def _routes(task: str) -> tuple[type, dict]:
    routes = app.frozen_routes()
    if task == "REGRESSION":
        return V57.CoreV57Config, app._core_options(routes["regression"], None)
    return V551.CoreV551Config, app._core_options(routes["classification"], None)


@pytest.mark.parametrize("task,metric,n", [("BINARY", "roc_auc", 150), ("MULTICLASS", "log_loss", 150),
                                          ("REGRESSION", "mae", 150)])
def test_retained_fit_predict_equals_frozen_core(task, metric, n):
    """No time budget and the same seed: identical candidates, weights and evaluation predictions."""
    train, y, evals, classes = _table(n, task)
    Config, opts = _routes(task)
    opts["neural"] = False  # keeps the test light; the neural path is covered by the app smoke test
    config = Config(**opts)
    positive = "pos" if task == "BINARY" else None
    ids = [str(i) for i in range(len(y))]
    eval_ids = [f"e{i}" for i in range(len(evals["a"]))]
    run = V57.run_core_v5_7 if task == "REGRESSION" else V551.run_core_v5_5_1
    frozen = run(config=config, task_type=task, metric_id=metric, class_order=classes, positive_class=positive,
                 seed=7, threads=2, train_features=train, train_targets=y, train_row_ids=ids,
                 eval_features=evals, eval_row_ids=eval_ids)
    model, report, cats = fit_retained(config=config, task_type=task, metric_id=metric, class_order=classes,
                                       positive_class=positive, seed=7, threads=2, train_features=train,
                                       train_targets=y, n_eval_hint=len(eval_ids))
    assert report.ensemble_weights == pytest.approx(frozen.ensemble_weights)
    assert [c.learner for c in report.candidates] == [c.learner for c in frozen.candidates]
    assert [c.score for c in report.candidates] == pytest.approx([c.score for c in frozen.candidates], nan_ok=True)
    X_eval, _ = _frame(evals, cats)
    np.testing.assert_allclose(model.predict(X_eval), np.asarray(frozen.eval_predictions), rtol=1e-6, atol=1e-6)


def _frame_for(task: str, n: int = 260) -> pd.DataFrame:
    rng = np.random.default_rng(3)
    df = pd.DataFrame({"x1": rng.normal(size=n), "x 2": rng.normal(size=n), "city": rng.choice(["a", "b"], n),
                       "when": pd.date_range("2021-01-01", periods=n, freq="D").strftime("%Y-%m-%d")})
    s = df["x1"] - df["x 2"] + (df["city"] == "a")
    if task == "regression":
        df["target"] = s * 10 + rng.normal(size=n)
    else:
        df["target"] = np.where(s > 0.5, "yes", "no")
    return df


def test_app_model_trains_saves_loads_and_predicts(tmp_path):
    df = _frame_for("classification")
    model = app.VixanaCoreV57Model().fit(df, "target", budget_seconds=45, threads=2)
    assert model.task_type == "BINARY" and model.metric_id == "roc_auc"
    assert model.positive_class == df["target"].value_counts().idxmin()
    assert 0.5 < model.oof_metrics["roc_auc"] <= 1.0
    proba = model.predict_proba(df.head(5))
    assert proba.shape == (5, 2) and np.allclose(proba.sum(axis=1), 1.0)
    path = model.save(tmp_path / "m.pkl")
    loaded = app.VixanaCoreV57Model.load(path)
    np.testing.assert_allclose(loaded.predict_proba(df.head(20)), model.predict_proba(df.head(20)))
    assert set(loaded.predict(df.drop(columns=["target"]).head(20))) <= {"yes", "no"}
    assert any(r["status"] == "COMPLETED" for r in model.leaderboard())


def test_task_inference():
    assert app.infer_task_type(pd.Series([1.5, 2.25, 3.0] * 20 + list(range(40)))) == "REGRESSION"
    assert app.infer_task_type(pd.Series(["a", "b"] * 10)) == "BINARY"
    assert app.infer_task_type(pd.Series([0, 1, 2] * 10)) == "MULTICLASS"
    with pytest.raises(ValueError):
        app.infer_task_type(pd.Series(["a", "b"]), "regression")


def _iris_like(n: int, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    y = rng.choice(["setosa", "versicolor", "virginica"], n, p=[0.5, 0.3, 0.2])
    shift = pd.Series(y).map({"setosa": 0.0, "versicolor": 1.5, "virginica": 3.0}).to_numpy()
    return pd.DataFrame({"a": rng.normal(size=n) + shift, "b": rng.normal(size=n) - shift, "target": y})


class _Captured(Exception):
    pass


@pytest.mark.parametrize("rows,small", [(60, True), (400, False)])
def test_small_data_guard_switches_calibration_off_below_400_rows(monkeypatch, rows, small):
    seen = {}

    def capture(*, config, **_kw):
        seen["config"] = config
        raise _Captured

    monkeypatch.setattr("backend.automl.v6.app_core_v5_7.fit_retained", capture)
    model = app.VixanaCoreV57Model()
    with pytest.raises(_Captured):
        model.fit(_iris_like(rows), "target", budget_seconds=30)
    assert seen["config"].calibrate is (not small) and seen["config"].member_temperature is False
    assert model.route.startswith("v5_7_1:small(n=60,prior=1):" if small else "v5_7_1:v5_7:")


def test_small_classification_probabilities_shrink_towards_the_class_prior():
    """Reference ``run_vixana_core_v5_7_1``: p = (n p + s pi) / (n + s), pi = training class frequencies."""
    df = _iris_like(60)
    model = app.VixanaCoreV57Model().fit(df, "target", budget_seconds=30, threads=2)
    assert model.fit_report.temperature is None
    n = len(df)
    pi = df["target"].value_counts(normalize=True).reindex(model.class_order).to_numpy()
    from backend.automl.v6.research_core_v2 import _frame
    frame, _ = _frame(model.prep.transform(app._column_dict(df.head(8), model.feature_names)), model.categories)
    core = np.asarray(model.core.predict(frame), dtype=float)
    np.testing.assert_allclose(model.predict_proba(df.head(8)), (n * core + pi) / (n + 1))
    assert np.all(model.predict_proba(df.head(8)) >= pi / (n + 1) - 1e-12)  # never a near-zero probability
    assert model.summary()["small_data_guard"]["train_rows"] == n
