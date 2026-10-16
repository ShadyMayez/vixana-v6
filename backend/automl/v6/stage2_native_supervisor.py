"""Dormant Stage 2 supervisor protocol for a future separately authorized run.

Importing or preparing this module never instantiates durable authority, issues
tokens, launches processes, or fits.  execute_authorized() refuses while the
Stage 2 step/scope and physical-fit cap are inactive (as they are in this source).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Sequence
import uuid

from .canonical import canonical_digest
from .stage2_execution_contract import (
    MAX_STAGE2_ATTEMPTS, STAGE2_SCOPE, STAGE2_STEP_ID,
    Stage2ExecutionPlan, Stage2PlanError, validate_stage2_plan,
    verify_stage2_completion, runtime_environment_digest,
    validate_frozen_native_qualification_plan,
    FROZEN_NATIVE_CANDIDATE_DIGEST, FROZEN_NATIVE_RECIPE_DIGEST,
    FROZEN_NATIVE_FEATURE_VIEW_DIGEST,
)

# The proposed qualification is one frozen candidate, recipe and raw view.
# Generic plan validation exercises engineered feature contracts in no-fit tests,
# but it does not enlarge the future physical qualification scope.
def _append_durable(path: Path, event: dict[str, Any]) -> None:
    flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        payload = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
        while payload:
            payload = payload[os.write(fd, payload):]
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare_worker_request(plan: Stage2ExecutionPlan, *, source_root: Path,
                           source_manifest_path: Path, dependency_lock_path: Path,
                           output_dir: Path) -> dict[str, Any]:
    """Commit deterministic inputs before a token exists; learned state is absent."""
    validate_stage2_plan(plan)
    root = Path(source_root).resolve()
    manifest_path = Path(source_manifest_path)
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise Stage2PlanError("Source manifest missing or symlinked")
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != plan.source_manifest_sha256:
        raise Stage2PlanError("Stage 2 source manifest digest mismatch")
    if runtime_environment_digest(plan.source_manifest_sha256, dependency_lock_path) != plan.environment_digest:
        raise Stage2PlanError("Stage 2 dependency/interpreter identity mismatch")
    manifest = json.loads(manifest_path.read_text())
    required = {
        "backend/automl/v6/deterministic_coordinator.py",
        "backend/automl/v6/data_transformation_pipeline.py",
        "backend/automl/v6/preprocessing_executor.py",
        "backend/automl/v6/feature_programs.py",
        "backend/automl/v6/trial_authority.py",
        "backend/automl/v6/cgroup_executor.py",
        "backend/automl/v6/stage2_execution_contract.py",
        "backend/automl/v6/stage2_worker_child.py",
        "backend/automl/v6/stage2_fit_accounting.py",
        "backend/automl/v6/stage2_native_supervisor.py",
        "backend/automl/v6/stage2_supervisor_gate.py",
    }
    if not isinstance(manifest, dict) or len(manifest) < 576 or not required.issubset(manifest):
        raise Stage2PlanError("Stage 2 source manifest is incomplete")
    for rel, expected in manifest.items():
        path = Path(rel)
        target = root / path
        if path.is_absolute() or ".." in path.parts or target.is_symlink() or not target.is_file():
            raise Stage2PlanError("Unsafe source-manifest path")
        if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise Stage2PlanError(f"Stage 2 source drift: {rel}")
    if output_dir.is_symlink() or not output_dir.is_dir():
        raise Stage2PlanError("New run-scoped output directory is required")
    req = {
        "schema_version": "vixana.v6.stage2-worker-request/1",
        "stage2_plan": plan.to_dict(),
        "stage2_plan_digest": plan.digest,
        "candidate_digest": plan.candidate_digest,
        "proposal_digest": plan.candidate_digest,
        "fold_idx": plan.fold_idx,
        "environment_digest": plan.environment_digest,
        "source_root": str(root),
        "source_manifest_path": str(manifest_path.resolve()),
        "dependency_lock_path": str(Path(dependency_lock_path).resolve()),
        "output_artifact_path": str(output_dir / f"fold_{plan.fold_idx}_model.joblib"),
        "prediction_artifact_path": str(output_dir / f"fold_{plan.fold_idx}_predictions.json"),
        "learned_state_artifact_path": str(output_dir / f"fold_{plan.fold_idx}_learned_state.json"),
    }
    req["worker_request_digest"] = canonical_digest(req)
    return req


def execute_authorized(*, plans: Sequence[Stage2ExecutionPlan], source_root: Path,
                       source_manifest_path: Path, dependency_lock_path: Path, run_dir: Path,
                       cancellation_requested: Any = None) -> dict[str, Any]:
    """Future physical path.  Its first gate is closed in this candidate."""
    from .trial_authority import (
        AUTHORIZED_SCOPES, AUTHORIZED_STEP_IDS, AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT,
        MAX_EXPERIMENT_FITS_BY_STEP, STAGE2_AUTHORIZED_RUN_DIR, SyntheticTrialAuthority,
    )
    if (STAGE2_STEP_ID not in AUTHORIZED_STEP_IDS
            or STAGE2_SCOPE not in AUTHORIZED_SCOPES
            or STAGE2_STEP_ID not in AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT
            or MAX_EXPERIMENT_FITS_BY_STEP.get(STAGE2_STEP_ID) != MAX_STAGE2_ATTEMPTS):
        raise PermissionError("Stage 2 native execution is not separately authorized")
    if (STAGE2_AUTHORIZED_RUN_DIR is None
            or not Path(STAGE2_AUTHORIZED_RUN_DIR).is_absolute()
            or Path(STAGE2_AUTHORIZED_RUN_DIR) != Path(run_dir).absolute()):
        raise PermissionError("Stage 2 native run directory is not pinned by reviewed source")
    # Refuse before run creation, reservation or token issuance when the
    # independently reviewed supervisor-only signing identity is absent.
    if len(os.fsencode(str(run_dir / "stage2-gate-xxxxxxxxxxxx.sock"))) >= 108:
        raise PermissionError("Stage 2 pinned run path is too long for the pre-fit Unix socket")
    if len(plans) != MAX_STAGE2_ATTEMPTS or {p.fold_idx for p in plans} != {0, 1, 2}:
        raise Stage2PlanError("Stage 2 requires exactly three distinct committed folds")
    for plan in plans:
        validate_frozen_native_qualification_plan(plan)
    if len({p.candidate_digest for p in plans}) != 1 or len({p.source_manifest_sha256 for p in plans}) != 1:
        raise Stage2PlanError("Stage 2 folds must share one candidate and source")
    if run_dir.exists() or run_dir.is_symlink() or run_dir.parent.is_symlink():
        raise FileExistsError("Run-scoped authority/evidence directory must be new")
    from .stage2_supervisor_gate import load_supervisor_signing_key
    stage2_signing_key = load_supervisor_signing_key()
    run_dir.mkdir(parents=True, mode=0o700)
    os.chmod(run_dir, 0o700)
    journal = run_dir / "stage2_supervisor_events.jsonl"
    from .bounded_improvement_controller import (
        ExecutionIdentityBinding, RealTrialAuthorityAdapter, SupervisorChannelFactory,
    )
    from .cgroup_executor import check_host_safety_invariants, execute_native_worker_in_cgroup
    authority = SyntheticTrialAuthority(ledger_path=run_dir / "stage2_trial_ledger.json")
    factory = SupervisorChannelFactory()
    channel = factory.mint_channel("vixana.v6.cgroup-executor")
    adapter = RealTrialAuthorityAdapter(
        authority=authority, step_id=STAGE2_STEP_ID, scope=STAGE2_SCOPE,
        supervisor_factory=factory, journal_path=run_dir / "stage2_lifecycle_journal.jsonl",
    )
    attempted = 0
    completions: list[dict[str, Any]] = []
    started = time.monotonic()
    try:
        for plan in sorted(plans, key=lambda p: p.fold_idx):
            if cancellation_requested is not None and cancellation_requested.is_set():
                raise RuntimeError("Stage 2 cancellation before token issuance")
            if time.monotonic() - started > 120.0:
                raise TimeoutError("Stage 2 total deadline reached")
            check_host_safety_invariants(require_psi=True)
            request = prepare_worker_request(
                plan, source_root=source_root,
                source_manifest_path=source_manifest_path,
                dependency_lock_path=dependency_lock_path, output_dir=run_dir,
            )
            digest = request["worker_request_digest"]
            binding = ExecutionIdentityBinding.create(
                proposal_digest=plan.candidate_digest,
                executable_candidate_digest=plan.candidate_digest,
                learner_id=plan.candidate["learner_id"],
                hyperparameters=plan.candidate["hyperparameters"],
                seed=int(plan.candidate["seed"]) + plan.fold_idx,
                feature_program_digest=plan.candidate.get("feature_program_digest", ""),
                preprocessing_recipe_digest=plan.preprocessing_program_digest,
                fixture_id=plan.fixture_id,
                content_commitment=plan.content_commitment,
                split_digest=plan.split_digest,
                environment_digest=plan.environment_digest,
                step_id=STAGE2_STEP_ID,
                worker_request_digest=digest,
                fold_idx=plan.fold_idx,
                task_type=plan.candidate["task_type"],
            )
            adapter.register_execution_binding(binding)
            _append_durable(journal, {
                "event": "PLAN_COMMITTED", "fold_idx": plan.fold_idx,
                "plan_digest": plan.digest, "request_digest": digest,
                "binding_digest": binding.binding_digest,
                "planned_fit_operations": plan.planned_fit_operations,
            })
            # A durable reservation precedes minting. A crash in issue_token or
            # between mint and TOKEN_ISSUED consumes the slot conservatively.
            _append_durable(journal, {
                "event": "ISSUE_SLOT_RESERVED", "fold_idx": plan.fold_idx,
                "plan_digest": plan.digest, "request_digest": digest,
                "reserved_slot": plan.fold_idx + 1,
            })
            token = authority.issue_token(
                trial_id=f"stage2_{uuid.uuid4().hex}", fixture_id=plan.fixture_id,
                content_commitment=plan.content_commitment, split_digest=plan.split_digest,
                candidate_digest=plan.candidate_digest,
                authorized_learner_id=plan.candidate["learner_id"],
                fold_idx=plan.fold_idx, worker_request_digest=digest,
                feature_program_digest=plan.candidate.get("feature_program_digest", ""),
                environment_digest=plan.environment_digest,
                step_id=STAGE2_STEP_ID, scope=STAGE2_SCOPE,
                max_worker_memory_bytes=plan.memory_max_bytes,
                aggregate_memory_ceiling_bytes=plan.aggregate_ceiling_bytes,
                deadline_seconds=plan.deadline_seconds, max_fits=1,
            )
            _append_durable(journal, {
                "event": "TOKEN_ISSUED", "fold_idx": plan.fold_idx,
                "token_id": token.token_id, "request_digest": digest,
            })
            request["authorization_token"] = token.to_dict()
            req_path = run_dir / f"fold_{plan.fold_idx}_request.json"
            resp_path = run_dir / f"fold_{plan.fold_idx}_response.json"
            fd = os.open(req_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(request, stream, sort_keys=True, allow_nan=False)
                stream.flush(); os.fsync(stream.fileno())
            authority.validate_and_consume(
                token, trial_id=token.trial_id, fixture_id=plan.fixture_id,
                content_commitment=plan.content_commitment,
                split_digest=plan.split_digest,
                candidate_digest=plan.candidate_digest,
                learner_id=plan.candidate["learner_id"],
                environment_digest=plan.environment_digest,
                fold_idx=plan.fold_idx, worker_request_digest=digest,
                feature_program_digest=plan.candidate.get("feature_program_digest", ""),
            )
            attempted += 1  # Charge the whole declared vector even after crash.
            _append_durable(journal, {
                "event": "ATTEMPT_CHARGED", "fold_idx": plan.fold_idx,
                "token_id": token.token_id,
                "charged_fit_operations": plan.planned_fit_operations,
            })
            if cancellation_requested is not None and cancellation_requested.is_set():
                raise RuntimeError("Stage 2 cancellation after token consumption; attempt retained")
            result = execute_native_worker_in_cgroup(
                unit_name=f"vixana-stage2-{uuid.uuid4().hex[:12]}.scope",
                request_path=req_path, response_path=resp_path,
                repo_root=source_root, memory_max_bytes=plan.memory_max_bytes,
                aggregate_ceiling_bytes=plan.aggregate_ceiling_bytes,
                deadline_seconds=plan.deadline_seconds,
                thread_limit=plan.thread_limit, expected_worker_request_digest=digest,
                token_id=token.token_id, candidate_digest=plan.candidate_digest,
                fold_idx=plan.fold_idx, binding_digest=binding.binding_digest,
                supervisor_channel=channel, authority_adapter=adapter,
                worker_module="backend.automl.v6.stage2_worker_child",
                cancellation_event=cancellation_requested,
                stage2_signing_key=stage2_signing_key,
            )
            pred_path = Path(result["prediction_artifact_path"])
            if pred_path != Path(request["prediction_artifact_path"]) or pred_path.is_symlink():
                raise Stage2PlanError("Prediction artifact escaped committed output path")
            pred_bytes = pred_path.read_bytes()
            state_path = run_dir / f"fold_{plan.fold_idx}_learned_state.json"
            if state_path.is_symlink() or not state_path.is_file():
                raise Stage2PlanError("Missing or symlinked learned-state evidence")
            state_bytes = state_path.read_bytes()
            completion = result["worker_response"]["stage2_completion"]
            verify_stage2_completion(plan, completion, pred_bytes, state_bytes)
            model_path = Path(request["output_artifact_path"])
            if model_path.is_symlink() or not model_path.is_file():
                raise Stage2PlanError("Missing or symlinked fitted-model artifact")
            model_sha = hashlib.sha256(model_path.read_bytes()).hexdigest()
            if completion.get("model_sha256") != model_sha:
                raise Stage2PlanError("Fitted-model artifact bytes differ from worker completion")
            completions.append({
                "fold_idx": plan.fold_idx, "plan_digest": plan.digest,
                "token_id": token.token_id,
                "supervisor_launch_digest": result["supervisor_launch_digest"],
                "supervisor_completion_digest": result["supervisor_completion_digest"],
                "worker_receipt_digest": result["worker_receipt_digest"],
                "prediction_sha256": hashlib.sha256(pred_bytes).hexdigest(),
                "learned_state_sha256": hashlib.sha256(state_bytes).hexdigest(),
                "model_sha256": model_sha,
                "completion": completion,
            })
            _append_durable(journal, {"event": "FOLD_VERIFIED", "completion": completions[-1]})
        if attempted != MAX_STAGE2_ATTEMPTS or len(completions) != attempted:
            raise RuntimeError("Stage 2 attempt/completion conservation failed")
        from .trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
        fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(plans[0].fixture_id)
        dev_rows = tuple(fixture.outer_split_manifest["development"])
        row_index = {row_id: i for i, row_id in enumerate(fixture.row_ids)}
        oof: dict[str, str] = {}
        for plan in plans:
            pred_path = run_dir / f"fold_{plan.fold_idx}_predictions.json"
            payload = json.loads(pred_path.read_bytes())
            for row_id, label in zip(payload["val_row_ids"], payload["y_pred"]):
                if row_id in oof:
                    raise Stage2PlanError("Duplicate OOF row across completed folds")
                oof[row_id] = label
        if set(oof) != set(dev_rows) or len(oof) != len(dev_rows):
            raise Stage2PlanError("Native OOF predictions do not cover development rows exactly")
        targets = {row_id: str(fixture.dataset_records[fixture.target_column][row_index[row_id]]) for row_id in dev_rows}
        recalls = [
            sum(oof[row_id] == cls for row_id in dev_rows if targets[row_id] == cls)
            / sum(targets[row_id] == cls for row_id in dev_rows)
            for cls in plans[0].class_order
        ]
        result = {
            "schema_version": "vixana.v6.stage2-native-run/1",
            "status": "COMPLETE",
            "attempts_charged": attempted,
            "genuine_tokens_consumed": len(authority.consumed_tokens),
            "oof_rows": len(oof),
            "independent_balanced_accuracy": sum(recalls) / len(recalls),
            "folds": completions,
        }
        _append_durable(journal, {"event": "RUN_COMPLETE", "result_digest": canonical_digest(result)})
        return result
    except BaseException as exc:
        _append_durable(journal, {
            "event": "RUN_FAILED_CONSERVATIVE", "attempts_charged": attempted,
            "completed_folds": len(completions), "reason": type(exc).__name__,
        })
        raise


def recover_stage2_run(run_dir: Path) -> dict[str, Any]:
    """Read-only conservative recovery; never retries or mints a replacement token."""
    directory = Path(run_dir)
    ledger_path = directory / "stage2_trial_ledger.json"
    journal_path = directory / "stage2_supervisor_events.jsonl"
    if directory.is_symlink() or ledger_path.is_symlink() or journal_path.is_symlink():
        raise Stage2PlanError("Recovery refuses symlinked run evidence")
    if not ledger_path.is_file() or not journal_path.is_file():
        raise Stage2PlanError("Recovery requires both durable authority ledger and supervisor journal")
    ledger = json.loads(ledger_path.read_text())
    if not isinstance(ledger, dict) or not isinstance(ledger.get("consumed"), list):
        raise Stage2PlanError("Durable authority ledger has invalid schema")
    events = [json.loads(line) for line in journal_path.read_text().splitlines() if line]
    plans = {int(event["fold_idx"]): event for event in events if event.get("event") == "PLAN_COMMITTED"}
    reservations = [event for event in events if event.get("event") == "ISSUE_SLOT_RESERVED"]
    reserved_folds = [int(event["fold_idx"]) for event in reservations]
    if (len(reservations) > MAX_STAGE2_ATTEMPTS or len(set(reserved_folds)) != len(reserved_folds)
            or any(fold not in (0, 1, 2) for fold in reserved_folds)):
        raise Stage2PlanError("Recovered issue-slot reservations exceed or duplicate Stage 2 ceiling")
    consumed = [row for row in ledger["consumed"] if row.get("step_id") == STAGE2_STEP_ID]
    if len(consumed) > MAX_STAGE2_ATTEMPTS:
        raise Stage2PlanError("Recovered authority ledger exceeds Stage 2 attempt ceiling")
    token_ids = [row.get("token_id") for row in consumed]
    folds = [row.get("fold_idx") for row in consumed]
    if len(set(token_ids)) != len(token_ids) or len(set(folds)) != len(folds):
        raise Stage2PlanError("Recovered ledger contains duplicate token or fold")
    verified_folds = {int(event["completion"]["fold_idx"]) for event in events
                      if event.get("event") == "FOLD_VERIFIED"}
    charged = []
    for row in consumed:
        fold_idx = int(row["fold_idx"])
        declaration = plans.get(fold_idx)
        charged.append({
            "fold_idx": fold_idx,
            "token_id": row["token_id"],
            "plan_digest": declaration.get("plan_digest") if declaration else None,
            "charged_fit_operations": declaration.get("planned_fit_operations") if declaration else "UNKNOWN_FULL_ATTEMPT",
            "completion_verified": fold_idx in verified_folds,
        })
    unconsumed_reserved = [fold for fold in reserved_folds if fold not in set(folds)]
    return {
        "schema_version": "vixana.v6.stage2-recovery/1",
        "status": "COMPLETE" if len(charged) == MAX_STAGE2_ATTEMPTS and len(verified_folds) == MAX_STAGE2_ATTEMPTS else "INCOMPLETE_NO_RETRY",
        "attempts_charged": len(charged),
        "issue_slots_reserved": len(reservations),
        "unconsumed_reserved_folds": unconsumed_reserved,
        "charged": charged,
        "remaining_authorized_retries": 0,
    }
