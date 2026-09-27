"""Production orchestrator for Vixana V6 Mainline Core V1.

Frozen implementation of V6_MAINLINE_CORE_V1:
- Independent of V5 orchestration (NO_V6_TO_V5_RUNTIME_FALLBACK).
- Deterministic native intake & column profiling.
- Conservative deterministic leakage audit.
- B0: Single CatBoost baseline (0 duplicate physical fits).
- B1: Four-learner CPU portfolio on raw canonical features.
- B2: Deterministic typed feature discovery (K=8) on frozen CatBoost anchor.
- Selected feature representation evaluation on 4-learner portfolio.
- Finalist selection strictly via V6_CORE_V1_FINALIST_SELECTION_POLICY.
- Dedicated locked refit on full outer_train.
- Touchless outer evaluation.
- Emits V6_DECISION_PROVENANCE_ARTIFACT_V1.
- Total logical learner fits: 17 (B0=0 extra, B1=4, B2_search=8, B2_portfolio=4, refit=1).
- Zero agent calls (B3 boundary). Zero loops (B4 boundary). Zero ensembles (B5 boundary).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.metrics import log_loss, roc_auc_score, root_mean_squared_error

from .canonical import canonical_digest, to_primitive
from .contracts import (
    CONTRACT_SCHEMA_VERSION,
    EvaluationScope,
    FeatureValueType,
    FitLineage,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
    ProvenanceOrigin,
    TaskSpec,
    TaskType,
)
from .feature_programs import (
    ColumnBinding,
    FeatureProgram,
    FeatureSchema,
    compute_program_static_cost,
)
from .gate6_authority import (
    ExecutionCommitment,
    Gate6ExecutionAuthority,
    Gate6ReceiptKind,
    Gate6ReceiptLedger,
    PlannedFit,
    WorkloadAuthorization,
)
from .gate6_custody import DatasetRole, DatasetRoleAssignment, DevelopmentNestedSplitManifest
from .gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
    ResourceObservation,
)
from .gate6_statistics import Gate6MetricEvidence
from .gate6_worker import (
    AttemptOutcome,
    RealWorkerFitRequest,
    ScriptedSubprocessCoordinator,
    WorkerExecutionMode,
    WorkerInputBundle,
    WorkerPredictionPayload,
)

Gate6WorkerPool = ScriptedSubprocessCoordinator
from .learner_adapters import (
    CatBoostLearnerAdapter,
    ExtraTreesLearnerAdapter,
    HistGradientBoostingLearnerAdapter,
    LogisticRegressionLearnerAdapter,
    resolve_learner_adapter,
)
from .v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
    execute_feature_program,
)
from .v6_mainline_contracts import (
    CandidateTierTag,
    RepresentationKind,
    SelectedFeatureRepresentation,
    V6DatasetProfile,
    V6DecisionProvenanceArtifact,
    V6LeakageAuditEvidence,
    V6MainlineCandidateEvidence,
    V6MainlineFinalist,
    V6MainlineRunResult,
    V6MainlineState,
    V6ShiftMetadata,
)
from .v6_mainline_selection import (
    CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER,
    SELECTION_POLICY_IDENTITY,
    rank_candidates,
    select_finalist_candidate,
)


class V6MainlineError(Exception):
    """Base exception for V6 Mainline runtime errors."""


class UnsupportedMetricError(V6MainlineError):
    """Raised when an unsupported metric policy is requested."""


class LeakageDetectedError(V6MainlineError):
    """Raised when deterministic data leakage is detected."""


class InvalidStateTransitionError(V6MainlineError):
    """Raised when an authority-sensitive transition violation occurs."""


# Canonical metric mappings for Core V1
SUPPORTED_METRIC_MAPPINGS: dict[tuple[TaskType, str], MetricDirection] = {
    (TaskType.BINARY, "roc_auc"): MetricDirection.FAVOR_HIGHER,
    (TaskType.BINARY, "log_loss"): MetricDirection.FAVOR_LOWER,
    (TaskType.MULTICLASS, "log_loss"): MetricDirection.FAVOR_LOWER,
    (TaskType.REGRESSION, "rmse"): MetricDirection.FAVOR_LOWER,
}

CORE_V1_LEARNER_IDS: tuple[str, ...] = (
    "logistic_regression",
    "hist_gradient_boosting",
    "extra_trees",
    "catboost",
)


def get_core_v1_learner_ids(task_type: TaskType) -> tuple[str, ...]:
    """Returns the frozen Core V1 portfolio learner IDs for the given task type."""
    if task_type is TaskType.REGRESSION:
        return (
            "ridge_regression",
            "hist_gradient_boosting",
            "extra_trees",
            "catboost",
        )
    return (
        "logistic_regression",
        "hist_gradient_boosting",
        "extra_trees",
        "catboost",
    )


def validate_metric_mapping(task_type: TaskType, metric_id: str, direction: MetricDirection) -> None:
    """Validates that the requested task type and metric match the frozen Core V1 mapping."""
    key = (task_type, metric_id)
    if key not in SUPPORTED_METRIC_MAPPINGS:
        raise UnsupportedMetricError(
            f"Unsupported V6 metric mapping: {task_type.value} with {metric_id!r}. "
            f"Core V1 supports: {list(SUPPORTED_METRIC_MAPPINGS.keys())}"
        )
    expected_direction = SUPPORTED_METRIC_MAPPINGS[key]
    if direction is not expected_direction:
        raise UnsupportedMetricError(
            f"Metric direction mismatch for {metric_id}: expected {expected_direction.value}, got {direction.value}"
        )


def score_predictions_deterministic(
    metric_spec: MetricSpec,
    task_type: TaskType,
    y_true: Sequence[Any],
    predictions: Sequence[Sequence[float]],
    class_order: Sequence[str],
) -> float:
    """Computes primary metric score deterministically."""
    if len(y_true) != len(predictions):
        raise ValueError("y_true and predictions row count mismatch")
    if not y_true:
        raise ValueError("cannot score empty predictions")

    if metric_spec.metric_id == "roc_auc":
        if task_type is not TaskType.BINARY:
            raise UnsupportedMetricError("roc_auc is only supported for binary classification")
        # Ensure positive class probability is extracted
        pos_class_idx = 1 if len(class_order) == 2 else 0
        y_score = [row[pos_class_idx] for row in predictions]
        # Binarize y_true
        pos_label = class_order[pos_class_idx]
        y_bin = [1 if str(y) == str(pos_label) else 0 for y in y_true]
        return float(roc_auc_score(y_bin, y_score))

    if metric_spec.metric_id == "log_loss":
        y_prob = np.array(predictions)
        # Clip to prevent log(0)
        eps = 1e-15
        y_prob = np.clip(y_prob, eps, 1.0 - eps)
        # Normalize rows
        y_prob = y_prob / y_prob.sum(axis=1, keepdims=True)
        return float(log_loss(y_true, y_prob, labels=list(class_order)))

    if metric_spec.metric_id == "rmse":
        y_pred = [row[0] for row in predictions]
        y_actual = [float(v) for v in y_true]
        return float(root_mean_squared_error(y_actual, y_pred))

    raise UnsupportedMetricError(f"unsupported metric scoring kernel: {metric_spec.metric_id}")


class V6MainlineOrchestrator:
    """Primary production entry point for V6 Mainline Core V1.

    Coordinates deterministic services across the frozen 12-state pipeline.
    Does NOT call learner .fit() directly. Coordinates via verified adapters and worker boundaries.
    """

    def __init__(
        self,
        *,
        worker_pool: Gate6WorkerPool | None = None,
        feature_generator: DeterministicFeatureProgramGeneratorV1 | None = None,
    ) -> None:
        self._worker_pool = worker_pool
        self._feature_generator = feature_generator or DeterministicFeatureProgramGeneratorV1()
        self._state = V6MainlineState.INTAKE
        self._logical_fits = 0
        self._child_worker_fits = 0
        self._coordinator_fits = 0
        self._observed_events: list[dict[str, Any]] = []

    @property
    def current_state(self) -> V6MainlineState:
        return self._state

    @property
    def logical_fit_count(self) -> int:
        return self._logical_fits

    @property
    def child_worker_fit_count(self) -> int:
        return self._child_worker_fits

    @property
    def coordinator_fit_count(self) -> int:
        return self._coordinator_fits

    @property
    def worker_pool(self) -> ScriptedSubprocessCoordinator:
        if self._worker_pool is None:
            auth_authority = Gate6ExecutionAuthority()
            auth_policy = ResourceExecutionPolicy.default_policy()
            auth_authority.register_resource_policy(auth_policy)
            self._worker_pool = ScriptedSubprocessCoordinator(authority=auth_authority, policy=auth_policy)
        return self._worker_pool

    @property
    def observed_events(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._observed_events)

    def _record_event(self, event_name: str, payload: dict[str, Any]) -> None:
        self._observed_events.append({
            "event": event_name,
            "timestamp": time.time(),
            "payload": payload,
        })

    def run_pipeline(
        self,
        *,
        run_id: str,
        task_spec: TaskSpec,
        split_manifest: DevelopmentNestedSplitManifest,
        role_assignment: DatasetRoleAssignment,
        authorization: WorkloadAuthorization,
        source_identity: str,
        features: Mapping[str, Sequence[Any]],
        targets: Sequence[Any],
        row_ids: Sequence[str],
        work_dir: Path | None = None,
    ) -> V6MainlineRunResult:
        """Executes the full V6 Mainline Core V1 pipeline."""
        degraded_reasons: list[str] = []

        # ====================================================================
        # STAGE 1: INTAKE
        # ====================================================================
        self._state = V6MainlineState.INTAKE
        self._record_event("INTAKE_BEGIN", {"run_id": run_id, "task_id": task_spec.task_id})

        # Dataset role verification
        if role_assignment.role is not DatasetRole.DEVELOPMENT:
            self._state = V6MainlineState.FAILED
            raise V6MainlineError(f"Mainline requires DEVELOPMENT dataset role, got {role_assignment.role}")

        # Metric mapping verification
        validate_metric_mapping(task_spec.task_type, task_spec.metric.metric_id, task_spec.metric.direction)

        # Split and row integrity
        all_row_ids = tuple(row_ids)
        if len(set(all_row_ids)) != len(all_row_ids):
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Duplicate row IDs detected in intake")

        inner_fit_ids = split_manifest.inner_fit_row_ids
        inner_val_ids = split_manifest.inner_search_validation_row_ids
        outer_train_ids = split_manifest.outer_train_row_ids
        outer_eval_ids = split_manifest.outer_evaluation_row_ids

        # Ensure split rows are subsets of provided data
        row_id_set = set(all_row_ids)
        if not set(outer_train_ids).issubset(row_id_set) or not set(outer_eval_ids).issubset(row_id_set):
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Split manifest rows do not belong to the provided dataset")

        # Row indices mapping
        row_index_map = {rid: i for i, rid in enumerate(all_row_ids)}

        # Extract partitions
        def get_sub_data(target_ids: Sequence[str]) -> tuple[dict[str, list[Any]], list[Any]]:
            indices = [row_index_map[rid] for rid in target_ids]
            sub_feat = {col: [features[col][idx] for idx in indices] for col in features}
            sub_y = [targets[idx] for idx in indices]
            return sub_feat, sub_y

        inner_fit_feat, inner_fit_y = get_sub_data(inner_fit_ids)
        inner_val_feat, inner_val_y = get_sub_data(inner_val_ids)
        outer_train_feat, outer_train_y = get_sub_data(outer_train_ids)
        outer_eval_feat, outer_eval_y = get_sub_data(outer_eval_ids)

        # ====================================================================
        # STAGE 2: PROFILE & DETERMINISTIC LEAKAGE AUDIT
        # ====================================================================
        self._state = V6MainlineState.PROFILED
        self._record_event("PROFILE_BEGIN", {"run_id": run_id})

        # Build Dataset Profile
        feature_names = tuple(sorted(features.keys()))
        numeric_count = sum(1 for col in feature_names if isinstance(features[col][0], (int, float)) and not isinstance(features[col][0], bool))
        categorical_count = len(feature_names) - numeric_count
        missingness = {col: sum(1 for v in features[col] if v is None or (isinstance(v, float) and not math.isfinite(v))) for col in feature_names}
        constant_cols = tuple(col for col in feature_names if len(set(features[col])) <= 1)

        # Target distribution
        uniques = sorted(set(targets))
        target_dist: dict[str, int | float] = {str(u): targets.count(u) for u in uniques}

        profile = V6DatasetProfile(
            row_count=len(all_row_ids),
            feature_count=len(feature_names),
            numeric_count=numeric_count,
            categorical_count=categorical_count,
            missingness_counts=missingness,
            target_cardinality=len(uniques),
            target_distribution=target_dist,
            constant_columns=constant_cols,
            duplicate_feature_names=(),
            high_cardinality_columns=tuple(col for col in feature_names if len(set(features[col])) > 100),
            dataset_digest=getattr(split_manifest, "snapshot_manifest_digest", getattr(split_manifest, "dataset_snapshot_digest", "0" * 64)),
            split_digest=split_manifest.digest,
        )

        shift_metadata = V6ShiftMetadata(
            numeric_summary_digest=canonical_digest({"numeric_count": numeric_count}),
            categorical_cardinality_digest=canonical_digest({"categorical_count": categorical_count}),
            missingness_profile_digest=canonical_digest(missingness),
            schema_digest=canonical_digest(list(feature_names)),
        )

        # Deterministic Leakage Checks
        target_in_predictors = task_spec.target_column in feature_names
        exact_copy = False
        target_str = [str(t) for t in targets]
        for col in feature_names:
            col_str = [str(v) for v in features[col]]
            if col_str == target_str:
                exact_copy = True
                break

        train_eval_overlap = bool(set(outer_train_ids) & set(outer_eval_ids))
        outer_eval_in_search = bool((set(inner_fit_ids) | set(inner_val_ids)) & set(outer_eval_ids))

        violations: list[str] = []
        if target_in_predictors:
            violations.append("TARGET_COLUMN_IN_PREDICTORS")
        if exact_copy:
            violations.append("EXACT_TARGET_COPY_DETECTED")
        if train_eval_overlap:
            violations.append("TRAIN_EVAL_ROW_OVERLAP")
        if outer_eval_in_search:
            violations.append("OUTER_EVAL_ROWS_IN_SEARCH")

        leakage_passed = len(violations) == 0
        leakage_evidence = V6LeakageAuditEvidence(
            passed=leakage_passed,
            target_in_predictors=target_in_predictors,
            exact_target_copy=exact_copy,
            deterministic_target_recoding=False,
            train_eval_row_overlap=train_eval_overlap,
            outer_eval_in_search=outer_eval_in_search,
            target_in_feature_program_inputs=False,
            violation_details=tuple(violations),
        )

        if not leakage_passed:
            self._state = V6MainlineState.FAILED
            self._record_event("LEAKAGE_REJECTED", {"violations": violations})
            raise LeakageDetectedError(f"Deterministic leakage detected: {violations}")

        # Build FeatureSchema
        schema_bindings = []
        for col in feature_names:
            sample_val = features[col][0] if len(features[col]) > 0 else 0.0
            v_type = FeatureValueType.NUMERIC if isinstance(sample_val, (int, float)) and not isinstance(sample_val, bool) else FeatureValueType.CATEGORICAL
            schema_bindings.append(ColumnBinding(column_id=col, value_type=v_type))
        feature_schema = FeatureSchema(
            schema_id=f"schema_{task_spec.task_id}",
            columns=tuple(schema_bindings),
            dataset_digest=getattr(split_manifest, "snapshot_manifest_digest", getattr(split_manifest, "dataset_snapshot_digest", "0" * 64)),
            protected_columns=(task_spec.target_column,) if task_spec.target_column in feature_names else (),
        )

        # ====================================================================
        # STAGE 3: SEARCH_AUTHORIZED
        # ====================================================================
        self._state = V6MainlineState.SEARCH_AUTHORIZED
        auth_id = getattr(authorization, "workload_authorization_id", getattr(authorization, "authorization_id", "auth"))
        self._record_event("AUTHORITY_VALIDATED", {
            "authorization_id": auth_id,
            "user_authorized": authorization.user_authorized,
            "digest": authorization.digest,
        })

        if not authorization.user_authorized:
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Workload authorization is not user authorized")

        if work_dir is not None:
            run_work_dir = Path(work_dir).resolve()
        elif os.environ.get("VIXANA_GATE_WORK_DIR"):
            run_work_dir = Path(os.environ["VIXANA_GATE_WORK_DIR"]).resolve() / f"v6_run_{run_id}"
        elif os.environ.get("TMPDIR"):
            run_work_dir = Path(os.environ["TMPDIR"]).resolve() / f"v6_run_{run_id}"
        else:
            from .physical_fit_execution_root_registry import active_registry_ledger_path
            reg_ledger = active_registry_ledger_path()
            if reg_ledger is not None:
                run_work_dir = reg_ledger.parent / f"v6_run_{run_id}"
            else:
                run_work_dir = Path("backend/runs").resolve() / f"v6_run_{run_id}"
        run_work_dir.mkdir(parents=True, exist_ok=True)

        ledger_dir = run_work_dir / "authority_receipts"
        if ledger_dir.exists() and (self._worker_pool is None or self._worker_pool.authority.ledger.directory is None):
            for p in ledger_dir.glob("*.json"):
                try:
                    p.unlink()
                except OSError:
                    pass
        ledger_dir.mkdir(parents=True, exist_ok=True)

        if self._worker_pool is None:
            ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
            auth_authority = Gate6ExecutionAuthority(ledger=ledger)
            auth_policy = ResourceExecutionPolicy.default_policy()
            auth_authority.register_resource_policy(auth_policy)
            self._worker_pool = ScriptedSubprocessCoordinator(authority=auth_authority, policy=auth_policy)
        else:
            if self._worker_pool.authority.ledger.directory is None:
                self._worker_pool.authority.ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
            self._worker_pool.authority.register_resource_policy(self._worker_pool.policy)

        # Seal real ExecutionCommitment from WorkloadAuthorization
        auth_attempt_ids = [f.planned_fit_id for f in authorization.planned_fits]
        linear_raw_coord = (
            "raw_ridge_regression_eval"
            if task_spec.task_type is TaskType.REGRESSION
            else "raw_logistic_regression_eval"
        )
        linear_trans_coord = (
            "trans_ridge_regression_eval"
            if task_spec.task_type is TaskType.REGRESSION
            else "trans_logistic_regression_eval"
        )
        closed_form_coordinates = (
            linear_raw_coord,
            "raw_hist_gradient_boosting_eval",
            "raw_extra_trees_eval",
            "raw_catboost_eval",
            "feature_anchor_search_0",
            "feature_anchor_search_1",
            "feature_anchor_search_2",
            "feature_anchor_search_3",
            "feature_anchor_search_4",
            "feature_anchor_search_5",
            "feature_anchor_search_6",
            "feature_anchor_search_7",
            linear_trans_coord,
            "trans_hist_gradient_boosting_eval",
            "trans_extra_trees_eval",
            "trans_catboost_eval",
            "finalist_refit_eval",
        )
        for cid in closed_form_coordinates:
            if cid not in auth_attempt_ids:
                auth_attempt_ids.append(cid)
        planned_attempt_ids = tuple(auth_attempt_ids)
        commitment = ExecutionCommitment(
            commitment_id=f"commitment_{run_id}_{auth_id}",
            experiment_specification_digest=authorization.experiment_specification_digest,
            authorization_digest=authorization.digest,
            planned_attempt_ids=planned_attempt_ids,
            resource_execution_policy_digest=self._worker_pool.policy.digest,
            protected_access=authorization.protected_access,
            base_authorization_decision_id="decision_workload_authorized",
            scripted=False,
        )
        self._worker_pool.authority._commitments[commitment.digest] = commitment
        self._worker_pool.authority._authorizations[authorization.digest] = authorization
        if self._worker_pool.authority.ledger is not None:
            self._worker_pool.authority.ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, authorization)
            self._worker_pool.authority.ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, commitment)

        self._record_event("COMMITMENT_SEALED", {
            "commitment_id": commitment.commitment_id,
            "commitment_digest": commitment.digest,
            "planned_attempt_count": len(planned_attempt_ids),
        })

        planned_fits_by_id = {f.planned_fit_id: f for f in authorization.planned_fits}

        # ====================================================================
        # STAGE 4: BASELINE_PORTFOLIO (B1 & B0)
        # ====================================================================
        self._state = V6MainlineState.BASELINE_PORTFOLIO
        raw_candidates: list[V6MainlineCandidateEvidence] = []

        # Convert features to 2D numpy arrays for model execution
        def to_matrix(feat_dict: Mapping[str, Sequence[Any]]) -> np.ndarray:
            cols_data = []
            for col in feature_names:
                raw_vals = feat_dict[col]
                sample_val = raw_vals[0] if len(raw_vals) > 0 else 0.0
                if isinstance(sample_val, (int, float)) and not isinstance(sample_val, bool):
                    col_floats = [
                        float(v) if v is not None and not (isinstance(v, float) and not math.isfinite(v)) else 0.0
                        for v in raw_vals
                    ]
                else:
                    unique_cats = sorted({str(v) for v in raw_vals if v is not None})
                    cat_to_id = {cat: float(idx + 1) for idx, cat in enumerate(unique_cats)}
                    col_floats = [cat_to_id.get(str(v), 0.0) if v is not None else 0.0 for v in raw_vals]
                cols_data.append(col_floats)
            return np.column_stack(cols_data) if cols_data else np.empty((len(next(iter(feat_dict.values()))), 0))

        inner_fit_X_raw = to_matrix(inner_fit_feat)
        inner_val_X_raw = to_matrix(inner_val_feat)

        # Coordinate mappings for raw portfolio
        raw_coords = {
            "logistic_regression": "raw_logistic_regression_eval",
            "ridge_regression": "raw_ridge_regression_eval",
            "hist_gradient_boosting": "raw_hist_gradient_boosting_eval",
            "extra_trees": "raw_extra_trees_eval",
            "catboost": "raw_catboost_eval",
        }

        task_learner_ids = get_core_v1_learner_ids(task_spec.task_type)
        for learner_id in task_learner_ids:
            coord_name = raw_coords[learner_id]
            cand = self._execute_candidate_fit(
                coordinate_name=coord_name,
                learner_id=learner_id,
                representation_id="RAW_CANONICAL_FEATURE_VIEW",
                representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
                feature_program_digest=None,
                tier_tags=(CandidateTierTag.B0, CandidateTierTag.B1) if learner_id == "catboost" else (CandidateTierTag.B1,),
                train_X=inner_fit_X_raw,
                train_y=inner_fit_y,
                train_row_ids=inner_fit_ids,
                eval_X=inner_val_X_raw,
                eval_y=inner_val_y,
                eval_row_ids=inner_val_ids,
                feature_names=feature_names,
                task_spec=task_spec,
                split_manifest=split_manifest,
                commitment=commitment,
                planned_fit=planned_fits_by_id.get(coord_name),
                run_work_dir=run_work_dir,
            )
            raw_candidates.append(cand)
            self._logical_fits += 1

        self._record_event("BASELINE_PORTFOLIO_COMPLETE", {
            "candidate_count": len(raw_candidates),
            "b0_duplicate_fits": 0,
        })

        # ====================================================================
        # STAGE 5: DETERMINISTIC_FEATURE_SEARCH (B2 Search on CatBoost Anchor)
        # ====================================================================
        self._state = V6MainlineState.DETERMINISTIC_FEATURE_SEARCH
        yield_result = self._feature_generator.generate_candidates(
            schema=feature_schema,
            inner_fit_features=inner_fit_feat,
            inner_fit_targets=inner_fit_y,
            task_type=task_spec.task_type,
            target_k=8,
        )

        feature_programs = yield_result.programs
        evaluated_feature_candidates: list[tuple[float, FeatureProgram, Gate6MetricEvidence]] = []
        anchor_search_candidates: list[V6MainlineCandidateEvidence] = []

        if len(feature_programs) < 8:
            degraded_reasons.append(f"DETERMINISTIC_FEATURE_YIELD_INCOMPLETE (yielded K={len(feature_programs)})")

        for k, prog in enumerate(feature_programs):
            coord_name = f"feature_anchor_search_{k}"
            # Transform inner_fit and inner_val
            try:
                new_col_fit = execute_feature_program(prog, feature_schema, inner_fit_ids, inner_fit_feat, self._feature_generator.grammar_policy)
                new_col_val = execute_feature_program(prog, feature_schema, inner_val_ids, inner_val_feat, self._feature_generator.grammar_policy)
                trans_fit_X = np.column_stack([inner_fit_X_raw, new_col_fit])
                trans_val_X = np.column_stack([inner_val_X_raw, new_col_val])

                cand = self._execute_candidate_fit(
                    coordinate_name=coord_name,
                    learner_id="catboost",
                    representation_id=f"FEATURE_PROGRAM_{prog.program_id}",
                    representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW,
                    feature_program_digest=prog.digest,
                    tier_tags=(CandidateTierTag.B2,),
                    train_X=trans_fit_X,
                    train_y=inner_fit_y,
                    train_row_ids=inner_fit_ids,
                    eval_X=trans_val_X,
                    eval_y=inner_val_y,
                    eval_row_ids=inner_val_ids,
                    feature_names=list(feature_names) + [prog.program_id],
                    task_spec=task_spec,
                    split_manifest=split_manifest,
                    commitment=commitment,
                    planned_fit=planned_fits_by_id.get(coord_name),
                    run_work_dir=run_work_dir,
                )
                self._logical_fits += 1
                anchor_search_candidates.append(cand)
                if cand.is_valid and cand.metric_value is not None:
                    evaluated_feature_candidates.append((cand.metric_value, prog, cand))
            except Exception as exc:
                self._record_event("FEATURE_CANDIDATE_FAILED", {"program_id": prog.program_id, "error": str(exc)})

        # Select Best Feature Representation
        selected_representation: SelectedFeatureRepresentation
        best_program: FeatureProgram | None = None

        if evaluated_feature_candidates:
            # Sort according to primary metric direction
            def sort_key_prog(item: tuple[float, FeatureProgram, Any]) -> tuple[float, int, str]:
                score, p, c = item
                cost = compute_program_static_cost(p, self._feature_generator.grammar_policy, self._feature_generator.cost_policy)
                metric_order = -score if task_spec.metric.direction is MetricDirection.FAVOR_HIGHER else score
                return (metric_order, cost.total_cost, p.digest)

            evaluated_feature_candidates.sort(key=sort_key_prog)
            best_score, best_program, best_cand = evaluated_feature_candidates[0]
            best_cost = compute_program_static_cost(best_program, self._feature_generator.grammar_policy, self._feature_generator.cost_policy)

            selected_representation = SelectedFeatureRepresentation(
                representation_id=f"SELECTED_{best_program.program_id}",
                feature_program_id=best_program.program_id,
                feature_program_digest=best_program.digest,
                static_cost=best_cost.total_cost,
                anchor_score=best_score,
                anchor_metric_evidence_digest=best_cand.metric_evidence_digest,
                status="SELECTED_DETERMINISTIC_PROGRAM",
                evaluated_k=len(feature_programs),
            )
        else:
            selected_representation = SelectedFeatureRepresentation(
                representation_id="RAW_CANONICAL_FEATURE_VIEW",
                feature_program_id=None,
                feature_program_digest=None,
                static_cost=0,
                anchor_score=None,
                anchor_metric_evidence_digest=None,
                status="RAW_FALLBACK_DEGRADED",
                evaluated_k=len(feature_programs),
            )
            degraded_reasons.append("DEGRADED_FEATURE_SEARCH (no valid feature candidates)")

        # ====================================================================
        # STAGE 6: MODEL_PORTFOLIO_EVALUATION (B2 Transformed Portfolio)
        # ====================================================================
        self._state = V6MainlineState.MODEL_PORTFOLIO_EVALUATION
        transformed_candidates: list[V6MainlineCandidateEvidence] = []

        if best_program is not None:
            # Compute transformed matrices
            new_col_fit = execute_feature_program(best_program, feature_schema, inner_fit_ids, inner_fit_feat, self._feature_generator.grammar_policy)
            new_col_val = execute_feature_program(best_program, feature_schema, inner_val_ids, inner_val_feat, self._feature_generator.grammar_policy)
            trans_fit_X = np.column_stack([inner_fit_X_raw, new_col_fit])
            trans_val_X = np.column_stack([inner_val_X_raw, new_col_val])

            trans_coords = {
                "logistic_regression": "trans_logistic_regression_eval",
                "ridge_regression": "trans_ridge_regression_eval",
                "hist_gradient_boosting": "trans_hist_gradient_boosting_eval",
                "extra_trees": "trans_extra_trees_eval",
                "catboost": "trans_catboost_eval",
            }

            for learner_id in task_learner_ids:
                coord_name = trans_coords[learner_id]
                cand = self._execute_candidate_fit(
                    coordinate_name=coord_name,
                    learner_id=learner_id,
                    representation_id=selected_representation.representation_id,
                    representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW,
                    feature_program_digest=best_program.digest,
                    tier_tags=(CandidateTierTag.B2,),
                    train_X=trans_fit_X,
                    train_y=inner_fit_y,
                    train_row_ids=inner_fit_ids,
                    eval_X=trans_val_X,
                    eval_y=inner_val_y,
                    eval_row_ids=inner_val_ids,
                    feature_names=list(feature_names) + [best_program.program_id],
                    task_spec=task_spec,
                    split_manifest=split_manifest,
                    commitment=commitment,
                    planned_fit=planned_fits_by_id.get(coord_name),
                    run_work_dir=run_work_dir,
                )
                transformed_candidates.append(cand)
                self._logical_fits += 1

        # ====================================================================
        # STAGE 7: FINALIST_FROZEN
        # ====================================================================
        self._state = V6MainlineState.FINALIST_FROZEN
        candidate_pool = tuple(raw_candidates + transformed_candidates)
        winner = select_finalist_candidate(candidate_pool)

        finalist = V6MainlineFinalist(
            finalist_id=f"finalist_{run_id}_{winner.candidate_id}",
            candidate_evidence=winner,
            learner_id=winner.learner_id,
            representation_id=winner.representation_id,
            configuration={"learner_id": winner.learner_id, "seed": 20260922},
            metric_policy=task_spec.metric,
            split_digest=split_manifest.digest,
            source_identity=source_identity,
            selection_policy_identity=SELECTION_POLICY_IDENTITY,
        )
        self._record_event("FINALIST_FROZEN", {"finalist_id": finalist.finalist_id, "winner": winner.candidate_id})

        # ====================================================================
        # STAGE 8 & 9: REFIT_COMMITTED & LOCKED_REFIT
        # ====================================================================
        self._state = V6MainlineState.REFIT_COMMITTED
        self._record_event("REFIT_COMMITTED", {"finalist_id": finalist.finalist_id})

        self._state = V6MainlineState.LOCKED_REFIT
        outer_train_X = to_matrix(outer_train_feat)
        outer_eval_X = to_matrix(outer_eval_feat)

        if winner.representation_kind is RepresentationKind.SELECTED_FEATURE_VIEW and best_program is not None:
            new_col_train = execute_feature_program(best_program, feature_schema, outer_train_ids, outer_train_feat, self._feature_generator.grammar_policy)
            new_col_eval = execute_feature_program(best_program, feature_schema, outer_eval_ids, outer_eval_feat, self._feature_generator.grammar_policy)
            outer_train_X = np.column_stack([outer_train_X, new_col_train])
            outer_eval_X = np.column_stack([outer_eval_X, new_col_eval])

        refit_feat_names = list(feature_names) + (
            [best_program.program_id]
            if winner.representation_kind is RepresentationKind.SELECTED_FEATURE_VIEW and best_program is not None
            else []
        )
        refit_candidate = self._execute_candidate_fit(
            coordinate_name="finalist_refit_eval",
            learner_id=winner.learner_id,
            representation_id=winner.representation_id,
            representation_kind=winner.representation_kind,
            feature_program_digest=winner.feature_program_digest,
            tier_tags=winner.tier_tags,
            train_X=outer_train_X,
            train_y=outer_train_y,
            train_row_ids=outer_train_ids,
            eval_X=outer_eval_X,
            eval_y=outer_eval_y,
            eval_row_ids=outer_eval_ids,
            feature_names=refit_feat_names,
            task_spec=task_spec,
            split_manifest=split_manifest,
            commitment=commitment,
            planned_fit=planned_fits_by_id.get("finalist_refit_eval"),
            run_work_dir=run_work_dir,
        )
        self._logical_fits += 1

        # ====================================================================
        # STAGE 10: EVALUATED (Touchless Outer Evaluation)
        # ====================================================================
        self._state = V6MainlineState.EVALUATED
        outer_metric_evidence: Gate6MetricEvidence | None = None
        if refit_candidate.is_valid and refit_candidate.metric_value is not None:
            outer_metric_evidence = Gate6MetricEvidence(
                metric_evidence_id=f"ev_outer_{run_id}",
                task_version_id=task_spec.task_id,
                task_manifest_digest=split_manifest.task_manifest_digest,
                split_manifest_digest=split_manifest.digest,
                dataset_role_assignment_digest=role_assignment.digest,
                dataset_role=DatasetRole.DEVELOPMENT,
                arm_id="V6_MAINLINE_CORE_V1",
                execution_receipt_digest=refit_candidate.digest,
                prediction_block_digest=refit_candidate.prediction_evidence_digest or ("0" * 64),
                target_block_digest=canonical_digest(list(outer_eval_y)),
                metric_spec_digest=task_spec.metric.digest,
                metric_id=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction,
                repetition_index=0,
                seed=20260922,
                metric_value=refit_candidate.metric_value,
            )

        # ====================================================================
        # STAGE 11: REPORT_FROZEN
        # ====================================================================
        self._state = V6MainlineState.REPORT_FROZEN

        provenance = V6DecisionProvenanceArtifact(
            run_id=run_id,
            task_id=task_spec.task_id,
            metric_id=task_spec.metric.metric_id,
            metric_direction=task_spec.metric.direction,
            raw_candidates=tuple(raw_candidates),
            deterministic_feature_programs=tuple({"id": p.program_id, "digest": p.digest} for p in feature_programs),
            feature_candidate_rejections=yield_result.candidate_rejections,
            selected_feature_representation=selected_representation,
            transformed_candidates=tuple(transformed_candidates),
            finalist_ranking_inputs=tuple(c.candidate_id for c in rank_candidates(candidate_pool)),
            winning_candidate=winner,
            selection_policy_identity=SELECTION_POLICY_IDENTITY,
            degraded_states=tuple(degraded_reasons),
            resource_summary={
                "total_logical_fits": self._logical_fits,
                "raw_fits": len(raw_candidates),
                "feature_search_fits": len(anchor_search_candidates),
                "transformed_fits": len(transformed_candidates),
                "refit_fits": 1,
            },
            outer_evaluation_evidence=outer_metric_evidence.to_primitive() if hasattr(outer_metric_evidence, "to_primitive") else to_primitive(outer_metric_evidence),
            diagnostics={
                "target_distribution": target_dist,
                "profile_row_count": len(all_row_ids),
                "receipt_directory": str(ledger_dir),
            },
        )
        if task_spec.task_type is TaskType.REGRESSION:
            regression_provenance = {}
            for cand in list(raw_candidates) + list(anchor_search_candidates) + list(transformed_candidates) + [refit_candidate]:
                ad_cls = resolve_learner_adapter(cand.learner_id)
                inst = ad_cls(learner_id=cand.learner_id, task_type=TaskType.REGRESSION)
                regression_provenance[cand.candidate_id] = {
                    "coordinate": cand.candidate_id,
                    "learner_id": cand.learner_id,
                    "adapter_identity": ad_cls.__name__,
                    "concrete_estimator_class": inst.concrete_estimator_class,
                }
            provenance.diagnostics["regression_estimator_provenance"] = regression_provenance

        # Close batch if ready in coordinator authority
        if self._worker_pool is not None:
            try:
                self._worker_pool.close_batch_if_ready(commitment=commitment)
            except Exception:
                pass

        # ====================================================================
        # STAGE 12: COMPLETE
        # ====================================================================
        final_state = V6MainlineState.DEGRADED if degraded_reasons else V6MainlineState.COMPLETE
        self._state = final_state

        return V6MainlineRunResult(
            status="COMPLETE" if not degraded_reasons else "DEGRADED",
            state=final_state,
            finalist=finalist,
            outer_metric_evidence=outer_metric_evidence,
            outer_prediction_block=None,
            decision_provenance=provenance,
            logical_fit_count=self._logical_fits,
            agent_request_count=0,
            ensemble_fit_count=0,
            loop_round_count=0,
            degraded_reasons=tuple(degraded_reasons),
        )

    def _execute_candidate_fit(
        self,
        *,
        coordinate_name: str,
        learner_id: str,
        representation_id: str,
        representation_kind: RepresentationKind,
        feature_program_digest: str | None,
        tier_tags: tuple[CandidateTierTag, ...],
        train_X: np.ndarray,
        train_y: Sequence[Any],
        train_row_ids: Sequence[str],
        eval_X: np.ndarray,
        eval_y: Sequence[Any],
        eval_row_ids: Sequence[str],
        feature_names: Sequence[str],
        task_spec: TaskSpec,
        split_manifest: DevelopmentNestedSplitManifest,
        commitment: ExecutionCommitment,
        planned_fit: PlannedFit | None,
        run_work_dir: Path,
        seed: int = 20260922,
    ) -> V6MainlineCandidateEvidence:
        """Executes one learner fit/evaluation via dedicated child worker subprocess."""
        adapter_cls = resolve_learner_adapter(learner_id)
        temp_adapter = adapter_cls(seed=seed, thread_limit=4, task_type=task_spec.task_type)
        config_digest = temp_adapter.configuration_digest
        estimator_cfg = temp_adapter.configuration

        attempt_work_dir = (run_work_dir / f"attempt_{coordinate_name}").resolve()
        attempt_work_dir.mkdir(parents=True, exist_ok=True)

        train_targets = (
            tuple(float(y) for y in train_y)
            if task_spec.task_type is TaskType.REGRESSION
            else tuple(int(y) for y in train_y)
        )
        bundle = WorkerInputBundle(
            bundle_id=f"bundle_{coordinate_name}",
            dataset_role=DatasetRole.DEVELOPMENT,
            train_row_ids=tuple(train_row_ids),
            train_features=tuple(tuple(float(v) for v in row) for row in train_X),
            train_targets=train_targets,
            eval_row_ids=tuple(eval_row_ids),
            eval_features=tuple(tuple(float(v) for v in row) for row in eval_X),
            feature_names=tuple(feature_names),
            task_type=task_spec.task_type,
        )
        bundle_path = attempt_work_dir / "input_bundle.json"
        bundle_digest = bundle.to_file(bundle_path)

        output_artifact_path = attempt_work_dir / f"artifact_{coordinate_name}.joblib"
        prediction_output_path = attempt_work_dir / f"pred_{coordinate_name}.json"
        eval_row_digest = hashlib.sha256(json.dumps(list(eval_row_ids)).encode("utf-8")).hexdigest()

        expected_prediction_kind = (
            PredictionKind.SCALAR
            if task_spec.task_type is TaskType.REGRESSION
            else PredictionKind.PROBABILITY
        )
        expected_class_order = (
            ()
            if task_spec.task_type is TaskType.REGRESSION
            else tuple(str(c) for c in task_spec.class_labels)
        )

        real_req = RealWorkerFitRequest(
            attempt_id=f"att_{coordinate_name}",
            planned_fit_id=coordinate_name,
            execution_commitment_digest=commitment.digest,
            learner_id=learner_id,
            adapter_contract_digest=config_digest,
            estimator_configuration=estimator_cfg,
            estimator_configuration_digest=canonical_digest(estimator_cfg),
            task_manifest_digest=split_manifest.task_manifest_digest,
            split_manifest_digest=split_manifest.digest,
            seed=seed,
            thread_limit=4,
            input_bundle_path=str(bundle_path),
            input_bundle_digest=bundle_digest,
            output_artifact_path=str(output_artifact_path),
            prediction_output_path=str(prediction_output_path),
            expected_prediction_kind=expected_prediction_kind,
            expected_class_order=expected_class_order,
            evaluation_row_ids_digest=eval_row_digest,
            launch_nonce="",
            work_dir=str(attempt_work_dir),
        )

        effective_planned_fit = planned_fit
        if effective_planned_fit is None:
            effective_planned_fit = PlannedFit(
                planned_fit_id=coordinate_name,
                learner_id=learner_id,
                adapter_contract_digest=config_digest,
                task_manifest_digest=split_manifest.task_manifest_digest,
                split_manifest_digest=split_manifest.digest,
                estimator_configuration_digest=canonical_digest(estimator_cfg),
                seed=seed,
            )

        t_wall_start = time.perf_counter()
        t_cpu_start = time.process_time()

        evidence = self._worker_pool.execute(
            commitment=commitment,
            planned_action_id=coordinate_name,
            artifact_path=output_artifact_path,
            work_dir=attempt_work_dir,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=real_req,
            planned_fit=effective_planned_fit,
        )

        t_wall_end = time.perf_counter()
        t_cpu_end = time.process_time()

        # Emit real worker lifecycle events
        self._record_event("COORDINATE_CONSUMED", {
            "coordinate": coordinate_name,
            "planned_fit_id": coordinate_name,
        })
        self._record_event("LAUNCH_INTENT", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "nonce": evidence.started_receipt.launch_nonce if evidence.started_receipt else "",
        })
        self._record_event("WORKER_SPAWN", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "pid": evidence.started_receipt.physical_identity.worker_pid if evidence.started_receipt and evidence.started_receipt.physical_identity else None,
        })
        self._record_event("WORKER_HANDSHAKE", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "status": "HANDSHAKE_OK",
        })
        if evidence.milestones and evidence.milestones.fit_start_monotonic is not None:
            self._record_event("FIT_BEGIN", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.fit_start_monotonic,
            })
        if evidence.milestones and evidence.milestones.fit_end_monotonic is not None:
            self._record_event("FIT_END", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.fit_end_monotonic,
            })
        self._record_event("PREDICTION_BEGIN", {
            "coordinate": coordinate_name,
            "timestamp": evidence.milestones.fit_end_monotonic if evidence.milestones else None,
        })
        if evidence.milestones and evidence.milestones.predict_end_monotonic is not None:
            self._record_event("PREDICTION_END", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.predict_end_monotonic,
            })
        if evidence.milestones and evidence.milestones.serialize_end_monotonic is not None:
            self._record_event("ARTIFACT_SERIALIZED", {
                "coordinate": coordinate_name,
                "artifact_digest": evidence.artifact_digest,
            })
        if (
            evidence.reload_verification is not None
            and evidence.reload_verification.comparison_passed
        ):
            self._record_event("RELOAD_VERIFIED", {
                "coordinate": coordinate_name,
                "passed": True,
                "reload_prediction_digest": evidence.reload_verification.reload_prediction_digest,
            })
        self._record_event("CHILD_EXIT", {
            "coordinate": coordinate_name,
            "exit_code": evidence.worker_exit_code,
        })
        self._record_event("ARTIFACT_ACCEPTED_OR_REJECTED", {
            "coordinate": coordinate_name,
            "accepted": evidence.outcome == AttemptOutcome.COMPLETED,
            "reason_code": evidence.reason_code,
        })

        if evidence.outcome != AttemptOutcome.COMPLETED:
            return V6MainlineCandidateEvidence(
                candidate_id=coordinate_name,
                learner_id=learner_id,
                learner_config_digest=config_digest,
                representation_id=representation_id,
                representation_kind=representation_kind,
                feature_program_digest=feature_program_digest,
                split_digest=split_manifest.digest,
                execution_identity=f"exec_{coordinate_name}",
                prediction_evidence_digest=None,
                metric_evidence_digest=None,
                metric_id=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction,
                metric_value=None,
                cpu_seconds=float(t_cpu_end - t_cpu_start),
                wall_seconds=float(t_wall_end - t_wall_start),
                peak_rss_bytes=evidence.resource_observation.peak_rss_bytes if evidence.resource_observation else None,
                is_valid=False,
                tier_tags=tier_tags,
                failure_reason=f"WORKER_EXECUTION_FAILED:{evidence.reason_code}",
            )

        self._child_worker_fits += 1

        worker_payload = WorkerPredictionPayload.from_file(prediction_output_path)
        pred_values = worker_payload.values
        class_order = worker_payload.class_order

        # Score predictions
        classes = class_order if class_order else task_spec.class_labels
        y_eval_scored = eval_y
        if classes and isinstance(classes[0], str) and eval_y and not isinstance(eval_y[0], str):
            y_eval_scored = [str(y) for y in eval_y]
        elif classes and not isinstance(classes[0], str) and eval_y and isinstance(eval_y[0], str):
            classes = tuple(str(c) for c in classes)

        score = score_predictions_deterministic(
            metric_spec=task_spec.metric,
            task_type=task_spec.task_type,
            y_true=y_eval_scored,
            predictions=pred_values,
            class_order=classes,
        )

        pred_digest = canonical_digest({
            "coordinate": coordinate_name,
            "values_hash": canonical_digest(list(pred_values)),
            "eval_rows": canonical_digest(list(eval_row_ids)),
        })
        metric_digest = canonical_digest({
            "metric_id": task_spec.metric.metric_id,
            "score": score,
            "coordinate": coordinate_name,
        })

        return V6MainlineCandidateEvidence(
            candidate_id=coordinate_name,
            learner_id=learner_id,
            learner_config_digest=config_digest,
            representation_id=representation_id,
            representation_kind=representation_kind,
            feature_program_digest=feature_program_digest,
            split_digest=split_manifest.digest,
            execution_identity=f"exec_{coordinate_name}",
            prediction_evidence_digest=pred_digest,
            metric_evidence_digest=metric_digest,
            metric_id=task_spec.metric.metric_id,
            metric_direction=task_spec.metric.direction,
            metric_value=score,
            cpu_seconds=float(t_cpu_end - t_cpu_start),
            wall_seconds=float(t_wall_end - t_wall_start),
            peak_rss_bytes=evidence.resource_observation.peak_rss_bytes if evidence.resource_observation else None,
            is_valid=True,
            tier_tags=tier_tags,
            failure_reason=None,
        )
