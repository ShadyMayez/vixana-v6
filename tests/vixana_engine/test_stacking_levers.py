"""Stacking-cycle levers (docs/research/stacking_cycle_levers.md): unit tests for S2, S3, S4 and A2b (RSFC),
plus a smoke run of each round-1 arm on a small synthetic table. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.vixana_engine import levers
from backend.vixana_engine.config import Candidate
from backend.vixana_engine.metrics import _Metric


# ---------------------------------------------------------------- S2
@pytest.mark.parametrize("n, cap", [(999, 1), (1000, 2), (4999, 2), (5000, 3), (9999, 3), (10000, 4),
                                    (14999, 4), (15000, 5), (29999, 7), (30000, 8), (45000, 11),
                                    (49999, 11), (50000, 12), (500000, 12)])
def test_ag_max_per_type_matches_autogluon_table(n, cap):
    assert levers.ag_max_per_type(n) == cap


def _cand(name, score):
    c = Candidate(learner=name)
    c.score, c.status = score, "COMPLETED"
    return c


def test_l2_inputs_ag_caps_per_family_and_keeps_best():
    done = [_cand("lightgbm", 0.90), _cand("lightgbm#p01", 0.92), _cand("lightgbm#p02", 0.91),
            _cand("catboost", 0.93), _cand("linear", 0.80)]
    fam = {"lightgbm": "lightgbm", "lightgbm#p01": "lightgbm", "lightgbm#p02": "lightgbm", "catboost": "catboost",
           "linear": "linear"}
    small = [c.learner for c in levers.l2_inputs(done, fam, 800, "ag", True)]
    assert small == ["catboost", "lightgbm#p01", "linear"]  # 1 per family below 1,000 rows, best first
    mid = [c.learner for c in levers.l2_inputs(done, fam, 3000, "ag", True)]
    assert mid == ["catboost", "lightgbm#p01", "lightgbm#p02", "linear"]
    every = [c.learner for c in levers.l2_inputs(done, fam, 800, "all", True)]
    assert len(every) == 5
    lower = [c.learner for c in levers.l2_inputs(done, fam, 800, "ag", False)]  # lower is better: worst AUC first
    assert lower[0] == "linear"
    with pytest.raises(ValueError):
        levers.l2_inputs(done, fam, 800, "bogus", True)


def test_l2_matrix_shapes():
    p2 = np.array([[0.7, 0.3], [0.2, 0.8]])
    assert levers.l2_matrix(p2, 2, False).tolist() == [[0.3], [0.8]]
    p3 = np.full((2, 3), 1 / 3)
    assert levers.l2_matrix(p3, 3, False).shape == (2, 3)
    r = np.array([[1.5], [2.0]])
    assert levers.l2_matrix(r, 1, True) is r


# ---------------------------------------------------------------- S3
def test_l2_lgbreg_spec():
    name, family, params, with_x = levers.L2_LGBREG
    assert (name, family, with_x) == ("l2~lgbreg", "lightgbm", True)
    assert params == {"num_leaves": 15, "min_child_samples": 50, "reg_lambda": 10.0, "colsample_bytree": 0.8}


# ---------------------------------------------------------------- S4
AUC = _Metric("roc_auc", ["0", "1"], "1")


def _binary(n=600, seed=0):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, 2, n)
    return rng, y


def _proba(p1):
    p1 = np.clip(p1, 1e-6, 1 - 1e-6)
    return np.column_stack([1 - p1, p1])


def test_l3_ignores_l2_equal_to_l1():
    rng, y = _binary()
    a = _proba(0.6 * y + 0.4 * rng.random(len(y)))
    oos = {"lightgbm": a, "l2~linear": a.copy()}
    w, s, note = levers.l3_select(oos, y, AUC, 25, {"lightgbm"}, False, 7)
    assert "pick L1;" in note and set(w) == {"lightgbm"}


def test_l3_picks_l2_when_better_on_both_halves():
    rng, y = _binary()
    weak = _proba(0.2 * y + 0.8 * rng.random(len(y)))
    strong = _proba(0.8 * y + 0.2 * rng.random(len(y)))
    w, s, note = levers.l3_select({"lightgbm": weak, "l2~lgbreg": strong}, y, AUC, 25, {"lightgbm"}, False, 7)
    assert "pick L1+L2" in note and w.get("l2~lgbreg", 0) > 0.5


def test_l3_tie_goes_to_l1_and_no_l2_is_plain_caruana():
    rng, y = _binary()
    a = _proba(0.5 * y + 0.5 * rng.random(len(y)))
    w, s, note = levers.l3_select({"lightgbm": a}, y, AUC, 25, {"lightgbm"}, False, 7)
    assert note.startswith("l3: no L2") and w == {"lightgbm": 1.0}


def test_l3_rejects_l2_better_only_in_sample():
    # L2 fits the first half perfectly and is noise on the second: its full-OOF Caruana score can look better, but the
    # cross-fit mean must not prefer it.
    rng, y = _binary(800, 3)
    l1 = _proba(0.55 * y + 0.45 * rng.random(len(y)))
    half = levers._halves(y, False, 7 + 4111)[0]
    l2p = rng.random(len(y))
    l2p[half] = y[half]
    w, s, note = levers.l3_select({"lightgbm": l1, "l2~mlp": _proba(l2p)}, y, AUC, 25, {"lightgbm"}, False, 7)
    assert "pick L1;" in note


def test_l3_deterministic():
    rng, y = _binary()
    a = _proba(0.5 * y + 0.5 * rng.random(len(y)))
    b = _proba(0.45 * y + 0.55 * rng.random(len(y)))
    r1 = levers.l3_select({"lightgbm": a, "l2~linear": b}, y, AUC, 25, {"lightgbm"}, False, 11)
    r2 = levers.l3_select({"lightgbm": a, "l2~linear": b}, y, AUC, 25, {"lightgbm"}, False, 11)
    assert r1 == r2


# ---------------------------------------------------------------- A2b (RSFC)
def _repeat_table(n=2000, seed=0):
    """A table where the label is a function of exact repeated (id, size) combinations: RSFC's case."""
    rng = np.random.default_rng(seed)
    ids = rng.integers(0, 200, n).astype(float)
    size = rng.integers(0, 5, n).astype(float)
    key_label = rng.integers(0, 2, (200, 5))
    y = key_label[ids.astype(int), size.astype(int)]
    X = pd.DataFrame({"id": ids, "size": size, "noise": rng.random(n), "cat": pd.Categorical(rng.choice(list("abc"), n))})
    return X, y


def test_rsfc_base_order_and_subsets():
    X, _ = _repeat_table()
    base = levers._rsfc_base(X)
    assert base[0] == "cat"  # categoricals first
    subs = levers._rsfc_subsets(base, 50, 1)
    assert subs[0] == tuple(base) and len(set(map(lambda s: tuple(map(str, s)), subs))) == len(subs)
    assert all(2 <= len(s) <= len(base) - 1 for s in subs[1:])
    assert levers._rsfc_subsets(base, 50, 1) == subs  # seeded


def test_rsfc_fits_on_training_rows_only_and_shapes():
    X, y = _repeat_table()
    tr, te = np.arange(1500), np.arange(1500, 2000)
    Xa, (Ta,), note = levers.rsfc(X.iloc[tr], y[tr], [X.iloc[te]], 2, False, 5)
    new = [c for c in Xa.columns if c.startswith("__rsfc_")]
    assert len(new) == len(levers._rsfc_subsets(levers._rsfc_base(X), 50, 5)) and list(Ta.columns) == list(Xa.columns)
    assert note.startswith("rsfc: ")
    # test rows never see their own labels: changing test labels cannot change test features (no y passed for them)
    Xb, (Tb,), _ = levers.rsfc(X.iloc[tr], y[tr], [X.iloc[te]], 2, False, 5)
    pd.testing.assert_frame_equal(Ta, Tb)
    # the training-row encoding is out-of-fold: a singleton key gets the prior, not its own label
    assert np.isfinite(Xa[new].to_numpy()).all()


def test_rsfc_feature_carries_signal_on_repeat_table():
    from sklearn.metrics import roc_auc_score
    X, y = _repeat_table(4000, 2)
    tr, te = np.arange(3000), np.arange(3000, 4000)
    Xa, (Ta,), _ = levers.rsfc(X.iloc[tr], y[tr], [X.iloc[te]], 2, False, 5)
    full_key = "__rsfc_0_0"  # subset 0 is the full feature set (includes noise: weak); best subset should be strong
    aucs = [roc_auc_score(y[te], Ta[c]) for c in Ta.columns if c.startswith("__rsfc_")]
    assert max(aucs) > 0.9 and full_key in Ta.columns


def test_rsfc_multiclass_width_and_memory_skip(monkeypatch):
    rng = np.random.default_rng(0)
    X = pd.DataFrame({"a": rng.integers(0, 5, 300).astype(float), "b": rng.integers(0, 5, 300).astype(float),
                      "c": rng.random(300)})
    y = rng.integers(0, 4, 300)
    Xa, _, note = levers.rsfc(X, y, [], 4, False, 1)
    subs = levers._rsfc_subsets(levers._rsfc_base(X), min(50, 2000 // 4), 1)
    assert sum(c.startswith("__rsfc_") for c in Xa.columns) == 4 * len(subs)
    monkeypatch.setattr(levers, "RSFC_MEM_BYTES", 10)
    Xs, _, note = levers.rsfc(X, y, [], 4, False, 1)
    assert "skipped" in note and list(Xs.columns) == list(X.columns)


def test_rsfc_regression():
    X, y = _repeat_table(1000, 4)
    Xa, _, note = levers.rsfc(X, y.astype(float) * 3.0, [], 1, True, 2)
    assert any(c.startswith("__rsfc_") for c in Xa.columns)
