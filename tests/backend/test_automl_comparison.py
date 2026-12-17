"""Core V5.7 comparisons: system validation, Gate 5 binding, and one split scored for every system."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import backend.main as main_module
from backend.automl.comparison import run as comparison


def test_normalize_systems_orders_and_validates():
    assert comparison.normalize_systems("mljar, autogluon163,core_v5_7,,h2o") == ["autogluon163", "h2o", "mljar"]
    assert comparison.normalize_systems(None) == []
    with pytest.raises(ValueError):
        comparison.normalize_systems("autogluon163,tabpfn")


def test_comparator_list_is_bound_into_the_admitted_resource_identity():
    cfg = {"min_run_minutes": 12}
    plain = main_module._gate5_resource_policy_identity(cfg)
    assert plain == main_module._gate5_resource_policy_identity(cfg, [])  # unchanged without a comparison
    a = main_module._gate5_resource_policy_identity(cfg, ["h2o", "flaml270"])
    assert a == main_module._gate5_resource_policy_identity(cfg, ["flaml270", "h2o"])
    assert a != plain and a != main_module._gate5_resource_policy_identity(cfg, ["h2o"])


def test_run_endpoint_rejects_comparisons_outside_core_v5_7(tmp_path):
    from fastapi.testclient import TestClient

    client = TestClient(main_module.app)
    csv = b"x,y\n1,a\n2,b\n3,a\n4,b\n"
    bad = client.post("/run", files={"file": ("d.csv", csv, "text/csv")},
                      data={"target_col": "y", "goal_metric": "0.9", "max_minutes": "1",
                            "architecture_mode": "v5_pipeline", "compare_systems": "flaml270"})
    assert bad.status_code == 422
    unknown = client.post("/run", files={"file": ("d.csv", csv, "text/csv")},
                          data={"target_col": "y", "goal_metric": "0.9", "max_minutes": "1",
                                "architecture_mode": "core_v5_7", "compare_systems": "tabpfn"})
    assert unknown.status_code == 422


def test_every_system_is_cross_validated_on_the_same_folds(tmp_path, monkeypatch):
    """Comparators run as child processes; here every child uses this interpreter, where FLAML is
    installed and AutoGluon is not, so one completes and one fails cleanly."""
    pytest.importorskip("flaml")
    monkeypatch.setattr(comparison, "interpreter", lambda _system: Path(sys.executable))
    rng = np.random.default_rng(1)
    n = 220
    df = pd.DataFrame({"a": rng.normal(size=n), "b": rng.normal(size=n), "c": rng.choice(["u", "v"], n)})
    df["y"] = np.where(df["a"] + (df["c"] == "u") > 0.3, "yes", "no")
    updates: list[dict] = []
    result = comparison.run_comparison(df=df, target_col="y", systems=["flaml270", "autogluon163"],
                                       budget_seconds=20, threads=2, seed=3, run_dir=tmp_path,
                                       on_update=updates.append)
    by = {r.system: r for r in result.results}
    assert result.folds == 5 and result.holdout_rows == n and result.train_rows == n - n // 5
    assert by["core_v5_7"].status == "COMPLETED" and 0.5 < by["core_v5_7"].primary <= 1.0
    # every row is scored once, by a model that never saw it
    assert by["core_v5_7"].metrics["rows_scored"] == n and by["flaml270"].metrics["rows_scored"] == n
    assert by["flaml270"].status == "COMPLETED" and by["flaml270"].total_seconds >= by["flaml270"].seconds
    assert sorted(p.name for p in (tmp_path / "comparison" / "flaml270").iterdir()) == [f"fold{i}" for i in range(1, 6)]
    assert by["autogluon163"].status == "FAILED" and "autogluon" in by["autogluon163"].error.lower()
    assert by["autogluon163"].error.startswith("fold 1:")
    assert sorted(r.rank for r in result.results if r.rank) == [1, 2]
    assert result.model is not None and result.model.task_type == "BINARY"
    assert any(u["results"][1]["status"] == "RUNNING" for u in updates)  # live progress for the UI
    assert any(u["results"][1].get("progress") == "fold 3 of 5" for u in updates)
    assert result.model.oof_metrics["rows_scored"] == n  # the kept model is trained on every row
    saved = json.loads((tmp_path / "comparison.json").read_text())
    assert saved["metric_id"] == "roc_auc" and len(saved["results"]) == 3
    assert (tmp_path / "comparison.csv").is_file()
    assert not list(tmp_path.glob("comparison/*/input_bundle.pkl"))  # data copies are removed
    # the noise check, own validation, like-for-like time and the predictions to recheck the scores
    sig = saved["significance"]
    assert sig["top"] in ("core_v5_7", "flaml270") and set(sig["systems"]) == {"core_v5_7", "flaml270"}
    assert {r["verdict"] for r in saved["results"] if r["status"] == "COMPLETED"} <= {"top", "tied", "behind"}
    assert by["core_v5_7"].own_validation is not None and by["flaml270"].own_validation is not None
    assert by["flaml270"].process_seconds >= by["flaml270"].seconds  # start-up is not counted in train time
    preds = pd.read_csv(tmp_path / "holdout_predictions.csv")
    pos = result.model.positive_class
    assert len(preds) == n and {"row_id", "truth", f"core_v5_7_p_{pos}", f"flaml270_p_{pos}"} <= set(preds.columns)
    assert preds[f"core_v5_7_p_{pos}"].notna().all() and preds[f"flaml270_p_{pos}"].notna().all()
    assert sorted(preds["fold"].unique().tolist()) == [1, 2, 3, 4, 5]
    assert len(by["core_v5_7"].fold_scores) == 5
    assert abs(by["core_v5_7"].primary - float(np.mean(by["core_v5_7"].fold_scores))) < 1e-12  # mean of folds
    assert "tied" in saved["protocol"] and saved["protocol"].startswith("5-fold cross-validation on all 220 rows")


def test_folds_cover_every_row_once_and_keep_rare_classes():
    labels = pd.Series(["a"] * 50 + ["b"] * 7 + ["c"] * 3)
    folds = comparison.cv_folds(labels, len(labels), seed=4)
    assert len(folds) == 3  # the rarest class has 3 rows, so at most 3 stratified folds
    tests = np.concatenate([te for _, te in folds])
    assert sorted(tests.tolist()) == list(range(len(labels)))
    for tr, te in folds:
        assert not set(tr) & set(te) and {"a", "b", "c"} <= set(labels.iloc[tr])
    assert comparison.global_class_order(pd.Series(["no"] * 8 + ["yes"] * 2)) == (["no", "yes"], "yes")
    aligned = comparison._align(np.array([[0.2, 0.8]]), ["b", "a"], ["a", "b", "c"])
    assert aligned.tolist() == [[0.8, 0.2, 0.0]]


def test_bootstrap_calls_a_real_gap_a_win_and_noise_a_tie():
    from backend.automl.comparison.verdict import bootstrap_verdicts

    rng = np.random.default_rng(0)
    n = 400
    y = rng.integers(0, 2, n)
    good = np.clip(y * 0.6 + rng.normal(0.2, 0.15, n), 0.01, 0.99)  # separates the classes well
    bad = np.clip(rng.uniform(0, 1, n), 0.01, 0.99)                 # no signal
    twin = np.clip(good + rng.normal(0, 0.01, n), 0.01, 0.99)       # the same model, a hair of noise
    as_proba = lambda p: np.column_stack([1 - p, p])  # noqa: E731
    truth = np.where(y == 1, "yes", "no")
    real = bootstrap_verdicts("BINARY", "roc_auc", ["no", "yes"], truth,
                              {"a": as_proba(good), "b": as_proba(bad)}, higher_is_better=True, seed=1)
    assert real["top"] == "a" and real["winner"] == "a" and real["systems"]["b"]["verdict"] == "behind"
    assert real["systems"]["b"]["low"] > 0
    noise = bootstrap_verdicts("BINARY", "roc_auc", ["no", "yes"], truth,
                               {"a": as_proba(good), "c": as_proba(twin)}, higher_is_better=True, seed=1)
    other = "c" if noise["top"] == "a" else "a"
    assert noise["winner"] is None and noise["systems"][other]["verdict"] == "tied"
    assert noise["systems"][other]["low"] <= 0 <= noise["systems"][other]["high"]
    # lower-is-better metrics: the gap is still reported as >= 0 for the systems behind
    errs = bootstrap_verdicts("REGRESSION", "mae", [], rng.normal(size=n),
                              {"x": rng.normal(size=n) * 0.1, "z": rng.normal(size=n) * 3}, higher_is_better=False)
    assert errs["top"] == "x" and errs["systems"]["z"]["gap"] > 0 and errs["winner"] == "x"


def test_cross_validated_check_scores_the_mean_of_folds():
    """Two folds whose models use different scales: pooled AUC punishes that, the mean of per-fold AUC does not."""
    from backend.automl.comparison.verdict import bootstrap_verdicts

    rng = np.random.default_rng(2)
    n = 600
    y = rng.integers(0, 2, n)
    fold = np.repeat([1, 2], n // 2)
    signal = y + rng.normal(0, 0.8, n)
    same = 1 / (1 + np.exp(-signal))
    shifted = np.where(fold == 1, same * 0.3, 0.7 + same * 0.3)  # same ranking inside each fold, other scale
    as_proba = lambda p: np.column_stack([1 - p, p])  # noqa: E731
    truth = np.where(y == 1, "yes", "no")
    out = bootstrap_verdicts("BINARY", "roc_auc", ["no", "yes"], truth,
                             {"a": as_proba(same), "b": as_proba(shifted)}, higher_is_better=True, seed=3, groups=fold)
    assert abs(out["systems"]["b"]["gap"] if out["top"] == "a" else out["systems"]["a"]["gap"]) < 1e-12
    assert out["winner"] is None
