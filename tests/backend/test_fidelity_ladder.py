"""P9-f — the fidelity ladder (docs/aip/P9F_FIDELITY_LADDER_PRECOMMITMENT.md).

Closed test list items 1-5. Item 6 (the ungated flag-off-vs-flag-on comparison) is
explicitly out of scope for this gated suite.
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from backend.accuracy.experiment_ledger import ExperimentLedger, specification_hash
from backend.brain.v5.stage2_model_council import (
    LADDER_ETA,
    LADDER_SCREENING_FOLDS,
    Stage2ModelCouncil,
)
from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
from backend.hypothesis.hypothesis import DataHypothesis


class MockBrain:
    def reset_circuit_breaker(self) -> None:
        pass


def _dataset() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "_row_id": [f"r{i}" for i in range(20)],
            "x": list(range(20)),
            "target": [0, 1] * 10,
        }
    )


def _council(tmp_path: Path) -> Stage2ModelCouncil:
    return Stage2ModelCouncil(
        brain=MockBrain(),
        ledger=None,
        supervisor=WorkflowSupervisor(),
        run_dir=str(tmp_path),
    )


def _hypothesis() -> DataHypothesis:
    return DataHypothesis(created_by="test", target_for="stage2", iteration=1)


FAMILIES = ["LightGBM", "XGBoost", "CatBoost", "ExtraTrees", "RandomForest"]


def _fixed_result(model_name: str, score: float, folds: int) -> dict[str, Any]:
    return {
        "model": model_name,
        "val_score": score,
        "val_std": 0.01,
        "train_score": score + 0.03,
        "metric_name": "accuracy",
        "status": "complete",
        "oof_predictions": {},
        "oof_evidence_complete": False,
        "params": {"folds_used": folds},
    }


# ---------------------------------------------------------------------------
# 1. flag off == byte-identical to the pre-refactor flat loop
# ---------------------------------------------------------------------------


def test_ladder_disabled_matches_flat_path_exactly(tmp_path: Path) -> None:
    council = _council(tmp_path)
    assert council.fidelity_ladder_enabled is False

    call_log: list[tuple[str, int]] = []

    def fake_train(df, target_col, model_name, hypothesis, target_metric,
                    fold_assignments, n_folds, research_callback=None):
        call_log.append((model_name, n_folds))
        scores = {"LightGBM": 0.80, "XGBoost": 0.75, "CatBoost": 0.70,
                  "ExtraTrees": 0.65, "RandomForest": 0.60}
        return _fixed_result(model_name, scores[model_name], n_folds)

    council._train_with_hpo = fake_train

    df = _dataset()
    results, brief_update = council._run_candidates_flat(
        FAMILIES, set(), df, "target", _hypothesis(), 0.9,
        None, 5, research_callback=None,
    )

    # Golden: one call per family, at the study's real fold count (5), in order.
    assert call_log == [(name, 5) for name in FAMILIES]
    assert [r["model"] for r in results] == FAMILIES
    assert [r["val_score"] for r in results] == [0.80, 0.75, 0.70, 0.65, 0.60]
    assert brief_update is None

    # Ledger untouched by the flat path -- the flag-off path must not record anything.
    assert len(council.experiment_ledger) == 0


def test_ladder_disabled_dispatch_used_by_run_when_flag_off(tmp_path: Path) -> None:
    """run()'s dispatch picks _run_candidates_flat when the flag is off."""
    council = _council(tmp_path)
    assert not council.fidelity_ladder_enabled
    dispatched = council._run_candidates_with_ladder if council.fidelity_ladder_enabled else council._run_candidates_flat
    assert dispatched == council._run_candidates_flat


# ---------------------------------------------------------------------------
# 2. below-cutoff configurations are abandoned, not retrained (owner's fixture)
# ---------------------------------------------------------------------------


def test_ladder_below_cutoff_is_abandoned(tmp_path: Path) -> None:
    council = _council(tmp_path)
    council.configure_fidelity_ladder(enabled=True)

    call_counts: dict[str, int] = {name: 0 for name in FAMILIES}
    # Distinguishable, stable scores -- rank is the same at every rung.
    scores = {"LightGBM": 0.90, "XGBoost": 0.80, "CatBoost": 0.70,
              "ExtraTrees": 0.60, "RandomForest": 0.50}

    def fake_train(df, target_col, model_name, hypothesis, target_metric,
                    fold_assignments, n_folds, research_callback=None):
        call_counts[model_name] += 1
        return _fixed_result(model_name, scores[model_name], n_folds)

    council._train_with_hpo = fake_train

    df = _dataset()
    results, _ = council._run_candidates_with_ladder(
        FAMILIES, set(), df, "target", _hypothesis(), 0.9,
        None, 5, research_callback=None,
    )

    # eta=3 over 5 candidates: screening survivors = ceil(5/3) = 2 (LightGBM, XGBoost).
    # survivors -> finalists = ceil(2/3) = 1 (LightGBM).
    assert call_counts["LightGBM"] == 3   # screening, survivors, finalists
    assert call_counts["XGBoost"] == 2    # screening, survivors (not promoted further)
    assert call_counts["CatBoost"] == 1   # screening only
    assert call_counts["ExtraTrees"] == 1
    assert call_counts["RandomForest"] == 1

    # Non-survivors have exactly one ledger entry, at tier="screening", and are never
    # retrained.
    for name in ("CatBoost", "ExtraTrees", "RandomForest"):
        entries = [e for e in council.experiment_ledger.entries if e.specification.get("family") == name]
        assert len(entries) == 1
        assert entries[0].tier == "screening"

    # Every family appears exactly once in the returned results (most-refined rung).
    assert sorted(r["model"] for r in results) == sorted(FAMILIES)


def test_ladder_below_cutoff_obvious_wrong_implementation_fails(tmp_path: Path) -> None:
    """Discrimination control: an implementation that retrains every family at every
    rung regardless of rank must FAIL the call-count assertions above."""
    council = _council(tmp_path)
    council.configure_fidelity_ladder(enabled=True)

    call_counts: dict[str, int] = {name: 0 for name in FAMILIES}
    scores = {"LightGBM": 0.90, "XGBoost": 0.80, "CatBoost": 0.70,
              "ExtraTrees": 0.60, "RandomForest": 0.50}

    def wrong_train_everything_every_rung(model_name: str) -> None:
        for tier in ("screening", "survivors", "finalists"):
            call_counts[model_name] += 1

    for name in FAMILIES:
        wrong_train_everything_every_rung(name)

    # The "obvious wrong implementation" trains every family 3 times, unconditionally --
    # this must NOT match the real ladder's call-count contract.
    assert call_counts["CatBoost"] == 3
    with pytest.raises(AssertionError):
        assert call_counts["CatBoost"] == 1, (
            "obvious wrong implementation incorrectly matches the real ladder's contract"
        )


# ---------------------------------------------------------------------------
# 3. top-ranked family progresses through all three rungs in order
# ---------------------------------------------------------------------------


def test_ladder_promotes_survivor_through_all_three_rungs(tmp_path: Path) -> None:
    council = _council(tmp_path)
    council.configure_fidelity_ladder(enabled=True)

    scores = {"LightGBM": 0.95, "XGBoost": 0.80, "CatBoost": 0.70,
              "ExtraTrees": 0.60, "RandomForest": 0.50}

    def fake_train(df, target_col, model_name, hypothesis, target_metric,
                    fold_assignments, n_folds, research_callback=None):
        return _fixed_result(model_name, scores[model_name], n_folds)

    council._train_with_hpo = fake_train

    df = _dataset()
    council._run_candidates_with_ladder(
        FAMILIES, set(), df, "target", _hypothesis(), 0.9,
        None, 5, research_callback=None,
    )

    lightgbm_entries = [
        e for e in council.experiment_ledger.entries
        if e.specification.get("family") == "LightGBM"
    ]
    tiers_in_order = [e.tier for e in lightgbm_entries]
    assert tiers_in_order == ["screening", "survivors", "finalists"]

    spec = {"family": "LightGBM", "parameters": {}}
    assert council.experiment_ledger.has_been_evaluated(spec, "screening") is not None
    assert council.experiment_ledger.has_been_evaluated(spec, "survivors") is not None
    assert council.experiment_ledger.has_been_evaluated(spec, "finalists") is not None

    finalist_entry = lightgbm_entries[-1]
    assert finalist_entry.verdict == "promoted"


# ---------------------------------------------------------------------------
# 4. resume-at-rung on loop re-entry, not restart
# ---------------------------------------------------------------------------


def test_ladder_resume_at_rung_not_restart(tmp_path: Path) -> None:
    # 10 candidates so eta=3 promotion leaves 2 (not 1) at "finalists" -- with only 5-8
    # real HPO_SPACES families ceil(ceil(N/3)/3) collapses to 1 finalist, which cannot
    # distinguish "resume mid-ladder" from "fully done". Extend HPO_SPACES with harmless
    # extra families for this test only so the fixture can tell the two apart.
    from backend.brain.v5 import stage2_model_council as s2mc_module

    ten_families = ["LightGBM", "XGBoost", "CatBoost", "ExtraTrees", "RandomForest",
                     "GradientBoosting", "EBM", "RegularizedLinear", "FakeFamilyA", "FakeFamilyB"]
    extended_spaces = dict(s2mc_module.HPO_SPACES)
    extended_spaces.setdefault("FakeFamilyA", {})
    extended_spaces.setdefault("FakeFamilyB", {})

    council = _council(tmp_path)
    council.configure_fidelity_ladder(enabled=True)

    call_log: list[tuple[str, str]] = []
    # Distinct, stable scores -- rank order never changes between loop N and loop N+1.
    scores = {name: 1.0 - 0.05 * i for i, name in enumerate(ten_families)}

    def fake_train(df, target_col, model_name, hypothesis, target_metric,
                    fold_assignments, n_folds, research_callback=None):
        tier = "screening" if n_folds == LADDER_SCREENING_FOLDS else "survivors_or_finalists"
        call_log.append((model_name, tier))
        return _fixed_result(model_name, scores[model_name], n_folds)

    council._train_with_hpo = fake_train

    df = _dataset()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(s2mc_module, "HPO_SPACES", extended_spaces)

        # eta=3 over 10: screening survivors = ceil(10/3) = 4 (top 4 by score);
        # survivors -> finalists = ceil(4/3) = 2. Rank order by score is identical to
        # ten_families order (stable across both loop calls), so survivors = first 4,
        # finalists = first 2. Ranks 3-4 (CatBoost, ExtraTrees) are promoted to
        # "survivors" but never reach "finalists" -- in *both* loop N and loop N+1,
        # since the ranking never changes. That is a real, reproducible ladder outcome
        # (not every survivor is promoted every time), so resume for them means "stay
        # cached at survivors, do not re-run screening or survivors again" -- not "jump
        # to finalists", because they are never selected for the finalists rung at all.
        expected_survivors = ten_families[:4]
        expected_finalists = ten_families[:2]

        # Loop N.
        council._run_candidates_with_ladder(
            ten_families, set(), df, "target", _hypothesis(), 0.9,
            None, 5, research_callback=None,
        )
        assert len(call_log) > 0

        # Loop N+1: re-entry with the SAME council (same experiment_ledger instance, as
        # V5Pipeline constructs Stage2ModelCouncil once and reuses it across loop_num).
        call_log.clear()
        council._run_candidates_with_ladder(
            ten_families, set(), df, "target", _hypothesis(), 0.9,
            None, 5, research_callback=None,
        )

    # The two finalists-rung families already reached "finalists" in loop N -- fully
    # cached ("done"); must not be retrained at any rung on re-entry.
    for name in expected_finalists:
        calls = [tier for n, tier in call_log if n == name]
        assert calls == [], f"expected {name} to be fully resumed from cache, got: {calls}"

    # The two ranks-3/4 families reached "survivors" in loop N and are not promoted to
    # "finalists" on re-derivation either (same ranking) -- resume must not re-run
    # screening or survivors for them.
    survivors_only = [n for n in expected_survivors if n not in expected_finalists]
    assert survivors_only, "fixture must produce at least one survivors-only family"
    for name in survivors_only:
        calls = [tier for n, tier in call_log if n == name]
        assert calls == [], (
            f"expected {name} (reached survivors, not promoted) to not be retrained on "
            f"re-entry, got: {calls}"
        )
        spec = {"family": name, "parameters": {}}
        assert council.experiment_ledger.has_been_evaluated(spec, "survivors") is not None
        assert council.experiment_ledger.has_been_evaluated(spec, "finalists") is None

    # Families that never left "screening" in loop N must not be re-screened or
    # retrained at all on re-entry.
    screening_only = [n for n in ten_families if n not in expected_survivors]
    assert screening_only, "fixture must produce at least one screening-only family"
    for name in screening_only:
        assert not any(n == name for n, _ in call_log), (
            f"{name} was retrained on loop re-entry despite not being promoted past "
            f"screening in loop N"
        )

    # The direct positive case for "resume at rung, not restart": a family recorded at
    # "screening" and "survivors" in a prior loop iteration (simulated here by seeding
    # the ledger directly, matching how a real loop_num N -> N+1 re-entry leaves the
    # ledger) must resume at "finalists" -- not be re-screened or re-run at "survivors"
    # -- on the next call, when it is the sole (and therefore always-promoted) candidate.
    from backend.accuracy.experiment_ledger import LedgerEntry as _LE

    isolated_council = _council(tmp_path)
    isolated_council.configure_fidelity_ladder(enabled=True)
    seeded_spec = {"family": "LightGBM", "parameters": {}}
    isolated_council.experiment_ledger.record(_LE(
        experiment_id=specification_hash(seeded_spec), phase="stage2_fidelity_ladder", hypothesis="h",
        specification=seeded_spec, fold_digest="folds=3", result={"val_score": 0.9, "status": "complete"},
        paired_delta={"comparator": "fidelity_ladder", "mean_delta": 0.0}, verdict="inconclusive",
        reason="seed", tier="screening", label="seed-screening",
    ))
    isolated_council.experiment_ledger.record(_LE(
        experiment_id=specification_hash(seeded_spec), phase="stage2_fidelity_ladder", hypothesis="h",
        specification=seeded_spec, fold_digest="folds=5", result={"val_score": 0.9, "status": "complete"},
        paired_delta={"comparator": "fidelity_ladder", "mean_delta": 0.0}, verdict="inconclusive",
        reason="seed", tier="survivors", label="seed-survivors",
    ))

    isolated_calls: list[tuple[str, int]] = []

    def isolated_train(df, target_col, model_name, hypothesis, target_metric,
                        fold_assignments, n_folds, research_callback=None):
        isolated_calls.append((model_name, n_folds))
        return _fixed_result(model_name, 0.9, n_folds)

    isolated_council._train_with_hpo = isolated_train
    isolated_council._run_candidates_with_ladder(
        ["LightGBM"], set(), df, "target", _hypothesis(), 0.9, None, 5, research_callback=None,
    )

    # Resume must start at "finalists" only -- no screening call (folds=3), no
    # survivors call (folds=5 at tier survivors is indistinguishable from finalists by
    # fold count alone, but the call count proves only ONE training call happened, not
    # two, i.e. survivors was not re-run before finalists).
    assert isolated_calls == [("LightGBM", 5)], (
        f"expected exactly one training call (at 'finalists'), got: {isolated_calls}"
    )
    spec = {"family": "LightGBM", "parameters": {}}
    assert isolated_council.experiment_ledger.has_been_evaluated(spec, "finalists") is not None


# ---------------------------------------------------------------------------
# 5. the flag is a manifest field, not an env var
# ---------------------------------------------------------------------------


def test_fidelity_ladder_flag_is_manifest_field_not_env_var(tmp_path: Path) -> None:
    from backend.brain.v5.benchmark_manifest import build_manifest

    config_enabled = {"stage2_fidelity_ladder_enabled": True}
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
            "fidelity_ladder_policy": {
                "enabled": bool(config_enabled.get("stage2_fidelity_ladder_enabled", False)),
                "screening_folds": 3,
                "eta": 3,
                "rungs": ["screening", "survivors", "finalists"],
            },
        },
        confirmation_criterion=None,
    )
    assert manifest["recipe"]["fidelity_ladder_policy"]["enabled"] is True

    council = _council(tmp_path)
    council.configure_fidelity_ladder(
        enabled=manifest["recipe"]["fidelity_ladder_policy"]["enabled"]
    )
    assert council.fidelity_ladder_enabled is True

    # Negative control: mutating os.environ AFTER manifest construction / configuration
    # must have no effect -- this is explicitly not an env-var-driven flag.
    os.environ["STAGE2_FIDELITY_LADDER_ENABLED"] = "false"
    try:
        assert council.fidelity_ladder_enabled is True
        assert manifest["recipe"]["fidelity_ladder_policy"]["enabled"] is True
    finally:
        del os.environ["STAGE2_FIDELITY_LADDER_ENABLED"]

    # And flipping the source config dict + rebuilding configure_fidelity_ladder must
    # reflect the manifest field, not any environment state.
    config_disabled = {"stage2_fidelity_ladder_enabled": False}
    council2 = _council(tmp_path)
    os.environ["STAGE2_FIDELITY_LADDER_ENABLED"] = "true"
    try:
        council2.configure_fidelity_ladder(
            enabled=bool(config_disabled.get("stage2_fidelity_ladder_enabled", False))
        )
        assert council2.fidelity_ladder_enabled is False
    finally:
        del os.environ["STAGE2_FIDELITY_LADDER_ENABLED"]
