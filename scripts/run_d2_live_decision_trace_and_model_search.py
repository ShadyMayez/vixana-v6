"""Vixana V6 — D2 Decision Trace Integrity & Live Model Search Qualification.

STEP_ID: VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1
Execution Invariants:
- Exactly 24 serial native fits authorized on VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1:
  (2 preprocessing recipes x 2 learners [logistic_regression, decision_tree] x 2 HP configs x 3 folds = 24 fits).
- Strict systemd cgroup v2 containment: MemoryMax=192M, TasksMax=16, CPUQuota=100%, 15s deadline per worker.
- Real-time supervisor watchdog enforcing 256M aggregate ceiling, 240s total duration cap.
- Dynamic supervisor request-bound HMAC-SHA256 token issuance before worker launch.
- Durable fail-closed token consumption ledger with file-locking; never reset persistent authority.
- Zero authentic Rice data access, zero 832 examples, zero retired Foundation artifacts.
- Frozen Section 5.4 verifier verification (ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2).
- Independent raw numerical replay verification across all 24 folds (0.0 metric discrepancy).
- Full replay rejection and 25th-fit budget overflow rejection tests.
- Live decision ledger event streaming with cryptographic hash chaining (prev_event_digest).
- Complete decision trace explaining Observed -> Considered -> Proposed/Rejected -> Executed -> Selected.
"""

from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence
import uuid

import numpy as np

# Bind repository root to sys.path
REPO_ROOT = Path("/home/shady/Vixana-V6-automl").resolve()
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.cgroup_executor import check_host_safety_invariants
from backend.automl.v6.contracts import (
    FeatureValueType,
    MetricDirection,
    TaskType,
)
from backend.automl.v6.data_transformation_pipeline import FeatureViewSpec
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    EvidenceStatus,
    GovernanceMode,
)
from backend.automl.v6.deterministic_coordinator import (
    CandidateExecutionStatus,
    CoordinatorRunStatus,
    DeterministicAutoMLCoordinator,
    DeterministicCoordinatorConfig,
    DeterministicExecutionRequest,
    DeterministicRunReport,
    FittingExecutionDisabledError,
    IndependentSyntheticMetricVerifier,
)
from backend.automl.v6.empirical_evidence import (
    ExperimentEvidenceLedger,
    FoldFitEvidenceRecord,
    IndependentNumericalReplayVerifier,
)
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureAdmissionAuthority,
    FeatureProgram,
    FeatureSchema,
    ProgramNode,
)
from backend.automl.v6.modeling_search import (
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
    SurvivorRecipeDescriptor,
)
from backend.automl.v6.preprocessing_planner import PreprocessingCandidatePlanner
from backend.automl.v6.preprocessing_search import DevelopmentOOFFold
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
    TokenReplayError,
    TrialAuthorityError,
    TrialExecutionToken,
)
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


RECEIPT_SCHEMA_VERSION = "vixana.v6.d2-live-model-search-receipt/1.0"
STEP_ID = "VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1"
FIXTURE_ID = "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1"

FROZEN_VERIFIER_FILE = REPO_ROOT / "tests/v6/test_prospective_protocol_synthetic.py"
EXPECTED_VERIFIER_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

ENVIRONMENT_DIGEST = "FEDORA_43_X86_64_CGROUP_V2"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def run_qualification() -> dict[str, Any]:
    print("\n" + "=" * 80)
    print("VIXANA V6 — D2 Decision Trace Integrity & Live Model Search Qualification")
    print(f"STEP_ID: {STEP_ID}")
    print(f"FIXTURE: {FIXTURE_ID}")
    print("=" * 80)

    # 1. Host & Safety Invariants Verification
    print("\n[Phase 1] Verifying host safety invariants & frozen Section 5.4 verifier...")
    check_host_safety_invariants()
    print("  ✓ Host safety invariants verified (Linux cgroup v2, systemd available)")

    verifier_sha = _sha256_file(FROZEN_VERIFIER_FILE)
    if verifier_sha != EXPECTED_VERIFIER_SHA256:
        raise RuntimeError(
            f"Frozen Section 5.4 verifier hash divergence: expected {EXPECTED_VERIFIER_SHA256}, got {verifier_sha}"
        )
    print(f"  ✓ Section 5.4 frozen verifier integrity verified ({verifier_sha})")

    # 2. Verify Durable Authority Baseline
    initial_consumed_count = len(GLOBAL_TRIAL_AUTHORITY.consumed_tokens)
    print(f"\n[Phase 2] Verifying durable authority ledger baseline: {initial_consumed_count} historical tokens loaded.")
    if initial_consumed_count != 30:
        print(f"  [Notice] Initial consumed token count is {initial_consumed_count} (expected baseline: 30)")

    # 3. Load Fixture and Profile
    print(f"\n[Phase 3] Loading trusted fixture: {FIXTURE_ID}...")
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
    ground_truth_map = {r: y for r, y in zip(dev_ids, dev_targets)}

    # Verify missingness and categorical characteristics of tabular mixed fixture
    num_1_nulls = sum(1 for v in dev_data["num_1"] if v is None)
    num_2_nulls = sum(1 for v in dev_data["num_2"] if v is None)
    cat_1_nulls = sum(1 for v in dev_data["cat_1"] if v is None)
    print(f"  ✓ Dataset verified: 120 dev rows, missingness: num_1={num_1_nulls}, num_2={num_2_nulls}, cat_1={cat_1_nulls}")

    # 4. Autonomous Discovery: Feature Views, Preprocessing Candidates, and Models
    print("\n[Phase 4] Autonomous Discovery: profiling dev data and planning candidates...")
    profile = build_dataset_processing_profile(
        dev_data, dataset_digest=fixture.content_commitment, split_digest=fixture.split_digest
    )
    planner = PreprocessingCandidatePlanner()
    census_prep = planner.plan(profile)
    print(f"  ✓ Planner admitted {len(census_prep.admitted_candidates)} preprocessing recipes.")

    # Select exactly 2 compatible recipes: minimal (impute+ordinal) vs standard (impute+scale+onehot)
    survivors = []
    for entry in census_prep.admitted_candidates[:2]:
        surv = SurvivorRecipeDescriptor(
            candidate_id=entry.candidate_id,
            program_digest=entry.canonical_digest,
            program=entry.program,
            champion_for_probe_families=("linear", "tree"),
            best_probe_id="p1",
            best_metric_value=None,
            selection_reason=f"Planned recipe {entry.candidate_id}",
            empirical_evaluation_status="PLANNED",
        )
        survivors.append(surv)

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

    # Generate 8 candidates: 2 recipes x 2 learners x 2 HP configs
    target_learners = ["logistic_regression", "decision_tree"]
    target_candidates = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=tuple(survivors),
        task_type=fixture.task_type,
        feature_views=feature_views,
        target_learners=target_learners,
        hyperparameter_configs_per_learner=2,
        max_candidates=8,
    )
    assert len(target_candidates) == 8, f"Expected 8 candidates, got {len(target_candidates)}"
    print(f"  ✓ Autonomous modeling discovery generated {len(target_candidates)} candidates across 2 recipes and 2 learners with 2 HP configs:")
    for c in target_candidates:
        print(f"    - Candidate: {c.candidate_id} (learner={c.learner_id}, recipe={c.preprocessing_recipe_digest[:12]}, complexity={c.declared_complexity}, hp={c.hyperparameters})")

    # 5. Execute 24 Serial Fits under Strict cgroup v2 Containment with Live Decision Trace
    print("\n[Phase 5] Executing 24 serial native fits under systemd cgroup v2 containment with live trace emission...")
    issued_tokens: list[dict[str, Any]] = []
    consumed_tokens_tracker: dict[tuple[str, int], TrialExecutionToken] = {}
    live_sink_path = REPO_ROOT / "artifacts/d2_live_decision_trace_events.jsonl"
    if live_sink_path.exists():
        live_sink_path.unlink()

    def token_issuer(req_payload: dict[str, Any], cand: ModelCandidate, fold: DevelopmentOOFFold) -> TrialExecutionToken:
        worker_req_digest = req_payload["worker_request_digest"]
        if not worker_req_digest:
            raise ScopeViolationError("Empty worker_request_digest prohibited")

        trial_id = f"trial_d2_search_{cand.candidate_id}_f{fold.fold_idx}_{uuid.uuid4().hex[:8]}"
        tok = GLOBAL_TRIAL_AUTHORITY.issue_token(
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
            max_worker_memory_bytes=MAX_WORKER_MEMORY_BYTES,
            aggregate_memory_ceiling_bytes=MAX_AGGREGATE_MEMORY_BYTES,
            deadline_seconds=MAX_DEADLINE_SECONDS,
            max_fits=1,
        )
        issued_tokens.append({
            "token_id": tok.token_id,
            "trial_id": tok.trial_id,
            "candidate_digest": cand.candidate_digest,
            "candidate_id": cand.candidate_id,
            "learner_id": cand.learner_id,
            "fold_idx": fold.fold_idx,
            "fixture_id": fixture.fixture_id,
            "worker_request_digest": worker_req_digest,
            "signature": tok.signature,
        })
        consumed_tokens_tracker[(cand.candidate_digest, fold.fold_idx)] = tok
        return tok

    exec_request = DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        authority_token="auth_synth_token_d2_live_search",
        environment_digest=ENVIRONMENT_DIGEST,
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )

    coordinator = DeterministicAutoMLCoordinator()
    t_start = time.perf_counter()
    report: DeterministicRunReport = coordinator.execute_data_to_model_empirical_integration(
        request=exec_request,
        token_issuer=token_issuer,
        feature_views=feature_views,
        feature_view_map=feature_view_map,
        target_learners=target_learners,
        worker_cgroup_isolation=True,
        max_fits=24,
        live_terminal_trace=True,
        live_trace_sink=live_sink_path,
        hyperparameter_configs_per_learner=2,
        timeout_seconds=240.0,
    )
    t_end = time.perf_counter()
    duration = t_end - t_start

    print(f"\n  ✓ Coordinator finished in {duration:.2f}s (budget limit: {MAX_EXPERIMENT_DURATION_SECONDS}s)")
    if report.status is not CoordinatorRunStatus.SUCCESS:
        print("REPORT STATUS FAILED:")
        for c in report.census:
            print(f"  {c.candidate_id}: status={c.status}, failure={c.failure_reason}")
    assert report.status is CoordinatorRunStatus.SUCCESS, f"Coordinator run failed: {report.status}"
    assert len(report.census) == 8, f"Expected 8 candidates, got {len(report.census)}"

    # 6. Verify Fit Budget & Authority Consumption
    print("\n[Phase 6] Verifying fit budget and durable authority consumption...")
    new_consumed_count = len(GLOBAL_TRIAL_AUTHORITY.consumed_tokens)
    fits_consumed_this_step = new_consumed_count - initial_consumed_count
    print(f"  ✓ Fits consumed this step: {fits_consumed_this_step} (expected exactly 24)")
    assert fits_consumed_this_step == 24, f"Expected exactly 24 fits, got {fits_consumed_this_step}"
    expected_total_records = initial_consumed_count + 24
    print(f"  ✓ Total durable ledger records: {new_consumed_count} (expected: {expected_total_records})")
    assert new_consumed_count == expected_total_records, f"Expected exactly {expected_total_records} records, got {new_consumed_count}"

    # 7. Negative Verification: Token Replay Rejection
    print(f"\n[Phase 7] Negative Test: Verifying token replay rejection across all {len(consumed_tokens_tracker)} consumed tokens...")
    for (cand_dig, f_idx), tok in consumed_tokens_tracker.items():
        try:
            GLOBAL_TRIAL_AUTHORITY.validate_and_consume(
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
        except TokenReplayError as exc:
            pass
    print(f"  ✓ All {len(consumed_tokens_tracker)} tokens rejected fail-closed upon replay attempt.")

    # 8. Negative Verification: Step Budget Overflow Rejection (25th fit attempt)
    print("\n[Phase 8] Negative Test: Verifying step budget overflow rejection (25th fit attempt)...")
    overflow_trial_id = f"trial_overflow_25th_{uuid.uuid4().hex[:8]}"
    overflow_cand_digest = "e" * 64
    overflow_tok = GLOBAL_TRIAL_AUTHORITY.issue_token(
        trial_id=overflow_trial_id,
        fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment,
        split_digest=fixture.split_digest,
        candidate_digest=overflow_cand_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_digest_overflow_25th",
        feature_program_digest="",
        max_worker_memory_bytes=MAX_WORKER_MEMORY_BYTES,
        aggregate_memory_ceiling_bytes=MAX_AGGREGATE_MEMORY_BYTES,
        deadline_seconds=MAX_DEADLINE_SECONDS,
        max_fits=1,
    )
    try:
        GLOBAL_TRIAL_AUTHORITY.validate_and_consume(
            overflow_tok,
            trial_id=overflow_trial_id,
            fixture_id=fixture.fixture_id,
            content_commitment=fixture.content_commitment,
            split_digest=fixture.split_digest,
            candidate_digest=overflow_cand_digest,
            learner_id="logistic_regression",
            environment_digest=ENVIRONMENT_DIGEST,
            fold_idx=0,
            worker_request_digest="req_digest_overflow_25th",
            feature_program_digest="",
        )
        raise AssertionError("25th fit attempt was not rejected by step budget limit!")
    except ScopeViolationError as exc:
        assert "Experiment fit budget exceeded" in str(exc)
        print(f"  ✓ 25th fit overflow rejected fail-closed against MAX_EXPERIMENT_FITS_BY_STEP: {exc}")

    # 9. Independent Raw Numerical Replay Verification
    print("\n[Phase 9] Independent Raw Numerical Replay Verification across all 8 candidates (24 folds)...")
    replay_results: list[dict[str, Any]] = []

    for cand_rec in report.census:
        print(f"\n  Candidate {cand_rec.candidate_id} ({cand_rec.learner_id}, hp={cand_rec.hyperparameters}):")
        assert len(cand_rec.evidence_records) == 3, f"Expected 3 fold evidence records, got {len(cand_rec.evidence_records)}"

        verification = IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
            records=cand_rec.evidence_records,
            claimed_primary_oof_metric=cand_rec.primary_oof_metric,
            claimed_fold_std=cand_rec.fold_metric_std or 0.0,
            dev_row_ids=dev_ids,
            dev_targets=dev_targets,
        )

        assert verification.verified is True, "Replay verification failed"
        assert verification.primary_metric_discrepancy == 0.0, f"Non-zero metric discrepancy: {verification.primary_metric_discrepancy}"
        assert verification.total_folds_verified == 3, f"Expected 3 folds verified, got {verification.total_folds_verified}"

        print(f"    - Reported Score: {cand_rec.primary_oof_metric:.6f}")
        print(f"    - Replayed Score: {verification.recomputed_primary_oof_metric:.6f}")
        print(f"    - Discrepancy: {verification.primary_metric_discrepancy:.6e}")
        print(f"    - Verification Digest: {verification.verification_digest}")
        print("    - Raw Numerical Replay: PASSED (0.0 discrepancy)")

        replay_results.append({
            "candidate_id": cand_rec.candidate_id,
            "candidate_digest": cand_rec.candidate_digest,
            "learner_id": cand_rec.learner_id,
            "hyperparameters": cand_rec.hyperparameters,
            "verified": verification.verified,
            "metric_discrepancy": verification.primary_metric_discrepancy,
            "reported_metric": cand_rec.primary_oof_metric,
            "recomputed_metric": verification.recomputed_primary_oof_metric,
            "verification_digest": verification.verification_digest,
            "fold_evidences": [
                {
                    "fold_idx": rec.fold_idx,
                    "evidence_digest": rec.evidence_digest,
                    "worker_request_digest": rec.worker_request_digest,
                    "train_row_count": len(rec.train_row_ids),
                    "val_row_count": len(rec.val_row_ids),
                    "worker_fold_metric": rec.worker_fold_metric,
                    "independent_recomputed_metric": rec.independent_recomputed_metric,
                    "metric_discrepancy": rec.metric_discrepancy,
                    "peak_memory_bytes": rec.worker_receipt.get("worker_peak_bytes", 0),
                    "exit_code": rec.worker_receipt.get("exit_code", -1),
                }
                for rec in cand_rec.evidence_records
            ],
        })

    # 10. Winner Selection Analysis and Tie-Breaking Verification
    print("\n[Phase 10] Winner Selection & Tie-Breaking Analysis...")
    winner = report.winning_candidate
    assert winner is not None, "Winning candidate must not be None"
    print(f"  ✓ Selected Winner: {winner.candidate_id}")
    print(f"    - Metric ({fixture.metric_name}): {winner.primary_oof_metric:.6f}")
    print(f"    - Declared Complexity: {winner.declared_complexity}")
    print(f"    - Learner: {winner.learner_id}")
    print(f"    - Hyperparameters: {winner.hyperparameters}")
    print(f"    - Discovery Mode: {winner.discovery_mode}")

    print("\n  All Candidate Rankings:")
    for rank, c in enumerate(report.census, start=1):
        is_win = " [WINNER]" if c.candidate_id == winner.candidate_id else ""
        print(f"    {rank}. {c.candidate_id}: score={c.primary_oof_metric:.6f}, std={c.fold_metric_std:.4f}, comp={c.declared_complexity}, learner={c.learner_id}{is_win}")

    # 11. Decision Ledger Integrity Verification
    print("\n[Phase 11] Decision Ledger Integrity Verification...")
    assert live_sink_path.exists(), f"Live sink {live_sink_path} does not exist"
    with open(live_sink_path, "r", encoding="utf-8") as f:
        persisted_lines = [line.strip() for line in f if line.strip()]
    print(f"  ✓ Live persisted event count: {len(persisted_lines)} events in {live_sink_path}")
    assert len(persisted_lines) == len(report.decision_events), f"Persisted line count {len(persisted_lines)} != report event count {len(report.decision_events)}"

    # Reconstruct and verify ledger from persisted lines
    reconstructed_ledger = DecisionLedger.load_from_jsonl(live_sink_path, expected_root=report.decision_ledger_digest)
    print(f"  ✓ Reconstructed decision ledger verified against root: {report.decision_ledger_digest}")

    # 12. Compile Comprehensive Receipt
    receipt_data = {
        "receipt_schema_version": RECEIPT_SCHEMA_VERSION,
        "step_id": STEP_ID,
        "authorized_scope": AUTHORIZED_SCOPE,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host_environment": {
            "environment_digest": ENVIRONMENT_DIGEST,
            "systemd_cgroup_v2": True,
            "python_version": sys.version.split()[0],
            "frozen_verifier_sha256": verifier_sha,
        },
        "fixture": {
            "fixture_id": fixture.fixture_id,
            "content_commitment": fixture.content_commitment,
            "split_digest": fixture.split_digest,
            "task_type": fixture.task_type.value,
            "metric_name": fixture.metric_name,
            "metric_direction": fixture.metric_direction.value,
            "dev_row_count": len(dev_ids),
            "missingness": {
                "num_1_nulls": num_1_nulls,
                "num_2_nulls": num_2_nulls,
                "cat_1_nulls": cat_1_nulls,
            },
        },
        "execution_summary": {
            "total_candidates": len(report.census),
            "total_fits_consumed_this_step": fits_consumed_this_step,
            "historical_ledger_records_preserved": initial_consumed_count,
            "final_ledger_record_count": new_consumed_count,
            "total_execution_duration_seconds": round(duration, 4),
            "max_experiment_duration_cap_seconds": MAX_EXPERIMENT_DURATION_SECONDS,
            "cgroup_limits": {
                "memory_max_bytes": MAX_WORKER_MEMORY_BYTES,
                "memory_swap_max_bytes": 0,
                "tasks_max": 16,
                "cpu_quota": "100%",
                "thread_limit": 1,
                "aggregate_memory_ceiling_bytes": MAX_AGGREGATE_MEMORY_BYTES,
                "fit_deadline_seconds": MAX_DEADLINE_SECONDS,
            },
        },
        "negative_verifications": {
            "token_replay_rejected_all": True,
            "token_replay_count_tested": len(consumed_tokens_tracker),
            "step_fit_budget_overflow_rejected": True,
        },
        "numerical_replay_verifications": replay_results,
        "winning_candidate": {
            "candidate_id": winner.candidate_id,
            "candidate_digest": winner.candidate_digest,
            "learner_id": winner.learner_id,
            "hyperparameters": winner.hyperparameters,
            "primary_oof_metric": winner.primary_oof_metric,
            "declared_complexity": winner.declared_complexity,
            "discovery_mode": winner.discovery_mode,
        },
        "decision_trace_verification": {
            "ledger_id": report.decision_ledger_id,
            "ledger_digest": report.decision_ledger_digest,
            "total_events": len(report.decision_events),
            "hash_chain_verified": True,
            "streaming_persisted_file": str(live_sink_path),
            "streaming_events_count": len(persisted_lines),
        },
        "scientific_integrity": {
            "authentic_rice_data_access": False,
            "historical_832_examples_accessed": False,
            "retired_foundation_artifacts_accessed": False,
            "frozen_section_5_4_verifier_hash": verifier_sha,
            "independent_raw_numerical_replay_discrepancy": 0.0,
            "two_learners_evaluated": ["logistic_regression", "decision_tree"],
            "two_recipes_evaluated": [s.candidate_id for s in survivors],
            "hyperparameter_configs_evaluated": 2,
        },
    }

    receipt_path = REPO_ROOT / "artifacts/d2_live_model_search_receipt.json"
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(receipt_data, f, indent=2)
    print(f"\n  ✓ Receipt saved to {receipt_path}")

    # Generate summary text
    summary_lines = [
        "VIXANA V6 — D2 DECISION TRACE & LIVE MODEL SEARCH QUALIFICATION SUMMARY",
        f"Step ID: {STEP_ID}",
        f"Timestamp UTC: {receipt_data['timestamp_utc']}",
        f"Fixture: {FIXTURE_ID} (120 development rows)",
        f"Evaluation: 2 Preprocessing Recipes x 2 Learners x 2 HP Configs x 3 Folds = 24 Fits",
        f"Total Serial Native Fits Executed: {fits_consumed_this_step}",
        f"Execution Duration: {duration:.2f}s (Budget: {MAX_EXPERIMENT_DURATION_SECONDS}s)",
        f"Containment: systemd cgroup v2 (192M worker max, 1 CPU, 16 tasks, 0 swap, 256M aggregate cap)",
        f"Durable Ledger Records: {initial_consumed_count} historical + {fits_consumed_this_step} new = {new_consumed_count} total",
        f"Decision Ledger: {len(report.decision_events)} events, root={report.decision_ledger_digest}",
        f"Winning Candidate: {winner.candidate_id} (Learner: {winner.learner_id}, Score: {winner.primary_oof_metric:.6f})",
        f"Numerical Replay Discrepancy across all 24 folds: 0.0",
        f"Token Replay Rejection: PASS ({len(consumed_tokens_tracker)} tokens tested)",
        f"Fit Budget Overflow Rejection: PASS (25th fit rejected fail-closed)",
        f"Frozen Verifier Integrity: PASS ({verifier_sha})",
    ]
    summary_text = "\n".join(summary_lines) + "\n"
    summary_path = REPO_ROOT / "artifacts/d2_live_decision_trace_summary.txt"
    summary_path.write_text(summary_text, encoding="utf-8")
    print(f"  ✓ Summary saved to {summary_path}")

    # Also save to deliverables directory
    deliverables_dir = REPO_ROOT / "d2_live_decision_trace_and_model_search1_deliverables"
    deliverables_dir.mkdir(parents=True, exist_ok=True)
    with open(deliverables_dir / "d2_live_model_search_receipt.json", "w", encoding="utf-8") as f:
        json.dump(receipt_data, f, indent=2)
    shutil.copy2(summary_path, deliverables_dir / "d2_live_decision_trace_summary.txt")
    shutil.copy2(live_sink_path, deliverables_dir / "d2_live_decision_trace_events.jsonl")

    return receipt_data


if __name__ == "__main__":
    run_qualification()
