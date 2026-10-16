"""Stage 2 adversarial tests; every path is explicitly non-fitting."""

from dataclasses import replace
import hashlib
import json

import pytest

from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.cgroup_executor import execute_native_worker_in_cgroup, verify_native_scope_observation
from backend.automl.v6.contracts import FeatureValueType, MetricDirection, TaskType
from backend.automl.v6.data_transformation_pipeline import FeatureViewSpec
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator, DeterministicCoordinatorConfig,
    FittingExecutionDisabledError,
)
from backend.automl.v6.feature_programs import (
    ColumnBinding, FeatureAdmissionAuthority, FeatureProgram, FeatureSchema, ProgramNode,
)
from backend.automl.v6.gate4_policies import FeatureGrammarPolicy
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.preprocessing_programs import OperatorInvocation, PreprocessingProgram
from backend.automl.v6.preprocessing_search import SurvivorRecipeDescriptor
from backend.automl.v6.stage2_execution_contract import (
    STAGE2_STEP_ID, Stage2PlanError, build_stage2_plan,
    decode_feature_view, planned_operation_vector, validate_stage2_plan,
    verify_stage2_completion, verify_stage2_learned_state,
)
from backend.automl.v6.stage2_no_fit_supervisor import Stage2NoFitSupervisor, verify_no_fit_sentinel
from backend.automl.v6.stage2_native_supervisor import (
    FROZEN_NATIVE_CANDIDATE_DIGEST, FROZEN_NATIVE_RECIPE_DIGEST,
    FROZEN_NATIVE_FEATURE_VIEW_DIGEST, execute_authorized, recover_stage2_run,
)
from backend.automl.v6.stage2_fit_accounting import FitOperationAccountant
from backend.automl.v6.stage2_worker_child import verify_stage2_worker_request, verify_stage2_no_fit_request
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


def _parts():
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1")
    program = PreprocessingProgram(
        "stage2_fixed_mixed_recipe_v1",
        numeric_branch=(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN"),),
        categorical_branch=(OperatorInvocation("CATEGORICAL_ORDINAL"),),
    )
    view = FeatureViewSpec("raw_baseline", True)
    candidate = ModelCandidate(
        candidate_id="stage2_fixed_logistic_v1", learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0, "max_iter": 200, "solver": "lbfgs"},
        preprocessing_recipe_digest=program.digest, seed=42,
    )
    return fixture, program, view, candidate


def _plan(fold_idx=0):
    fixture, program, view, candidate = _parts()
    coordinator = DeterministicAutoMLCoordinator(
        DeterministicCoordinatorConfig(step_id=STAGE2_STEP_ID, max_fits=0)
    )
    return coordinator.prepare_stage2_execution_plan(
        fixture_id=fixture.fixture_id, fold_idx=fold_idx,
        candidate=candidate, program=program, feature_view=view,
        environment_digest="e" * 64, source_manifest_sha256="s" * 64,
    )


def test_alternate_native_entrypoints_reject_valid_but_unfrozen_plan_before_authority(tmp_path):
    fixture, program, view, candidate = _parts()
    changed_candidate = replace(candidate, hyperparameters={
        "C": 1.0, "max_iter": 201, "solver": "lbfgs",
    })
    plan = build_stage2_plan(
        fixture_id=fixture.fixture_id, fold_idx=0, candidate=changed_candidate,
        program=program, feature_view=view,
        environment_digest="e" * 64, source_manifest_sha256="s" * 64,
    )
    assert plan.candidate_digest != FROZEN_NATIVE_CANDIDATE_DIGEST
    validate_stage2_plan(plan)  # Structurally valid for no-fitting planning.
    request = {
        "schema_version": "vixana.v6.stage2-worker-request/1",
        "stage2_plan": plan.to_dict(), "stage2_plan_digest": plan.digest,
        "candidate_digest": plan.candidate_digest,
        "proposal_digest": plan.candidate_digest,
        "fold_idx": plan.fold_idx,
        "environment_digest": plan.environment_digest,
    }
    request["worker_request_digest"] = canonical_digest(request)
    with pytest.raises(Stage2PlanError, match="frozen"):
        verify_stage2_worker_request(request)
    request_path = tmp_path / "request.json"
    request_path.write_text(json.dumps(request))
    with pytest.raises(Stage2PlanError, match="frozen"):
        execute_native_worker_in_cgroup(
            unit_name="stage2-no-launch-test.scope", request_path=request_path,
            response_path=tmp_path / "response.json", repo_root=tmp_path,
            worker_module="backend.automl.v6.stage2_worker_child",
        )
    assert not (tmp_path / "response.json").exists()


def test_native_receipt_cannot_claim_completion_without_observed_scope(tmp_path):
    evidence = dict(scope_path=None, worker_peak_bytes=0,
                    worker_pids_peak=0, memory_events={}, cpu_stat={})
    with pytest.raises(RuntimeError, match="telemetry missing"):
        verify_native_scope_observation(**evidence)
    evidence.update(scope_path=tmp_path, worker_peak_bytes=4096,
                    worker_pids_peak=1, memory_events={"oom": 0, "oom_kill": 0},
                    cpu_stat={"usage_usec": 1})
    verify_native_scope_observation(**evidence)  # Simulated counters only.
    with pytest.raises(RuntimeError, match="OOM"):
        verify_native_scope_observation(**{**evidence, "memory_events": {"oom": 1}})


def test_coordinator_commits_complete_plan_without_fit():
    plans = [_plan(i) for i in range(3)]
    assert [p.fold_idx for p in plans] == [0, 1, 2]
    assert all(len(p.train_row_ids) == 80 and len(p.val_row_ids) == 40 for p in plans)
    assert len(set(row for p in plans for row in p.val_row_ids)) == 120
    assert plans[0].planned_fit_operations == {
        "pipeline_fit": 1, "preprocessing_state_stage": 2,
        "feature_state_stage": 0, "sklearn_preprocessor_fit": 0, "estimator_fit": 1,
    }
    assert (plans[0].candidate_digest, plans[0].preprocessing_program_digest,
            plans[0].feature_view_digest) == (
        FROZEN_NATIVE_CANDIDATE_DIGEST, FROZEN_NATIVE_RECIPE_DIGEST,
        FROZEN_NATIVE_FEATURE_VIEW_DIGEST,
    )


@pytest.mark.parametrize("field,value", [
    ("candidate_digest", "0" * 64),
    ("preprocessing_program_digest", "0" * 64),
    ("content_commitment", "0" * 64),
    ("split_digest", "0" * 64),
    ("fold_digest", "0" * 64),
    ("class_order", ("1", "0")),
    ("memory_max_bytes", 193 * 1024 * 1024),
    ("planned_fit_operations", {"pipeline_fit": 1, "preprocessing_state_stage": 1,
                                "feature_state_stage": 0, "sklearn_preprocessor_fit": 0, "estimator_fit": 1}),
])
def test_plan_tampering_fails_before_any_learned_operation(field, value):
    with pytest.raises((Stage2PlanError, ValueError)):
        validate_stage2_plan(replace(_plan(), **{field: value}))


def test_duplicate_and_moved_rows_rejected():
    plan = _plan()
    with pytest.raises(Stage2PlanError):
        validate_stage2_plan(replace(plan, val_row_ids=(plan.val_row_ids[0],) + plan.val_row_ids[:-1]))
    with pytest.raises(Stage2PlanError):
        validate_stage2_plan(replace(plan, train_row_ids=plan.train_row_ids[1:] + plan.val_row_ids[:1]))


def test_recipe_content_swap_rejected():
    plan = _plan()
    changed = dict(plan.preprocessing_program)
    changed["program_id"] = "substitute"
    with pytest.raises(Stage2PlanError):
        validate_stage2_plan(replace(plan, preprocessing_program=changed))


def test_fitted_feature_operator_count_is_separate_from_pipeline_fit():
    fixture, program, _, candidate = _parts()
    schema = FeatureSchema(
        "stage2_feature_schema", (ColumnBinding("cat_1", FeatureValueType.CATEGORICAL, cardinality=3),),
        fixture.content_commitment,
    )
    feature = FeatureProgram(
        program_id="stage2_frequency", grammar_version="vixana.feature-program/1.0",
        input_columns=("cat_1",),
        nodes=(ProgramNode("freq", "FREQUENCY_TIER", ("column:cat_1",), FeatureValueType.NUMERIC),),
        output_node_id="freq", origin=Origin.DETERMINISTIC,
    )
    authority = FeatureAdmissionAuthority(FeatureGrammarPolicy())
    compiled = authority.compile(feature, schema, authority.admit(feature, schema))
    view = FeatureViewSpec("frequency", False, feature, schema, compiled)
    decoded = decode_feature_view(to_primitive(view))
    assert decoded.digest == view.digest
    assert planned_operation_vector(program, view)["feature_state_stage"] == 1
    engineered_candidate = replace(candidate, feature_program_digest=feature.digest)
    plan = build_stage2_plan(
        fixture_id=fixture.fixture_id, fold_idx=0, candidate=engineered_candidate,
        program=program, feature_view=view,
        environment_digest="e" * 64, source_manifest_sha256="s" * 64,
    )
    assert plan.planned_fit_operations["feature_state_stage"] == 1


def test_global_sklearn_fit_has_its_own_counter():
    _, program, view, _ = _parts()
    changed = replace(program, global_transforms=(OperatorInvocation("PCA_VAR_95"),))
    vector = planned_operation_vector(changed, view)
    assert vector["pipeline_fit"] == 1
    assert vector["preprocessing_state_stage"] == 3
    assert vector["sklearn_preprocessor_fit"] == 1
    assert vector["estimator_fit"] == 1


def test_simulated_supervisor_accepts_plan_and_refuses_replay(tmp_path):
    plan = _plan()
    supervisor = Stage2NoFitSupervisor(tmp_path / "events.jsonl")
    decision = supervisor.decide(plan)
    receipt, pred_bytes = supervisor.run_sentinel(plan, decision)
    verify_no_fit_sentinel(plan, decision, receipt, pred_bytes)
    assert decision["authority_kind"] == "SIMULATED_NO_FIT_TEST_AUTHORITY"
    assert not receipt["model_fitted"] and not receipt["native_worker_launched"]
    with pytest.raises(Stage2PlanError, match="replay"):
        supervisor.decide(plan)
    with pytest.raises(Stage2PlanError, match="replay"):
        Stage2NoFitSupervisor(tmp_path / "events.jsonl").decide(plan)


def test_sentinel_prediction_and_class_corruption_rejected(tmp_path):
    plan = _plan()
    supervisor = Stage2NoFitSupervisor(tmp_path / "events.jsonl")
    decision = supervisor.decide(plan)
    receipt, pred_bytes = supervisor.run_sentinel(plan, decision)
    with pytest.raises(Stage2PlanError):
        verify_no_fit_sentinel(plan, decision, receipt, pred_bytes + b" ")
    bad_receipt = dict(receipt)
    bad_receipt["class_order"] = ["1", "0"]
    with pytest.raises(Stage2PlanError):
        verify_no_fit_sentinel(plan, decision, bad_receipt, pred_bytes)


def test_mock_physical_completion_requires_byte_and_state_binding():
    plan = _plan()
    from backend.automl.v6.lineage import RowSetIdentity
    state = {
        "schema_version": "vixana.v6.stage2-learned-state-evidence/1",
        "feature_view_digest": plan.feature_view_digest,
        "training_partition_digest": plan.fold_digest,
        "search_membership_digest": RowSetIdentity.from_rows((*plan.train_row_ids, *plan.val_row_ids)).digest,
        "preprocessing": {"pipeline_digest": "p" * 64, "numeric": [], "categorical": [],
                          "global": [], "vocabularies": {}, "native_indices": [], "sparse": False},
        "feature_states": [],
    }
    state_bytes = json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
    state_digest = verify_stage2_learned_state(plan, state_bytes)
    payload = {
        "plan_digest": plan.digest, "val_row_ids": list(plan.val_row_ids),
        "class_order": ["0", "1"],
        "fitted_state_digest": state_digest,
        "y_pred": ["0"] * 40, "y_proba": [[0.5, 0.5]] * 40,
    }
    raw = json.dumps(payload).encode()
    completion = {
        "schema_version": "vixana.v6.stage2-completion-evidence/1",
        "execution_kind": "PHYSICAL_FIT", "plan_digest": plan.digest,
        "prediction_sha256": hashlib.sha256(raw).hexdigest(),
        "fitted_state_digest": state_digest,
        "learned_state_sha256": hashlib.sha256(state_bytes).hexdigest(),
        "fit_operations": plan.planned_fit_operations,
    }
    verify_stage2_completion(plan, completion, raw, state_bytes)
    with pytest.raises(Stage2PlanError):
        verify_stage2_completion(plan, completion, raw + b" ", state_bytes)
    with pytest.raises(Stage2PlanError):
        verify_stage2_completion(plan, {**completion, "fitted_state_digest": "a" * 64}, raw, state_bytes)
    with pytest.raises(Stage2PlanError):
        verify_stage2_completion(plan, completion, raw, state_bytes + b" ")
    swapped = dict(payload)
    swapped["y_proba"] = [[0.4, 0.6]] + swapped["y_proba"][1:]
    swapped_raw = json.dumps(swapped).encode()
    with pytest.raises(Stage2PlanError):
        verify_stage2_completion(plan, {**completion, "prediction_sha256": hashlib.sha256(swapped_raw).hexdigest()}, swapped_raw, state_bytes)


def test_native_supervisor_and_child_deny_before_token_or_fit(tmp_path):
    plan = _plan()
    with pytest.raises(PermissionError, match="not separately authorized"):
        execute_authorized(plans=(_plan(0), _plan(1), _plan(2)),
                           source_root=tmp_path, source_manifest_path=tmp_path / "manifest.json",
                           dependency_lock_path=tmp_path / "dependencies.json",
                           run_dir=tmp_path / "native")
    assert not (tmp_path / "native").exists()
    req = {
        "schema_version": "vixana.v6.stage2-worker-request/1",
        "stage2_plan": plan.to_dict(), "stage2_plan_digest": plan.digest,
        "candidate_digest": plan.candidate_digest, "fold_idx": plan.fold_idx,
        "environment_digest": plan.environment_digest,
    }
    req["worker_request_digest"] = canonical_digest(req)
    with pytest.raises(PermissionError, match="inactive"):
        verify_stage2_worker_request(req)


def test_historical_bridge_denies_before_preprocessing_fit():
    _, program, _, candidate = _parts()
    survivor = SurvivorRecipeDescriptor(
        candidate_id="recipe", program_digest=program.digest, program=program,
        champion_for_probe_families=("linear",), best_probe_id="p1",
        best_metric_value=None, selection_reason="fixed", empirical_evaluation_status="PLANNED",
    )
    coordinator = DeterministicAutoMLCoordinator(
        DeterministicCoordinatorConfig(trial_execution_tokens={}, step_id="VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1")
    )
    with pytest.raises(FittingExecutionDisabledError, match="before learned preprocessing"):
        coordinator._execute_candidate_via_worker_bridge(
            cand=candidate, survivor=survivor, dev_data={}, dev_row_ids=(), dev_targets=(),
            inner_folds=(), task_type=TaskType.BINARY, metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE, class_labels=("0", "1"),
            source_hash="a" * 64, split_digest="b" * 64, environment_digest="c" * 64,
        )


def test_operation_vector_refuses_unplanned_primitive_fit():
    limits = _plan().planned_fit_operations
    accountant = FitOperationAccountant(limits)
    accountant.before("pipeline_fit", "fold0")
    for i in range(limits["preprocessing_state_stage"]):
        accountant.before("preprocessing_state_stage", f"stage{i}")
    with pytest.raises(PermissionError, match="budget exceeded"):
        accountant.before("preprocessing_state_stage", "extra")
    assert accountant.observed["estimator_fit"] == 0


def test_no_fit_worker_boundary_authenticates_pre_dispatch_request():
    plan = _plan()
    req = {
        "schema_version": "vixana.v6.stage2-worker-request/1",
        "stage2_plan": plan.to_dict(), "stage2_plan_digest": plan.digest,
        "candidate_digest": plan.candidate_digest, "fold_idx": plan.fold_idx,
        "environment_digest": plan.environment_digest,
    }
    req["worker_request_digest"] = canonical_digest(req)
    assert verify_stage2_no_fit_request(req).digest == plan.digest
    with pytest.raises(Stage2PlanError, match="digest"):
        verify_stage2_no_fit_request({**req, "fold_idx": 1})
    with pytest.raises(Stage2PlanError):
        verify_stage2_no_fit_request({**req, "authorization_token": {"test": True}})


def test_supervisor_journal_failure_does_not_admit_or_fit(tmp_path, monkeypatch):
    supervisor = Stage2NoFitSupervisor(tmp_path / "events.jsonl")
    def fail(_):
        raise OSError("synthetic journal write failure")
    monkeypatch.setattr(supervisor, "_append", fail)
    with pytest.raises(OSError, match="journal"):
        supervisor.decide(_plan())
    assert supervisor._seen == set()


def test_recovery_conservatively_charges_consumed_token_without_completion(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    token_id = "synthetic_record_only"
    (run_dir / "stage2_trial_ledger.json").write_text(json.dumps({"consumed": [{
        "step_id": STAGE2_STEP_ID, "fold_idx": 0, "token_id": token_id,
    }]}))
    (run_dir / "stage2_supervisor_events.jsonl").write_text(json.dumps({
        "event": "PLAN_COMMITTED", "fold_idx": 0, "plan_digest": _plan().digest,
        "planned_fit_operations": _plan().planned_fit_operations,
    }) + "\n")
    result = recover_stage2_run(run_dir)
    assert result["status"] == "INCOMPLETE_NO_RETRY"
    assert result["attempts_charged"] == 1
    assert result["charged"][0]["completion_verified"] is False
    assert result["remaining_authorized_retries"] == 0


def test_recovery_rejects_duplicate_fold_consumption(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "stage2_trial_ledger.json").write_text(json.dumps({"consumed": [
        {"step_id": STAGE2_STEP_ID, "fold_idx": 0, "token_id": "a"},
        {"step_id": STAGE2_STEP_ID, "fold_idx": 0, "token_id": "b"},
    ]}))
    (run_dir / "stage2_supervisor_events.jsonl").write_text("{}\n")
    with pytest.raises(Stage2PlanError, match="duplicate"):
        recover_stage2_run(run_dir)


def test_recovery_keeps_issue_slot_after_synthetic_mint_crash(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "stage2_trial_ledger.json").write_text(json.dumps({"consumed": []}))
    (run_dir / "stage2_supervisor_events.jsonl").write_text(json.dumps({
        "event": "ISSUE_SLOT_RESERVED", "fold_idx": 0,
        "plan_digest": _plan().digest, "reserved_slot": 1,
    }) + "\n")
    result = recover_stage2_run(run_dir)
    assert result["status"] == "INCOMPLETE_NO_RETRY"
    assert result["issue_slots_reserved"] == 1
    assert result["unconsumed_reserved_folds"] == [0]
    assert result["remaining_authorized_retries"] == 0


def test_recovery_rejects_duplicate_issue_reservation(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "stage2_trial_ledger.json").write_text(json.dumps({"consumed": []}))
    event = json.dumps({"event": "ISSUE_SLOT_RESERVED", "fold_idx": 0}) + "\n"
    (run_dir / "stage2_supervisor_events.jsonl").write_text(event + event)
    with pytest.raises(Stage2PlanError, match="reservations"):
        recover_stage2_run(run_dir)
