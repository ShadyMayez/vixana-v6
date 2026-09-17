"""Competitive Accuracy Plan, Phase A — bagged OOF (docs/aip/CAP_A_BAGGED_OOF_PRECOMMITMENT.md).

Closed test list, 4 items. `run_bagged_oof` (backend/brain/v5/bagged_oof.py) holds fold
assignment fixed and varies only the model's random seed, averaging per-row OOF
predictions -- the opposite axis from `stability_check.py`'s fold-assignment sensitivity
check, which is left untouched. Wired into `AgentGuidedHPOExecutor.run()` as an opt-in,
manifest-committed flag (`stage2_bagged_oof_enabled`), following the Item 4 (fidelity
ladder) pattern exactly.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import StratifiedKFold

from backend.brain.v5.bagged_oof import BaggedOOFResult, run_bagged_oof
from backend.brain.v5.stage2_hpo import AgentGuidedHPOExecutor, HPOExecutionConfig, MetricPolicy
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.workflow_supervisor import WorkflowSupervisor


class MockBrain:
    def reset_circuit_breaker(self) -> None:
        pass


def _council(tmp_path: Path) -> Stage2ModelCouncil:
    return Stage2ModelCouncil(
        brain=MockBrain(), ledger=None, supervisor=WorkflowSupervisor(), run_dir=str(tmp_path),
    )


def _data() -> tuple[pd.DataFrame, pd.Series]:
    frame = pd.DataFrame(
        {
            "_row_id": [f"r{i}" for i in range(30)],
            "signal": [i % 7 for i in range(30)],
            "target": [0] * 18 + [1] * 12,
        }
    )
    return frame.drop(columns=["target"]), frame["target"]


def _build(family: str, params: dict, frame: pd.DataFrame):
    seed = params.pop("random_state", 42)
    return RandomForestClassifier(**params, random_state=seed)


# ---------------------------------------------------------------------------
# Module-level: run_bagged_oof itself, independent of Stage 2 wiring
# ---------------------------------------------------------------------------


def test_run_bagged_oof_averages_distinct_seed_predictions() -> None:
    seen_seeds: list[int] = []

    def eval_fn(_result: dict, seed: int) -> dict:
        seen_seeds.append(seed)
        return {"val_score": 0.7 + seed * 0.001, "oof_pred": {"r0": seed * 0.1, "r1": 1.0 - seed * 0.1}}

    result = run_bagged_oof({"val_score": 0.65}, eval_fn, n_seeds=3)

    assert isinstance(result, BaggedOOFResult)
    assert result.n_seeds == 3
    assert len(set(seen_seeds)) == 3, "a stub reusing one seed 3 times must fail this"
    assert set(result.seed_scores.keys()) == set(seen_seeds)
    assert result.averaged_oof_predictions["r0"] == pytest.approx(sum(s * 0.1 for s in seen_seeds) / 3)


def test_run_bagged_oof_reports_degradation_and_stability() -> None:
    def eval_fn(_result: dict, seed: int) -> dict:
        return {"val_score": 0.5, "oof_pred": {"r0": 0.5}}

    result = run_bagged_oof({"val_score": 0.6}, eval_fn, n_seeds=2)
    assert result.degradation_from_original == pytest.approx(0.1)
    assert result.is_stable is False


# ---------------------------------------------------------------------------
# 1. flag off -> byte-identical to today's single-seed path, no bagged_oof key
# ---------------------------------------------------------------------------


def test_bagged_oof_flag_default_off_matches_single_seed(tmp_path: Path) -> None:
    X, y = _data()
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    policy = MetricPolicy.for_target(y, "binary")

    baseline = AgentGuidedHPOExecutor(
        tmp_path / "baseline", HPOExecutionConfig(max_trials=3, min_random_trials=1, max_seconds=30, seed=42),
    ).run(
        manifest_id="m", family="RandomForest", recipe_fingerprint="rf",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=_build,
    )
    explicit_off = AgentGuidedHPOExecutor(
        tmp_path / "explicit_off", HPOExecutionConfig(max_trials=3, min_random_trials=1, max_seconds=30, seed=42),
    ).run(
        manifest_id="m", family="RandomForest", recipe_fingerprint="rf",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=_build,
        bagged_oof_enabled=False,
    )

    assert "bagged_oof" not in baseline
    assert "bagged_oof" not in explicit_off
    assert baseline["val_score"] == explicit_off["val_score"]
    assert baseline["oof_predictions"] == explicit_off["oof_predictions"]


# ---------------------------------------------------------------------------
# 2. flag on -> N distinct seeds actually used (not a call-count stub)
# ---------------------------------------------------------------------------


def test_bagged_oof_averages_across_seeds(tmp_path: Path) -> None:
    X, y = _data()
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    policy = MetricPolicy.for_target(y, "binary")

    seen_seeds: list[int] = []

    def spying_build(family: str, params: dict, frame: pd.DataFrame):
        seed = params.pop("random_state", 42)
        seen_seeds.append(seed)
        return RandomForestClassifier(**params, random_state=seed)

    result = AgentGuidedHPOExecutor(
        tmp_path, HPOExecutionConfig(max_trials=3, min_random_trials=1, max_seconds=30, seed=42),
    ).run(
        manifest_id="m", family="RandomForest", recipe_fingerprint="rf",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=spying_build,
        bagged_oof_enabled=True, bagged_oof_n_seeds=3,
    )

    assert "bagged_oof" in result
    bagged = result["bagged_oof"]
    assert bagged["n_seeds"] == 3
    assert len(set(bagged["seed_scores"].keys())) == 3
    # oof_predictions from a predict_proba-capable estimator are per-class
    # probability lists, not scalars -- every row must average cleanly (no
    # partial coverage, no NaN from a naive float() cast on a list value).
    assert len(bagged["averaged_oof_predictions"]) == len(X)
    for pred in bagged["averaged_oof_predictions"].values():
        values = pred if isinstance(pred, list) else [pred]
        assert all(v == v for v in values), f"NaN in averaged prediction: {pred}"


# ---------------------------------------------------------------------------
# 3. the stability/variance figure is reported, not silently discarded
# ---------------------------------------------------------------------------


def test_bagged_oof_reports_variance(tmp_path: Path) -> None:
    X, y = _data()
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    policy = MetricPolicy.for_target(y, "binary")

    result = AgentGuidedHPOExecutor(
        tmp_path, HPOExecutionConfig(max_trials=3, min_random_trials=1, max_seconds=30, seed=42),
    ).run(
        manifest_id="m", family="RandomForest", recipe_fingerprint="rf",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=_build,
        bagged_oof_enabled=True, bagged_oof_n_seeds=2,
    )

    bagged = result["bagged_oof"]
    assert "mean_score" in bagged
    assert "degradation_from_original" in bagged
    assert "is_stable" in bagged
    assert isinstance(bagged["mean_score"], float)


# ---------------------------------------------------------------------------
# 4. the flag is a manifest field, not an env var (mirrors Item 4's test 5)
# ---------------------------------------------------------------------------


def test_bagged_oof_flag_is_manifest_field_not_env_var(tmp_path: Path) -> None:
    from backend.brain.v5.benchmark_manifest import build_manifest

    config_enabled = {"stage2_bagged_oof_enabled": True}
    manifest = build_manifest(
        run_id="run-1",
        dataset=pd.DataFrame({"_row_id": ["r0", "r1"], "x": [1, 2], "target": [0, 1]}),
        target_name="target",
        task_type="binary",
        train_row_ids=["r0", "r1"],
        fold_assignments={"r0": 0, "r1": 1},
        primary_metric="accuracy",
        dev_provenance_hash="deadbeef",
        recipe={
            "pipeline": "v5",
            "bagged_oof_policy": {
                "enabled": bool(config_enabled.get("stage2_bagged_oof_enabled", False)),
                "n_seeds": 3,
            },
        },
        confirmation_criterion=None,
    )
    assert manifest["recipe"]["bagged_oof_policy"]["enabled"] is True

    council = _council(tmp_path)
    council.configure_bagged_oof(enabled=manifest["recipe"]["bagged_oof_policy"]["enabled"], n_seeds=3)
    assert council.bagged_oof_enabled is True

    os.environ["STAGE2_BAGGED_OOF_ENABLED"] = "false"
    try:
        assert council.bagged_oof_enabled is True
        assert manifest["recipe"]["bagged_oof_policy"]["enabled"] is True
    finally:
        del os.environ["STAGE2_BAGGED_OOF_ENABLED"]

    config_disabled = {"stage2_bagged_oof_enabled": False}
    council2 = _council(tmp_path)
    os.environ["STAGE2_BAGGED_OOF_ENABLED"] = "true"
    try:
        council2.configure_bagged_oof(enabled=bool(config_disabled.get("stage2_bagged_oof_enabled", False)))
        assert council2.bagged_oof_enabled is False
    finally:
        del os.environ["STAGE2_BAGGED_OOF_ENABLED"]
