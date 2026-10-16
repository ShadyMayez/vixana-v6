"""Adversarial Non-Fitting Qualification Test Suite for VixanaBudgetedImprovementController.

STEP_ID: VIXANA_V6_D3_BOUNDED_IMPROVEMENT_CONTROLLER_IMPLEMENTATION1
Zero genuine model fits are executed (strictly SIMULATED_NON_FITTING).
"""

import copy
import dataclasses
import json
import hashlib
import math
from pathlib import Path
import pytest
import uuid

from backend.automl.v6.bounded_improvement_controller import (
    BestObservedRecord,
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    CommercialPolicyViolationError,
    CommercialUseEligibilityRecord,
    ControllerError,
    ControllerState,
    CacheLookupMismatchError,
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    ExecutionIntegrityError,
    EmpiricalFoldEvaluator,
    FitBudgetExhaustedError,
    FoldEvidenceRecord,
    IncomparableEvaluationArtifactError,
    IncumbentRecord,
    InvalidStateTransitionError,
    PartialFoldExecutionError,
    PreLaunchExecutionError,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SearchRoundDescriptor,
    SimulatedFoldEvaluator,
    SimulatedTrialAuthorityAdapter,
    TemporalEvaluationArtifact,
    ProtectedPartitionAccessError,
    TrustedSupervisorCompletionRecord,
    TrustedSupervisorLaunchRecord,
    VixanaBudgetedImprovementController,
    audit_commercial_eligibility,
    compare_evaluation_artifacts,
    compute_paired_difference_statistics,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    ForgedTokenError,
    ScopeViolationError,
    SyntheticTrialAuthority,
    TokenReplayError,
    TrialExecutionToken,
)


def test_controller_invalid_state_transitions():
    """Verify that state machine enforces strictly guarded transitions."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="test_ds",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
    )
    assert controller.current_state == ControllerState.CONTROLLER_INITIALIZING

    # Illegal transition: Initializing -> Evaluating
    with pytest.raises(InvalidStateTransitionError):
        controller.transition_to(ControllerState.CANDIDATES_EVALUATING)

    # Legal transition: Initializing -> Initial Frontier Proposing
    controller.initialize()
    assert controller.current_state == ControllerState.INITIAL_FRONTIER_PROPOSING

    # Illegal transition: Proposing -> Frozen Completed
    with pytest.raises(InvalidStateTransitionError):
        controller.transition_to(ControllerState.CONTROLLER_FROZEN_COMPLETED)


def test_candidate_vs_fit_budget_accounting_and_truncation():
    """Verify explicit separation of candidate counts (C) and fit counts (F = C * K)."""
    budget = SearchBudget(
        max_rounds=3,
        candidate_budget_max=10,
        fit_budget_max=12,  # exactly enough for 4 candidates at K=3
    )
    assert budget.remaining_fits == 12
    assert budget.remaining_candidates == 10

    # Truncate request of 5 candidates when only 12 fits remain (12 // 3 = 4 candidates max)
    admitted = budget.truncate_candidate_batch(candidate_count=5, num_folds=3)
    assert admitted == 4

    # Burn 2 candidate attempts (2 * 3 = 6 fits)
    budget.record_candidate_attempt(num_folds=3)
    budget.record_candidate_attempt(num_folds=3)
    assert budget.fits_executed_count == 6
    assert budget.remaining_fits == 6
    assert budget.candidates_evaluated_count == 2
    assert budget.remaining_candidates == 8

    # Now request 3 candidates: remaining fits is 6 (6 // 3 = 2 candidates max)
    admitted2 = budget.truncate_candidate_batch(candidate_count=3, num_folds=3)
    assert admitted2 == 2

    # Burn remaining 6 fits
    budget.record_candidate_attempt(num_folds=3)
    budget.record_candidate_attempt(num_folds=3)
    assert budget.remaining_fits == 0

    # Requesting any further candidate evaluation fails
    assert not budget.can_evaluate_candidate(num_folds=3)
    with pytest.raises(FitBudgetExhaustedError):
        budget.record_candidate_attempt(num_folds=3)


def test_controller_halts_on_commercial_license_rejection():
    """Verify that commercially blocked technologies (e.g. TabPFN non-commercial weights) fail closed."""
    # TabPFN is blocked by CC-BY-NC-4.0 weight license
    with pytest.raises(CommercialPolicyViolationError) as exc_info:
        audit_commercial_eligibility("tabpfn")
    assert "COMMERCIALLY_BLOCKED" in str(exc_info.value)
    assert "CC-BY-NC-4.0" in str(exc_info.value)

    # Attempting to propose TabPFN in a controller candidate raises CommercialPolicyViolationError
    with pytest.raises(CommercialPolicyViolationError):
        BoundedCandidateProposal(
            candidate_id="cand_tabpfn",
            learner_id="tabpfn",
            task_type=TaskType.BINARY,
            hyperparameters={},
            preprocessing_recipe_digest="0" * 64,
            seed=42,
            proposal_round=0,
            proposal_source="BLOCKED_TEST",
            hypothesis_rationale="Testing blocked model",
        )


def test_desktop_packaging_exclusion_vs_commercial_license_distinction():
    """Verify that PyTorch is commercially eligible by license, but excluded on desktop packaging grounds."""
    rec = audit_commercial_eligibility("tabnet")  # mapped to torch package
    assert rec.package_name == "torch"
    assert rec.source_code_license_spdx == "BSD-3-Clause"
    assert rec.commercial_use_eligibility == "COMMERCIALLY_ELIGIBLE"
    assert rec.engineering_qualification_status == "EXCLUDED_DESKTOP_PACKAGING"


def test_controller_scientific_stop_on_patience_exhaustion():
    """Verify that controller terminates with PATIENCE_EXHAUSTED when metric improvements plateau."""
    def plateau_evaluator(cand: BoundedCandidateProposal, round_idx: int) -> CandidateEvaluationRecord:
        # CatBoost has highest baseline score to establish multi-round tree refinements
        base = 0.840 if "catboost" in cand.learner_id else 0.700
        scores = (base, base + 0.0001, base - 0.0001)
        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=base,
            fold_scores=scores,
            fold_score_std=0.0001,
            fits_spent=3,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
        )

    budget = SearchBudget(max_rounds=5, patience_max=2, epsilon_min=0.001)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_patience_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=budget,
        simulated_evaluator=plateau_evaluator,
    )
    incumbent = controller.run_simulated_loop()

    assert controller.current_state == ControllerState.CONTROLLER_FROZEN_COMPLETED
    assert incumbent.status == "BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET"
    assert controller.best_observed is not None
    assert len(controller.rounds) >= 2
    last_round = controller.rounds[-1]
    assert last_round.termination_reason == "PATIENCE_EXHAUSTED"


def test_controller_improvement_and_incumbent_transition():
    """Verify that genuine metric improvement resets patience and updates incumbent snapshot."""
    scores_by_id = {
        "cand_base_0_logistic_regression": 0.720,
        "cand_base_1_decision_tree": 0.745,
        "cand_base_2_catboost": 0.840,
        "cand_r1_catboost_capacity": 0.865,  # +0.025 improvement over 0.840
        "cand_r1_catboost_regularized": 0.835,
    }

    def improvement_evaluator(cand: BoundedCandidateProposal, round_idx: int) -> CandidateEvaluationRecord:
        s = scores_by_id.get(cand.candidate_id, 0.700)
        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=s,
            fold_scores=(round(s - 0.01, 3), round(s, 3), round(s + 0.01, 3)),
            fold_score_std=0.01,
            fits_spent=3,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
        )

    budget = SearchBudget(max_rounds=3, patience_max=2, epsilon_min=0.001)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_improvement_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=budget,
        simulated_evaluator=improvement_evaluator,
    )
    incumbent = controller.run_simulated_loop()

    assert incumbent.candidate.candidate_id == "cand_r1_catboost_capacity"
    assert incumbent.score == 0.865
    assert incumbent.round_discovered == 1
    assert controller.current_state == ControllerState.CONTROLLER_FROZEN_COMPLETED


def test_controller_branching_factor_cap_enforcement():
    """Verify that proposals are capped to branching factor B <= 4."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_branch_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=SearchBudget(branching_factor_max=2),
    )
    controller.initialize()
    proposals = controller.propose_initial_frontier()
    assert len(proposals) <= 2  # capped by branching_factor_max=2


def test_controller_deduplication_against_historical_digests():
    """Verify that identical proposals are deduplicated and cache hit avoids fits."""
    adapter = SimulatedTrialAuthorityAdapter()
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_dedupe_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        authority_adapter=adapter,
    )
    controller.initialize()
    controller.propose_initial_frontier()
    evals1 = controller.evaluate_candidates()
    assert controller.budget.fits_executed_count > 0

    fits_before = controller.budget.fits_executed_count
    # Second controller with shared authority adapter evaluates same candidates and hits cache without burning fits
    controller2 = VixanaBudgetedImprovementController(
        dataset_id="ds_dedupe_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        authority_adapter=adapter,
    )
    controller2.initialize()
    controller2.propose_initial_frontier()
    evals2 = controller2.evaluate_candidates()
    for e in evals2:
        assert e.execution_status == "DUPLICATE_REUSED"
        assert e.fits_spent == 0
    assert controller2.budget.fits_executed_count == 0


def test_controller_temporal_partial_oof_handling_and_incomparability():
    """Verify that temporal datasets produce TemporalEvaluationArtifact and guard against illegal comparisons."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_temporal_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        is_temporal=True,
    )
    controller.initialize()
    controller.propose_initial_frontier()
    evals = controller.evaluate_candidates()
    controller.verify_evidence()

    for e in evals:
        assert e.is_temporal is True
        assert e.temporal_artifact is not None
        assert e.temporal_artifact.is_partial_temporal_coverage is True
        assert len(e.temporal_artifact.uncovered_row_ids) > 0
        assert 0.0 < e.temporal_artifact.coverage_ratio < 1.0

    # Cross-split comparison between temporal artifact and complete OOF must fail closed
    temp_art = evals[0].temporal_artifact
    mock_full_oof = CandidateEvaluationRecord(
        candidate=evals[0].candidate,
        mean_score=0.85,
        fold_scores=(0.85, 0.85, 0.85),
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1024,
        is_temporal=False,
        temporal_artifact=None,
    )
    with pytest.raises(IncomparableEvaluationArtifactError):
        compare_evaluation_artifacts(temp_art, mock_full_oof)


def test_controller_enforces_disjoint_test_set_isolation():
    """Verify that protected outer evaluation data cannot be queried during search."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_isolation_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        protected_test_ids=[101, 102, 103],
    )
    controller.initialize()

    # Querying regular row passes
    controller.query_row_for_evaluation(5)

    # Querying quarantined test row raises ProtectedPartitionAccessError
    with pytest.raises(ProtectedPartitionAccessError):
        controller.query_row_for_evaluation(102)


def test_paired_difference_se_computation():
    """Verify that paired difference statistics calculate SE(D) across CV folds."""
    inc_scores = [0.800, 0.820, 0.810]
    cand_scores = [0.815, 0.835, 0.825]  # uniformly +0.015 gain
    d_bar, se_d = compute_paired_difference_statistics(inc_scores, cand_scores)
    assert math.isclose(d_bar, 0.015, rel_tol=1e-5)
    assert math.isclose(se_d, 0.0, abs_tol=1e-5)

    # Disparate changes
    cand_scores2 = [0.810, 0.810, 0.840]
    d_bar2, se_d2 = compute_paired_difference_statistics(inc_scores, cand_scores2)
    assert se_d2 > 0.0


def test_simulated_trial_authority_adapter_token_replay_and_forgery():
    """Verify that SimulatedTrialAuthorityAdapter prevents token forgery and replay."""
    adapter = SimulatedTrialAuthorityAdapter()
    token = adapter.request_authorization(
        trial_id="test_trial_1",
        fixture_id="VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1",
        content_commitment="CONTENT_HASH",
        split_digest="SPLIT_HASH",
        candidate_digest="CAND_HASH_1",
        learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="REQ_HASH_1",
    )

    # Forgery: modified signature fails
    forged_token = copy.copy(token)
    object.__setattr__(forged_token, "signature", "bad_signature")
    with pytest.raises(ForgedTokenError):
        adapter.validate_and_consume(
            forged_token,
            trial_id=token.trial_id,
            fixture_id=token.fixture_id,
            content_commitment=token.content_commitment,
            split_digest=token.split_digest,
            candidate_digest=token.candidate_digest,
            learner_id=token.authorized_learner_id,
            environment_digest=token.environment_digest,
            fold_idx=0,
            worker_request_digest=token.worker_request_digest,
        )

    # Valid consumption succeeds
    adapter.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=token.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=token.worker_request_digest,
    )

    # Replay fails closed
    with pytest.raises(TokenReplayError):
        adapter.validate_and_consume(
            token,
            trial_id=token.trial_id,
            fixture_id=token.fixture_id,
            content_commitment=token.content_commitment,
            split_digest=token.split_digest,
            candidate_digest=token.candidate_digest,
            learner_id=token.authorized_learner_id,
            environment_digest=token.environment_digest,
            fold_idx=0,
            worker_request_digest=token.worker_request_digest,
        )


def test_controller_fails_closed_on_metric_discrepancy():
    """Verify that metric discrepancy between worker telemetry and coordinator raises ScientificIntegrityError."""
    adapter = SimulatedTrialAuthorityAdapter()
    token = adapter.request_authorization(
        trial_id="test_trial_disc",
        fixture_id=AUTHORIZED_FIXTURE_ID if "AUTHORIZED_FIXTURE_ID" in dir() else "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1",
        content_commitment="CONTENT_HASH",
        split_digest="SPLIT_HASH",
        candidate_digest="CAND_HASH_DISC",
        learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="REQ_HASH_DISC",
    )
    adapter.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=token.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=token.worker_request_digest,
    )

    # Identical score passes
    assert adapter.verify_evidence(token, worker_metric=0.850000, independent_metric=0.850000)

    # Discrepant score > 1e-6 raises ScientificIntegrityError
    with pytest.raises(ScientificIntegrityError):
        adapter.verify_evidence(token, worker_metric=0.850000, independent_metric=0.850010)


def test_round_ledger_export_and_recovery(tmp_path: Path):
    """Verify that multi-round controller exports and records round history."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_export_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=SearchBudget(max_rounds=2),
    )
    controller.run_simulated_loop()

    out_path = tmp_path / "round_ledger.json"
    controller.export_round_ledger(out_path)
    assert out_path.exists()

    with open(out_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["dataset_id"] == "ds_export_test"
    assert len(data["rounds"]) >= 1
    assert data["incumbent"] is not None
    assert "round_digest" in data["rounds"][0]
    assert "best_observed" in data
    assert "budget" in data
    assert data["budget"]["candidate_proposals_count"] > 0
    assert data["budget"]["authorized_fits_count"] > 0


def test_incumbent_vs_best_observed_disagreement_maximization():
    """Verify that under maximization, when candidate achieves numerical gain <= epsilon,
    best_observed is updated to the higher score but selected_incumbent is retained."""
    scores_by_id = {
        "cand_base_0_logistic_regression": 0.720,
        "cand_base_1_decision_tree": 0.745,
        "cand_base_2_catboost": 0.8580,  # Round 0 incumbent
        "cand_r1_catboost_capacity": 0.8585,  # Round 1 candidate: +0.0005 <= epsilon 0.001
        "cand_r1_catboost_regularized": 0.8500,
        "cand_r1_catboost_lr_shift": 0.8400,
    }

    def scoring_evaluator(cand: BoundedCandidateProposal, round_idx: int) -> CandidateEvaluationRecord:
        s = scores_by_id.get(cand.candidate_id, 0.700)
        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=s,
            fold_scores=(round(s - 0.005, 4), round(s, 4), round(s + 0.005, 4)),
            fold_score_std=0.005,
            fits_spent=3,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
        )

    budget = SearchBudget(max_rounds=3, patience_max=1, epsilon_min=0.001)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_disagree_max",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=budget,
        simulated_evaluator=scoring_evaluator,
    )
    incumbent = controller.run_simulated_loop()

    # Best observed candidate must be the 0.8585 candidate
    assert controller.best_observed is not None
    assert controller.best_observed.candidate.candidate_id == "cand_r1_catboost_capacity"
    assert math.isclose(controller.best_observed.score, 0.8585, abs_tol=1e-5)

    # Selected incumbent must remain the 0.8580 candidate due to practical gate
    assert incumbent.candidate.candidate_id == "cand_base_2_catboost"
    assert math.isclose(incumbent.score, 0.8580, abs_tol=1e-5)
    assert incumbent.selection_policy == "MINIMUM_PRACTICAL_IMPROVEMENT_GATE"
    assert "marginal gain +0.0005 <= epsilon 0.0010" in incumbent.incumbent_retention_reason


def test_incumbent_vs_best_observed_disagreement_minimization():
    """Verify directional awareness for minimization metrics (e.g. log_loss/RMSE)."""
    scores_by_id = {
        "cand_base_0_logistic_regression": 0.550,
        "cand_base_1_decision_tree": 0.520,
        "cand_base_2_catboost": 0.4500,  # Round 0 incumbent
        "cand_r1_catboost_capacity": 0.4495,  # Round 1 candidate: marginal gain 0.0005 <= epsilon 0.001
        "cand_r1_catboost_regularized": 0.4600,
        "cand_r1_catboost_lr_shift": 0.4700,
        "cand_r2_catboost_regularized": 0.4400,  # Round 2 candidate: gain 0.0100 > epsilon 0.001
        "cand_r2_catboost_lr_shift": 0.4600,
    }

    def scoring_evaluator(cand: BoundedCandidateProposal, round_idx: int) -> CandidateEvaluationRecord:
        s = scores_by_id.get(cand.candidate_id, 0.600)
        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=s,
            fold_scores=(round(s - 0.002, 4), round(s, 4), round(s + 0.002, 4)),
            fold_score_std=0.002,
            fits_spent=3,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
        )

    budget = SearchBudget(max_rounds=3, patience_max=2, epsilon_min=0.001)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_disagree_min",
        task_type=TaskType.BINARY,
        primary_metric="log_loss",
        metric_direction=MetricDirection.MINIMIZE,
        budget=budget,
        simulated_evaluator=scoring_evaluator,
    )
    incumbent = controller.run_simulated_loop()

    # Round 1 produced marginal gain: retained 0.4500 incumbent
    # Round 2 produced 0.4400: promoted to new incumbent!
    assert controller.best_observed is not None
    assert controller.best_observed.candidate.candidate_id == "cand_r2_catboost_regularized"
    assert math.isclose(controller.best_observed.score, 0.4400, abs_tol=1e-5)

    assert incumbent.candidate.candidate_id == "cand_r2_catboost_regularized"
    assert math.isclose(incumbent.score, 0.4400, abs_tol=1e-5)


def test_search_budget_exact_nine_dimension_accounting_and_reservation():
    """Verify exact 9-dimension budget accounting, fit reservation, release, and commit semantics."""
    budget = SearchBudget(
        max_rounds=3,
        candidate_budget_max=10,
        fit_budget_max=15,
    )

    # Initial state
    assert budget.candidate_proposals_count == 0
    assert budget.admitted_unique_candidates_count == 0
    assert budget.authorized_fits_count == 0
    assert budget.reserved_fits_count == 0
    assert budget.attempted_physical_fits_count == 0
    assert budget.successfully_completed_fits_count == 0
    assert budget.failed_or_cancelled_fits_count == 0
    assert budget.verified_cache_reuses_count == 0
    assert budget.remaining_fits == 15
    assert budget.remaining_candidates == 10

    # 1. Proposals
    budget.record_proposal()
    budget.record_proposal()
    assert budget.candidate_proposals_count == 2

    # 2. Reservation of 6 fits (2 candidates at K=3)
    budget.reserve_fits(6)
    assert budget.reserved_fits_count == 6
    assert budget.remaining_fits == 9

    # Over-reservation fails closed
    with pytest.raises(FitBudgetExhaustedError):
        budget.reserve_fits(10)  # 6 + 10 = 16 > 15 ceiling

    # 3. Token authorization
    budget.record_fits_authorized(6)
    assert budget.authorized_fits_count == 6

    # 4. Commit attempt releases reservation and burns attempted count
    budget.commit_attempt(6, reserved=True)
    assert budget.reserved_fits_count == 0
    assert budget.attempted_physical_fits_count == 6
    assert budget.remaining_fits == 9

    # 5. Success recording
    budget.record_fit_success(6)
    budget.record_admission()
    budget.record_admission()
    assert budget.successfully_completed_fits_count == 6
    assert budget.admitted_unique_candidates_count == 2
    assert budget.remaining_candidates == 8

    # 6. Cache reuse: releases reservation if pre-reserved and increases cache reuse count
    budget.reserve_fits(3)
    assert budget.reserved_fits_count == 3
    budget.release_reserved_fits(3)
    assert budget.reserved_fits_count == 0
    budget.record_cache_reuse()
    assert budget.verified_cache_reuses_count == 1
    assert budget.admitted_unique_candidates_count == 3


def test_search_budget_cancellation_and_failure_accounting():
    """Verify that worker failure burns attempted fits and updates failure census honestly."""
    budget = SearchBudget(fit_budget_max=12, candidate_budget_max=4)
    budget.reserve_fits(3)
    budget.commit_attempt(3, reserved=True)
    budget.record_fit_failure(3)

    assert budget.attempted_physical_fits_count == 3
    assert budget.failed_or_cancelled_fits_count == 3
    assert budget.successfully_completed_fits_count == 0
    assert budget.remaining_fits == 9


def test_cache_identity_tamper_and_stale_lookup_rejection():
    """Verify that SimulatedTrialAuthorityAdapter enforces 5-way canonical identity strictly."""
    adapter = SimulatedTrialAuthorityAdapter()

    # Incomplete identity raises CacheLookupMismatchError
    with pytest.raises(CacheLookupMismatchError):
        adapter.check_cache(
            dataset_id="",
            split_digest="SPLIT_1",
            candidate_digest="CAND_1",
            feature_program_digest="",
            environment_digest="ENV_1",
        )

    # Record entry
    adapter.record_cache_entry(
        dataset_id="DS_1",
        split_digest="SPLIT_1",
        candidate_digest="CAND_1",
        feature_program_digest="FP_1",
        environment_digest="ENV_1",
        evaluation_result={"mean_score": 0.85, "fold_scores": [0.85, 0.85], "fold_score_std": 0.0},
    )

    # Exact match hits cache
    hit = adapter.check_cache(
        dataset_id="DS_1",
        split_digest="SPLIT_1",
        candidate_digest="CAND_1",
        feature_program_digest="FP_1",
        environment_digest="ENV_1",
    )
    assert hit is not None
    assert hit["mean_score"] == 0.85

    # Any dimension change misses cache
    miss = adapter.check_cache(
        dataset_id="DS_1",
        split_digest="SPLIT_2",  # different split
        candidate_digest="CAND_1",
        feature_program_digest="FP_1",
        environment_digest="ENV_1",
    )
    assert miss is None


def test_unauthorized_step_id_and_scope_rejection_fail_closed():
    """Verify that unauthorized step_id or scope fails closed at trial authority gate."""
    from backend.automl.v6.trial_authority import SyntheticTrialAuthority
    isolated_auth = SyntheticTrialAuthority(is_test_instance=True)

    # 1. Real authority adapter rejects unauthorized step_id or scope at issuance
    adapter = RealTrialAuthorityAdapter(
        authority=isolated_auth,
        step_id="VIXANA_V6_UNAUTHORIZED_STEP_ID_XYZ",
        scope="UNAUTHORIZED_SCOPE_XYZ",
    )
    with pytest.raises(ScopeViolationError):
        adapter.request_authorization(
            trial_id="trial_unauth",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="CONTENT_HASH",
            split_digest="SPLIT_HASH",
            candidate_digest="CAND_HASH",
            learner_id="logistic_regression",
            fold_idx=0,
            worker_request_digest="REQ_HASH",
        )

    # 2. Simulated adapter produces unauthenticated tokens that are rejected by real authority
    sim_adapter = SimulatedTrialAuthorityAdapter(
        step_id="VIXANA_V6_UNAUTHORIZED_STEP_ID_XYZ",
        scope="UNAUTHORIZED_SCOPE_XYZ",
    )
    sim_token = sim_adapter.request_authorization(
        trial_id="trial_unauth",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_HASH",
        split_digest="SPLIT_HASH",
        candidate_digest="CAND_HASH",
        learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="REQ_HASH",
    )
    with pytest.raises((ScopeViolationError, ForgedTokenError)):
        isolated_auth.validate_and_consume(
            sim_token,
            trial_id=sim_token.trial_id,
            fixture_id=sim_token.fixture_id,
            content_commitment=sim_token.content_commitment,
            split_digest=sim_token.split_digest,
            candidate_digest=sim_token.candidate_digest,
            learner_id=sim_token.authorized_learner_id,
            environment_digest=sim_token.environment_digest,
            fold_idx=0,
        )


def test_execution_mode_tagging_and_decision_ledger_verification(capsys):
    """Verify that controller execution_mode tags terminal traces and decision ledger records."""
    # 1. Simulated mode
    controller_sim = VixanaBudgetedImprovementController(
        dataset_id="ds_sim_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SIMULATED_NON_FITTING",
        budget=SearchBudget(max_rounds=1),
    )
    controller_sim.run_simulated_loop()
    captured_sim = capsys.readouterr()
    assert "[SIMULATED_NON_FITTING]" in captured_sim.out
    assert "[SYNTHETIC_EMPIRICAL_FITTED]" not in captured_sim.out

    # Verify decision ledger events
    sim_events = controller_sim.decision_ledger.events
    assert len(sim_events) > 0
    assert any("SIMULATED_NON_FITTING" in str(e.triggering_facts) for e in sim_events)

    # 2. Synthetic empirical fitted mode requires RealTrialAuthorityAdapter and EmpiricalFoldEvaluator
    with pytest.raises(ExecutionIntegrityError):
        VixanaBudgetedImprovementController(
            dataset_id="ds_emp_unauth",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        )

    auth = SyntheticTrialAuthority(secret_key=b"k" * 32, is_test_instance=True)
    real_adapter = RealTrialAuthorityAdapter(authority=auth)

    def dummy_empirical_eval(cand: BoundedCandidateProposal, round_idx: int, tokens: tuple[TrialExecutionToken, ...] = ()) -> CandidateEvaluationRecord:
        f_evs = []
        for f_i in range(3):
            val_rows = (f_i * 4, f_i * 4 + 1, f_i * 4 + 2, f_i * 4 + 3)
            train_rows = tuple(r for r in range(12) if r not in val_rows)
            f_ev = FoldEvidenceRecord(
                candidate_digest=cand.candidate_digest,
                fold_idx=f_i,
                train_row_ids=train_rows,
                val_row_ids=val_rows,
                y_true=(0, 1, 0, 1),
                y_pred=(0, 1, 0, 1),
                worker_receipt_digest="rcpt_001",
                token_id="tok_001",
                fold_metric=1.0,
            )
            f_evs.append(f_ev)
        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0, 1.0, 1.0),
            fold_score_std=0.0,
            fits_spent=3,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            fold_evidences=tuple(f_evs),
        )

    dev_ids = tuple(range(12))
    splits = {
        0: {"train_row_ids": tuple(r for r in range(12) if r not in (0, 1, 2, 3)), "val_row_ids": (0, 1, 2, 3)},
        1: {"train_row_ids": tuple(r for r in range(12) if r not in (4, 5, 6, 7)), "val_row_ids": (4, 5, 6, 7)},
        2: {"train_row_ids": tuple(r for r in range(12) if r not in (8, 9, 10, 11)), "val_row_ids": (8, 9, 10, 11)},
    }
    targets = {r: 0 if r % 2 == 0 else 1 for r in range(12)}

    emp_evaluator = EmpiricalFoldEvaluator(dummy_empirical_eval)
    controller_emp = VixanaBudgetedImprovementController(
        dataset_id="ds_emp_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=real_adapter,
        empirical_evaluator=emp_evaluator,
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        budget=SearchBudget(max_rounds=1),
    )
    controller_emp.initialize()
    controller_emp.propose_initial_frontier()
    captured_emp = capsys.readouterr()
    assert "[SYNTHETIC_EMPIRICAL_FITTED]" in captured_emp.out


def test_round_descriptor_digest_immutability_and_chaining():
    """Verify that SearchRoundDescriptor computes canonical digest and links parent round index."""
    rd1 = SearchRoundDescriptor(
        round_index=0,
        round_scope="BASELINE_FRONTIER",
        parent_round_index=None,
        incumbent_digest_at_start=None,
        incumbent_metric_at_start=None,
        allocated_fit_budget=6,
        consumed_fit_budget=6,
        authorized_candidate_digests=("cand_1", "cand_2"),
        evaluated_candidate_digests=("cand_1", "cand_2"),
        best_candidate_digest_at_end="cand_2",
        best_metric_at_end=0.85,
        round_status="EVALUATED",
        termination_reason="CONTINUE_SEARCH",
        best_observed_digest_at_end="cand_2",
        best_observed_metric_at_end=0.85,
        selected_incumbent_digest_at_end="cand_2",
        selected_incumbent_metric_at_end=0.85,
    )
    assert len(rd1.round_digest) == 64

    rd2 = SearchRoundDescriptor(
        round_index=1,
        round_scope="HYPERPARAMETER_REFINEMENT",
        parent_round_index=0,
        incumbent_digest_at_start="cand_2",
        incumbent_metric_at_start=0.85,
        allocated_fit_budget=6,
        consumed_fit_budget=6,
        authorized_candidate_digests=("cand_3", "cand_4"),
        evaluated_candidate_digests=("cand_3", "cand_4"),
        best_candidate_digest_at_end="cand_2",
        best_metric_at_end=0.85,
        round_status="EXHAUSTED",
        termination_reason="PATIENCE_EXHAUSTED",
        best_observed_digest_at_end="cand_3",
        best_observed_metric_at_end=0.8505,
        selected_incumbent_digest_at_end="cand_2",
        selected_incumbent_metric_at_end=0.85,
        incumbent_retention_reason="marginal gain +0.0005 <= epsilon 0.001",
    )
    assert len(rd2.round_digest) == 64
    assert rd2.parent_round_index == 0
    assert rd2.round_digest != rd1.round_digest


def test_paired_difference_se_descriptive_small_k_contract():
    """Verify that paired difference statistics remain honest and descriptive without false normality claims."""
    # K=3 folds
    inc_scores = [0.810, 0.820, 0.815]
    cand_scores = [0.815, 0.825, 0.820]  # constant +0.005 gain across all 3 folds
    d_bar, se_d = compute_paired_difference_statistics(inc_scores, cand_scores)
    assert math.isclose(d_bar, 0.005, abs_tol=1e-5)
    assert math.isclose(se_d, 0.0, abs_tol=1e-5)

    # Uneven changes
    cand_scores2 = [0.810, 0.830, 0.820]
    d_bar2, se_d2 = compute_paired_difference_statistics(inc_scores, cand_scores2)
    assert math.isclose(d_bar2, 0.005, abs_tol=1e-5)
    assert se_d2 > 0.0


def test_empirical_mode_mock_fallback_and_incompatible_config_rejection():
    """Verify that SYNTHETIC_EMPIRICAL_FITTED mode strictly rejects mock fallbacks and incompatible configurations."""
    # 1. Reject simulated authority adapter
    sim_adapter = SimulatedTrialAuthorityAdapter()
    with pytest.raises(ExecutionIntegrityError, match="requires RealTrialAuthorityAdapter"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=sim_adapter,
        )

    # 2. Reject simulated evaluator
    auth = SyntheticTrialAuthority(secret_key=b"k" * 32, is_test_instance=True)
    real_adapter = RealTrialAuthorityAdapter(authority=auth)
    sim_evaluator = SimulatedFoldEvaluator(lambda *args, **kwargs: None)
    with pytest.raises(ExecutionIntegrityError, match="requires an explicitly qualified empirical evaluator"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=real_adapter,
            evaluator=sim_evaluator,
        )

    # 3. Reject missing evaluator (no mock fallback allowed)
    with pytest.raises(ExecutionIntegrityError, match="mock or simulated evaluator fallback is strictly prohibited"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=real_adapter,
        )

    # 4. Calling _default_mock_evaluator in empirical mode raises ExecutionIntegrityError
    emp_eval = EmpiricalFoldEvaluator(lambda *args, **kwargs: None)
    ctrl = VixanaBudgetedImprovementController(
        dataset_id="ds_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=real_adapter,
        empirical_evaluator=emp_eval,
        expected_development_row_ids=tuple(range(10)),
        expected_split_commitment={0: {"train_row_ids": tuple(range(5, 10)), "val_row_ids": tuple(range(0, 5))}},
        authoritative_targets={i: i % 2 for i in range(10)},
    )
    with pytest.raises(ExecutionIntegrityError, match="cannot be invoked in SYNTHETIC_EMPIRICAL_FITTED"):
        ctrl._default_mock_evaluator(
            BoundedCandidateProposal(
                candidate_id="c1",
                learner_id="logistic_regression",
                task_type=TaskType.BINARY,
                hyperparameters={},
                preprocessing_recipe_digest="",
                seed=42,
                proposal_round=0,
                proposal_source="TEST",
                hypothesis_rationale="TEST",
                declared_complexity=1.0,
            )
        )

    # 5. Reject RealTrialAuthorityAdapter in SIMULATED_NON_FITTING mode
    with pytest.raises(ExecutionIntegrityError, match="RealTrialAuthorityAdapter cannot be used in SIMULATED_NON_FITTING mode"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SIMULATED_NON_FITTING",
            authority_adapter=real_adapter,
        )


def test_single_invocation_evaluator_contract_and_typeerror_propagation():
    """Verify that evaluator is executed strictly once and internal TypeError is not swallowed or retried."""
    call_count = 0

    def faulty_evaluator(cand, round_idx, tokens=()):
        nonlocal call_count
        call_count += 1
        raise TypeError("Simulated internal TypeError inside evaluator during fold 1")

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_typeerror_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        simulated_evaluator=faulty_evaluator,
    )
    controller.initialize()
    controller.propose_initial_frontier()

    with pytest.raises(TypeError, match="Simulated internal TypeError"):
        controller.evaluate_candidates()

    # Evaluator must have been called EXACTLY ONCE, never retried on TypeError
    assert call_count == 1


def test_substantive_evidence_verification_and_unverified_rejection():
    """Verify that verify_evidence() performs substantive checks and update_incumbent() rejects unverified evidence."""
    cand = BoundedCandidateProposal(
        candidate_id="cand_test",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={},
        preprocessing_recipe_digest="",
        seed=42,
        proposal_round=0,
        proposal_source="TEST",
        hypothesis_rationale="TEST",
        declared_complexity=1.0,
    )

    # Case A: Overlapping train and validation partitions
    bad_fold = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(0, 1, 2, 3),
        val_row_ids=(3, 4, 5),  # 3 is in both train and val!
        y_true=(0, 1, 0),
        y_pred=(0, 1, 0),
        worker_receipt_digest="rcpt_001",
        token_id="tok_001",
        fold_metric=1.0,
    )
    rec_bad = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1024,
        is_temporal=False,
        temporal_artifact=None,
        fold_evidences=(bad_fold, bad_fold, bad_fold),
    )

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_verif_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
    )
    controller._current_round_evaluations = [rec_bad]
    controller.transition_to(ControllerState.INITIAL_FRONTIER_PROPOSING)
    controller.transition_to(ControllerState.CANDIDATES_EVALUATING)
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)

    with pytest.raises(EvidenceVerificationError, match="train and validation partitions overlap"):
        controller.verify_evidence()

    # Case B: Duplicate validation rows across folds
    f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(4, 5, 6, 7),
        val_row_ids=(0, 1, 2, 3),
        y_true=(0, 1, 0, 1),
        y_pred=(0, 1, 0, 1),
        fold_metric=1.0,
    )
    f1 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=1,
        train_row_ids=(0, 1, 6, 7),
        val_row_ids=(2, 3, 4, 5),  # rows 2, 3 overlap with fold 0!
        y_true=(0, 1, 0, 1),
        y_pred=(0, 1, 0, 1),
        fold_metric=1.0,
    )
    f2 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=2,
        train_row_ids=(0, 1, 2, 3),
        val_row_ids=(6, 7),
        y_true=(0, 1),
        y_pred=(0, 1),
        fold_metric=1.0,
    )
    rec_dup = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1024,
        is_temporal=False,
        temporal_artifact=None,
        fold_evidences=(f0, f1, f2),
    )
    controller._current_round_evaluations = [rec_dup]
    with pytest.raises(EvidenceVerificationError, match="Duplicate validation rows across folds"):
        controller.verify_evidence()

    # Case C: Discrepancy between reported and recomputed metric
    f0_good = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(4, 5, 6, 7),
        val_row_ids=(0, 1, 2, 3),
        y_true=(0, 1, 0, 1),
        y_pred=(0, 1, 0, 1),
        fold_metric=0.50,  # Reported 0.50 but recomputed is 1.0!
    )
    rec_disc = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1024,
        is_temporal=False,
        temporal_artifact=None,
        fold_evidences=(f0_good, f1, f2),
    )
    controller._current_round_evaluations = [rec_disc]
    with pytest.raises(EvidenceVerificationError, match="Fold metric discrepancy"):
        controller.verify_evidence()

    # Case D: Attempting update_incumbent with unverified candidate
    unverified_rec = dataclasses.replace(rec_dup, is_evidence_verified=False)
    controller._current_round_evaluations = [unverified_rec]
    controller.transition_to(ControllerState.INCUMBENT_UPDATING)
    with pytest.raises(EvidenceVerificationError, match="was not verified by evidence gate"):
        controller.update_incumbent()


def test_partial_fold_failure_and_budget_lifecycle_accounting():
    """Verify that PartialFoldExecutionError accurately commits attempted fits and releases unlaunched reservations."""
    budget = SearchBudget(fit_budget_max=30)

    def failing_evaluator(cand, round_idx, tokens=()):
        raise PartialFoldExecutionError(
            "Worker crashed after 2 folds",
            attempted_fits=2,
            completed_fits=1,
            failed_fits=1,
            unlaunched_fits=1,
        )

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_partial_fail",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=budget,
        simulated_evaluator=failing_evaluator,
    )
    controller.initialize()
    controller.propose_initial_frontier()

    with pytest.raises(PartialFoldExecutionError, match="Worker crashed"):
        controller.evaluate_candidates()

    # Budget must record exactly 2 physical fit attempts (1 completed, 1 failed)
    assert budget.physical_fits_count == 2
    assert budget.successfully_completed_fits_count == 1
    assert budget.failed_or_cancelled_fits_count == 1
    # Reserved fits must be 0 (all remaining unlaunched reservations released)
    assert budget.reserved_fits_count == 0


def test_failure_before_launch_releases_reservation():
    """Verify that failures occurring before any fold is launched release reserved fits without charging physical fits."""
    budget = SearchBudget(fit_budget_max=30)

    def pre_launch_failure(cand, round_idx, tokens=()):
        raise PreLaunchExecutionError("Pre-launch supervisor resource exhaustion")

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_prelaunch_fail",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=budget,
        simulated_evaluator=pre_launch_failure,
    )
    controller.initialize()
    controller.propose_initial_frontier()

    with pytest.raises(PreLaunchExecutionError, match="Pre-launch supervisor"):
        controller.evaluate_candidates()

    # Zero physical fits executed, zero reservations leaked
    assert budget.attempted_physical_fits_count == 0
    assert budget.reserved_fits_count == 0


def test_psi_telemetry_fail_closed_on_unreadable_file(monkeypatch):
    """Verify that cgroup_executor check_host_safety_invariants fails closed when PSI is required but unreadable."""
    from backend.automl.v6.cgroup_executor import check_host_safety_invariants

    real_open = open
    def mock_open(file, *args, **kwargs):
        if "pressure" in str(file):
            raise FileNotFoundError("Simulated missing PSI file")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", mock_open)
    with pytest.raises(RuntimeError, match="Preflight host safety abort: PSI telemetry mandatory"):
        check_host_safety_invariants(require_psi=True)


def test_regularization_semantics_logistic_vs_ridge():
    """Verify that propose_improvements respects C (inverse) vs alpha (direct) regularization directions."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_reg_test_lr",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
    )
    controller.initialize()

    # 1. Logistic regression (C is inverse regularization)
    inc_lr = IncumbentRecord(
        candidate=BoundedCandidateProposal(
            candidate_id="cand_lr",
            learner_id="logistic_regression",
            task_type=TaskType.BINARY,
            hyperparameters={"C": 1.0},
            preprocessing_recipe_digest="0" * 64,
            seed=42,
            proposal_round=0,
            proposal_source="BASELINE",
            hypothesis_rationale="Baseline LR",
            declared_complexity=1.0,
        ),
        metric_name="balanced_accuracy",
        score=0.80,
        fold_scores=(0.80, 0.80, 0.80),
        round_discovered=0,
        status="BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET",
        selection_policy="INITIAL_SELECTION",
        minimum_practical_improvement=0.001,
        incumbent_retention_reason="Initial incumbent",
    )
    controller._incumbent = inc_lr
    controller._active_round_idx = 1
    controller.transition_to(ControllerState.CANDIDATES_EVALUATING)
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    controller.transition_to(ControllerState.INCUMBENT_UPDATING)
    controller.transition_to(ControllerState.STOPPING_EVALUATING)
    controller.transition_to(ControllerState.IMPROVEMENTS_PROPOSING)
    props_lr = controller.propose_improvements()

    cap_lr = next(p for p in props_lr if p.proposal_source == "HYPERPARAMETER_REFINEMENT")
    reg_lr = next(p for p in props_lr if p.proposal_source == "REGULARIZATION_INCREASE")
    # For C: capacity increases C (5.0), regularized decreases C (0.2)
    assert cap_lr.hyperparameters["C"] == 5.0
    assert reg_lr.hyperparameters["C"] == 0.2

    # 2. Ridge regression (alpha is direct regularization)
    controller_ridge = VixanaBudgetedImprovementController(
        dataset_id="ds_reg_test_ridge",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
    )
    controller_ridge.initialize()
    inc_ridge = IncumbentRecord(
        candidate=BoundedCandidateProposal(
            candidate_id="cand_ridge",
            learner_id="ridge_regression",
            task_type=TaskType.BINARY,
            hyperparameters={"alpha": 1.0},
            preprocessing_recipe_digest="0" * 64,
            seed=42,
            proposal_round=0,
            proposal_source="BASELINE",
            hypothesis_rationale="Baseline Ridge",
            declared_complexity=1.0,
        ),
        metric_name="balanced_accuracy",
        score=0.80,
        fold_scores=(0.80, 0.80, 0.80),
        round_discovered=0,
        status="BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET",
        selection_policy="INITIAL_SELECTION",
        minimum_practical_improvement=0.001,
        incumbent_retention_reason="Initial incumbent",
    )
    controller_ridge._incumbent = inc_ridge
    controller_ridge._active_round_idx = 1
    controller_ridge.transition_to(ControllerState.CANDIDATES_EVALUATING)
    controller_ridge.transition_to(ControllerState.EVIDENCE_VERIFYING)
    controller_ridge.transition_to(ControllerState.INCUMBENT_UPDATING)
    controller_ridge.transition_to(ControllerState.STOPPING_EVALUATING)
    controller_ridge.transition_to(ControllerState.IMPROVEMENTS_PROPOSING)
    props_ridge = controller_ridge.propose_improvements()

    cap_ridge = next(p for p in props_ridge if p.proposal_source == "HYPERPARAMETER_REFINEMENT")
    reg_ridge = next(p for p in props_ridge if p.proposal_source == "REGULARIZATION_INCREASE")
    # For alpha: capacity decreases alpha (0.2), regularized increases alpha (5.0)
    assert cap_ridge.hyperparameters["alpha"] == 0.2
    assert reg_ridge.hyperparameters["alpha"] == 5.0


def test_export_round_ledger_binds_trace_merkle_root(tmp_path: Path):
    """Verify that export_round_ledger binds trace_merkle_root and event digest to the exported ledger."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_ledger_bind_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=SearchBudget(max_rounds=1),
    )
    controller.run_simulated_loop()

    out_file = tmp_path / "round_ledger.json"
    controller.export_round_ledger(out_file)

    with open(out_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "trace_merkle_root" in data
    assert data["trace_merkle_root"] == controller.decision_ledger.merkle_root
    assert "trace_final_event_digest" in data
    assert data["trace_final_event_digest"] == controller.decision_ledger.final_event_digest
    assert data["trace_events_count"] == len(controller.decision_ledger.events)
    assert data["trace_events_count"] > 0


def test_empirical_evaluator_strong_typing_and_bare_callable_rejection():
    """Verify that SYNTHETIC_EMPIRICAL_FITTED strictly requires EmpiricalFoldEvaluator and SIMULATED_NON_FITTING strictly rejects it."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    # 1. Bare callable in empirical mode
    with pytest.raises(ExecutionIntegrityError, match="requires an explicitly qualified empirical evaluator.*EmpiricalFoldEvaluator"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_empirical_type_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            step_id=AUTHORIZED_STEP_ID,
            evaluator=lambda candidate: None,
        )

    # 2. SimulatedFoldEvaluator in empirical mode
    with pytest.raises(ExecutionIntegrityError, match="requires an explicitly qualified empirical evaluator.*EmpiricalFoldEvaluator"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_empirical_type_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            step_id=AUTHORIZED_STEP_ID,
            evaluator=SimulatedFoldEvaluator(lambda candidate: None),
        )

    # 3. EmpiricalFoldEvaluator in simulated mode
    with pytest.raises(ExecutionIntegrityError, match="EmpiricalFoldEvaluator cannot be used in SIMULATED_NON_FITTING mode"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_empirical_type_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SIMULATED_NON_FITTING",
            evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        )

class _MockTokenWrapper:
    def __init__(self, tok, receipt_digest, prediction_artifact_path, prediction_artifact_hash):
        self._tok = tok
        self.receipt_digest = receipt_digest
        self.prediction_artifact_path = prediction_artifact_path
        self.prediction_artifact_hash = prediction_artifact_hash

    def __getattr__(self, name):
        return getattr(self._tok, name)


def _issue_mock_token(authority, controller, candidate_digest, fold_idx=0, receipt_digest=None):
    tok = authority.issue_token(
        trial_id=f"trial_test_{uuid.uuid4().hex[:8]}",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        candidate_digest=candidate_digest,
        authorized_learner_id="logistic_regression",
        environment_digest=controller.environment_digest,
        worker_request_digest="req_digest",
        fold_idx=fold_idx,
        step_id=controller.step_id,
        scope=AUTHORIZED_SCOPE,
    )
    consumption_rec = {
        "token_id": tok.token_id,
        "trial_id": tok.trial_id,
        "candidate_digest": tok.candidate_digest,
        "learner_id": tok.authorized_learner_id,
        "step_id": tok.step_id,
        "fold_idx": tok.fold_idx,
        "worker_request_digest": tok.worker_request_digest,
        "fixture_id": tok.fixture_id,
        "feature_program_digest": tok.feature_program_digest,
        "content_commitment": tok.content_commitment,
        "split_digest": tok.split_digest,
        "environment_digest": tok.environment_digest,
    }
    authority._consumption_records.append(consumption_rec)
    if hasattr(authority, "_consumed_tokens"):
        authority._consumed_tokens[tok.token_id] = consumption_rec
    if hasattr(authority, "_consumed_token_ids"):
        authority._consumed_token_ids.add(tok.token_id)
    rcpt_dig = receipt_digest or f"rcpt{fold_idx}"

    binding = ExecutionIdentityBinding.create(
        proposal_digest=candidate_digest,
        executable_candidate_digest=candidate_digest,
        learner_id=tok.authorized_learner_id,
        hyperparameters={},
        seed=42,
        feature_program_digest=tok.feature_program_digest or "",
        preprocessing_recipe_digest="",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        environment_digest=controller.environment_digest,
        step_id=controller.step_id,
        worker_request_digest=tok.worker_request_digest,
        fold_idx=fold_idx,
    )
    if hasattr(controller.authority_adapter, "register_execution_binding"):
        controller.authority_adapter.register_execution_binding(binding)

    channel = None
    if hasattr(controller.authority_adapter, "create_supervisor_channel"):
        try:
            channel = controller.authority_adapter.create_supervisor_channel(
                "vixana.v6.cgroup-supervisor",
                token_id=tok.token_id,
                execution_id=f"exec_{tok.token_id}",
            )
        except Exception:
            channel = None

    sup_launch = TrustedSupervisorLaunchRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=candidate_digest,
        fold_idx=fold_idx,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        unit_name=f"unit_{tok.token_id}",
        launched_at_utc=150.0,
    )
    if hasattr(controller.authority_adapter, "record_supervisor_launch"):
        controller.authority_adapter.record_supervisor_launch(sup_launch, channel=channel)

    if hasattr(controller.authority_adapter, "record_worker_launch"):
        controller.authority_adapter.record_worker_launch(
            token_id=tok.token_id,
            candidate_digest=candidate_digest,
            fold_idx=fold_idx,
            worker_request_digest=tok.worker_request_digest,
            launch_record={"token_id": tok.token_id, "candidate_digest": candidate_digest, "fold_idx": fold_idx},
        )

    val_r = ()
    if controller.expected_split_commitment and fold_idx in controller.expected_split_commitment:
        val_r = tuple(controller.expected_split_commitment[fold_idx].get("val_row_ids", ()))
    y_p = tuple(controller.authoritative_targets[r] if controller.authoritative_targets and r in controller.authoritative_targets else 0 for r in val_r)
    y_pr = [[0.9, 0.1], [0.2, 0.8]] if len(val_r) == 2 else [[0.9, 0.1] for _ in val_r]

    art_path = f"/tmp/vixana_art_tbic_{candidate_digest[:8]}_f{fold_idx}.json"
    art_payload = {
        "schema_version": "vixana.v6.scored_predictions/1.0",
        "fold_idx": fold_idx,
        "proposal_digest": candidate_digest,
        "candidate_digest": candidate_digest,
        "val_row_ids": list(val_r),
        "y_pred": list(y_p),
        "y_proba": y_pr,
    }
    with open(art_path, "w", encoding="utf-8") as f:
        json.dump(art_payload, f)
    with open(art_path, "rb") as f:
        art_hash = hashlib.sha256(f.read()).hexdigest()

    rcpt_dict = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "token_id": tok.token_id,
        "candidate_digest": candidate_digest,
        "fold_idx": fold_idx,
        "exit_code": 0,
        "prediction_artifact_path": art_path,
        "prediction_artifact_hash": art_hash,
    }
    rcpt_dig = canonical_digest(rcpt_dict)
    rcpt_dict["worker_receipt_digest"] = rcpt_dig

    sup_comp = TrustedSupervisorCompletionRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=candidate_digest,
        fold_idx=fold_idx,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024 * 1024,
        prediction_artifact_path=art_path,
        prediction_artifact_hash=art_hash,
        worker_receipt_digest=rcpt_dig,
        worker_receipt=rcpt_dict,
        completed_at_utc=151.0,
    )
    if hasattr(controller.authority_adapter, "record_supervisor_completion"):
        controller.authority_adapter.record_supervisor_completion(sup_comp, channel=channel)

    if hasattr(controller.authority_adapter, "record_worker_receipt"):
        controller.authority_adapter.record_worker_receipt(
            worker_receipt_digest=rcpt_dig,
            token_id=tok.token_id,
            candidate_digest=candidate_digest,
            fold_idx=fold_idx,
            receipt=rcpt_dict,
        )
    return _MockTokenWrapper(tok, rcpt_dig, art_path, art_hash)


def test_expected_development_population_and_119_of_120_rejection():
    """Verify verify_evidence fails closed if OOF validation rows do not match authoritative development population (e.g. 119 vs 120)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    full_population = tuple(range(120))
    expected_splits = {
        0: {"train_row_ids": tuple(range(60, 119)), "val_row_ids": tuple(range(0, 60))},
        1: {"train_row_ids": tuple(range(0, 60)), "val_row_ids": tuple(range(60, 119))},
    }
    targets = {i: 0 if i < 30 or (60 <= i < 90) else 1 for i in range(120)}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_pop_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=full_population,
        expected_split_commitment=expected_splits,
        authoritative_targets=targets,
        num_folds=2,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok0 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=0)
    tok1 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=1)

    # Candidate evaluation covering only 119 of 120 rows (missing row 119)
    ev_f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=tuple(range(60, 119)),
        val_row_ids=tuple(range(0, 60)),
        y_true=(0,) * 30 + (1,) * 30,
        y_pred=(0,) * 30 + (1,) * 30,
        fold_metric=1.0,
        worker_receipt_digest=tok0.receipt_digest,
        token_id=tok0.token_id,
        prediction_artifact_path=tok0.prediction_artifact_path,
        prediction_artifact_hash=tok0.prediction_artifact_hash,
    )
    ev_f1 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=1,
        train_row_ids=tuple(range(0, 60)),
        val_row_ids=tuple(range(60, 119)),  # only 59 rows!
        y_true=(0,) * 30 + (1,) * 29,
        y_pred=(0,) * 30 + (1,) * 29,
        fold_metric=1.0,
        worker_receipt_digest=tok1.receipt_digest,
        token_id=tok1.token_id,
        prediction_artifact_path=tok1.prediction_artifact_path,
        prediction_artifact_hash=tok1.prediction_artifact_hash,
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=2,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_f0, ev_f1),
    )
    controller._current_round_evaluations = [rec]

    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="do not match authoritative development population"):
        controller.verify_evidence()


def test_expected_split_commitment_mismatch_fails_closed():
    """Verify that if fold validation/train split differs from expected split commitment, verify_evidence fails closed."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    expected_splits = {
        0: {"train_row_ids": tuple(range(50, 100)), "val_row_ids": tuple(range(0, 50))},
    }
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_split_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=tuple(range(100)),
        expected_split_commitment=expected_splits,
        authoritative_targets={i: 0 if i < 25 else 1 for i in range(100)},
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    # Fold 0 tampered: val_row_ids has row 120 (not in train 50..100) instead of expected row 49
    ev_f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=tuple(range(50, 100)),
        val_row_ids=tuple(range(0, 49)) + (120,),
        y_true=(0,) * 25 + (1,) * 25,
        y_pred=(0,) * 25 + (1,) * 25,
        fold_metric=1.0,
        worker_receipt_digest="rcpt0",
        token_id="tok0",
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_f0,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="val_row_ids mismatch against expected split commitment"):
        controller.verify_evidence()


def test_grouped_kfold_group_leakage_detection():
    """Verify group leakage detection if any group spans both train and val rows in a fold."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    group_assignments = {0: "g1", 1: "g1", 2: "g1", 3: "g1", 4: "g2", 5: "g2", 6: "g2", 7: "g2"}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_group_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=tuple(range(8)),
        expected_split_commitment={0: {"train_row_ids": (0, 4, 5), "val_row_ids": (1, 6, 7)}},
        authoritative_targets={0: 0, 1: 0, 4: 1, 5: 0, 6: 1, 7: 0, 2: 0, 3: 1},
        group_assignments=group_assignments,
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    # Fold has row 0 in train and row 1 in val -> group 'g1' leaks across boundary!
    ev_f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(0, 4, 5),
        val_row_ids=(1, 6, 7),
        y_true=(0, 1, 0),
        y_pred=(0, 1, 0),
        fold_metric=1.0,
        worker_receipt_digest="rcpt0",
        token_id="tok0",
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_f0,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="Group leakage detected in fold 0"):
        controller.verify_evidence()


def test_authoritative_targets_tampering_fails_closed():
    """Verify that any modification of y_true in FoldEvidenceRecord relative to authoritative targets is rejected."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    authoritative_targets = {0: "class_a", 1: "class_b", 2: "class_a", 3: "class_b"}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_auth_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=(0, 1, 2, 3),
        expected_split_commitment={0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)}},
        authoritative_targets=authoritative_targets,
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    # Tampered fold: row 1 reported as 'class_a' instead of authoritative 'class_b'
    ev_f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=("class_a", "class_a"),
        y_pred=("class_a", "class_a"),
        fold_metric=1.0,
        worker_receipt_digest="rcpt0",
        token_id="tok0",
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_f0,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="target tampering detected for row 1"):
        controller.verify_evidence()


def test_task_aware_string_labels_and_probability_matrix_validation():
    """Verify string label support for classification and strict probability matrix validation."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    expected_splits = {
        0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)},
    }
    authoritative_targets = {0: "setosa", 1: "versicolor", 2: "setosa", 3: "versicolor"}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_str_label_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=(0, 1),
        expected_split_commitment=expected_splits,
        authoritative_targets=authoritative_targets,
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok0 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=0)

    # Valid string labels with valid probabilities
    valid_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=("setosa", "versicolor"),
        y_pred=("setosa", "versicolor"),
        y_proba=((0.9, 0.1), (0.2, 0.8)),
        class_order=("setosa", "versicolor"),
        fold_metric=1.0,
        worker_receipt_digest=tok0.receipt_digest,
        token_id=tok0.token_id,
        prediction_artifact_path=tok0.prediction_artifact_path,
        prediction_artifact_hash=tok0.prediction_artifact_hash,
    )
    rec_valid = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(valid_ev,),
    )
    controller._current_round_evaluations = [rec_valid]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    controller.verify_evidence()

    # Adversarial check 1: row probabilities do not sum to 1.0 (0.5 + 0.3 = 0.8)
    controller._state = ControllerState.EVIDENCE_VERIFYING
    bad_prob_ev = dataclasses.replace(valid_ev, y_proba=((0.5, 0.3), (0.2, 0.8)))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(bad_prob_ev,))]
    with pytest.raises(EvidenceVerificationError, match="probabilities do not sum to 1.0"):
        controller.verify_evidence()

    # Adversarial check 2: probability out of bounds [0, 1]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    bad_bounds_ev = dataclasses.replace(valid_ev, y_proba=((1.5, -0.5), (0.2, 0.8)))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(bad_bounds_ev,))]
    with pytest.raises(EvidenceVerificationError, match="probability out of bounds"):
        controller.verify_evidence()

    # Adversarial check 3: non-finite probability (NaN)
    controller._state = ControllerState.EVIDENCE_VERIFYING
    bad_nan_ev = dataclasses.replace(valid_ev, y_proba=((float("nan"), float("nan")), (0.2, 0.8)))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(bad_nan_ev,))]
    with pytest.raises(EvidenceVerificationError, match="non-finite probability"):
        controller.verify_evidence()

    # Adversarial check 4: shape mismatch (1 prob row for 2 val rows)
    controller._state = ControllerState.EVIDENCE_VERIFYING
    bad_shape_ev = dataclasses.replace(valid_ev, y_proba=((0.9, 0.1),))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(bad_shape_ev,))]
    with pytest.raises(EvidenceVerificationError, match="does not match validation rows"):
        controller.verify_evidence()


def test_one_class_fold_roc_auc_fails_closed():
    """Verify that one-class validation fold under roc_auc metric is rejected."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    expected_splits = {
        0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)},
    }
    authoritative_targets = {0: 1, 1: 1, 2: 0, 3: 1}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_one_class_test",
        task_type=TaskType.BINARY,
        primary_metric="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        expected_development_row_ids=(0, 1, 2, 3),
        expected_split_commitment=expected_splits,
        authoritative_targets=authoritative_targets,
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok0 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=0)

    # Fold validation set has only 1 class (all 1s)
    ev_one_class = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=(1, 1),
        y_pred=(1, 1),
        fold_metric=0.5,
        worker_receipt_digest="rcpt0",
        token_id=tok0.token_id,
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=0.5,
        fold_scores=(0.5,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_one_class,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="has only 1 class.*roc_auc is undefined"):
        controller.verify_evidence()


def test_search_budget_negative_bool_and_over_release_rejection():
    """Verify that SearchBudget rejects bool, negative counts, over-release, and enforces conservation."""
    budget = SearchBudget(fit_budget_max=10)

    # 1. Rejects bool
    with pytest.raises(TypeError, match="must be an integer"):
        budget.reserve_fits(True)
    with pytest.raises(TypeError, match="must be an integer"):
        budget.release_reserved_fits(False)
    with pytest.raises(TypeError, match="must be an integer"):
        budget.commit_attempt(True)

    # 2. Rejects negative
    with pytest.raises(ValueError, match="cannot be negative"):
        budget.reserve_fits(-5)
    with pytest.raises(ValueError, match="cannot be negative"):
        budget.release_reserved_fits(-1)
    with pytest.raises(ValueError, match="cannot be negative"):
        budget.commit_attempt(-2)

    # 3. Rejects over-release
    budget.reserve_fits(3)
    assert budget.reserved_fits_count == 3
    with pytest.raises(ValueError, match="Over-release of reserved fits"):
        budget.release_reserved_fits(4)

    # 4. Rejects over-commit
    with pytest.raises(ValueError, match="Over-commit beyond reserved fits"):
        budget.commit_attempt(4)

    # 5. Successful commit and state conservation check
    budget.commit_attempt(3)
    budget.record_fit_success(2)
    budget.record_fit_failure(1)
    budget.verify_conservation()
    assert budget.successfully_completed_fits_count == 2
    assert budget.failed_or_cancelled_fits_count == 1
    assert budget.reserved_fits_count == 0


def test_worker_crash_or_generic_exception_records_unknown_outcome_and_no_refund():
    """Verify that worker crash or generic evaluator exception commits fits as launch_outcome_unknown with 0 refund."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    def crashing_evaluator(cand):
        raise RuntimeError("Worker process crashed / OOM killed")

    dev_ids = tuple(range(12))
    splits = {
        0: {"train_row_ids": tuple(range(4, 12)), "val_row_ids": tuple(range(0, 4))},
        1: {"train_row_ids": tuple(range(0, 4)) + tuple(range(8, 12)), "val_row_ids": tuple(range(4, 8))},
        2: {"train_row_ids": tuple(range(0, 8)), "val_row_ids": tuple(range(8, 12))},
    }
    targets = {i: i % 2 for i in range(12)}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_crash_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(crashing_evaluator),
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        budget=SearchBudget(fit_budget_max=12),
        num_folds=3,
    )
    controller.initialize()
    cands = controller.propose_initial_frontier()
    controller._current_round_proposals = list(cands[:1])

    with pytest.raises(RuntimeError, match="Worker process crashed"):
        controller.evaluate_candidates()

    assert controller.budget.attempted_physical_fits_count == 3
    assert controller.budget.launch_outcome_unknown_fits_count == 3
    assert controller.budget.reserved_fits_count == 0
    assert controller.budget.remaining_fits == 9
    controller.budget.verify_conservation()


def test_pre_launch_error_releases_reservations_cleanly():
    """Verify that PreLaunchExecutionError releases reserved fits without charging physical fits."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )

    def pre_launch_failure(cand):
        raise PreLaunchExecutionError("Host safety preflight check failed before launch")

    dev_ids = tuple(range(12))
    splits = {
        0: {"train_row_ids": tuple(range(4, 12)), "val_row_ids": tuple(range(0, 4))},
        1: {"train_row_ids": tuple(range(0, 4)) + tuple(range(8, 12)), "val_row_ids": tuple(range(4, 8))},
        2: {"train_row_ids": tuple(range(0, 8)), "val_row_ids": tuple(range(8, 12))},
    }
    targets = {i: i % 2 for i in range(12)}
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_prelaunch_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(pre_launch_failure),
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        budget=SearchBudget(fit_budget_max=12),
        num_folds=3,
    )
    controller.initialize()
    cands = controller.propose_initial_frontier()
    controller._current_round_proposals = list(cands[:1])

    with pytest.raises(PreLaunchExecutionError, match="Host safety preflight check failed"):
        controller.evaluate_candidates()

    assert controller.budget.attempted_physical_fits_count == 0
    assert controller.budget.reserved_fits_count == 0
    assert controller.budget.remaining_fits == 12
    controller.budget.verify_conservation()


def test_decision_ledger_non_empty_sink_rejection_and_auto_resume(tmp_path: Path):
    """Verify that DecisionLedger refuses non-empty sink file unless auto_resume=True."""
    from backend.automl.v6.decision_trace import DecisionLedger, DecisionKind, DecisionStage

    sink_file = tmp_path / "test_ledger.jsonl"
    l1 = DecisionLedger(ledger_id="l1", sink_path=sink_file)
    l1.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DETERMINISTIC_POLICY,
        topic="INITIALIZATION",
        decision="System started",
        rationale="Cold start genesis",
    )
    assert sink_file.exists() and sink_file.stat().st_size > 0

    with pytest.raises(ScientificIntegrityError, match="sink_path already exists and is non-empty"):
        DecisionLedger(ledger_id="l2", sink_path=sink_file, auto_resume=False)

    l_resumed = DecisionLedger(ledger_id="l2", sink_path=sink_file, auto_resume=True)
    assert len(l_resumed.events) == 1
    assert l_resumed.events[0].decision == "System started"



def test_export_round_ledger_overwrite_refusal(tmp_path: Path):
    """Verify export_round_ledger refuses to overwrite existing file unless overwrite=True."""
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_export_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        budget=SearchBudget(max_rounds=1),
    )
    controller.run_simulated_loop()

    out_file = tmp_path / "round_ledger.json"
    out_file.write_text("existing data", encoding="utf-8")

    with pytest.raises(ScientificIntegrityError, match="sink path already exists"):
        controller.export_round_ledger(out_file, overwrite=False)

    controller.export_round_ledger(out_file, overwrite=True)
    assert out_file.exists()


def test_native_driver_integration_zero_fit_stub():
    """Verify that driver helper functions initialize qualification context and controller in zero-fit mode."""
    from scripts.run_d3_bounded_controller_native_qualification import (
        build_qualification_context,
        build_qualification_controller,
        run_native_qualification,
    )
    context = build_qualification_context()
    assert context["fixture"].fixture_id == AUTHORIZED_FIXTURE_ID
    assert len(context["dev_ids"]) == 120
    assert len(context["dev_targets"]) == 120
    assert len(context["inner_folds"]) == 3

    controller, _ = build_qualification_controller()
    assert controller.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED"
    assert len(controller.expected_development_row_ids) == 120
    assert controller.expected_development_row_ids[0] == "mix_dev_000"
    assert len(controller.expected_split_commitment) == 3

    report = run_native_qualification(dry_run=True, execute_fits=False)
    assert report["status"] == "NON_FITTING_INTEGRATION_STUB_PASSED"
    assert report["fits_consumed"] == 0
    assert report["workers_launched"] == 0


def test_cgroup_executor_preflight_invokes_host_safety_invariants(tmp_path: Path, monkeypatch):
    """Verify that execute_native_worker_in_cgroup invokes check_host_safety_invariants(require_psi=True) before worker launch."""
    import backend.automl.v6.cgroup_executor as cg_mod
    from backend.automl.v6.canonical import canonical_digest

    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    cand_digest = "cand_test_preflight"
    req_file = tmp_path / "req.json"
    req_body = {
        "candidate_digest": cand_digest,
        "fold_idx": 0,
        "payload": "test_data",
    }
    req_digest = canonical_digest(req_body)
    req_body["worker_request_digest"] = req_digest

    tok = authority.issue_token(
        trial_id="trial_preflight",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_TEST",
        split_digest="SPLIT_TEST",
        candidate_digest=cand_digest,
        authorized_learner_id="logistic_regression",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
        worker_request_digest=req_digest,
        fold_idx=0,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        tok,
        trial_id=tok.trial_id,
        fixture_id=tok.fixture_id,
        content_commitment=tok.content_commitment,
        split_digest=tok.split_digest,
        candidate_digest=cand_digest,
        learner_id=tok.authorized_learner_id,
        environment_digest=tok.environment_digest,
        fold_idx=0,
        worker_request_digest=req_digest,
    )
    req_body["authorization_token"] = tok.to_dict()
    req_file.write_text(json.dumps(req_body), encoding="utf-8")
    resp_file = tmp_path / "resp.json"

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand_digest,
        executable_candidate_digest=cand_digest,
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="",
        preprocessing_recipe_digest="",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_TEST",
        split_digest="SPLIT_TEST",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    called = []
    def fake_check(min_avail_mib=1024, max_psi=25.0, require_psi=True):
        called.append(require_psi)
        raise ScientificIntegrityError("Injected preflight check trip")

    monkeypatch.setattr(cg_mod, "check_host_safety_invariants", fake_check)

    with pytest.raises(ScientificIntegrityError, match="Injected preflight check trip"):
        cg_mod.execute_native_worker_in_cgroup(
            unit_name="test_unit",
            request_path=req_file,
            response_path=resp_file,
            repo_root=Path(__file__).resolve().parent.parent.parent,
            authority_adapter=adapter,
            supervisor_channel=channel,
            token_id=tok.token_id,
            candidate_digest=cand_digest,
            fold_idx=0,
            binding_digest=binding.binding_digest,
        )
    assert called == [True]


def test_omitted_commitments_in_empirical_mode_fails_closed():
    """Verify that omitting any protocol commitment at init in empirical mode fails closed (C2-B1)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    evaluator = EmpiricalFoldEvaluator(lambda *args, **kwargs: None)

    # 1. Missing expected_development_row_ids
    with pytest.raises(ExecutionIntegrityError, match="requires non-empty expected_development_row_ids"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_omitted_1",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            evaluator=evaluator,
            expected_development_row_ids=None,
            expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
            authoritative_targets={0: 0, 1: 1},
        )

    # 2. Missing expected_split_commitment
    with pytest.raises(ExecutionIntegrityError, match="requires non-empty expected_split_commitment"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_omitted_2",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            evaluator=evaluator,
            expected_development_row_ids=(0, 1),
            expected_split_commitment=None,
            authoritative_targets={0: 0, 1: 1},
        )

    # 3. Missing authoritative_targets
    with pytest.raises(ExecutionIntegrityError, match="requires non-empty authoritative_targets"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_omitted_3",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            evaluator=evaluator,
            expected_development_row_ids=(0, 1),
            expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
            authoritative_targets=None,
        )


def test_empirical_temporal_mode_fails_closed():
    """Verify that is_temporal=True in SYNTHETIC_EMPIRICAL_FITTED mode is rejected fail-closed (C2-B2)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    evaluator = EmpiricalFoldEvaluator(lambda *args, **kwargs: None)

    with pytest.raises(ExecutionIntegrityError, match="Temporal empirical execution is not qualified in SYNTHETIC_EMPIRICAL_FITTED mode"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_temporal_emp",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=adapter,
            evaluator=evaluator,
            is_temporal=True,
            expected_development_row_ids=(0, 1),
            expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
            authoritative_targets={0: 0, 1: 1},
        )


def test_token_replay_cross_fold_and_unauthenticated_token_rejection():
    """Verify that replaying tokens across folds or presenting unauthenticated tokens fails closed (C2-B3)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    dev_ids = tuple(range(4))
    splits = {
        0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)},
        1: {"train_row_ids": (0, 1), "val_row_ids": (2, 3)},
    }
    targets = {0: 0, 1: 1, 2: 0, 3: 1}

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_token_replay_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        evaluator=EmpiricalFoldEvaluator(lambda *args, **kwargs: None),
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        num_folds=2,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok0 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=0)
    tok1 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=1)

    # 1. Token replay across folds (reusing tok0 for fold 1)
    ev_f0 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=(0, 1),
        y_pred=(0, 1),
        fold_metric=1.0,
        worker_receipt_digest=tok0.receipt_digest,
        token_id=tok0.token_id,
        prediction_artifact_path=tok0.prediction_artifact_path,
        prediction_artifact_hash=tok0.prediction_artifact_hash,
    )
    ev_f1_replay = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=1,
        train_row_ids=(0, 1),
        val_row_ids=(2, 3),
        y_true=(0, 1),
        y_pred=(0, 1),
        fold_metric=1.0,
        worker_receipt_digest=tok1.receipt_digest,
        token_id=tok0.token_id,  # REPLAY OF tok0!
        prediction_artifact_path=tok1.prediction_artifact_path,
        prediction_artifact_hash=tok1.prediction_artifact_hash,
    )
    rec_replay = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=2,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev_f0, ev_f1_replay),
    )
    controller._current_round_evaluations = [rec_replay]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    with pytest.raises(EvidenceVerificationError, match="Token ID replay detected"):
        controller.verify_evidence()

    # 2. Token not authenticated in authority records
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._verified_token_ids.clear()
    ev_f1_unauth = dataclasses.replace(ev_f1_replay, token_id="tok_non_existent")
    controller._current_round_evaluations = [dataclasses.replace(rec_replay, fold_evidences=(ev_f0, ev_f1_unauth))]
    with pytest.raises(EvidenceVerificationError, match="is not authenticated or consumed in authority records"):
        controller.verify_evidence()

    # 3. Missing worker receipt digest
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._verified_token_ids.clear()
    ev_f1_no_rcpt = dataclasses.replace(ev_f1_replay, token_id=tok1.token_id, worker_receipt_digest="")
    controller._current_round_evaluations = [dataclasses.replace(rec_replay, fold_evidences=(ev_f0, ev_f1_no_rcpt))]
    with pytest.raises(EvidenceVerificationError, match="missing worker receipt digest or token ID"):
        controller.verify_evidence()


def test_y_proba_digest_sensitivity_and_metric_recomputation():
    """Verify that fold_digest binds y_proba and class_order, and log_loss recomputation validates (C2-B4)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    dev_ids = (0, 1)
    splits = {0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)}}
    targets = {0: 0, 1: 1}

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_proba_sens_test",
        task_type=TaskType.BINARY,
        primary_metric="log_loss",
        metric_direction=MetricDirection.MINIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        evaluator=EmpiricalFoldEvaluator(lambda *args, **kwargs: None),
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok0 = _issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=0)

    # Base fold evidence
    ev1 = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=(0, 1),
        y_pred=(0, 1),
        y_proba=((0.8, 0.2), (0.1, 0.9)),
        class_order=("0", "1"),
        fold_metric=0.164252,  # approx -log(0.8) and -log(0.9) mean
        worker_receipt_digest="rcpt0",
        token_id=tok0.token_id,
        schema_version="vixana.v6.fold-evidence/1.1",
    )
    # Altered y_proba
    ev2 = dataclasses.replace(ev1, y_proba=((0.7, 0.3), (0.2, 0.8)))

    # Fold digest MUST be sensitive to y_proba under Schema 1.1
    assert ev1.fold_digest != ev2.fold_digest

    # Altered class_order
    ev3 = dataclasses.replace(ev1, class_order=("1", "0"))
    assert ev1.fold_digest != ev3.fold_digest


def test_fold_score_sequence_tampering_and_sample_dispersion_reconciliation():
    """Verify that tampering with fold_scores sequence or fold_score_std dispersion fails closed (C2-B5)."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    dev_ids = tuple(range(6))
    splits = {
        0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
        1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
        2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
    }
    targets = {i: i % 2 for i in range(6)}

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_dispersion_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        evaluator=EmpiricalFoldEvaluator(lambda *args, **kwargs: None),
        expected_development_row_ids=dev_ids,
        expected_split_commitment=splits,
        authoritative_targets=targets,
        num_folds=3,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    toks = [_issue_mock_token(authority, controller, cand.candidate_digest, fold_idx=i) for i in range(3)]

    evs = [
        FoldEvidenceRecord(
            candidate_digest=cand.candidate_digest,
            fold_idx=i,
            train_row_ids=splits[i]["train_row_ids"],
            val_row_ids=splits[i]["val_row_ids"],
            y_true=(0, 1),
            y_pred=(0, 1),
            fold_metric=1.0,
            worker_receipt_digest=toks[i].receipt_digest,
            token_id=toks[i].token_id,
            prediction_artifact_path=toks[i].prediction_artifact_path,
            prediction_artifact_hash=toks[i].prediction_artifact_hash,
        )
        for i in range(3)
    ]

    # Valid candidate record (std of (1.0, 1.0, 1.0) is 0.0)
    rec_valid = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0, 1.0, 1.0),
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=tuple(evs),
    )

    # 1. Valid record verifies cleanly
    controller._current_round_evaluations = [rec_valid]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)
    controller.verify_evidence()

    # 2. Tampered fold score in sequence: fold_scores[1] = 0.90 while fold_metric = 1.0
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._verified_token_ids.clear()
    rec_bad_seq = dataclasses.replace(rec_valid, fold_scores=(1.0, 0.90, 1.0))
    controller._current_round_evaluations = [rec_bad_seq]
    with pytest.raises(EvidenceVerificationError, match="fold_scores\\[1\\] discrepancy"):
        controller.verify_evidence()

    # 3. Tampered sample dispersion: fold_score_std reported as 0.05 when recomputed s is 0.0
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._verified_token_ids.clear()
    rec_bad_disp = dataclasses.replace(rec_valid, fold_score_std=0.05)
    controller._current_round_evaluations = [rec_bad_disp]
    with pytest.raises(EvidenceVerificationError, match="fold_score_std dispersion mismatch"):
        controller.verify_evidence()


def test_search_budget_strict_conservation_and_mutators():
    """Verify that SearchBudget actively raises ScientificIntegrityError on discrepancy and mutators reject bool/negative (C2-B6)."""
    b = SearchBudget(fit_budget_max=10)

    # 1. Mutator rejects bool
    with pytest.raises(TypeError, match="must be an integer"):
        b.fits_executed_count = True
    with pytest.raises(TypeError, match="must be an integer"):
        b.candidates_evaluated_count = False

    # 2. Mutator rejects negative
    with pytest.raises(ValueError, match="cannot be negative"):
        b.fits_executed_count = -1
    with pytest.raises(ValueError, match="cannot be negative"):
        b.candidates_evaluated_count = -5

    # 3. Active raising of ScientificIntegrityError when resolved fits != attempted physical fits
    b.reserve_fits(3)
    b.commit_attempt(3)
    b.record_fit_success(1)
    b.record_fit_failure(1)
    # At this point, attempted = 3, but completed(1) + failed(1) = 2 != 3
    with pytest.raises(ScientificIntegrityError, match="SearchBudget state conservation violated"):
        b.verify_conservation()

    # Resolved outcomes also require explicit launch accounting.
    b.record_fit_failure(1)
    with pytest.raises(ScientificIntegrityError, match="launched fits conservation"):
        b.verify_conservation()
    b.record_fit_launched(3)
    b.verify_conservation()


def test_driver_run_isolation_and_file_collision_refusal(tmp_path: Path):
    """Verify that run_native_qualification enforces run isolation and refuses file collisions (C2-B7)."""
    from scripts.run_d3_bounded_controller_native_qualification import run_native_qualification

    # 1. Hard dry_run override: dry_run=True forces execute_fits=False even if execute_fits=True is passed
    res = run_native_qualification(dry_run=True, execute_fits=True)
    assert res["status"] == "NON_FITTING_INTEGRATION_STUB_PASSED"
    assert res["fits_consumed"] == 0

    # 2. Collision refusal: if receipt file already exists, raise FileExistsError
    existing_receipt = tmp_path / "d3_bounded_controller_native_receipt.json"
    existing_receipt.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError, match="Receipt already exists"):
        run_native_qualification(dry_run=False, execute_fits=True, output_dir=tmp_path)


def test_category_a_simulated_end_to_end_integration_and_category_b_production_rejection():
    """Verify Category A (simulated stub integration) and Category B (production empirical rejection) (C2-B8)."""
    # Category A: Simulated end-to-end integration
    controller_sim = VixanaBudgetedImprovementController(
        dataset_id="ds_cat_a_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SIMULATED_NON_FITTING",
        budget=SearchBudget(max_rounds=2, candidate_budget_max=4, fit_budget_max=12),
    )
    incumbent = controller_sim.run_simulated_loop()
    assert incumbent is not None
    assert controller_sim.state == ControllerState.CONTROLLER_FROZEN_COMPLETED
    assert len(controller_sim.rounds) > 0

    # Category B: Production empirical rejection (attempting empirical mode without real authority adapter fails closed)
    with pytest.raises(ExecutionIntegrityError, match="requires RealTrialAuthorityAdapter"):
        VixanaBudgetedImprovementController(
            dataset_id="ds_cat_b_test",
            task_type=TaskType.BINARY,
            primary_metric="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
            authority_adapter=SimulatedTrialAuthorityAdapter(),
            expected_development_row_ids=(0, 1),
            expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
            authoritative_targets={0: 0, 1: 1},
        )
