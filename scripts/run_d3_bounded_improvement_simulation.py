"""Vixana V6 — Bounded Improvement Loop Simulated Execution Runner.

STEP_ID: VIXANA_V6_D3_BOUNDED_IMPROVEMENT_CONTROLLER_IMPLEMENTATION1
Strict boundaries:
- ZERO genuine native fits (SIMULATED_NON_FITTING).
- ZERO real data access.
- Emits observable live terminal trace across all required tags:
  [DATA], [PROFILE], [PREPROCESSING], [FEATURES], [MODELING], [HYPERPARAMETERS],
  [SEARCH ROUND], [PROPOSAL], [EVALUATION], [VERIFICATION], [INCUMBENT], [STOP], [OUTCOME].
- Exports decision ledger to artifacts/d3_bounded_loop/controller_decision_trace.jsonl.
- Exports round ledger to artifacts/d3_bounded_loop/round_ledger.json.
- Exports simulation summary to artifacts/d3_bounded_loop/simulation_summary.json.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.automl.v6.bounded_improvement_controller import (
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    CommercialUseEligibilityRecord,
    ControllerState,
    SearchBudget,
    SearchRoundDescriptor,
    SimulatedTrialAuthorityAdapter,
    TemporalEvaluationArtifact,
    VixanaBudgetedImprovementController,
    audit_commercial_eligibility,
    compute_paired_difference_statistics,
)
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
)

OUTPUT_DIR = Path("artifacts/d3_bounded_loop")
DECISION_LEDGER_PATH = OUTPUT_DIR / "controller_decision_trace.jsonl"
ROUND_LEDGER_PATH = OUTPUT_DIR / "round_ledger.json"
SUMMARY_PATH = OUTPUT_DIR / "simulation_summary.json"


def run_simulation() -> None:
    print("=" * 80)
    print("VIXANA V6 — BOUNDED IMPROVEMENT CONTROLLER SIMULATION RUNNER")
    print("MODE: SIMULATED_NON_FITTING (ZERO GENUINE NATIVE FITS)")
    print("=" * 80, flush=True)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if DECISION_LEDGER_PATH.exists():
        DECISION_LEDGER_PATH.unlink()

    ledger = DecisionLedger(ledger_id="ledger_d3_bounded_simulation", sink_path=DECISION_LEDGER_PATH)
    authority_adapter = SimulatedTrialAuthorityAdapter(step_id="VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1")

    # Observable Terminal Trace Tags
    print("[DATA] [SIMULATED_NON_FITTING] Dataset: synthetic_tabular_challenge_v1 | Rows: 1,000 | Columns: 24 (16 numeric, 8 categorical) | Target: binary_class", flush=True)
    print("[PROFILE] [SIMULATED_NON_FITTING] Class Balance: 52.4% / 47.6% | Missingness: 3.2% numeric (MCAR), 0.8% categorical | Multicollinearity: None > 0.85", flush=True)
    print("[PREPROCESSING] [SIMULATED_NON_FITTING] Active Pipeline: [NUMERIC_IMPUTE_MEDIAN -> NUMERIC_STANDARD_SCALE | CATEGORICAL_ORDINAL(min_freq=2)]", flush=True)
    print("[FEATURES] [SIMULATED_NON_FITTING] Grammars evaluated: 0 (Baseline exploration round; raw feature views admitted)", flush=True)

    # Simulated Evaluator with planned multi-round dynamics:
    # Round 0: CatBoost leads (0.840) over DT (0.745) and LR (0.720).
    # Round 1: Capacity CatBoost improves (+0.018 -> 0.858 > epsilon 0.001).
    # Round 2: Higher depth yields diminishing gain (+0.0004 -> 0.8584 < epsilon 0.001). Inconclusive.
    # Round 3: Regularized variant regresses (0.8570). Patience exhausted (0). Stop triggered.
    simulated_scores = {
        # Round 0 Frontier
        "cand_base_0_logistic_regression": (0.718, 0.722, 0.720),
        "cand_base_1_decision_tree": (0.742, 0.748, 0.745),
        "cand_base_2_catboost": (0.838, 0.842, 0.840),
        # Round 1 Refinements
        "cand_r1_catboost_capacity": (0.856, 0.860, 0.858),
        "cand_r1_catboost_regularized": (0.832, 0.838, 0.835),
        "cand_r1_catboost_lr_shift": (0.848, 0.852, 0.850),
        # Round 2 Refinements
        "cand_r2_catboost_capacity": (0.857, 0.860, 0.8584),
        "cand_r2_catboost_regularized": (0.840, 0.844, 0.842),
        "cand_r2_catboost_lr_shift": (0.850, 0.854, 0.852),
        # Round 3 Refinements
        "cand_r3_catboost_capacity": (0.855, 0.859, 0.8570),
        "cand_r3_catboost_regularized": (0.845, 0.849, 0.847),
        "cand_r3_catboost_lr_shift": (0.851, 0.855, 0.853),
    }

    def simulation_evaluator(cand: BoundedCandidateProposal, round_idx: int) -> CandidateEvaluationRecord:
        fold_scores = simulated_scores.get(
            cand.candidate_id,
            (0.800, 0.800, 0.800)
        )
        mean_s = round(sum(fold_scores) / len(fold_scores), 4)
        variance = sum((s - mean_s) ** 2 for s in fold_scores) / (len(fold_scores) - 1)
        std_s = round(math.sqrt(variance), 4)

        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=mean_s,
            fold_scores=fold_scores,
            fold_score_std=std_s,
            fits_spent=3,
            rss_bytes=48 * 1024 * 1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
        )

    budget = SearchBudget(
        max_rounds=4,
        candidate_budget_max=16,
        fit_budget_max=48,
        patience_max=2,
        epsilon_min=0.001,
        branching_factor_max=3,
        deadline_seconds=300.0,
    )

    controller = VixanaBudgetedImprovementController(
        dataset_id="synthetic_tabular_challenge_v1",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=3,
        is_temporal=False,
        budget=budget,
        authority_adapter=authority_adapter,
        decision_ledger=ledger,
        simulated_evaluator=simulation_evaluator,
    )

    print("[MODELING] [SIMULATED_NON_FITTING] Initializing Bounded Improvement Controller with 9 guarded states", flush=True)
    print(f"[HYPERPARAMETERS] [SIMULATED_NON_FITTING] Default hyperparameter grids loaded for 5 available learners | Patience: {budget.patience_max} | Epsilon: {budget.epsilon_min}", flush=True)

    # Initialize
    controller.initialize()

    # Round 0: Frontier
    print(f"[SEARCH ROUND] [SIMULATED_NON_FITTING] Round 0 Starting — Remaining fit budget: {budget.remaining_fits} fits | Scope: BASELINE_FRONTIER", flush=True)
    controller.propose_initial_frontier()
    controller.evaluate_candidates()
    controller.verify_evidence()
    controller.update_incumbent()
    stop_0 = controller.evaluate_stopping_criteria()
    controller.close_current_round(stop_0)

    # Round 1: First Refinement
    print(f"[SEARCH ROUND] [SIMULATED_NON_FITTING] Round 1 Starting — Remaining fit budget: {budget.remaining_fits} fits | Incumbent: {controller.incumbent.candidate.candidate_id} (Score: {controller.incumbent.score:.4f})", flush=True)
    controller.propose_improvements()
    controller.evaluate_candidates()
    controller.verify_evidence()
    controller.update_incumbent()
    stop_1 = controller.evaluate_stopping_criteria()
    controller.close_current_round(stop_1)

    # Round 2: Inconclusive / Plateau
    print(f"[SEARCH ROUND] [SIMULATED_NON_FITTING] Round 2 Starting — Remaining fit budget: {budget.remaining_fits} fits | Incumbent: {controller.incumbent.candidate.candidate_id} (Score: {controller.incumbent.score:.4f})", flush=True)
    controller.propose_improvements()
    controller.evaluate_candidates()
    controller.verify_evidence()
    controller.update_incumbent()
    stop_2 = controller.evaluate_stopping_criteria()
    controller.close_current_round(stop_2)

    # Round 3: Convergence & Patience Stop
    print(f"[SEARCH ROUND] [SIMULATED_NON_FITTING] Round 3 Starting — Remaining fit budget: {budget.remaining_fits} fits | Incumbent: {controller.incumbent.candidate.candidate_id} (Score: {controller.incumbent.score:.4f})", flush=True)
    controller.propose_improvements()
    controller.evaluate_candidates()
    controller.verify_evidence()
    controller.update_incumbent()
    stop_3 = controller.evaluate_stopping_criteria()
    controller.close_current_round(stop_3)

    # Export Ledgers
    controller.export_round_ledger(ROUND_LEDGER_PATH)

    # Verify decision trace ledger integrity
    ledger.verify_integrity()
    print(f"[*] Verified Decision Ledger Merkle Root: {ledger.chain_root[:16]}... (Total Events: {len(ledger.events)})", flush=True)

    summary = {
        "step_id": "VIXANA_V6_D3_BOUNDED_IMPROVEMENT_CONTROLLER_IMPLEMENTATION1",
        "simulation_mode": "SIMULATED_NON_FITTING",
        "dataset_id": controller.dataset_id,
        "task_type": controller.task_type.value,
        "primary_metric": controller.primary_metric,
        "final_state": controller.current_state.value,
        "winning_candidate_id": controller.incumbent.candidate.candidate_id if controller.incumbent else None,
        "winning_candidate_digest": controller.incumbent.candidate.candidate_digest if controller.incumbent else None,
        "winning_score": controller.incumbent.score if controller.incumbent else None,
        "winning_status": controller.incumbent.status if controller.incumbent else None,
        "total_rounds_executed": len(controller.rounds),
        "total_candidates_evaluated": controller.budget.candidates_evaluated_count,
        "total_fits_consumed": controller.budget.fits_executed_count,
        "decision_ledger_event_count": len(ledger.events),
        "decision_ledger_root": ledger.chain_root,
        "round_descriptors": [r.to_dict() for r in controller.rounds],
    }
    with open(SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"[*] Simulation artifacts committed to {OUTPUT_DIR}", flush=True)
    print("=" * 80)
    print("BOUNDED IMPROVEMENT CONTROLLER SIMULATION COMPLETED SUCCESSFULLY")
    print("=" * 80, flush=True)


if __name__ == "__main__":
    run_simulation()
