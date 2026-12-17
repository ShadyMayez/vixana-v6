"""Lever 8, CPU-side half (backend/vixana_engine/lanes/views.py): view labels, the budget plan, the context-fitted view
transform and the Caruana aggregation of view predictions. No GPU, no checkpoint. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED."""
from __future__ import annotations

import numpy as np
import pytest

from backend.vixana_engine.lanes import views
from backend.vixana_engine.metrics import _Metric


def test_labels_round_trip_and_reject_bad():
    for v in views.grid():
        base, parsed = views.parse_label(f"kumo:small@{v.label}")
        assert base == "kumo:small" and parsed == v
    assert views.parse_label("kumo:small") == ("kumo:small", None)
    for bad in ("kumo@e3", "kumo@x4", "kumo@e4-minmax", "kumo@e4-none-cube"):
        with pytest.raises(ValueError):
            views.parse_label(bad)


def test_plan_views_fits_budget_and_needs_two():
    plan = views.plan_views(60.0, 1.0)
    assert sum(v.estimators for v in plan) <= 60 and len(plan) <= 12
    assert plan[:3] == [views.View(4, s) for s in views.SCALINGS]
    assert views.plan_views(1.5, 1.0) == []  # one 1-estimator view only: run the plain member
    assert [v.estimators for v in views.plan_views(5.0, 1.0)] == [4, 1]  # cheaper views fill the rest
    assert len(views.plan_views(1e9, 0.01, max_views=5)) == 5


def test_apply_view_fits_on_context_only():
    rng = np.random.default_rng(0)
    Xc = rng.normal(size=(200, 3)).astype(np.float32)
    Xc[:, 2] = rng.integers(0, 4, 200)
    Xp = rng.normal(size=(50, 3)).astype(np.float32)
    v = views.View(4, "quantile", True)
    A1, B1 = views.apply_view(v, Xc, Xp, [2])
    A2, B2 = views.apply_view(v, Xc, Xp * 5 + 3, [2])  # other prediction rows: the context transform is unchanged
    assert np.array_equal(A1, A2) and A1.shape == (200, 5) and B1.shape == (50, 5)
    assert np.array_equal(A1[:, 2], Xc[:, 2])  # categorical codes untouched
    A0, _ = views.apply_view(views.View(), Xc, Xp, [2])
    assert np.array_equal(A0, Xc)


def test_aggregate_prefers_good_views_and_combines_tests():
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 500)
    good = np.clip(0.6 * y + 0.4 * rng.random(500), 1e-6, 1 - 1e-6)
    bad = rng.random(500)
    oofs = {"e4-none": np.column_stack([1 - good, good]), "e1-none": np.column_stack([1 - bad, bad])}
    tests = {nm: p[:20] for nm, p in oofs.items()}
    metric = _Metric("roc_auc", ["0", "1"], "1")
    oof, test, w, note = views.aggregate(oofs, tests, y, metric)
    assert w.get("e4-none", 0) > w.get("e1-none", 0) and abs(sum(w.values()) - 1) < 1e-9
    assert oof.shape == (500, 2) and test.shape == (20, 2) and note.startswith("views:")
