"""P9-e -- the configuration ledger gets its production callers.

Proves two things: `ExperimentLedger.has_been_evaluated` finds a prior entry by
(specification, tier) regardless of verdict, and `AgentGuidedHPOExecutor.run()` actually
consults it -- a re-entrant call over the same manifest/family/recipe/tier does not spend
a single `build_pipeline` call re-evaluating a configuration this tier already paid for.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import StratifiedKFold

from backend.accuracy.experiment_ledger import (
    ExperimentLedger,
    LedgerEntry,
    LedgerError,
    specification_hash,
)
from backend.brain.v5 import stage2_hpo
from backend.brain.v5.stage2_hpo import AgentGuidedHPOExecutor, HPOExecutionConfig, MetricPolicy


def _entry(spec: dict, tier: str, verdict: str) -> LedgerEntry:
    return LedgerEntry(
        experiment_id=specification_hash(spec), phase="stage2_hpo", hypothesis="h",
        specification=spec, fold_digest="d" * 8, result={"mean": 0.5},
        paired_delta={"comparator": "x", "mean_delta": 0.0}, verdict=verdict,
        reason="r", tier=tier, label="exp-1",
    )


def test_has_been_evaluated_finds_entry_at_same_tier_any_verdict() -> None:
    ledger = ExperimentLedger()
    spec = {"family": "LightGBM", "parameters": {"a": 1}}
    ledger.record(_entry(spec, "screening", "promoted"))
    ledger.record(_entry({**spec, "parameters": {"a": 2}}, "screening", "inconclusive"))
    assert ledger.has_been_evaluated(spec, "screening") is not None
    assert ledger.has_been_evaluated({**spec, "parameters": {"a": 2}}, "screening") is not None
    assert ledger.has_been_evaluated({**spec, "parameters": {"a": 3}}, "screening") is None


def test_has_been_evaluated_ignores_different_tier() -> None:
    ledger = ExperimentLedger()
    spec = {"family": "LightGBM", "parameters": {"a": 1}}
    ledger.record(_entry(spec, "screening", "promoted"))
    assert ledger.has_been_evaluated(spec, "survivors") is None


def test_has_been_evaluated_rejects_unknown_tier() -> None:
    ledger = ExperimentLedger()
    with pytest.raises(LedgerError):
        ledger.has_been_evaluated({"family": "x"}, "not-a-real-tier")


def _data() -> tuple[pd.DataFrame, pd.Series]:
    frame = pd.DataFrame(
        {
            "_row_id": [f"r{i}" for i in range(24)],
            "signal": [i % 6 for i in range(24)],
            "target": [0] * 18 + [1] * 6,
        }
    )
    return frame.drop(columns=["target"]), frame["target"]


def test_stage2_hpo_skips_already_evaluated_suggestions_on_reentry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # This package wires only the deterministic warm/random suggestion path (see
    # P9E_CONFIG_LEDGER_PRECOMMITMENT.md, "Scope"). The TPE-sampled path already has its
    # own Optuna-native persistence and would otherwise fill the remaining trial budget
    # with genuinely new, unrecorded configurations once every deterministic suggestion
    # is filtered out -- correct behaviour, but it would measure the wrong path here.
    monkeypatch.setattr(stage2_hpo, "optuna", None)
    X, y = _data()
    cv = StratifiedKFold(n_splits=2, shuffle=True, random_state=42)
    call_count = {"n": 0}

    def build(_family: str, params: dict, _frame: pd.DataFrame):
        call_count["n"] += 1
        return ExtraTreesClassifier(**params, random_state=42)

    ledger = ExperimentLedger()
    config = HPOExecutionConfig(max_trials=5, min_random_trials=1, max_seconds=30)
    policy = MetricPolicy.for_target(y, "binary")

    first = AgentGuidedHPOExecutor(tmp_path / "run1", config, ledger=ledger).run(
        manifest_id="manifest-reentry", family="ExtraTrees", recipe_fingerprint="recipe-test",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=build, tier="screening",
    )
    assert first["status"] == "complete"
    first_calls = call_count["n"]
    assert first_calls > 0
    assert first["skipped_ledger_hits"] == []

    second = AgentGuidedHPOExecutor(tmp_path / "run2", config, ledger=ledger).run(
        manifest_id="manifest-reentry", family="ExtraTrees", recipe_fingerprint="recipe-test",
        X=X, y=y, cv=cv, policy=policy, build_pipeline=build, tier="screening",
    )

    # The deterministic warm/random suggestions for the same family+seed are identical
    # across calls -- every one of them was already recorded in the ledger by the first
    # run, so the second run must filter all of them out before ever calling build().
    assert call_count["n"] == first_calls, (
        "build_pipeline was called again for configurations already evaluated at this "
        "tier -- the re-proposal rate is not zero"
    )
    assert second["status"] == "failed"
    assert second["failure_mode"] == "all_suggestions_previously_evaluated"
    assert len(second["skipped_ledger_hits"]) > 0


def test_stage2_hpo_without_ledger_is_unaffected(tmp_path: Path) -> None:
    """None preserves existing behaviour -- no ledger, no filtering, no recording."""
    X, y = _data()
    cv = StratifiedKFold(n_splits=2, shuffle=True, random_state=42)

    def build(_family: str, params: dict, _frame: pd.DataFrame):
        return ExtraTreesClassifier(**params, random_state=42)

    config = HPOExecutionConfig(max_trials=5, min_random_trials=1, max_seconds=30)
    result = AgentGuidedHPOExecutor(tmp_path, config).run(
        manifest_id="manifest-no-ledger", family="ExtraTrees", recipe_fingerprint="recipe-test",
        X=X, y=y, cv=cv, policy=MetricPolicy.for_target(y, "binary"), build_pipeline=build,
    )
    assert result["status"] == "complete"
    assert result["skipped_ledger_hits"] == []


def test_stage2_model_council_passes_its_own_ledger_to_the_executor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Item 2's real gap: the executor accepted `ledger=` but the one production call
    site (Stage2ModelCouncil._train_with_agentic_hpo) never passed one, so
    ExperimentLedger still had zero live callers despite the mechanism being tested.
    Proves the actual call site now threads the council's own ledger instance through,
    not just that the executor's filter works in isolation (already covered above).
    """
    from backend.brain.v5 import stage2_model_council as s2mc_module
    from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
    from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
    from backend.hypothesis.hypothesis import DataHypothesis

    class MockBrain:
        def reset_circuit_breaker(self) -> None:
            pass

        def reason(self, system: str = "", prompt: str = "", **kwargs: object) -> str:
            return '{"analysis": "clean"}'

    captured: dict[str, Any] = {}

    class CapturingExecutor:
        def __init__(self, run_dir: object, config: object, *, ledger: object = None, **_: object) -> None:
            captured["ledger"] = ledger

        def run(self, **kwargs: object) -> dict[str, Any]:
            return {"status": "failed", "model": kwargs.get("family"), "val_score": None,
                     "failure_mode": "no_valid_trials", "n_trials": 0, "trial_results": [],
                     "study_path": None, "browser_research": None, "skipped_ledger_hits": []}

    monkeypatch.setattr(s2mc_module, "AgentGuidedHPOExecutor", CapturingExecutor)

    council = Stage2ModelCouncil(brain=MockBrain(), ledger=None, supervisor=WorkflowSupervisor(), run_dir=str(tmp_path))
    council.agentic_hpo_enabled = True
    frame = pd.DataFrame({"_row_id": [f"r{i}" for i in range(12)], "x": list(range(12)), "y": [0, 1] * 6})
    hypothesis = DataHypothesis(created_by="test", target_for="stage2", iteration=1)

    council._train_with_agentic_hpo(
        frame, "y", "ExtraTrees", hypothesis, fold_assignments=None, n_folds=2,
    )

    assert captured["ledger"] is council.experiment_ledger, (
        "the production call site built its own AgentGuidedHPOExecutor without passing "
        "the council's ExperimentLedger -- the ledger would have zero live callers"
    )


def test_stage2_hpo_records_valid_hash_identity_in_ledger_end_to_end(tmp_path: Path) -> None:
    """Verify that a real Stage 2 HPO run records entries satisfying the ledger identity contract."""
    X, y = _data()
    cv = StratifiedKFold(n_splits=2, shuffle=True, random_state=42)

    def build(_family: str, params: dict, _frame: pd.DataFrame):
        return ExtraTreesClassifier(**params, random_state=42)

    ledger = ExperimentLedger()
    config = HPOExecutionConfig(max_trials=2, min_random_trials=1, max_seconds=30)
    policy = MetricPolicy.for_target(y, "binary")

    res = AgentGuidedHPOExecutor(tmp_path, config, ledger=ledger).run(
        manifest_id="manifest-identity-test",
        family="ExtraTrees",
        recipe_fingerprint="recipe-identity-test",
        X=X,
        y=y,
        cv=cv,
        policy=policy,
        build_pipeline=build,
        tier="screening",
    )
    assert res["status"] == "complete"
    assert len(ledger) > 0
    for entry in ledger.entries:
        assert entry.experiment_id == specification_hash(entry.specification)
        assert entry.label is not None and entry.label.startswith("s2_ExtraTrees_")
        assert entry.tier == "screening"
        assert ledger.has_been_evaluated(entry.specification, "screening") is not None

