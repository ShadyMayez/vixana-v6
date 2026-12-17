"""V6.0 plan layer, T5a (docs/research/vixana_core_v6_0_spec.md §7): "alone" (classification and regression) and its
fallback, with replay; ``member_plan`` / ``PLAN_SKIPPED`` / ``drop_priority`` through ``plan_override``; the CPU
line writes no lane fields. Light profile on the CPU (no torch network, no TabICL); the GPU lane is replaced by a
small in-process fake so the "alone" logic is exercised without CUDA."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from tests.vixana_engine.test_parity import OPTIONS, _light, _table

FAKE = "gpu~fake"


class FakeLane:
    """Stands in for ``lanes.gpu.GpuLane``: a ridge / logistic model per shared fold, returned by ``collect`` as a
    completed lane member (OOF on every training row, eval predictions from all rows), like the real lane."""
    fail = False
    last_test = None

    def __init__(self, members, *, task_type, metric_id, k, seed, **_):
        self.regression, self.k, self.notes, self.out = task_type == "REGRESSION", k, [], {}

    def start(self, X, y, X_eval, folds, seconds):
        from sklearn.linear_model import LogisticRegression, Ridge
        num = X.select_dtypes("number").fillna(0.0)
        num_eval = X_eval[num.columns].fillna(0.0)
        if self.fail:
            return
        make = (lambda: Ridge()) if self.regression else (lambda: LogisticRegression(max_iter=500))
        oof = np.zeros((len(y), self.k))
        for tr, va in folds:
            m = make().fit(num.iloc[tr], y[tr])
            oof[va] = m.predict(num.iloc[va]).reshape(-1, 1) if self.regression else m.predict_proba(num.iloc[va])
        m = make().fit(num, y)
        test = m.predict(num_eval).reshape(-1, 1) if self.regression else m.predict_proba(num_eval)
        self.out = {FAKE: (oof, test, 0.1)}
        FakeLane.last_test = test

    def collect(self, deadline):
        return dict(self.out)


@pytest.fixture
def fake_lane(monkeypatch):
    import backend.vixana_engine.core.classification as cls
    import backend.vixana_engine.core.regression as reg
    FakeLane.fail = False
    monkeypatch.setattr(cls, "GpuLane", FakeLane)
    monkeypatch.setattr(reg, "GpuLane", FakeLane)
    return FakeLane


def _gpu_bundle(kind: str, override: dict | None, n: int = 800) -> dict:  # > 400 training rows: no small-data shrink
    options = _light(OPTIONS["vixana_g1_2@final"])
    options["core_g1"]["gpu"]["gpu_members"] = ["fake"]
    bundle = {**_table(kind, n, seed=n + len(kind)), **copy.deepcopy(options), "framework_budget_seconds": None}
    if override:
        route = "regression" if kind == "regression" else "classification"
        bundle["core_g1"][route] = {**bundle["core_g1"][route], "plan_override": override}
    return bundle


def _cpu_bundle(kind: str, override: dict | None, n: int = 400, neural: bool = False) -> dict:
    options = _light(OPTIONS["vixana_core_v5_7_1"])
    bundle = {**_table(kind, n, seed=n + len(kind)), **copy.deepcopy(options), "framework_budget_seconds": None}
    route = "regression" if kind == "regression" else "classification"
    if neural:
        bundle["core_v5_7"][route]["neural"] = True
    if override:
        bundle["core_v5_7"][route] = {**bundle["core_v5_7"][route], "plan_override": override}
    return bundle


@pytest.mark.parametrize("kind", ["binary", "multiclass", "regression"])
def test_alone_gives_the_lane_member_weight_one_and_replays(fake_lane, kind):
    from backend.vixana_engine.compat import FIT_STATE_KEY, run_bundle
    from backend.vixana_engine.core.replay import replay

    state: dict = {}
    out = run_bundle("v6_0_gpu_off", {**_gpu_bundle(kind, {"lane_mode": "alone"}), FIT_STATE_KEY: state})
    assert out["ensemble_weights"] == {FAKE: 1.0}, out["ensemble_weights"]
    assert any("lane alone: " + FAKE in note for note in out["notes"])
    assert not any(c["learner"].startswith(("l2~", "stack~")) and c["status"] == "COMPLETED" for c in out["candidates"])
    assert "plan:alone" in out["route"]
    # replay (the persist / predict path) honours "alone": the lane's eval predictions are fed back in, as
    # lane_predict would return them
    bundle = _gpu_bundle(kind, None)
    evals = state["prep"].transform(bundle["eval_features"])
    core = {**state["core"], "core_kind": state["core_kind"]}  # as api.fit stores it
    again = replay(core, evals, {FAKE: FakeLane.last_test})
    np.testing.assert_allclose(np.asarray(again), np.asarray(out["predictions"]), rtol=0, atol=1e-12)


@pytest.mark.parametrize("kind", ["binary", "regression"])
def test_alone_falls_back_to_the_ensemble_when_no_lane_member_completes(fake_lane, kind):
    from backend.vixana_engine.compat import run_bundle

    fake_lane.fail = True
    out = run_bundle("v6_0_gpu_off", _gpu_bundle(kind, {"lane_mode": "alone"}))
    assert any(note.startswith("alone_fallback") for note in out["notes"])
    assert out["ensemble_weights"] and FAKE not in out["ensemble_weights"]


def test_member_plan_skips_members_outside_the_plan():
    from backend.vixana_engine.compat import run_bundle

    out = run_bundle("v6_0_cpu_off", _cpu_bundle("binary", {"members": ["lightgbm", "linear"]}))
    by = {c["learner"]: c for c in out["candidates"]}
    skipped = [c for c in by.values() if c["failure"] == "PLAN_SKIPPED"]
    assert skipped, "nothing was plan-skipped"
    assert all(c["status"] == "NOT_RUN" for c in skipped)
    ran = [c["learner"] for c in by.values() if c["status"] == "COMPLETED"]
    assert all(name.startswith(("lightgbm", "linear", "l2~", "stack~")) for name in ran), ran
    assert any(c["status"] == "COMPLETED" for c in by.values())


def test_drop_priority_skips_the_priority_network():
    pytest.importorskip("torch")
    from backend.vixana_engine.compat import run_bundle

    out = run_bundle("v6_0_cpu_off", _cpu_bundle("binary", {"drop_priority": True}, n=300, neural=True))
    nets = [c for c in out["candidates"] if c["learner"] == "mlp"]
    assert nets and all(c["failure"] == "PLAN_SKIPPED" for c in nets), nets


def test_cpu_line_writes_no_lane_fields():
    from backend.vixana_engine.compat import run_bundle

    out = run_bundle("v6_0_cpu_off", _cpu_bundle("binary", None))
    assert not any(key.startswith(("lane_", "gpu_")) for key in out["config"]), sorted(out["config"])
    assert out["route"].startswith("v6_0:")


def test_policy_modes_on_need_step_7():
    from backend.vixana_engine.compat import run_bundle

    bundle = _cpu_bundle("binary", None)
    bundle["core_v5_7"]["classification"]["policy_mode"] = "learned"  # the light blocks replace the preset's
    with pytest.raises(NotImplementedError):
        run_bundle("v6_0_cpu_on", bundle)
