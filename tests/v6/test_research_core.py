"""RESEARCH_ONLY Core runner: estimator parity, label custody and independent scoring."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

from backend.automl.v6 import learner_adapters
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.research_core import (
    EXECUTION_CLASS,
    ResearchCoreRunner,
    build_core_estimator,
    compute_inner_split,
    derive_slot_seed,
    rows_digest,
)
from tools.research.independent_scorer import score


@pytest.mark.parametrize("task_type", [TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION])
@pytest.mark.parametrize("learner_id", ["linear", "hist_gradient_boosting", "extra_trees", "catboost"])
def test_research_estimator_matches_adapter_construction(monkeypatch, task_type, learner_id):
    if learner_id == "linear":
        learner_id = "ridge_regression" if task_type is TaskType.REGRESSION else "logistic_regression"
    captured = {}

    def capture(estimator, X, y):
        captured["estimator"] = estimator
        return estimator

    monkeypatch.setattr(learner_adapters, "guarded_backend_fit", capture)
    adapter = learner_adapters.resolve_learner_adapter(learner_id)(
        learner_id=learner_id, seed=999734655, thread_limit=2, task_type=task_type)
    X = np.zeros((4, 2))
    y = [0.0, 1.0, 2.0, 3.0] if task_type is TaskType.REGRESSION else ["a", "b", "a", "c"]
    adapter.fit(X=X, y=y)
    expected = captured["estimator"]
    mirrored = build_core_estimator(adapter, task_type)
    assert type(mirrored) is type(expected)
    assert mirrored.get_params() == expected.get_params()


def test_credit_g_seed_and_row_identity_reproduce_recorded_values():
    assert derive_slot_seed("vixana-b0/credit-g-slot-seed/1", 168757, "VIXANA_CORE", 0, 0, 42) == 999734655
    assert rows_digest([str(i) for i in range(1000)]) == (
        "cb88c247513aefa5aa24be76cb5df285105ff4041dc4eda601082af9cf3f075f")


def _synthetic(n, seed=0):
    rng = random.Random(seed)
    feats = {"num_a": [], "num_b": [], "cat_c": []}
    y = []
    for _ in range(n):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        c = rng.choice(["x", "y", "z"])
        feats["num_a"].append(a)
        feats["num_b"].append(b)
        feats["cat_c"].append(c)
        y.append("bad" if a + (0.8 if c == "x" else 0) + rng.gauss(0, 0.5) > 0.5 else "good")
    return feats, y


def test_runner_executes_seventeen_fits_without_eval_labels():
    feats, y = _synthetic(260)
    tr, te = list(range(200)), list(range(200, 260))
    spec = TaskSpec(task_id="synthetic", task_type=TaskType.BINARY, target_column="class",
                    metric=MetricSpec("roc_auc", MetricDirection.MAXIMIZE, "roc_auc", "roc_auc"),
                    class_labels=("good", "bad"))
    result = ResearchCoreRunner(seed=7, thread_limit=1).run(
        task_spec=spec, openml_task_id=1, dataset_digest="0" * 64,
        train_features={c: [v[i] for i in tr] for c, v in feats.items()},
        train_targets=[y[i] for i in tr], train_row_ids=[str(i) for i in tr],
        eval_features={c: [v[i] for i in te] for c, v in feats.items()}, eval_row_ids=[str(i) for i in te],
    )
    assert result.execution_class == EXECUTION_CLASS
    assert len(result.fit_receipts) == 4 + len(result.feature_programs) + 4 + 1
    assert result.fit_receipts[-1].phase == "locked_refit"
    assert result.leakage_audit["outer_eval_labels_supplied"] is False
    probs = np.asarray(result.eval_predictions)
    assert probs.shape == (60, 2) and np.allclose(probs.sum(axis=1), 1.0)
    auc = score("roc_auc", [y[i] for i in te], result.eval_predictions, ("good", "bad"), "bad")
    assert auc["probability_column"] == 1 and auc["value"] > 0.6


def test_regression_inner_split_is_deterministic_partition():
    spec = TaskSpec(task_id="r", task_type=TaskType.REGRESSION, target_column="t",
                    metric=MetricSpec("mae", MetricDirection.MINIMIZE, "mae", "mae"))
    ids = [str(i) for i in range(101)]
    fit, val = compute_inner_split(spec, 5, ids, [float(i) for i in range(101)])
    assert len(val) == 20 and set(fit) | set(val) == set(ids) and not set(fit) & set(val)
    assert (fit, val) == compute_inner_split(spec, 5, ids, [0.0] * 101)


def test_independent_scorer_respects_positive_class_column():
    y = ["good", "bad", "bad", "good"]
    p = [[0.9, 0.1], [0.2, 0.8], [0.4, 0.6], [0.7, 0.3]]
    assert score("roc_auc", y, p, ("good", "bad"), "bad")["value"] == 1.0
    swapped = [[b, a] for a, b in p]
    assert score("roc_auc", y, swapped, ("good", "bad"), "bad")["value"] == 0.0
    with pytest.raises(ValueError):
        score("roc_auc", y, [[0.5, 0.6]] * 4, ("good", "bad"), "bad")


def test_semantic_grammar_rejects_unknown_columns_and_ops():
    from tools.research.semantic import random_proposals, schema, validate
    cols = schema({"amount": [1.0, 2.0], "age": [30.0, 40.0], "job": ["a", "b"]})
    good = validate([{"op": "ratio", "a": "amount", "b": "age"}, {"op": "group_mean", "a": "amount", "g": "job"},
                     {"op": "ratio", "a": "amount", "b": "amount"}, {"op": "exec", "a": "amount"},
                     {"op": "ratio", "a": "missing", "b": "age"}, {"op": "ratio", "a": "amount", "b": "age"}], cols)
    assert good == [{"op": "ratio", "a": "amount", "b": "age"}, {"op": "group_mean", "a": "amount", "g": "job"}]
    assert len(random_proposals(cols, 3, seed=1)) == 3


def test_group_mean_uses_training_rows_only():
    import pandas as pd
    from backend.automl.v6.research_core_v2 import apply_terms
    train = pd.DataFrame({"a": [1.0, 3.0], "g": pd.Categorical(["x", "x"], categories=["x"])})
    test = pd.DataFrame({"a": [100.0], "g": pd.Categorical(["x"], categories=["x"])})
    tr, (te,), names = apply_terms([{"op": "group_mean", "a": "a", "g": "g"}], train, [test])
    assert list(te[names[0]]) == [2.0]


def test_core_v2_gate_accepts_informative_feature():
    from backend.automl.v6.research_core_v2 import CoreV2Config, run_core_v2
    rng = np.random.default_rng(0)
    a, b = rng.uniform(1, 10, 600), rng.uniform(1, 10, 600)
    y = ["bad" if v > 1.0 else "good" for v in a / b]
    tr, te = range(500), range(500, 600)
    feats = {"a": list(a), "b": list(b), "noise": list(rng.normal(size=600))}
    res = run_core_v2(
        config=CoreV2Config(selection="holdout", ensemble=False, feature_gate=True), task_type="BINARY",
        metric_id="roc_auc", class_order=["good", "bad"], positive_class="bad", seed=3, threads=1,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te],
        feature_proposals=[{"op": "product", "a": "a", "b": "noise"}, {"op": "ratio", "a": "a", "b": "b"}])
    decisions = {json.dumps(r["term"], sort_keys=True): r["decision"] for r in res.feature_gate if r["term"]}
    assert decisions[json.dumps({"op": "ratio", "a": "a", "b": "b"}, sort_keys=True)] == "ACCEPT"
    auc = score("roc_auc", [y[i] for i in te], res.eval_predictions, ("good", "bad"), "bad")
    assert auc["value"] > 0.95


@pytest.mark.parametrize("task_type,metric_id", [("MULTICLASS", "log_loss"), ("REGRESSION", "mae")])
def test_core_v4_budgeted_run_produces_normalised_predictions(task_type, metric_id):
    from backend.automl.v6.research_core_v4 import CoreV4Config, run_core_v4
    rng = np.random.default_rng(1)
    x1, x2 = rng.normal(size=400), rng.normal(size=400)
    cat = rng.choice(["p", "q", "r"], size=400)
    if task_type == "REGRESSION":
        y, classes = list(3 * x1 + (cat == "q") + rng.normal(scale=0.1, size=400)), []
    else:
        y, classes = [("a", "b", "c")[int(v)] for v in np.digitize(x1 + 0.5 * x2, [-0.5, 0.5])], ["a", "b", "c"]
    feats = {"x1": list(x1), "x2": list(x2), "cat": list(cat)}
    tr, te = range(320), range(320, 400)
    res = run_core_v4(
        config=CoreV4Config(time_budget_seconds=20, mlp=False), task_type=task_type, metric_id=metric_id,
        class_order=classes, positive_class=None, seed=5, threads=1,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING" and res.regime == "small"
    assert res.wall_seconds < 30 and abs(sum(res.ensemble_weights.values()) - 1) < 1e-9
    preds = np.asarray(res.eval_predictions)
    assert preds.shape == (80, 3 if classes else 1)
    if classes:
        assert np.allclose(preds.sum(axis=1), 1.0)
        assert score("log_loss", [y[i] for i in te], res.eval_predictions, tuple(classes), None)["value"] < 0.6
    else:
        assert score("mae", [y[i] for i in te], res.eval_predictions, (), None)["value"] < 0.6


@pytest.mark.parametrize("task_type,metric_id,refit", [("MULTICLASS", "log_loss", True), ("REGRESSION", "mae", False)])
def test_core_v5_budgeted_run(task_type, metric_id, refit):
    from backend.automl.v6.research_core_v5 import CoreV5Config, run_core_v5
    rng = np.random.default_rng(2)
    x1, x2 = rng.normal(size=400), rng.normal(size=400)
    cat = rng.choice(["p", "q", "r"], size=400)
    if task_type == "REGRESSION":
        y, classes = list(3 * x1 + (cat == "q") + rng.normal(scale=0.1, size=400)), []
    else:
        y, classes = [("a", "b", "c")[int(v)] for v in np.digitize(x1 + 0.5 * x2, [-0.5, 0.5])], ["a", "b", "c"]
    feats = {"x1": list(x1), "x2": list(x2), "cat": list(cat)}
    tr, te = range(320), range(320, 400)
    res = run_core_v5(
        config=CoreV5Config(time_budget_seconds=30, refit=refit), task_type=task_type, metric_id=metric_id,
        class_order=classes, positive_class=None, seed=5, threads=1,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING" and res.wall_seconds < 40
    modes = {c.final_mode for c in res.candidates if c.learner in res.ensemble_weights}
    assert modes == ({"refit"} if refit else {"bag"})
    if classes:
        assert np.allclose(np.asarray(res.eval_predictions).sum(axis=1), 1.0)
        assert score("log_loss", [y[i] for i in te], res.eval_predictions, tuple(classes), None)["value"] < 0.6
    else:
        assert score("mae", [y[i] for i in te], res.eval_predictions, (), None)["value"] < 0.6


@pytest.mark.parametrize("opts", [{}, {"schedule": "fair_share"}, {"schedule": "fair_share_capped"},
                                  {"schedule": "fair_share", "hp_alternatives": True},
                                  {"schedule": "fair_share", "extra_seeds": 2},
                                  {"schedule": "fair_share", "repeat_cv": True}, {"refit": False, "calibrate": False}])
def test_core_v5_1_toggles(opts):
    from backend.automl.v6.research_core_v5_1 import CoreV51Config, run_core_v5_1
    rng = np.random.default_rng(3)
    x1, x2 = rng.normal(size=400), rng.normal(size=400)
    cat = rng.choice(["p", "q", "r"], size=400)
    y, classes = [("a", "b", "c")[int(v)] for v in np.digitize(x1 + 0.5 * x2, [-0.5, 0.5])], ["a", "b", "c"]
    feats = {"x1": list(x1), "x2": list(x2), "cat": list(cat)}
    tr, te = range(320), range(320, 400)
    res = run_core_v5_1(
        config=CoreV51Config(time_budget_seconds=30, **opts), task_type="MULTICLASS", metric_id="log_loss",
        class_order=classes, positive_class=None, seed=5, threads=1,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING" and res.wall_seconds < 36
    assert np.allclose(np.asarray(res.eval_predictions).sum(axis=1), 1.0)
    assert score("log_loss", [y[i] for i in te], res.eval_predictions, tuple(classes), None)["value"] < 0.6
    done = [c.learner for c in res.candidates if c.status == "COMPLETED"]
    if opts.get("schedule", "v5") != "v5" and not opts.get("hp_alternatives"):
        assert done[0] == "linear" and len(done) == 5
    if opts.get("hp_alternatives"):
        assert any(c.endswith("#alt") for c in done)
    if opts.get("extra_seeds"):
        assert any(c.seeds > 1 for c in res.candidates)
    if opts.get("repeat_cv"):
        assert any(c.cv_repeats == 2 for c in res.candidates)
    if opts.get("refit") is False:
        assert res.temperature is None
        assert {c.final_mode for c in res.candidates if c.learner in res.ensemble_weights} == {"bag"}


def test_core_v5_1_log_target_and_capped_growth():
    import time as _t
    from backend.automl.v6.research_core_v5_1 import CoreV51Config, _alternative, _fit_capped, run_core_v5_1
    rng = np.random.default_rng(4)
    x1, cat = rng.normal(size=400), rng.choice(["p", "q", "r"], size=400)
    y = list(np.exp(1.5 * x1 + 0.3 * (cat == "q") + rng.normal(scale=0.2, size=400)))
    feats = {"x1": list(x1), "cat": list(cat)}
    tr, te = range(320), range(320, 400)
    maes = {}
    for lt in (False, True):
        res = run_core_v5_1(
            config=CoreV51Config(time_budget_seconds=20, schedule="fair_share_capped", log_target=lt),
            task_type="REGRESSION", metric_id="mae", class_order=[], positive_class=None, seed=5, threads=1,
            train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
            train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
            eval_row_ids=[str(i) for i in te])
        assert ("log_target applied" in res.notes) == lt
        maes[lt] = score("mae", [y[i] for i in te], res.eval_predictions, (), None)["value"]
    assert maes[True] < maes[False]
    import pandas as pd
    X = pd.DataFrame({"a": rng.normal(size=3000), "b": rng.normal(size=3000)})
    yy = X["a"].to_numpy() * 2 + rng.normal(size=3000)
    est = _alternative("extra_trees", "REGRESSION", "rmse", 1, 1, 1, 3000, None)
    est.set_params(n_estimators=100000)
    start = _t.perf_counter()
    _fit_capped("extra_trees", est, X, yy, 1, True, start + 2.0)
    assert _t.perf_counter() - start < 6.0 and 50 <= est.n_estimators < 100000


def _v52_regression(n=400, levels=300, seed=6):
    rng = np.random.default_rng(seed)
    x1, hi = rng.normal(size=n), rng.integers(0, levels, size=n)
    y = list(np.abs(2 * x1 + 0.01 * hi + rng.normal(scale=0.3, size=n)))
    feats = {"x1": list(x1), "hi": [f"h{v}" for v in hi]}
    return feats, y


def test_core_v5_2_defaults_reproduce_v5_1():
    from backend.automl.v6.research_core_v5_1 import CoreV51Config, run_core_v5_1
    from backend.automl.v6.research_core_v5_2 import CoreV52Config, run_core_v5_2
    feats, y = _synthetic(300, seed=2)
    tr, te = range(240), range(240, 300)
    kw = dict(task_type="BINARY", metric_id="roc_auc", class_order=["bad", "good"], positive_class="bad", seed=5,
              threads=1, train_features={k: [v[i] for i in tr] for k, v in feats.items()},
              train_targets=[y[i] for i in tr], train_row_ids=[str(i) for i in tr],
              eval_features={k: [v[i] for i in te] for k, v in feats.items()}, eval_row_ids=[str(i) for i in te])
    v51 = run_core_v5_1(config=CoreV51Config(schedule="fair_share_capped", extra_seeds=2, log_target=True,
                                             repeat_cv=True), **kw)
    v52 = run_core_v5_2(config=CoreV52Config(), **kw)
    assert v51.ensemble_weights == v52.ensemble_weights
    assert np.allclose(v51.eval_predictions, v52.eval_predictions)


def test_core_v5_2_frozen_toggles_on_mae_regression():
    from backend.automl.v6.research_core_v5_2 import CoreV52Config, run_core_v5_2
    from tools.research.portfolio import resolve
    feats, y = _v52_regression()
    tr, te = range(320), range(320, 400)
    portfolio = resolve("docs/research/v5_2_portfolio.json", None, False)[:2]
    res = run_core_v5_2(
        config=CoreV52Config(time_budget_seconds=60, portfolio=portfolio, surrogate_candidates=True,
                             hgb_target_encoding=True),
        task_type="REGRESSION", metric_id="mae", class_order=[], positive_class=None, seed=5, threads=1,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING" and res.wall_seconds < 66
    status = {c.learner: c.status for c in res.candidates}
    assert status["hist_gradient_boosting"] == "COMPLETED"  # 300 levels: fails without F'
    assert {"lightgbm~l2", "catboost~l2", "hist_gradient_boosting~l2"} <= set(status)
    assert all(p["name"] in status for p in portfolio)
    assert score("mae", [y[i] for i in te], res.eval_predictions, (), None)["value"] < 1.0


def test_core_v5_2_target_encoding_is_out_of_fold():
    import pandas as pd
    from backend.automl.v6.research_core_v5_2 import target_encode
    levels = [f"l{i}" for i in range(40)] + ["only_once"] * 1
    train = pd.DataFrame({"c": pd.Categorical(levels * 1 + [f"l{i % 40}" for i in range(159)])})
    y = np.arange(len(train)) % 2
    test = pd.DataFrame({"c": pd.Categorical(["only_once", None], categories=train["c"].cat.categories)})
    enc_train, (enc_test,) = target_encode([train, test], y, 2, False, 1, 32)
    prior = y.mean()
    once = int(np.flatnonzero(train["c"].astype(str) == "only_once")[0])
    assert list(enc_train.columns) == ["c__te0"]
    assert enc_train["c__te0"].iloc[once] == pytest.approx(prior)          # its own label is never used
    assert enc_test["c__te0"].iloc[1] == pytest.approx(prior)              # missing level -> prior
    assert enc_test["c__te0"].iloc[0] == pytest.approx((y[once] + 10 * prior) / 11)


def _v54_config(**over):
    from backend.automl.v6.research_core_v5_4 import CoreV54Config
    base = dict(time_budget_seconds=40, screen=True, focus=True, knn=True, xgboost=True, neural=True, deep_bag=True,
                stack=True, surrogate_candidates=True, screen_surrogates=True, neural_bag_only=True,
                stack_lightgbm_min_rows=5000, focus_cv_max_rows=30000, l2=True, lgb_xt=True, bag_only=True,
                repeat_cv=False, l1_fraction=0.6, l2_end=0.97, screen_fraction=0.15, neural_priority=0.5,
                soft_budget_factor=1.2)
    base.update(over)
    return CoreV54Config(**base)


def test_core_v5_4_level_two_and_bagged_members():
    from backend.automl.v6.research_core_v5_4 import run_core_v5_4
    rng = np.random.default_rng(7)
    x1, x2, cat = rng.normal(size=500), rng.normal(size=500), rng.choice(["p", "q", "r"], size=500)
    y = [("a", "b", "c")[int(v)] for v in np.digitize(x1 * x2 + 0.3 * (cat == "q"), [-0.3, 0.3])]
    feats = {"x1": list(x1), "x2": list(x2), "cat": list(cat)}
    tr, te = range(400), range(400, 500)
    res = run_core_v5_4(
        config=_v54_config(), task_type="MULTICLASS", metric_id="log_loss", class_order=["a", "b", "c"],
        positive_class=None, seed=5, threads=2, train_features={k: [v[i] for i in tr] for k, v in feats.items()},
        train_targets=[y[i] for i in tr], train_row_ids=[str(i) for i in tr],
        eval_features={k: [v[i] for i in te] for k, v in feats.items()}, eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING" and res.wall_seconds < 40 * 1.2 + 6
    assert np.allclose(np.asarray(res.eval_predictions).sum(axis=1), 1.0)
    done = {c.learner for c in res.candidates if c.status == "COMPLETED"}
    assert any(n.startswith("l2~") for n in done) and any(n.startswith("l2 inputs") for n in res.notes)
    modes = {c.final_mode for c in res.candidates if c.learner in res.ensemble_weights}
    assert modes == {"bag"}  # bag_only with CV: fold models, no refit


def test_core_v5_4_holdout_regime_still_refits():
    from backend.automl.v6.research_core_v5_4 import run_core_v5_4
    rng = np.random.default_rng(8)
    n = 700
    x1 = rng.normal(size=n)
    y = list(2 * x1 + rng.normal(scale=0.3, size=n))
    feats = {"x1": list(x1)}
    tr, te = range(600), range(600, n)
    res = run_core_v5_4(
        config=_v54_config(cv_max_rows=100, focus_cv_max_rows=100, time_budget_seconds=20), task_type="REGRESSION",
        metric_id="mae", class_order=[], positive_class=None, seed=5, threads=2,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.selection_scheme == "holdout" and res.status == "PENDING_INDEPENDENT_SCORING"
    assert not any(c.learner.startswith("l2~") for c in res.candidates)  # level 2 needs CV
    members = [c for c in res.candidates if c.learner in res.ensemble_weights]
    # without CV every member is refit on all rows, except the neural net (fold models only, max2 rule)
    assert all(c.final_mode == "refit" for c in members if not c.learner.startswith("mlp"))
    assert score("mae", [y[i] for i in te], res.eval_predictions, (), None)["value"] < 0.6


def test_core_v5_5_routes_regression_to_max2_and_blends_icl(tmp_path):
    import os
    from backend.automl.v6 import research_core_v5_5 as v55
    from tools.research.systems import run_vixana_core_v5_5
    rng = np.random.default_rng(9)
    x1, x2 = rng.normal(size=400), rng.normal(size=400)
    feats = {"x1": list(x1), "x2": list(x2)}
    tr, te = range(320), range(320, 400)
    common = dict(seed=5, threads=2, train_features={k: [v[i] for i in tr] for k, v in feats.items()},
                  train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
                  eval_row_ids=[str(i) for i in te], framework_budget_seconds=40, positive_class=None)
    y_reg = list(2 * x1 + rng.normal(scale=0.3, size=400))
    out = run_vixana_core_v5_5(dict(common, core_v5_5={"regression": {}, "classification": {}}, task_type="REGRESSION",
                                    metric_id="mae", class_order=[], train_targets=[y_reg[i] for i in tr]))
    assert out["route"] == "regression:v5_3@max2" and out["core_identity"].startswith("V6_CORE_V5_3")
    if not os.path.exists(v55._icl_model_path()):
        pytest.skip("TabICL checkpoint not cached")
    y_cls = [("a", "b", "c")[int(v)] for v in np.digitize(x1 + x2, [-0.7, 0.7])]
    out = run_vixana_core_v5_5(dict(common, core_v5_5={"regression": {}, "classification": {"icl": True}},
                                    task_type="MULTICLASS", metric_id="log_loss", class_order=["a", "b", "c"],
                                    train_targets=[y_cls[i] for i in tr]))
    assert out["route"] == "classification:v5_5" and out["status"] == "PENDING_INDEPENDENT_SCORING"
    assert any(n.startswith("icl:") for n in out["notes"]) and any("tabicl~holdout alpha" in n for n in out["notes"])
    assert np.allclose(np.asarray(out["predictions"]).sum(axis=1), 1.0)
    assert score("log_loss", [y_cls[i] for i in te], out["predictions"], ("a", "b", "c"), None)["value"] < 0.6


def test_core_v5_5_1_falls_back_to_icl_and_projects_quadratic_time(monkeypatch):
    import time
    from backend.automl.v6 import research_core_v5_5_1 as v551
    a, b, c, q = v551.ICL_SECONDS  # R2: 6,582 training rows, 3,291 predicted, 32 features ≈ 141 s measured
    assert 130 < a + b * (2 * 6582 + 3291) * (32 + c) + q * 6582 * (6582 + 3291) < 160

    def slow_icl(X_ctx, y_ctx, X_pred, k, seed, threads, stop_at=None):  # TabICL that uses up the whole budget
        time.sleep(2.0)
        return np.full((len(X_pred), k), 1.0 / k)
    monkeypatch.setattr(v551, "_icl_predict", slow_icl)
    rng = np.random.default_rng(3)
    x1 = rng.normal(size=300)
    y = [("a", "b", "c")[int(v)] for v in np.digitize(x1, [-0.5, 0.5])]
    tr, te = range(240), range(240, 300)
    res = v551.run_core_v5_5_1(
        config=v551.CoreV551Config(time_budget_seconds=3.0, icl=True, icl_share=100.0, l1_min_share=0.0, l2=True),
        task_type="MULTICLASS", metric_id="log_loss", class_order=["a", "b", "c"], positive_class=None, seed=1,
        threads=1, train_features={"x1": [x1[i] for i in tr]}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={"x1": [x1[i] for i in te]},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING"  # R1: TabICL alone instead of FAILED
    assert res.ensemble_weights == {"tabicl~holdout": 1.0} and res.best_single == "tabicl~holdout"
    assert np.allclose(np.asarray(res.eval_predictions), 1 / 3)


def test_prep_v5_6_cleans_parses_and_expands_dates_and_text():
    import random
    from backend.automl.v6.research_prep_v5_6 import PrepV56, _num
    assert _num("1,234") == 1234 and _num("12%") == 12 and _num("$5") == 5 and _num("(3.5)") == -3.5
    assert _num("abc") is None and _num("2017-01-02") is None
    rng = random.Random(0)
    n = 300
    words = "good bad great awful fine terrible lovely poor nice horrible".split()
    X = {"id": [f"u{i}" for i in range(n)], "const": ["a"] * n,
         "price": [f"${rng.randint(1, 999):,}" for _ in range(n)],
         "when": [f"{rng.randint(13, 28)}/{rng.randint(1, 12)}/20{rng.randint(10, 20)} {rng.randint(0, 23)}:00"
                  for _ in range(n)],
         "review": [" ".join(rng.choice(words) for _ in range(6)) for _ in range(n)],
         "x": [rng.random() for _ in range(n)], "inf": [float("inf") if i % 7 == 0 else 1.0 * i for i in range(n)]}
    X["x_copy"] = list(X["x"])
    y = ["pos" if ("good" in r or "great" in r) else "neg" for r in X["review"]]
    p = PrepV56("BINARY", ("neg", "pos"), seed=1)
    tr = p.fit_transform({c: v[:200] for c, v in X.items()}, y[:200])
    te = p.transform({c: v[200:] for c, v in X.items()})
    assert set(tr) == set(te)
    assert "id" in p.report["dropped_id"] and "const" in p.report["dropped_constant"]
    assert "x_copy" in p.report["dropped_duplicate"] and p.report["numeric_text"] == ["price"]
    assert p.report["dates"] == ["when"] and set(tr["when__month"]) <= set(range(1, 13))  # day-first parsed
    assert all(v is None or np.isfinite(v) for v in tr["inf"])
    s, pos = np.array(te["review__score0"]), np.array([v == "pos" for v in y[200:]])
    assert s[pos].mean() > s[~pos].mean()  # out-of-fold text score carries the label signal


def test_core_v5_6_runs_with_flags_encoding_and_tabprep_on_cpu():
    from backend.automl.v6 import research_core_v5_6 as v56
    rng = np.random.default_rng(4)
    n = 400
    a, b = rng.normal(size=n), rng.uniform(1, 2, size=n)
    a[::9] = np.nan
    city = [f"c{int(i)}" for i in rng.integers(0, 80, size=n)]
    y = [("lo", "hi")[int(v)] for v in (np.nan_to_num(a) / b > 0)]
    tr, te = range(320), range(320, 400)
    feats = {"a": list(a), "b": list(b), "city": city}
    res = v56.run_core_v5_6(
        config=v56.CoreV56Config(time_budget_seconds=40.0, missing_flags=True, te_levels=50, tabprep=True,
                                 device="cuda"),  # no GPU here: falls back to CPU
        task_type="BINARY", metric_id="roc_auc", class_order=["lo", "hi"], positive_class="hi", seed=2, threads=2,
        train_features={k: [v[i] for i in tr] for k, v in feats.items()}, train_targets=[y[i] for i in tr],
        train_row_ids=[str(i) for i in tr], eval_features={k: [v[i] for i in te] for k, v in feats.items()},
        eval_row_ids=[str(i) for i in te])
    assert res.status == "PENDING_INDEPENDENT_SCORING"
    assert any(c.learner == "lightgbm#fe" for c in res.candidates)
    assert score("roc_auc", [y[i] for i in te], res.eval_predictions, ("lo", "hi"), "hi")["value"] > 0.8
