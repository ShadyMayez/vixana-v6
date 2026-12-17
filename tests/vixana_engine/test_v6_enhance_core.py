"""V6.0 enhancements inside the cores (backend/vixana_engine/enhance.py): the new members and their family labels,
the level-2 stackers, the best-of-family and sample-first options, the fold-leakage spy, and the replay guard.
Tiny synthetic tables, no time budget, 2 threads at most. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.vixana_engine import datalayer, enhance
from backend.vixana_engine.config import ClassificationConfig, RegressionConfig
from backend.vixana_engine.core import classification as cls_core
from backend.vixana_engine.core.classification import run_classification
from backend.vixana_engine.core.regression import run_regression
from backend.vixana_engine.metrics import _Metric
from tests.vixana_engine.test_parity import _table

BASE = dict(learners=("lightgbm", "linear"), cv_folds=3, extra_seeds=0, repeat_cv=False, time_budget_seconds=None)


def _run(kind: str, n: int = 240, fit_state: dict | None = None, **opts):
    t = _table(kind, n, seed=n + len(kind))
    args = dict(task_type=t["task_type"], metric_id=t["metric_id"], class_order=t["class_order"],
                positive_class=t["positive_class"], seed=7, threads=1, train_features=t["train_features"],
                train_targets=t["train_targets"], train_row_ids=t["train_row_ids"],
                eval_features=t["eval_features"], eval_row_ids=t["eval_row_ids"], fit_state=fit_state)
    if kind == "regression":
        return run_regression(config=RegressionConfig(**{**BASE, **opts}), **args)
    return run_classification(config=ClassificationConfig(**{**BASE, **opts}), **args)


def _cand(res, name):
    return {c.learner: c for c in res.candidates}[name]


# ---------------------------------------------------------------- options off
def test_enabled_lists_nothing_at_defaults():
    assert enhance.enabled(ClassificationConfig()) == [] and enhance.enabled(RegressionConfig()) == []
    assert enhance.member_items(ClassificationConfig(), 100, 5, []) == []
    assert enhance.l2_stackers(ClassificationConfig(), 100) == ()
    assert enhance.data_layer(ClassificationConfig(), 2, False, 0, 1) is None


# ---------------------------------------------------------------- data-layer members
@pytest.mark.parametrize("kind", ["binary", "multiclass", "regression"])
def test_view_members_complete(kind):
    res = _run(kind, oafe_member=True, catprep_member=True)
    for name in ("lightgbm~oafe", "lightgbm~catprep"):
        assert _cand(res, name).status == "COMPLETED", _cand(res, name).failure
    assert any(nt.startswith("lightgbm~oafe oafe:") for nt in res.notes)
    assert res.status == "PENDING_INDEPENDENT_SCORING"


@pytest.mark.parametrize("kind", ["binary", "regression"])
def test_global_data_layer_runs(kind):
    res = _run(kind, auto_typing=True, freq_encoding=True, probe_select=True, probe_min_cols=2)
    assert any(nt.startswith("data layer:") for nt in res.notes)
    assert all(c.status == "COMPLETED" for c in res.candidates if c.learner in ("lightgbm", "linear"))


def test_fold_statistics_never_touch_held_out_rows(monkeypatch):
    """Spy on every fold fit of the data layer and of the view members: whenever the fitting rows are a subset of
    the training rows (CV folds, the screen, sample-first), they are disjoint from the frame scored next (the
    fold's validation rows)."""
    calls = []
    real_view, real_call = enhance.apply_view, datalayer.DataLayer.__call__

    def spy_view(view, Xr, y_rows, parts, *a):
        calls.append((view, Xr.index.to_numpy(), parts[0].index.to_numpy()))
        return real_view(view, Xr, y_rows, parts, *a)

    def spy_call(self, rows, y_rows, Xr, parts):
        calls.append(("datalayer", Xr.index.to_numpy(), parts[0].index.to_numpy()))
        return real_call(self, rows, y_rows, Xr, parts)

    monkeypatch.setattr(enhance, "apply_view", spy_view)
    monkeypatch.setattr(datalayer.DataLayer, "__call__", spy_call)
    n = 240
    res = _run("binary", n, oafe_member=True, catprep_member=True, freq_encoding=True, auto_typing=True,
               screen=True, sample_first=True, sample_first_rows=50)
    n_train = int(0.75 * n)
    subset_calls = [(v, a, b) for v, a, b in calls if len(a) < n_train]
    assert {v for v, _, _ in subset_calls} >= {"oafe", "catprep", "datalayer"}
    for view, fit_idx, held in subset_calls:
        assert not set(fit_idx) & set(held), view
    assert res.status == "PENDING_INDEPENDENT_SCORING"


# ---------------------------------------------------------------- members
@pytest.mark.parametrize("kind", ["binary", "multiclass", "regression"])
def test_tabm_and_realmlp_members_complete_with_own_family(kind):
    res = _run(kind, 200, tabm_member=True, realmlp_member=True)
    for name in ("tabm", "realmlp"):
        c = _cand(res, name)
        assert c.status == "COMPLETED", c.failure
        assert c.score is not None and np.isfinite(c.score)
    preds = np.asarray(res.eval_predictions)
    assert np.isfinite(preds).all()


def test_new_members_skip_above_row_limit():
    notes: list[str] = []
    items = enhance.member_items(ClassificationConfig(tabm_member=True, realmlp_member=True), 20001, 5, notes)
    assert items == [] and len(notes) == 2


def test_tabm_member_refit_uses_learned_epochs():
    from backend.vixana_engine.models.pytabkit_members import TabMMember
    rng = np.random.default_rng(0)
    X = pd.DataFrame({"a": rng.normal(size=150), "b": rng.normal(size=150),
                      "c": pd.Categorical(rng.choice(list("xyz"), 150))})
    y = (X.a + (X.c == "x") > 0).astype(int).to_numpy()
    m = TabMMember(False, "log_loss", 2, 0, 1, None)
    epochs = m.fit(X, y, float("inf"), True)
    assert 1 <= epochs <= TabMMember.MAX_EPOCHS
    p = m.predict_proba(X)
    assert p.shape == (150, 2) and np.allclose(p.sum(axis=1), 1, atol=1e-5)
    r = TabMMember(False, "log_loss", 2, 0, 1, 3)
    assert r.fit(X, y, float("inf"), False) == 3
    Z = X.copy()
    Z["c"] = pd.Categorical(["unseen"] * 150)
    assert np.isfinite(m.predict_proba(Z)).all()


class _Oracle:
    """A stub network that knows the true labels by row index, wrong on a share ``e`` of rows (seeded)."""

    def __init__(self, labels: np.ndarray, k: int, e: float, seed: int):
        self.labels, self.k, self.e, self.seed = labels, k, e, seed
        self.classes_ = np.arange(k)

    def fit(self, X, y, stop_at, early):
        return 1

    def predict_proba(self, X):
        idx = X.index.to_numpy() % len(self.labels)
        rng = np.random.default_rng(self.seed)
        lab = self.labels[idx].copy()
        flip = rng.random(len(lab)) < self.e
        lab[flip] = rng.integers(0, self.k, flip.sum())
        return np.eye(self.k)[lab] * 0.9 + 0.1 / self.k


@pytest.mark.parametrize("own_label", [True, False])
def test_strong_new_member_reaches_level2_inputs(monkeypatch, own_label):
    """L2 takes the top 6 with at most 2 per family. Two strong in-house networks (family ``mlp``) and a strong
    ``tabm``: with its own family label TabM reaches the level-2 inputs; labelled ``mlp`` it would be crowded out."""
    t = _table("multiclass", 240, seed=11)
    order = {c: i for i, c in enumerate(t["class_order"])}
    labels = np.asarray([order[v] for v in t["train_targets"]])
    strength = {"mlp": 0.02, "mlp#wide": 0.03, "tabm": 0.04}
    real = cls_core.build_estimator

    def fake(family, params, task_type, metric_id, k, seed, threads, rows, iterations, surrogate):
        if family in ("mlp", "tabm") and not params.get("_stack"):
            e = strength["tabm"] if family == "tabm" or params.get("_tabm") else \
                strength["mlp#wide"] if params.get("width") == 512 else strength["mlp"]
            return _Oracle(labels, k, e, seed + int(1000 * e))
        return real(family, params, task_type, metric_id, k, seed, threads, rows, iterations, surrogate)

    monkeypatch.setattr(cls_core, "build_estimator", fake)
    if not own_label:  # the plan's problem: TabM labelled as one more "mlp"
        real_items = enhance.member_items

        def as_mlp(config, n, p, notes):
            return [dict(i, family="mlp", params={"_tabm": True}) if i["name"] == "tabm" else i
                    for i in real_items(config, n, p, notes)]
        monkeypatch.setattr(enhance, "member_items", as_mlp)
        monkeypatch.setattr(cls_core.enhance, "member_items", as_mlp)
    res = run_classification(
        config=ClassificationConfig(**BASE, neural=True, multiclass_focus=True, l2=True, tabm_member=True),
        task_type="MULTICLASS", metric_id="log_loss", class_order=t["class_order"], positive_class=None, seed=7,
        threads=1, train_features=t["train_features"], train_targets=t["train_targets"],
        train_row_ids=t["train_row_ids"], eval_features=t["eval_features"], eval_row_ids=t["eval_row_ids"])
    l2_note = [nt for nt in res.notes if nt.startswith("l2 inputs: ")][0]
    inputs = l2_note[len("l2 inputs: "):].split(", ")
    assert {"mlp", "mlp#wide"} <= set(inputs)
    assert ("tabm" in inputs) is own_label


def test_l2_select_helper_matches_family_cap():
    from backend.vixana_engine.config import Candidate

    def c(name, s):
        x = Candidate(learner=name)
        x.score, x.status = s, "COMPLETED"
        return x
    done = [c("mlp", 0.99), c("mlp#wide", 0.98), c("tabm", 0.97), c("lightgbm", 0.9), c("linear", 0.8)]
    own = {"mlp": "mlp", "mlp#wide": "mlp", "tabm": "tabm", "lightgbm": "lightgbm", "linear": "linear"}
    assert [x.learner for x in enhance.l2_select(done, own, True, 2, 6)] == ["mlp", "mlp#wide", "tabm", "lightgbm", "linear"]
    shared = dict(own, tabm="mlp")
    assert "tabm" not in [x.learner for x in enhance.l2_select(done, shared, True, 2, 6)]


# ---------------------------------------------------------------- level 2
@pytest.mark.parametrize("kind", ["binary", "regression"])
def test_l2_tabm_and_catboost_stackers(kind):
    l2 = {"regression_l2": True} if kind == "regression" else {"l2": True}
    res = _run(kind, 240, l2_tabm=True, l2_catboost=True, **l2)
    for name in ("l2~tabm", "l2~catboost"):
        assert _cand(res, name).status == "COMPLETED", _cand(res, name).failure
    assert enhance.l2_stackers(ClassificationConfig(l2_tabm=True), 20001) == ()


# ---------------------------------------------------------------- lever 5
AUC = _Metric("roc_auc", ["0", "1"], "1")


def _proba(p1):
    p1 = np.clip(p1, 1e-6, 1 - 1e-6)
    return np.column_stack([1 - p1, p1])


def test_best_of_family_keeps_all_when_one_per_family():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 400)
    oos = {"a": _proba(0.6 * y + 0.4 * rng.random(400)), "b": _proba(0.5 * y + 0.5 * rng.random(400))}
    w, s, note = enhance.best_of_family(oos, y, AUC, 25, {"a": "lightgbm", "b": "catboost"}, False, 1)
    assert "one candidate per family" in note


def test_best_of_family_choice_is_cross_fitted_and_deterministic():
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 600)
    sig = 0.5 * y + 0.5 * rng.random(600)
    oos = {"lgb": _proba(sig), "lgb#2": _proba(sig + 0.05 * rng.random(600)),
           "noise": _proba(rng.random(600)), "cat": _proba(0.4 * y + 0.6 * rng.random(600))}
    fam = {"lgb": "lightgbm", "lgb#2": "lightgbm", "noise": "knn", "cat": "catboost"}
    out1 = enhance.best_of_family(oos, y, AUC, 25, fam, False, 3)
    out2 = enhance.best_of_family(oos, y, AUC, 25, fam, False, 3)
    assert out1 == out2 and out1[2].startswith("bof: pick ")
    assert abs(sum(out1[0].values()) - 1) < 1e-9


def test_best_of_family_runs_in_core_on_small_tables_only():
    res = _run("binary", 240, best_of_family=True, learners=("lightgbm", "linear", "extra_trees"),
               portfolio=({"name": "lightgbm#b", "family": "lightgbm", "params": {"num_leaves": 7}},))
    assert any(nt.startswith("bof:") for nt in res.notes)
    res2 = _run("binary", 240, best_of_family=True, bof_max_rows=100)
    assert not any(nt.startswith("bof:") for nt in res2.notes)


# ---------------------------------------------------------------- lever 4
def test_sample_first_rows_superset_and_size():
    tr0 = np.arange(0, 100, 2)
    full = np.arange(1000)
    rows = enhance.sample_first_rows(tr0, full, 0)
    assert set(tr0) <= set(rows) and len(rows) == enhance.SF_GROWTH * len(tr0)
    assert len(enhance.sample_first_rows(tr0, np.arange(120), 0)) == 120


def test_sample_first_reorders_promoted_learners():
    screened = {"a": 0.80, "b": 0.85, "c": 0.70, "d": 0.60}
    stage2 = {"a": 0.90, "b": 0.86}
    order, note = enhance.sample_first(screened, True, lambda nm, stop: stage2[nm], float("inf"), lambda: 0.0)
    assert order == ["a", "b", "c", "d"] and note.startswith("sample_first:")

    def fails(nm, stop):
        raise RuntimeError("x")
    order2, _ = enhance.sample_first(screened, True, fails, float("inf"), lambda: 0.0)
    assert order2 == ["b", "a", "c", "d"]  # stage-1 order kept


def test_sample_first_in_core():
    res = _run("binary", 240, screen=True, sample_first=True, sample_first_rows=50)
    assert any(nt.startswith("sample_first:") for nt in res.notes)
    res2 = _run("binary", 240, screen=True, sample_first=True)  # 180 training rows < 30,000: off
    assert not any(nt.startswith("sample_first:") for nt in res2.notes)


# ---------------------------------------------------------------- persistence
def test_replay_refuses_enhancement_options():
    from backend.vixana_engine.core.replay import replay
    state: dict = {}
    res = _run("binary", 200, fit_state=state, oafe_member=True)
    assert res.status == "PENDING_INDEPENDENT_SCORING"
    state["core_kind"] = "classification"
    with pytest.raises(NotImplementedError):
        replay(state, _table("binary", 200, seed=200 + len("binary"))["eval_features"])
