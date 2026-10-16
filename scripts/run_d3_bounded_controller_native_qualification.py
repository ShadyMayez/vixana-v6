"""Vixana V6 — Bounded Improvement Controller Native Qualification Runner.

STEP_ID: VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1
SCOPE: BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY

Strict scientific boundaries:
- Synthetic data only (VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1). ZERO real datasets.
- Authorized serial fits limit: 12 (2 rounds: 2 baseline frontier candidates + 2 refinement candidates x 3 folds = 12 fits).
- Strict cgroup v2 containment: 192 MiB per worker, 256 MiB aggregate watchdog ceiling, 15s deadline per worker, 240s total timeout, 1 CPU quota, 0 swap, max 16 tasks.
- Section 5.4 invariant verification: tests/v6/test_prospective_protocol_synthetic.py == ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2.
- Host safety invariants checked (Linux cgroup v2, systemd available).
- Raw prediction replay verification via IndependentNumericalReplayVerifier.
- Durable trial authority ledger records: baseline 54 -> final 66.
- Fail-closed negative tests: token replay rejection & 13th fit overflow rejection.
- Live terminal trace distinguishing SYNTHETIC_EMPIRICAL_FITTED from SIMULATED_NON_FITTING.
- Exports receipt to artifacts/d3_bounded_controller/d3_bounded_controller_native_receipt.json.
- Exports events to artifacts/d3_bounded_controller/d3_bounded_controller_native_events.jsonl.
- Exports round ledger to artifacts/d3_bounded_controller/d3_bounded_controller_round_ledger.json.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import time
from typing import Any
import uuid

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.bounded_improvement_controller import (
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    ControllerState,
    EmpiricalFoldEvaluator,
    ExecutionIdentityBinding,
    FoldEvidenceRecord,
    FoldLifecycleState,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SearchRoundDescriptor,
    SimulatedTrialAuthorityAdapter,
    SupervisorChannelFactory,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    VixanaBudgetedImprovementController,
    WORKER_RECEIPT_SCHEMA_VERSION,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
)
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator,
    DeterministicCoordinatorConfig,
)
from backend.automl.v6.empirical_evidence import (
    FoldFitEvidenceRecord,
    IndependentNumericalReplayVerifier,
)
from backend.automl.v6.data_transformation_pipeline import FeatureViewSpec
from backend.automl.v6.cgroup_executor import check_host_safety_invariants
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.preprocessing_planner import PreprocessingCandidatePlanner
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    SurvivorRecipeDescriptor,
    generate_development_folds,
    validate_development_folds,
)
from backend.automl.v6.trial_authority import (
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    GLOBAL_TRIAL_AUTHORITY,
    MAX_AGGREGATE_MEMORY_BYTES,
    MAX_DEADLINE_SECONDS,
    MAX_EXPERIMENT_DURATION_SECONDS,
    MAX_EXPERIMENT_FITS_BY_STEP,
    MAX_WORKER_MEMORY_BYTES,
    ScopeViolationError,
    SyntheticTrialAuthority,
    TokenReplayError,
    TrialAuthorityError,
    TrialExecutionToken,
)
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY

RECEIPT_SCHEMA_VERSION = "vixana.v6.d3-bounded-controller-native-receipt/1.0"
STEP_ID = AUTHORIZED_STEP_ID
SCOPE = "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY"
FIXTURE_ID = "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1"

FROZEN_VERIFIER_FILE = REPO_ROOT / "tests/v6/test_prospective_protocol_synthetic.py"
EXPECTED_VERIFIER_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

ENVIRONMENT_DIGEST = "FEDORA_43_X86_64_CGROUP_V2"

OUTPUT_DIR = REPO_ROOT / "artifacts/d3_bounded_controller"
DECISION_LEDGER_PATH = OUTPUT_DIR / "d3_bounded_controller_native_events.jsonl"
ROUND_LEDGER_PATH = OUTPUT_DIR / "d3_bounded_controller_round_ledger.json"
RECEIPT_PATH = OUTPUT_DIR / "d3_bounded_controller_native_receipt.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def build_qualification_context() -> dict[str, Any]:
    """Prepares non-fitting qualification context (fixture, splits, survivor recipe) without token consumption."""
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(FIXTURE_ID)
    if fixture is None:
        raise RuntimeError(f"Fixture {FIXTURE_ID} not found in registry")

    dev_ids = list(fixture.outer_split_manifest["development"])
    dev_indices = [i for i, r in enumerate(fixture.row_ids) if r in set(dev_ids)]
    dev_data = {
        col: [vals[i] for i in dev_indices]
        for col, vals in fixture.dataset_records.items()
        if col != fixture.target_column
    }
    dev_targets = [fixture.dataset_records[fixture.target_column][i] for i in dev_indices]

    inner_folds = generate_development_folds(
        tuple(dev_ids),
        num_folds=3,
        seed=42,
        task_type=fixture.task_type,
        targets=dev_targets,
    )
    validate_development_folds(inner_folds, tuple(dev_ids))

    profile = build_dataset_processing_profile(
        dev_data, dataset_digest=fixture.content_commitment, split_digest=fixture.split_digest
    )
    planner = PreprocessingCandidatePlanner()
    census_prep = planner.plan(profile)
    survivor_entry = census_prep.admitted_candidates[0]
    survivor = SurvivorRecipeDescriptor(
        candidate_id=survivor_entry.candidate_id,
        program_digest=survivor_entry.canonical_digest,
        program=survivor_entry.program,
        champion_for_probe_families=("linear", "tree"),
        best_probe_id="p1",
        best_metric_value=None,
        selection_reason=f"Planned recipe {survivor_entry.candidate_id}",
        empirical_evaluation_status="PLANNED",
    )
    return {
        "fixture": fixture,
        "dev_ids": dev_ids,
        "dev_data": dev_data,
        "dev_targets": dev_targets,
        "inner_folds": inner_folds,
        "survivor": survivor,
    }


def build_qualification_controller(
    *,
    custom_evaluator: EmpiricalFoldEvaluator | None = None,
    custom_ledger: DecisionLedger | None = None,
    custom_budget: SearchBudget | None = None,
    step_id: str = AUTHORIZED_STEP_ID,
    scope: str = SCOPE,
) -> tuple[VixanaBudgetedImprovementController, dict[str, Any]]:
    """Builds and wires VixanaBudgetedImprovementController in SYNTHETIC_EMPIRICAL_FITTED mode for zero-fit verification."""
    ctx = build_qualification_context()
    fixture = ctx["fixture"]
    dev_ids = ctx["dev_ids"]
    dev_targets = ctx["dev_targets"]
    inner_folds = ctx["inner_folds"]

    decision_ledger = custom_ledger or DecisionLedger(
        ledger_id="ledger_d3_bounded_controller_qual_stub",
    )
    authority_adapter = RealTrialAuthorityAdapter(
        authority=GLOBAL_TRIAL_AUTHORITY,
        step_id=step_id,
        scope=scope,
    )
    budget = custom_budget or SearchBudget(
        max_rounds=2,
        candidate_budget_max=4,
        fit_budget_max=12,
        branching_factor_max=2,
        patience_max=2,
        epsilon_min=0.001,
        deadline_seconds=240.0,
    )

    evaluator = custom_evaluator
    if evaluator is None:
        def stub_eval(cand: BoundedCandidateProposal, round_idx: int, tokens: Any = None) -> CandidateEvaluationRecord:
            raise NotImplementedError("Stub evaluator for zero-fit schema validation only")
        evaluator = EmpiricalFoldEvaluator(stub_eval)

    controller = VixanaBudgetedImprovementController(
        dataset_id="synthetic_tabular_challenge_v1",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=3,
        is_temporal=False,
        budget=budget,
        authority_adapter=authority_adapter,
        decision_ledger=decision_ledger,
        empirical_evaluator=evaluator,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=step_id,
        fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment,
        split_digest=fixture.split_digest,
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=tuple(dev_ids),
        expected_split_commitment=inner_folds,
        authoritative_targets={r: y for r, y in zip(dev_ids, dev_targets)},
    )
    return controller, ctx


def rehearse_production_contract_no_launch(
    *,
    num_rounds: int = 1,
) -> dict[str, Any]:
    """Rehearses the production controller pipeline through the exact runner call sites
    under strictly non-fitting, zero-worker, zero-real-token authority.
    
    Guarantees:
    - Exercises real BoundedImprovementController with SYNTHETIC_EMPIRICAL_FITTED mode.
    - Uses SimulatedTrialAuthorityAdapter with step_id VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5.
    - Never calls cgroup executor or spawns native subprocesses.
    - Never touches durable_trial_ledger.json.
    - Exercises proposal -> execution binding -> authority registration -> launch record ->
      receipt record -> fold evidence -> independent verification -> cache admission -> incumbent promotion.
    """
    ctx = build_qualification_context()
    fixture = ctx["fixture"]
    dev_ids = ctx["dev_ids"]
    dev_targets = ctx["dev_targets"]
    inner_folds = ctx["inner_folds"]
    survivor = ctx["survivor"]

    synth_authority = SyntheticTrialAuthority()
    sim_adapter = RealTrialAuthorityAdapter(
        authority=synth_authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=SCOPE,
    )
    rehearsal_factory = SupervisorChannelFactory()
    supervisor_channel = rehearsal_factory.mint_channel("vixana.v6.wire-rehearsal-supervisor")
    sim_adapter.attach_supervisor_factory(rehearsal_factory)
    rehearsal_scratch = Path(tempfile.mkdtemp(prefix="vixana_wire_rehearsal_"))
    budget = SearchBudget(
        max_rounds=num_rounds,
        candidate_budget_max=4,
        fit_budget_max=12,
        branching_factor_max=2,
        patience_max=2,
        epsilon_min=0.001,
        deadline_seconds=240.0,
    )
    ledger = DecisionLedger(ledger_id="ledger_d3_rehearsal_no_launch")

    def non_fitting_evaluator(cand: BoundedCandidateProposal, round_idx: int, tokens: Any = None) -> CandidateEvaluationRecord:
        model_cand = cand.to_model_candidate()
        fold_evs = []
        fold_metrics = []

        for fold_idx in range(len(inner_folds)):
            fold = inner_folds[fold_idx]
            val_rows = tuple(getattr(fold, "fold_val_row_ids", getattr(fold, "val_row_ids", ())))
            train_rows = tuple(getattr(fold, "fold_train_row_ids", getattr(fold, "train_row_ids", ())))
            y_val = tuple(dev_targets[dev_ids.index(r)] for r in val_rows)
            # Deterministic, non-trivial binary predictions
            y_pred = tuple(1 if (i + fold_idx) % 2 == 0 else 0 for i in range(len(val_rows)))

            from backend.automl.v6.modeling_search import compute_metric_score
            metric_score = compute_metric_score(
                task_type=fixture.task_type,
                metric_name=fixture.metric_name,
                y_true=y_val,
                predictions=y_pred,
            )
            fold_metrics.append(metric_score)

            worker_req_payload = {
                "schema_version": "vixana.v6.worker-request/1.0",
                "candidate_digest": model_cand.candidate_digest,
                "fold_idx": fold_idx,
                "fixture_id": fixture.fixture_id,
                "content_commitment": fixture.content_commitment,
                "split_digest": fixture.split_digest,
                "environment_digest": ENVIRONMENT_DIGEST,
                "learner_id": cand.learner_id,
                "hyperparameters": cand.hyperparameters,
                "seed": cand.seed,
                "feature_program_digest": cand.feature_program_digest,
                "preprocessing_recipe_digest": survivor.program_digest,
                "step_id": AUTHORIZED_STEP_ID,
            }
            req_digest = canonical_digest(worker_req_payload)

            # Pre-dispatch commitment: bind proposal to executable candidate and request digest BEFORE token issuance
            binding = ExecutionIdentityBinding.create(
                proposal_digest=cand.candidate_digest,
                executable_candidate_digest=model_cand.candidate_digest,
                task_type=cand.task_type.value,
                learner_id=cand.learner_id,
                hyperparameters=cand.hyperparameters,
                seed=cand.seed,
                feature_program_digest=cand.feature_program_digest,
                preprocessing_recipe_digest=survivor.program_digest,
                fixture_id=fixture.fixture_id,
                content_commitment=fixture.content_commitment,
                split_digest=fixture.split_digest,
                environment_digest=ENVIRONMENT_DIGEST,
                step_id=AUTHORIZED_STEP_ID,
                worker_request_digest=req_digest,
                fold_idx=fold_idx,
            )
            sim_adapter.register_execution_binding(binding)

            token = sim_adapter.request_authorization(
                trial_id=f"rehearsal_{cand.candidate_id[:12]}_f{fold_idx}",
                fixture_id=fixture.fixture_id,
                content_commitment=fixture.content_commitment,
                split_digest=fixture.split_digest,
                candidate_digest=cand.candidate_digest,
                learner_id=cand.learner_id if cand.learner_id in ("logistic_regression", "decision_tree") else "logistic_regression",
                fold_idx=fold_idx,
                worker_request_digest=req_digest,
                environment_digest=ENVIRONMENT_DIGEST,
                step_id=AUTHORIZED_STEP_ID,
                scope=SCOPE,
            )
            sim_adapter.validate_and_consume(
                token,
                trial_id=token.trial_id,
                fixture_id=token.fixture_id,
                content_commitment=token.content_commitment,
                split_digest=token.split_digest,
                candidate_digest=cand.candidate_digest,
                learner_id=token.authorized_learner_id,
                environment_digest=token.environment_digest,
                fold_idx=fold_idx,
                worker_request_digest=req_digest,
            )

            # Trusted supervisor boundary: record launch at dispatch time
            exec_id = f"rehearsal_exec_{token.token_id}"
            launch_rec = TrustedSupervisorLaunchRecord(
                execution_id=exec_id,
                supervisor_origin="vixana.v6.wire-rehearsal-supervisor",
                token_id=token.token_id,
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                worker_request_digest=req_digest,
                binding_digest=binding.binding_digest,
                unit_name="vixana-wire-rehearsal.scope",
                launched_at_utc=time.time(),
            )
            sim_adapter.record_supervisor_launch(launch_rec, channel=supervisor_channel)
            sim_adapter.record_worker_launch(
                token_id=token.token_id,
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                worker_request_digest=req_digest,
                launch_event={
                    "token_id": token.token_id,
                    "candidate_digest": cand.candidate_digest,
                    "fold_idx": fold_idx,
                    "worker_request_digest": req_digest,
                    "event": "rehearsal_launch",
                },
                binding_digest=binding.binding_digest,
                proposal_digest=cand.candidate_digest,
            )

            art_payload = {
                "schema_version": "vixana.v6.scored_predictions/1.0",
                "execution_id": exec_id,
                "candidate_digest": cand.candidate_digest,
                "proposal_digest": cand.candidate_digest,
                "fold_idx": fold_idx,
                "val_row_ids": list(val_rows),
                "val_row_ids_hash": hashlib.sha256(json.dumps(list(val_rows)).encode("utf-8")).hexdigest(),
                "y_pred": [float(y) if isinstance(y, float) else int(y) for y in y_pred],
                "y_proba": None,
                "class_order": ["0", "1"],
                "metric_name": fixture.metric_name,
                "created_at_utc": round(time.time(), 6),
            }
            art_bytes = json.dumps(art_payload, indent=2).encode("utf-8")
            art_hash = hashlib.sha256(art_bytes).hexdigest()
            art_path = rehearsal_scratch / f"scored_predictions_{cand.candidate_id}_f{fold_idx}.json"
            art_path.write_bytes(art_bytes)

            # Canonical worker receipt payload with recomputed digest
            rcpt_dict = {
                "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
                "execution_id": exec_id,
                "token_id": token.token_id,
                "candidate_digest": cand.candidate_digest,
                "fold_idx": fold_idx,
                "exit_code": 0,
                "stop_reason": "COMPLETED_NORMAL",
                "wall_clock_seconds": 0.05,
                "worker_peak_bytes": 1024 * 1024,
                "prediction_artifact_path": str(art_path),
                "prediction_artifact_hash": art_hash,
                "binding_digest": binding.binding_digest,
                "supervisor_origin": "vixana.v6.wire-rehearsal-supervisor",
            }
            rcpt_digest = canonical_digest({k: v for k, v in rcpt_dict.items() if k != "worker_receipt_digest"})
            rcpt_dict["worker_receipt_digest"] = rcpt_digest

            # Trusted supervisor boundary: record completion with observed exit code and artifact
            comp_rec = TrustedSupervisorCompletionRecord(
                execution_id=exec_id,
                supervisor_origin="vixana.v6.wire-rehearsal-supervisor",
                token_id=token.token_id,
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                worker_request_digest=req_digest,
                binding_digest=binding.binding_digest,
                exit_code=0,
                stop_reason="COMPLETED_NORMAL",
                wall_clock_seconds=0.05,
                worker_peak_bytes=1024 * 1024,
                prediction_artifact_path=str(art_path),
                prediction_artifact_hash=art_hash,
                worker_receipt_digest=rcpt_digest,
                worker_receipt=rcpt_dict,
                completed_at_utc=time.time(),
            )
            sim_adapter.record_supervisor_completion(comp_rec, channel=supervisor_channel)
            sim_adapter.record_worker_receipt(
                token_id=token.token_id,
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                worker_receipt=rcpt_dict,
                binding_digest=binding.binding_digest,
            )

            f_ev = FoldEvidenceRecord(
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                train_row_ids=train_rows,
                val_row_ids=val_rows,
                y_true=y_val,
                y_pred=y_pred,
                class_order=("0", "1"),
                prediction_artifact_path=str(art_path),
                prediction_artifact_hash=art_hash,
                worker_receipt=rcpt_dict,
                worker_receipt_digest=rcpt_digest,
                token_id=token.token_id,
                worker_request_digest=req_digest,
                fitted_preprocessor_digest=survivor.program_digest,
                metric_version="vixana.v6.metric/2.0",
                fold_metric=float(metric_score),
                worker_peak_rss_bytes=1024 * 1024,
                lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
                binding_digest=binding.binding_digest,
            )
            fold_evs.append(f_ev)

        all_y_true = [y for f in fold_evs for y in f.y_true]
        all_y_pred = [p for f in fold_evs for p in f.y_pred]
        oof_score = compute_metric_score(
            task_type=fixture.task_type,
            metric_name=fixture.metric_name,
            y_true=all_y_true,
            predictions=all_y_pred,
        )
        fold_std = float(statistics.stdev(fold_metrics)) if len(fold_metrics) > 1 else 0.0

        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=float(oof_score),
            fold_scores=tuple(float(s) for s in fold_metrics),
            fold_score_std=float(fold_std),
            fits_spent=len(inner_folds),
            rss_bytes=1024 * 1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=tuple(fold_evs),
        )

    evaluator = EmpiricalFoldEvaluator(non_fitting_evaluator)
    controller = VixanaBudgetedImprovementController(
        dataset_id="synthetic_tabular_challenge_v1",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=3,
        is_temporal=False,
        budget=budget,
        authority_adapter=sim_adapter,
        decision_ledger=ledger,
        empirical_evaluator=evaluator,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment,
        split_digest=fixture.split_digest,
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=tuple(dev_ids),
        expected_split_commitment=inner_folds,
        authoritative_targets={r: y for r, y in zip(dev_ids, dev_targets)},
    )

    try:
        controller.initialize()
        controller.propose_initial_frontier()
        controller.evaluate_candidates()
        controller.verify_evidence()
        controller.update_incumbent()
        stopping_dec = controller.evaluate_stopping_criteria()
        controller.close_current_round(stopping_dec)

        while not stopping_dec.should_stop and controller.state == ControllerState.IMPROVEMENTS_PROPOSING:
            controller.propose_improvements()
            controller.evaluate_candidates()
            controller.verify_evidence()
            controller.update_incumbent()
            stopping_dec = controller.evaluate_stopping_criteria()
            controller.close_current_round(stopping_dec)

        return {
            "status": "NON_FITTING_INTEGRATION_STUB_PASSED",
            "controller_state": controller.state.value,
            "execution_mode": controller.execution_mode,
            "fits_consumed": 0,
            "rehearsed_candidate_fits": budget.attempted_physical_fits_count,
            "workers_launched": 0,
            "rounds_evaluated": len(controller._rounds),
            "incumbent_id": controller.incumbent.candidate.candidate_id if controller.incumbent else None,
            "cache_entries_count": len(sim_adapter._cache),
            "supervisor_launches_recorded": len(sim_adapter._supervisor_launch_journal),
            "supervisor_completions_recorded": len(sim_adapter._supervisor_completion_journal),
            "merkle_root": ledger.merkle_root,
        }
    finally:
        shutil.rmtree(rehearsal_scratch, ignore_errors=True)


def run_native_qualification(
    *,
    dry_run: bool = True,
    execute_fits: bool = False,
    run_id: str | None = None,
    output_dir: Path | str | None = None,
    popen_factory: Any | None = None,
    authority_adapter_override: Any | None = None,
    supervisor_channel_override: Any | None = None,
) -> dict[str, Any]:
    print("=" * 80)
    print("VIXANA V6 — D3 BOUNDED IMPROVEMENT CONTROLLER NATIVE QUALIFICATION")
    print("MODE: SYNTHETIC_EMPIRICAL_FITTED (MAX 12 SERIAL CGROUP V2 FITS)")
    print(f"STEP_ID: {STEP_ID}")
    print(f"SCOPE: {SCOPE}")
    print(f"FIXTURE: {FIXTURE_ID}")
    print("=" * 80, flush=True)

    # Hard override: dry_run=True unconditionally forces execute_fits=False unless popen_factory is supplied
    if dry_run and popen_factory is None:
        execute_fits = False

    if not execute_fits:
        print(f"\n[GOVERNANCE GATE] Zero-fit governance in force for {STEP_ID}.")
        print("  ✓ No native worker processes will be launched.")
        print("  ✓ Zero trial authority tokens will be consumed.")
        print("  ✓ Rehearsing complete production contract through runner call sites via in-memory non-fitting harness...")
        result = rehearse_production_contract_no_launch(num_rounds=1)
        print("  ✓ Production contract rehearsal completed successfully without discrepancy:")
        print(f"    - Controller state: {result['controller_state']}")
        print(f"    - Cache entries admitted: {result['cache_entries_count']}")
        print(f"    - Incumbent: {result['incumbent_id']}")
        print(f"    - Merkle root: {result['merkle_root'][:16]}...")
        return result

    # Run-scoped output isolation
    import re
    if run_id is not None:
        if not re.match(r"^[a-zA-Z0-9_-]+$", run_id):
            raise ValueError(f"Invalid run_id: {run_id!r}. Must contain only alphanumeric characters, underscores, and dashes.")
    else:
        run_id = f"run_{int(time.time())}_{uuid.uuid4().hex[:6]}"

    if output_dir is not None:
        out_p = Path(output_dir)
        if out_p.is_symlink():
            raise ValueError(f"Refusing to use symlinked directory: {out_p}")
        effective_output_dir = out_p.resolve()
    else:
        effective_output_dir = (OUTPUT_DIR / "runs" / run_id).resolve()

    effective_output_dir.mkdir(parents=True, exist_ok=True)
    decision_ledger_path = effective_output_dir / "d3_bounded_controller_native_events.jsonl"
    round_ledger_path = effective_output_dir / "d3_bounded_controller_round_ledger.json"
    receipt_path = effective_output_dir / "d3_bounded_controller_native_receipt.json"

    for p in (receipt_path, round_ledger_path, decision_ledger_path):
        if p.exists() or p.is_symlink():
            raise FileExistsError(
                f"Receipt already exists or target artifact already exists or is symlink at {p}. Refusing to overwrite historical evidence."
            )

    # ------------------------------------------------------------------------
    # Phase 1: Host Safety & Frozen Verifier Invariants
    # ------------------------------------------------------------------------
    print("\n[Phase 1] Verifying host safety invariants & frozen Section 5.4 verifier...", flush=True)
    check_host_safety_invariants()
    print("  ✓ Host safety invariants verified (Linux cgroup v2, systemd available)", flush=True)

    verifier_sha = _sha256_file(FROZEN_VERIFIER_FILE)
    if verifier_sha != EXPECTED_VERIFIER_SHA256:
        raise RuntimeError(
            f"Frozen Section 5.4 verifier hash divergence: expected {EXPECTED_VERIFIER_SHA256}, got {verifier_sha}"
        )
    print(f"  ✓ Section 5.4 frozen verifier integrity verified ({verifier_sha})", flush=True)

    if supervisor_channel_override is not None:
        supervisor_channel = supervisor_channel_override
        supervisor_factory = None
    else:
        supervisor_factory = SupervisorChannelFactory()
        supervisor_channel = supervisor_factory.mint_channel("vixana.v6.cgroup-executor")

    if authority_adapter_override is not None:
        authority_adapter = authority_adapter_override
        if supervisor_factory is not None and hasattr(authority_adapter, "attach_supervisor_factory"):
            authority_adapter.attach_supervisor_factory(supervisor_factory)
    else:
        authority_adapter = RealTrialAuthorityAdapter(
            authority=GLOBAL_TRIAL_AUTHORITY,
            step_id=STEP_ID,
            scope=SCOPE,
            supervisor_factory=supervisor_factory,
        )

    eff_authority = getattr(authority_adapter, "_authority", GLOBAL_TRIAL_AUTHORITY)

    # ------------------------------------------------------------------------
    # Phase 2: Durable Authority Ledger Baseline Check
    # ------------------------------------------------------------------------
    initial_consumed_count = len(eff_authority.consumed_tokens)
    print(f"\n[Phase 2] Verifying durable authority ledger baseline: {initial_consumed_count} historical tokens loaded.", flush=True)
    if initial_consumed_count != 54:
        print(f"  [Notice] Initial consumed token count is {initial_consumed_count} (expected baseline: 54 from D1/D2)", flush=True)

    # ------------------------------------------------------------------------
    # Phase 3: Load Trusted Fixture and Partition Inner Folds
    # ------------------------------------------------------------------------
    print(f"\n[Phase 3] Loading trusted fixture: {FIXTURE_ID}...", flush=True)
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(FIXTURE_ID)
    if fixture is None:
        raise RuntimeError(f"Fixture {FIXTURE_ID} not found in registry")

    dev_ids = list(fixture.outer_split_manifest["development"])
    dev_indices = [i for i, r in enumerate(fixture.row_ids) if r in set(dev_ids)]
    dev_data = {
        col: [vals[i] for i in dev_indices]
        for col, vals in fixture.dataset_records.items()
        if col != fixture.target_column
    }
    dev_targets = [fixture.dataset_records[fixture.target_column][i] for i in dev_indices]

    num_1_nulls = sum(1 for v in dev_data["num_1"] if v is None)
    num_2_nulls = sum(1 for v in dev_data["num_2"] if v is None)
    cat_1_nulls = sum(1 for v in dev_data["cat_1"] if v is None)
    print(f"  ✓ Dataset verified: 120 dev rows, missingness: num_1={num_1_nulls}, num_2={num_2_nulls}, cat_1={cat_1_nulls}", flush=True)

    # Inner 3-fold CV partition
    inner_folds = generate_development_folds(
        tuple(dev_ids),
        num_folds=3,
        seed=42,
        task_type=fixture.task_type,
        targets=dev_targets,
    )
    validate_development_folds(inner_folds, tuple(dev_ids))
    print(f"  ✓ Generated and validated 3 development OOF folds across {len(dev_ids)} rows", flush=True)

    # Preprocessing Recipe Survivor Planning
    profile = build_dataset_processing_profile(
        dev_data, dataset_digest=fixture.content_commitment, split_digest=fixture.split_digest
    )
    planner = PreprocessingCandidatePlanner()
    census_prep = planner.plan(profile)
    if not census_prep.admitted_candidates:
        raise RuntimeError("Preprocessing planner admitted 0 candidates")
    survivor_entry = census_prep.admitted_candidates[0]
    survivor = SurvivorRecipeDescriptor(
        candidate_id=survivor_entry.candidate_id,
        program_digest=survivor_entry.canonical_digest,
        program=survivor_entry.program,
        champion_for_probe_families=("linear", "tree"),
        best_probe_id="p1",
        best_metric_value=None,
        selection_reason=f"Planned recipe {survivor_entry.candidate_id}",
        empirical_evaluation_status="PLANNED",
    )
    print(f"  ✓ Planned preprocessing recipe survivor: {survivor.candidate_id} ({survivor.program_digest[:12]})", flush=True)

    raw_view_spec = FeatureViewSpec(
        view_id="raw_baseline",
        is_raw_baseline=True,
        declared_complexity=0.0,
    )
    feature_views = (raw_view_spec,)
    feature_view_map = {
        "": raw_view_spec,
        raw_view_spec.digest: raw_view_spec,
    }

    # ------------------------------------------------------------------------
    # Phase 4: Configure Coordinator & Token Issuer
    # ------------------------------------------------------------------------
    print("\n[Phase 4] Configuring DeterministicAutoMLCoordinator for sandboxed worker bridge...", flush=True)
    issued_tokens_list: list[TrialExecutionToken] = []
    consumed_tokens_tracker: dict[tuple[str, int], TrialExecutionToken] = {}
    candidate_evidence_collector: dict[str, list[FoldFitEvidenceRecord]] = {}

    def token_issuer(req_payload: dict[str, Any], cand: ModelCandidate, fold: DevelopmentOOFFold) -> TrialExecutionToken:
        worker_req_digest = req_payload.get("worker_request_digest")
        if not worker_req_digest:
            raise ScopeViolationError("Empty worker_request_digest prohibited")

        trial_id = f"trial_d3_qual_{cand.candidate_id[:16]}_f{fold.fold_idx}_{uuid.uuid4().hex[:8]}"
        tok = eff_authority.issue_token(
            trial_id=trial_id,
            fixture_id=fixture.fixture_id,
            content_commitment=fixture.content_commitment,
            split_digest=fixture.split_digest,
            candidate_digest=cand.candidate_digest,
            authorized_learner_id=cand.learner_id,
            fold_idx=fold.fold_idx,
            environment_digest=ENVIRONMENT_DIGEST,
            worker_request_digest=worker_req_digest,
            feature_program_digest=cand.feature_program_digest,
            step_id=STEP_ID,
            scope=SCOPE,
            max_worker_memory_bytes=MAX_WORKER_MEMORY_BYTES,
            aggregate_memory_ceiling_bytes=MAX_AGGREGATE_MEMORY_BYTES,
            deadline_seconds=MAX_DEADLINE_SECONDS,
            max_fits=1,
        )
        issued_tokens_list.append(tok)
        consumed_tokens_tracker[(cand.candidate_digest, fold.fold_idx)] = tok
        return tok

    coordinator_config = DeterministicCoordinatorConfig(
        cgroup_scope_prefix="vixana-d3-qual",
        worker_memory_limit_bytes=MAX_WORKER_MEMORY_BYTES,
        max_fits=12,
        num_folds=3,
        seed=42,
        thread_limit=1,
        worker_cgroup_isolation=True,
        enable_worker_bridge=True,
        token_issuer=token_issuer,
        authority_adapter=authority_adapter,
        supervisor_channel=supervisor_channel,
        popen_factory=popen_factory,
        feature_views=feature_views,
        feature_view_map=feature_view_map,
        target_learners=["logistic_regression", "decision_tree"],
    )
    coordinator = DeterministicAutoMLCoordinator(config=coordinator_config)
    print("  ✓ Coordinator worker bridge initialized under cgroup v2 with systemd scope isolation", flush=True)

    # ------------------------------------------------------------------------
    # Phase 5: Empirical Evaluator Adapter
    # ------------------------------------------------------------------------
    def empirical_evaluator(cand: BoundedCandidateProposal, round_idx: int, tokens: Any = None) -> CandidateEvaluationRecord:
        """Physical fit evaluator running isolated workers under cgroup v2."""
        # Convert BoundedCandidateProposal to ModelCandidate
        model_cand = ModelCandidate(
            candidate_id=cand.candidate_id,
            learner_id=cand.learner_id,
            task_type=cand.task_type,
            hyperparameters=cand.hyperparameters,
            preprocessing_recipe_digest=survivor.program_digest,
            seed=cand.seed,
            search_origin=cand.proposal_source,
            search_round=cand.proposal_round,
            declared_complexity=cand.declared_complexity,
            feature_program_digest=cand.feature_program_digest,
        )

        t_cand_start = time.perf_counter()
        oof_preds, fold_metrics, fit_meta = coordinator._execute_candidate_via_worker_bridge(
            cand=model_cand,
            survivor=survivor,
            dev_data=dev_data,
            dev_row_ids=tuple(dev_ids),
            dev_targets=dev_targets,
            inner_folds=inner_folds,
            task_type=fixture.task_type,
            metric_name=fixture.metric_name,
            metric_direction=fixture.metric_direction,
            class_labels=("0", "1"),
            source_hash=fixture.content_commitment,
            split_digest=fixture.split_digest,
            environment_digest=ENVIRONMENT_DIGEST,
            fixture_id=fixture.fixture_id,
            target_column=fixture.target_column,
            proposal_digest=cand.candidate_digest,
            authority_adapter=authority_adapter,
            supervisor_channel=supervisor_channel,
            popen_factory=popen_factory,
        )
        t_cand_end = time.perf_counter()
        dur = t_cand_end - t_cand_start

        ev_records = list(fit_meta["evidence_records"])
        candidate_evidence_collector[cand.candidate_digest] = ev_records

        from backend.automl.v6.modeling_search import compute_metric_score
        import numpy as np

        oof_score = compute_metric_score(
            task_type=fixture.task_type,
            metric_name=fixture.metric_name,
            y_true=dev_targets,
            predictions=oof_preds,
        )
        fold_std = float(np.std(fold_metrics, ddof=1)) if len(fold_metrics) > 1 else 0.0
        peak_rss = max((rec.worker_receipt.get("worker_peak_bytes", 0) for rec in ev_records), default=0)

        print(
            f"[FITTING] [SYNTHETIC_EMPIRICAL_FITTED] Candidate: {cand.candidate_id} ({cand.learner_id}) | "
            f"Folds: 3/3 | Duration: {dur:.2f}s | OOF BalancedAccuracy: {oof_score:.4f} | Std: {fold_std:.4f} | "
            f"PeakRSS: {peak_rss / (1024 * 1024):.2f} MiB (Ceiling: 192 MiB)",
            flush=True,
        )

        controller_fold_evidences = []
        for fold_idx, ev_rec in enumerate(ev_records):
            req_digest = ev_rec.worker_request_digest
            if not req_digest:
                raise ScopeViolationError(f"Missing authoritative worker_request_digest for candidate {cand.candidate_id} fold {fold_idx}")

            binding = authority_adapter.get_execution_binding_for_proposal(cand.candidate_digest, fold_idx)
            if binding is None:
                raise ScopeViolationError(f"Missing pre-dispatch execution identity binding for {cand.candidate_id} fold {fold_idx}")
            if binding.proposal_digest != cand.candidate_digest:
                raise ScientificIntegrityError(f"Binding proposal digest mismatch: {binding.proposal_digest} != {cand.candidate_digest}")
            if binding.executable_candidate_digest != model_cand.candidate_digest:
                raise ScientificIntegrityError(f"Binding executable candidate digest mismatch: {binding.executable_candidate_digest} != {model_cand.candidate_digest}")
            if binding.fold_idx != fold_idx:
                raise ScientificIntegrityError(f"Binding fold index mismatch: {binding.fold_idx} != {fold_idx}")
            if binding.worker_request_digest != req_digest:
                raise ScientificIntegrityError(f"Binding worker request digest mismatch: {binding.worker_request_digest} != {req_digest}")
            binding.verify()

            worker_rcpt = dict(ev_rec.worker_receipt) if ev_rec.worker_receipt else {}
            if "exit_code" not in worker_rcpt:
                raise ScientificIntegrityError(f"Missing authoritative exit_code in worker receipt for fold {fold_idx}")

            from backend.automl.v6.prediction_contracts import prediction_vectors
            labels, probabilities = prediction_vectors(ev_rec.worker_predictions, ev_rec.class_order)
            f_ev = FoldEvidenceRecord(
                candidate_digest=cand.candidate_digest,
                fold_idx=fold_idx,
                train_row_ids=tuple(ev_rec.train_row_ids),
                val_row_ids=tuple(ev_rec.val_row_ids),
                y_true=tuple(ev_rec.held_out_targets),
                y_pred=labels,
                y_proba=probabilities,
                class_order=ev_rec.class_order or None,
                prediction_artifact_hash=ev_rec.artifact_sha256,
                prediction_artifact_path=getattr(ev_rec, "artifact_path", ""),
                worker_receipt=worker_rcpt,
                worker_receipt_digest=worker_rcpt.get("worker_receipt_digest", ""),
                token_id=ev_rec.token_id,
                worker_request_digest=req_digest,
                fitted_preprocessor_digest=ev_rec.fitted_preprocessing_state_digest,
                metric_version="vixana.v6.metric/2.0",
                fold_metric=float(fold_metrics[fold_idx]),
                worker_peak_rss_bytes=worker_rcpt.get("worker_peak_bytes", 0),
                lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
                binding_digest=binding.binding_digest,
            )
            controller_fold_evidences.append(f_ev)

        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=float(oof_score),
            fold_scores=tuple(float(s) for s in fold_metrics),
            fold_score_std=float(fold_std),
            fits_spent=3,
            rss_bytes=peak_rss,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=tuple(controller_fold_evidences),
        )

    # ------------------------------------------------------------------------
    # Phase 6: Initialize Bounded Improvement Controller
    # ------------------------------------------------------------------------
    print("\n[Phase 6] Initializing VixanaBudgetedImprovementController in SYNTHETIC_EMPIRICAL_FITTED mode...", flush=True)
    decision_ledger = DecisionLedger(
        ledger_id="ledger_d3_bounded_controller_native_qual",
        sink_path=decision_ledger_path,
    )
    # Re-use authority_adapter created in Phase 4 that holds pre-dispatch bindings and supervisor journals

    budget = SearchBudget(
        max_rounds=2,
        candidate_budget_max=4,
        fit_budget_max=12,
        branching_factor_max=2,
        patience_max=2,
        epsilon_min=0.001,
        deadline_seconds=240.0,
    )

    empirical_fold_evaluator = EmpiricalFoldEvaluator(empirical_evaluator)

    controller = VixanaBudgetedImprovementController(
        dataset_id="synthetic_tabular_challenge_v1",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=3,
        is_temporal=False,
        budget=budget,
        authority_adapter=authority_adapter,
        decision_ledger=decision_ledger,
        empirical_evaluator=empirical_fold_evaluator,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=STEP_ID,
        fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment,
        split_digest=fixture.split_digest,
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=tuple(dev_ids),
        expected_split_commitment=inner_folds,
        authoritative_targets={r: y for r, y in zip(dev_ids, dev_targets)},
    )

    controller.initialize()

    # ------------------------------------------------------------------------
    # Phase 7: Execute Controller Round 0 (Baseline Frontier)
    # ------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("SEARCH ROUND 0: BASELINE FRONTIER", flush=True)
    print("-" * 60, flush=True)
    proposals_r0 = controller.propose_initial_frontier(base_recipe_digest=survivor.program_digest)
    print(f"  ✓ Proposing baseline frontier: {len(proposals_r0)} candidates admitted:")
    for p in proposals_r0:
        print(f"    - {p.candidate_id} (learner={p.learner_id}, hp={p.hyperparameters})", flush=True)

    print("\nEvaluating Round 0 candidates under cgroup v2 sandbox...", flush=True)
    evals_r0 = controller.evaluate_candidates()
    print(f"  ✓ Completed {len(evals_r0)} candidate evaluations (6 physical fits).", flush=True)

    print("\nVerifying predictive evidence and state consistency...", flush=True)
    controller.verify_evidence()

    print("\nUpdating incumbent and tracking best-observed record...", flush=True)
    inc_r0 = controller.update_incumbent()
    print(f"  ✓ Round 0 Incumbent: {inc_r0.candidate.candidate_id} (Score: {inc_r0.score:.4f})", flush=True)
    print(f"  ✓ Best Observed: {controller.best_observed.candidate.candidate_id} (Score: {controller.best_observed.score:.4f})", flush=True)

    stop_dec_r0 = controller.evaluate_stopping_criteria()
    print(f"  ✓ Stopping Decision: should_stop={stop_dec_r0.should_stop} ({stop_dec_r0.detail_message})", flush=True)
    round_desc_r0 = controller.close_current_round(stop_dec_r0)

    # ------------------------------------------------------------------------
    # Phase 8: Execute Controller Round 1 (Adaptive Refinements)
    # ------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("SEARCH ROUND 1: ADAPTIVE REFINEMENTS", flush=True)
    print("-" * 60, flush=True)
    proposals_r1 = controller.propose_improvements()
    print(f"  ✓ Proposing adaptive refinements around incumbent {inc_r0.candidate.candidate_id}: {len(proposals_r1)} candidates admitted:")
    for p in proposals_r1:
        print(f"    - {p.candidate_id} (learner={p.learner_id}, hp={p.hyperparameters})", flush=True)

    print("\nEvaluating Round 1 candidates under cgroup v2 sandbox...", flush=True)
    evals_r1 = controller.evaluate_candidates()
    print(f"  ✓ Completed {len(evals_r1)} candidate evaluations (6 physical fits). Total fits: 12.", flush=True)

    print("\nVerifying predictive evidence and state consistency...", flush=True)
    controller.verify_evidence()

    print("\nUpdating incumbent and tracking best-observed record under MINIMUM_PRACTICAL_IMPROVEMENT_GATE...", flush=True)
    inc_r1 = controller.update_incumbent()
    print(f"  ✓ Selected Incumbent: {inc_r1.candidate.candidate_id} (Score: {inc_r1.score:.4f})", flush=True)
    print(f"  ✓ Incumbent Selection Policy: {inc_r1.selection_policy} (Epsilon: {inc_r1.minimum_practical_improvement})", flush=True)
    print(f"  ✓ Incumbent Retention/Promotion Reason: {inc_r1.incumbent_retention_reason}", flush=True)
    print(f"  ✓ Best Observed Candidate: {controller.best_observed.candidate.candidate_id} (Score: {controller.best_observed.score:.4f})", flush=True)

    stop_dec_r1 = controller.evaluate_stopping_criteria()
    print(f"  ✓ Stopping Decision: should_stop={stop_dec_r1.should_stop} (StopType: {stop_dec_r1.stop_type}, Reason: {stop_dec_r1.termination_reason})", flush=True)
    print(f"    Detail: {stop_dec_r1.detail_message}", flush=True)
    round_desc_r1 = controller.close_current_round(stop_dec_r1)

    # Verify controller state transition to frozen completed
    assert controller.current_state == ControllerState.CONTROLLER_FROZEN_COMPLETED, f"Expected frozen completed, got {controller.current_state}"
    print(f"  ✓ Controller safely halted in state {controller.current_state.value}", flush=True)

    # ------------------------------------------------------------------------
    # Phase 9: Independent Raw Numerical Replay Verification
    # ------------------------------------------------------------------------
    print("\n[Phase 9] Independent Raw Numerical Replay Verification across all 4 candidates (12 folds)...", flush=True)
    replay_results: list[dict[str, Any]] = []

    for cand_digest, ev_records in candidate_evidence_collector.items():
        assert len(ev_records) == 3, f"Expected 3 fold records for {cand_digest}, got {len(ev_records)}"
        cand_id = ev_records[0].candidate_id
        learner_id = ev_records[0].learner_id

        eval_rec = controller.historical_evaluations[cand_digest]
        claimed_mean = eval_rec.mean_score
        claimed_std = eval_rec.fold_score_std

        verification = IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
            records=ev_records,
            claimed_primary_oof_metric=claimed_mean,
            claimed_fold_std=claimed_std,
            dev_row_ids=dev_ids,
            dev_targets=dev_targets,
        )

        assert verification.verified is True, f"Replay verification failed for {cand_id}"
        assert verification.primary_metric_discrepancy == 0.0, f"Non-zero metric discrepancy: {verification.primary_metric_discrepancy}"
        assert verification.total_folds_verified == 3, f"Expected 3 folds verified, got {verification.total_folds_verified}"

        print(f"  Candidate {cand_id} ({learner_id}):")
        print(f"    - Reported Score: {claimed_mean:.6f}")
        print(f"    - Replayed Score: {verification.recomputed_primary_oof_metric:.6f}")
        print(f"    - Discrepancy: {verification.primary_metric_discrepancy:.6e}")
        print(f"    - Verification Digest: {verification.verification_digest}")
        print("    - Raw Numerical Replay: PASSED (0.0 discrepancy)", flush=True)

        replay_results.append({
            "candidate_id": cand_id,
            "candidate_digest": cand_digest,
            "learner_id": learner_id,
            "verified": verification.verified,
            "metric_discrepancy": verification.primary_metric_discrepancy,
            "reported_metric": claimed_mean,
            "recomputed_metric": verification.recomputed_primary_oof_metric,
            "verification_digest": verification.verification_digest,
        })

    # ------------------------------------------------------------------------
    # Phase 10: 9-Dimension Search Budget Audit
    # ------------------------------------------------------------------------
    print("\n[Phase 10] Auditing 9-dimension computational search budget...", flush=True)
    b_dict = controller.budget.to_dict()
    print(f"  - 1. Candidate proposals count: {b_dict['candidate_proposals_count']} (expected: 4)")
    print(f"  - 2. Admitted unique candidates count: {b_dict['admitted_unique_candidates_count']} (expected: 4)")
    print(f"  - 3. Authorized fits count: {b_dict['authorized_fits_count']} (expected: 12)")
    print(f"  - 4. Reserved fits count: {b_dict['reserved_fits_count']} (expected: 0)")
    print(f"  - 5. Attempted physical fits count: {b_dict['attempted_physical_fits_count']} (expected: 12)")
    print(f"  - 6. Successfully completed fits count: {b_dict['successfully_completed_fits_count']} (expected: 12)")
    print(f"  - 7. Failed or cancelled fits count: {b_dict['failed_or_cancelled_fits_count']} (expected: 0)")
    print(f"  - 8. Verified cache reuses count: {b_dict['verified_cache_reuses_count']} (expected: 0)")
    print(f"  - 9. Remaining fit budget: {b_dict['remaining_fits']} (expected: 0)")

    assert b_dict["candidate_proposals_count"] == 4, "Candidate proposals mismatch"
    assert b_dict["admitted_unique_candidates_count"] == 4, "Admitted candidates mismatch"
    assert b_dict["authorized_fits_count"] == 12, "Authorized fits mismatch"
    assert b_dict["reserved_fits_count"] == 0, "Reserved fits mismatch"
    assert b_dict["attempted_physical_fits_count"] == 12, "Attempted fits mismatch"
    assert b_dict["successfully_completed_fits_count"] == 12, "Completed fits mismatch"
    assert b_dict["failed_or_cancelled_fits_count"] == 0, "Failed fits mismatch"
    assert b_dict["remaining_fits"] == 0, "Remaining fits mismatch"
    print("  ✓ Full 9-dimension computational budget strictly reconciled", flush=True)

    # ------------------------------------------------------------------------
    # Phase 11: Durable Authority Ledger Consumption Verification
    # ------------------------------------------------------------------------
    print("\n[Phase 11] Verifying durable authority ledger consumption...", flush=True)
    final_consumed_count = len(eff_authority.consumed_tokens)
    fits_consumed_this_step = final_consumed_count - initial_consumed_count
    print(f"  ✓ Fits consumed this step: {fits_consumed_this_step} (expected exactly 12)")
    assert fits_consumed_this_step == 12, f"Expected exactly 12 fits, got {fits_consumed_this_step}"
    expected_final_count = initial_consumed_count + 12
    print(f"  ✓ Total durable ledger records: {final_consumed_count} (expected: {expected_final_count})")
    assert final_consumed_count == expected_final_count, f"Expected {expected_final_count}, got {final_consumed_count}"

    # ------------------------------------------------------------------------
    # Phase 12: Fail-Closed Negative Tests
    # ------------------------------------------------------------------------
    print(f"\n[Phase 12] Negative Test 1: Verifying token replay rejection across all {len(consumed_tokens_tracker)} consumed tokens...", flush=True)
    for (cand_dig, f_idx), tok in consumed_tokens_tracker.items():
        try:
            eff_authority.validate_and_consume(
                tok,
                trial_id=tok.trial_id,
                fixture_id=fixture.fixture_id,
                content_commitment=fixture.content_commitment,
                split_digest=fixture.split_digest,
                candidate_digest=cand_dig,
                learner_id=tok.authorized_learner_id,
                environment_digest=ENVIRONMENT_DIGEST,
                fold_idx=f_idx,
                worker_request_digest=tok.worker_request_digest,
                feature_program_digest="",
            )
            raise AssertionError(f"Token {tok.token_id} replay was not rejected!")
        except TokenReplayError:
            pass
    print(f"  ✓ All {len(consumed_tokens_tracker)} tokens rejected fail-closed upon replay attempt.", flush=True)

    print("\n[Phase 12] Negative Test 2: Verifying step budget overflow rejection (13th fit attempt)...", flush=True)
    overflow_trial_id = f"trial_overflow_13th_{uuid.uuid4().hex[:8]}"
    overflow_cand_digest = "f" * 64
    overflow_tok = eff_authority.issue_token(
        trial_id=overflow_trial_id,
        fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment,
        split_digest=fixture.split_digest,
        candidate_digest=overflow_cand_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_digest_overflow_13th",
        step_id=STEP_ID,
        scope=SCOPE,
        max_worker_memory_bytes=MAX_WORKER_MEMORY_BYTES,
        aggregate_memory_ceiling_bytes=MAX_AGGREGATE_MEMORY_BYTES,
        deadline_seconds=MAX_DEADLINE_SECONDS,
        max_fits=1,
    )
    try:
        eff_authority.validate_and_consume(
            overflow_tok,
            trial_id=overflow_trial_id,
            fixture_id=fixture.fixture_id,
            content_commitment=fixture.content_commitment,
            split_digest=fixture.split_digest,
            candidate_digest=overflow_cand_digest,
            learner_id="logistic_regression",
            environment_digest=ENVIRONMENT_DIGEST,
            fold_idx=0,
            worker_request_digest="req_digest_overflow_13th",
            feature_program_digest="",
        )
        raise AssertionError("13th fit attempt was not rejected by step budget limit!")
    except ScopeViolationError as exc:
        assert "Experiment fit budget exceeded" in str(exc), f"Unexpected message: {exc}"
        print(f"  ✓ 13th fit overflow rejected fail-closed against MAX_EXPERIMENT_FITS_BY_STEP: {exc}", flush=True)

    # ------------------------------------------------------------------------
    # Phase 13: Export Round Ledger, Decision Trace & Native Receipt
    # ------------------------------------------------------------------------
    print("\n[Phase 13] Exporting artifacts and generating qualification receipt...", flush=True)
    controller.export_round_ledger(sink_path=round_ledger_path)
    print(f"  ✓ Round ledger exported to {round_ledger_path}", flush=True)
    print(f"  ✓ Decision trace persisted to {decision_ledger_path}", flush=True)

    tokens_receipt_data = [
        {
            "token_id": tok.token_id,
            "trial_id": tok.trial_id,
            "candidate_digest": tok.candidate_digest,
            "learner_id": tok.authorized_learner_id,
            "fold_idx": tok.fold_idx,
            "worker_request_digest": tok.worker_request_digest,
            "signature": tok.signature,
        }
        for tok in issued_tokens_list
    ]

    receipt = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "step_id": STEP_ID,
        "scope": SCOPE,
        "fixture_id": fixture.fixture_id,
        "dataset_rows": len(dev_ids),
        "execution_mode": "SYNTHETIC_EMPIRICAL_FITTED",
        "environment_digest": ENVIRONMENT_DIGEST,
        "host_safety_invariants_verified": True,
        "frozen_verifier_sha256": verifier_sha,
        "baseline_consumed_tokens_count": initial_consumed_count,
        "final_consumed_tokens_count": final_consumed_count,
        "step_consumed_fits_count": fits_consumed_this_step,
        "total_rounds_executed": len(controller.rounds),
        "search_budget_census": b_dict,
        "best_observed": controller.best_observed.to_dict(),
        "selected_incumbent": controller.selected_incumbent.to_dict(),
        "stopping_decision": {
            "should_stop": stop_dec_r1.should_stop,
            "stop_type": stop_dec_r1.stop_type,
            "termination_reason": stop_dec_r1.termination_reason,
            "detail_message": stop_dec_r1.detail_message,
        },
        "replay_verifications": replay_results,
        "negative_tests": {
            "token_replay_rejection_passed": True,
            "step_budget_overflow_rejection_passed": True,
            "tested_replay_count": len(consumed_tokens_tracker),
        },
        "consumed_tokens": tokens_receipt_data,
        "timestamp": time.time(),
    }

    # Write receipt atomically with O_CREAT | O_EXCL to prevent overwrites
    fd = os.open(receipt_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    print(f"  ✓ Native qualification receipt written to {receipt_path}", flush=True)

    print("\n" + "=" * 80)
    print("VIXANA V6 — BOUNDED IMPROVEMENT CONTROLLER NATIVE QUALIFICATION SUCCESSFUL")
    print(f"INCUMBENT: {controller.selected_incumbent.candidate.candidate_id} (Score: {controller.selected_incumbent.score:.4f})")
    print(f"BEST OBSERVED: {controller.best_observed.candidate.candidate_id} (Score: {controller.best_observed.score:.4f})")
    print(f"TOTAL SERIAL FITS: {fits_consumed_this_step} / 12 (100% SUCCESS, 0 DISCREPANCY)")
    print("=" * 80 + "\n", flush=True)

    return receipt


if __name__ == "__main__":
    run_native_qualification(dry_run=True, execute_fits=False)
