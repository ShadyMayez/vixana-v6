"""Deployment-realistic, custody-bound validation for the V-6 SEARCH cohort.

This Phase-2 layer is deliberately separate from the Phase-1 repeated-IID
measurement instrument.  It consumes Phase-1 ``SearchDataset`` and
``CandidateSpec`` values, but it neither changes nor aliases Phase-1 artifacts.
Protected partitions are represented only by their existing sealed commitments.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from backend.accuracy.measurement import (
    CandidateSpec,
    DEFAULT_FOLD_SEED_SCHEDULE,
    DEFAULT_MODEL_SEED_SCHEDULE,
    SearchDataset,
    _assert_fit_search_subset,
    canonical_json_bytes,
    validate_content_binding,
    validate_selection_identity,
)
from backend.accuracy.phase0_harness import canonical_digest
from backend.brain.v5 import v6_arms
from backend.studies import StudySpec, load_study_spec


POLICY_SCHEMA_VERSION = "vixana.accuracy.validation-policy.2"
PRIMARY_ASSIGNMENT_SCHEMA_VERSION = "vixana.accuracy.temporal-primary-assignment.1"
ASSIGNMENT_SCHEMA_VERSION = "vixana.accuracy.school-robustness-assignment.2"
IID_ARTIFACT_SCHEMA_VERSION = "vixana.accuracy.iid-variance-channel.2"
PRIMARY_ARTIFACT_SCHEMA_VERSION = "vixana.accuracy.temporal-promotion-channel.1"
ROBUSTNESS_ARTIFACT_SCHEMA_VERSION = "vixana.accuracy.school-robustness-channel.1"
CHANNEL_BUNDLE_SCHEMA_VERSION = "vixana.accuracy.validation-channel-bundle.2"
POLICY_VERSION = "temporal-primary.school-robustness.2.0.0"
ORDERING_RULE = "ascending_integer_time; train_time < validation_time"
CONFLICT_RULE = "validation_window_priority_purge_training_groups"
DEFAULT_SEED = 42
PRIMARY_ARTIFACT_KIND = "temporal_primary_promotion_channel"
ROBUSTNESS_ARTIFACT_KIND = "grouped_temporal_school_robustness_channel"
IID_ARTIFACT_KIND = "iid_repeated_cv_variance_diagnostic_channel"

class ValidationPolicyError(RuntimeError):
    """A validation request would violate the versioned policy contract."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class InfeasibleReason(str, Enum):
    TRAIN_BELOW_MINIMUM_SIZE = "TRAIN_BELOW_MINIMUM_SIZE"
    VALIDATION_BELOW_MINIMUM_SIZE = "VALIDATION_BELOW_MINIMUM_SIZE"
    TRAIN_MISSING_CLASS = "TRAIN_MISSING_CLASS"
    VALIDATION_MISSING_CLASS = "VALIDATION_MISSING_CLASS"


class InfeasibleValidationPolicy(ValidationPolicyError):
    """Typed terminal disposition for a policy-compliant fold that cannot score."""

    disposition = "INFEASIBLE_VALIDATION_POLICY"

    def __init__(
        self,
        *,
        fold_index: int,
        reason: InfeasibleReason,
        observed: Mapping[str, Any],
    ) -> None:
        self.fold_index = fold_index
        self.reason = reason.value
        self.observed = dict(observed)
        super().__init__(
            self.disposition,
            f"{self.disposition}: fold={fold_index} reason={reason.value} "
            f"observed={canonical_json_bytes(self.observed).decode('utf-8')}",
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "disposition": self.disposition,
            "fold_index": self.fold_index,
            "reason": self.reason,
            "observed": dict(self.observed),
        }


class AssignmentViolation(ValidationPolicyError):
    """A serialized assignment fails a named semantic invariant."""


class ArtifactTypeError(ValidationPolicyError):
    """An IID diagnostic and realistic result were used in the wrong channel."""


@dataclass(frozen=True, slots=True)
class ValidationPolicy:
    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class ValidationAssignmentReceipt:
    """The retained grouped-temporal School-robustness assignment."""

    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class TemporalPrimaryAssignmentReceipt:
    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class TemporalPromotionArtifact:
    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class SchoolRobustnessArtifact:
    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class IIDVarianceDiagnosticArtifact:
    payload: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(dict(self.payload))


@dataclass(frozen=True, slots=True)
class CandidateValidationChannels:
    temporal_primary: TemporalPromotionArtifact
    school_robustness: SchoolRobustnessArtifact
    iid_variance_diagnostic: IIDVarianceDiagnosticArtifact
    manifest_policy_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": CHANNEL_BUNDLE_SCHEMA_VERSION,
            "artifact_kind": "mandatory_three_channel_validation_index",
            "manifest_policy_digest": self.manifest_policy_digest,
            "required_channel_count": 3,
            "all_channels_required": True,
            "promotion_channel_fixed_by_manifest": PRIMARY_ARTIFACT_KIND,
            "channels": [
                {
                    "artifact_kind": artifact.payload["artifact_kind"],
                    "artifact_digest": artifact.payload["artifact_digest"],
                }
                for artifact in (
                    self.temporal_primary,
                    self.school_robustness,
                    self.iid_variance_diagnostic,
                )
            ],
        }


def _with_digest(payload: Mapping[str, Any], digest_key: str) -> dict[str, Any]:
    result = deepcopy(dict(payload))
    result[digest_key] = canonical_digest(result)
    return result


def _without_digest(payload: Mapping[str, Any], digest_key: str) -> dict[str, Any]:
    return {key: deepcopy(value) for key, value in payload.items() if key != digest_key}


def _validate_time_order(
    time_order: Sequence[int], expected_order: Sequence[int] | None = None
) -> tuple[int, ...]:
    """Validate the declared time domain.

    Before Package D this compared against a module constant ``(2009 … 2015)``, so no
    other study could ever satisfy it. The expected order now comes from the study
    manifest; when a manifest declares none, the only requirement is a strictly
    ascending integer domain.
    """
    values = tuple(time_order)
    if not values:
        raise ValidationPolicyError("INVALID_TIME_ORDERING", "time order must be non-empty")
    if expected_order is not None and values != tuple(expected_order):
        raise ValidationPolicyError(
            "INVALID_TIME_ORDERING",
            f"study declares time order {list(expected_order)}; got {list(values)}",
        )
    if any(later <= earlier for earlier, later in zip(values, values[1:])):
        raise ValidationPolicyError(
            "INVALID_TIME_ORDERING",
            f"time order must be strictly ascending; got {list(values)}",
        )
    return values


def build_validation_policy(
    spec: StudySpec,
    *,
    time_order: Sequence[int] | None = None,
    seed: int = DEFAULT_SEED,
    minimum_train_rows: int = 30,
    minimum_validation_rows: int = 30,
    reassignment_evidence: Mapping[str, Any] | None = None,
) -> ValidationPolicy:
    """Build the versioned policy manifest for one study.

    The time and group columns come from the study manifest. ``Age`` is never a time
    axis, but that is a fact about one dataset and belongs in its manifest, not here.
    """
    time_column = spec.time_key
    group_column = spec.group_key
    if not time_column or not group_column:
        raise ValidationPolicyError(
            "INFEASIBLE_VALIDATION_POLICY",
            f"study {spec.study_id!r} declares time_key={time_column!r} and "
            f"group_key={group_column!r}; a grouped-temporal policy requires both",
        )
    declared_order = spec.time_policy.get("expected_order")
    if time_order is None:
        if declared_order is None:
            raise ValidationPolicyError(
                "INVALID_TIME_ORDERING",
                f"study {spec.study_id!r} declares no expected_order and none was supplied",
            )
        time_order = declared_order
    ordered = _validate_time_order(time_order, declared_order)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValidationPolicyError("INVALID_POLICY_SEED", "seed must be an integer")
    if minimum_train_rows < 2 or minimum_validation_rows < 2:
        raise ValidationPolicyError("INVALID_MINIMUM_FOLD_SIZE", "minimum fold sizes must be at least 2")

    folds = [
        {
            "fold_index": index,
            "train_time_values": list(ordered[:index]),
            "validation_time_value": ordered[index],
        }
        for index in range(1, len(ordered))
    ]
    payload = {
        "schema_version": POLICY_SCHEMA_VERSION,
        "artifact_kind": "validation_policy_manifest",
        "policy_version": POLICY_VERSION,
        "primary_policy": "temporal_forward_chaining",
        "task_scope": "binary_classification_search_partition_only",
        "columns": {
            "time": time_column,
            "primary_group": None,
            "secondary_group": group_column,
            "explicitly_not_time": list(spec.time_policy.get("explicitly_not_time", ())),
        },
        "ordering": {
            "rule": ORDERING_RULE,
            "time_values": list(ordered),
        },
        "seed": {
            "value": seed,
            "usage": "digest_binding_only; assignments use no random fallback or random tie-break",
        },
        "group_normalization": {
            "rule": "type-tagged exact scalar; missing values share one __MISSING__ group",
            "case_folding": False,
            "whitespace_stripping": False,
        },
        "promotion_policy": {
            "artifact_kind": PRIMARY_ARTIFACT_KIND,
            "channel": "PRIMARY",
            "question": "deployment estimate for the next Year using all earlier Years",
            "group_constraint_applied": False,
            "promotion_eligible": True,
            "candidate_override_permitted": False,
        },
        "school_robustness_policy": {
            "artifact_kind": ROBUSTNESS_ARTIFACT_KIND,
            "channel": "SECONDARY",
            "question": "generalization to schools never seen in training",
            "deployment_estimate": False,
            "promotion_eligible": False,
            "conflict_resolution": {
            "name": CONFLICT_RULE,
            "rule": (
                "preserve every row in the validation year; exclude every earlier training-candidate "
                "row whose normalized group occurs in that validation year"
            ),
            "validation_rows_dropped_for_group_conflict": False,
            "training_rows_with_validation_groups_excluded": True,
            "constraint_relaxation_permitted": False,
            },
        },
        "iid_policy": {
            "artifact_kind": IID_ARTIFACT_KIND,
            "channel": "DIAGNOSTIC",
            "question": "IID repeated-CV variance diagnostic only",
            "promotion_eligible": False,
            "score_claim_permitted": False,
        },
        "channel_emission": {
            "required_for_every_candidate": [
                PRIMARY_ARTIFACT_KIND,
                ROBUSTNESS_ARTIFACT_KIND,
                IID_ARTIFACT_KIND,
            ],
            "required_channel_count": 3,
            "partial_emission_permitted": False,
            "promotion_channel": PRIMARY_ARTIFACT_KIND,
            "promotion_channel_chosen": "manifest_level_before_candidates",
            "per_candidate_channel_selection_permitted": False,
        },
        # Supplied by the caller from a committed record, not embedded here. These are
        # facts about one dataset's history; a second study has its own or none, and a
        # study with none must not inherit v6_cls's provenance.
        "policy_reassignment_evidence": (
            deepcopy(dict(reassignment_evidence)) if reassignment_evidence is not None else None
        ),
        "feasibility": {
            "minimum_train_rows": minimum_train_rows,
            "minimum_validation_rows": minimum_validation_rows,
            "required_classes": [0, 1],
            "failure_disposition": InfeasibleValidationPolicy.disposition,
            "random_fallback_permitted": False,
        },
        "folds": folds,
    }
    return ValidationPolicy(_with_digest(payload, "policy_digest"))



def build_study_validation_policy(
    study_id: str,
    *,
    repo_root: str | Path | None = None,
    **kwargs: Any,
) -> ValidationPolicy:
    """Build a study's policy from its manifest plus any committed reassignment record.

    The record is matched on ``study_id``: a study without one gets ``None`` rather than
    inheriting another study's provenance.
    """
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[2]
    spec = load_study_spec(study_id, repo_root=root)
    evidence: Mapping[str, Any] | None = None
    record = root / "docs" / "accuracy" / "phase2_reassignment_evidence.json"
    if record.is_file():
        payload = json.loads(record.read_text(encoding="utf-8"))
        if payload.get("study_id") == study_id:
            evidence = payload
    return build_validation_policy(spec, reassignment_evidence=evidence, **kwargs)

def _normalized_scalar(value: Any) -> str:
    if pd.isna(value):
        return "missing:__MISSING__"
    if isinstance(value, (bool, np.bool_)):
        return f"bool:{str(bool(value)).lower()}"
    if isinstance(value, (int, np.integer)):
        return f"int:{int(value)}"
    if isinstance(value, (float, np.floating)):
        number = float(value)
        if number.is_integer():
            return f"int:{int(number)}"
        return f"float:{number.hex()}"
    return f"str:{value}"


def _integer_times(series: pd.Series, *, column: str) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    invalid = numeric.isna() | (numeric % 1 != 0)
    if bool(invalid.any()):
        raise ValidationPolicyError(
            "INVALID_TIME_VALUE",
            f"{column} contains missing or non-integral time values",
        )
    return numeric.astype(int)


def _class_balance(target: pd.Series) -> dict[str, Any]:
    counts = target.value_counts().to_dict()
    zero = int(counts.get(0, 0))
    one = int(counts.get(1, 0))
    total = zero + one
    return {
        "class_counts": {"0": zero, "1": one},
        "positive_rate": (one / total) if total else None,
    }


def _check_fold_feasibility(
    *,
    fold_index: int,
    train_target: pd.Series,
    validation_target: pd.Series,
    policy: Mapping[str, Any],
) -> None:
    feasibility = policy["feasibility"]
    train_balance = _class_balance(train_target)
    validation_balance = _class_balance(validation_target)
    observed = {
        "train_rows": len(train_target),
        "validation_rows": len(validation_target),
        "train_class_counts": train_balance["class_counts"],
        "validation_class_counts": validation_balance["class_counts"],
    }
    if len(train_target) < int(feasibility["minimum_train_rows"]):
        raise InfeasibleValidationPolicy(
            fold_index=fold_index,
            reason=InfeasibleReason.TRAIN_BELOW_MINIMUM_SIZE,
            observed=observed,
        )
    if len(validation_target) < int(feasibility["minimum_validation_rows"]):
        raise InfeasibleValidationPolicy(
            fold_index=fold_index,
            reason=InfeasibleReason.VALIDATION_BELOW_MINIMUM_SIZE,
            observed=observed,
        )
    if 0 in observed["train_class_counts"].values():
        raise InfeasibleValidationPolicy(
            fold_index=fold_index,
            reason=InfeasibleReason.TRAIN_MISSING_CLASS,
            observed=observed,
        )
    if 0 in observed["validation_class_counts"].values():
        raise InfeasibleValidationPolicy(
            fold_index=fold_index,
            reason=InfeasibleReason.VALIDATION_MISSING_CLASS,
            observed=observed,
        )


def _sealed_accounting(dataset: SearchDataset) -> dict[str, Any]:
    sealed = dataset.binding.get("sealed_commitments_read_only", {})
    result: dict[str, Any] = {}
    for partition in ("confirmation", "terminal"):
        source = sealed.get(partition, {}) if isinstance(sealed, Mapping) else {}
        count = int(source.get("count", 0)) if isinstance(source, Mapping) else 0
        item: dict[str, Any] = {"role": "sealed", "count": count}
        if isinstance(source, Mapping) and source.get("content_digest"):
            item["content_digest"] = str(source["content_digest"])
        result[partition] = item
    return result


def generate_validation_assignment(
    dataset: SearchDataset,
    policy: ValidationPolicy | None = None,
    *,
    requested_strategy: str = "grouped-temporal",
) -> ValidationAssignmentReceipt:
    """Assign every SEARCH row in every fold, with sealed rows aggregate-bound."""
    if requested_strategy != "grouped-temporal":
        raise ValidationPolicyError(
            "VALIDATION_POLICY_BYPASS_REFUSED",
            "realistic validation accepts only grouped-temporal; random fallback is prohibited",
        )
    policy = policy or build_study_validation_policy("v6_cls")
    policy_payload = policy.to_dict()
    expected_policy_digest = canonical_digest(_without_digest(policy_payload, "policy_digest"))
    if policy_payload.get("policy_digest") != expected_policy_digest:
        raise ValidationPolicyError("POLICY_DIGEST_MISMATCH", "validation policy digest is invalid")
    _validate_time_order(policy_payload["ordering"]["time_values"])

    frame = dataset.frame
    validate_selection_identity(frame, dataset.row_ids)
    validate_content_binding(
        frame,
        str(dataset.binding["search_content_digest"]),
        expected_row_ids=dataset.row_ids,
    )
    if tuple(map(str, frame["_row_id"])) != tuple(map(str, dataset.row_ids)):
        raise ValidationPolicyError(
            "ROW_IDENTITY_ORDER_MISMATCH",
            "SEARCH frame order must exactly match the custody row-identity order",
        )

    target = dataset.target
    time_column = policy_payload["columns"]["time"]
    group_column = policy_payload["columns"]["secondary_group"]
    required = {"_row_id", target, time_column, group_column}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValidationPolicyError("MISSING_POLICY_COLUMN", f"missing required columns: {missing}")
    if target != dataset.binding.get("target", target):
        raise ValidationPolicyError("TARGET_BINDING_MISMATCH", "dataset target binding changed")

    declared_times = tuple(policy_payload["ordering"]["time_values"])
    times = _integer_times(frame[time_column], column=time_column)
    observed_times = tuple(sorted(map(int, times.unique())))
    if observed_times != declared_times:
        raise ValidationPolicyError(
            "SEARCH_TIME_DOMAIN_MISMATCH",
            f"SEARCH time domain must be {list(declared_times)}; got {list(observed_times)}",
        )
    groups = frame[group_column].map(_normalized_scalar)
    target_values = pd.to_numeric(frame[target], errors="coerce")
    if target_values.isna().any() or set(target_values.unique()) - {0, 1}:
        raise ValidationPolicyError("INVALID_BINARY_TARGET", "target must contain only classes 0 and 1")
    target_values = target_values.astype(int)

    row_ids = tuple(map(str, dataset.row_ids))
    folds: list[dict[str, Any]] = []
    for fold_spec in policy_payload["folds"]:
        fold_index = int(fold_spec["fold_index"])
        validation_time = int(fold_spec["validation_time_value"])
        train_times = set(map(int, fold_spec["train_time_values"]))
        validation_mask = times == validation_time
        validation_groups = set(groups[validation_mask])
        temporal_train_mask = times.isin(train_times)
        group_conflict_mask = temporal_train_mask & groups.isin(validation_groups)
        train_mask = temporal_train_mask & ~group_conflict_mask

        roles: list[dict[str, str]] = []
        exclusion_reasons = {
            "group_conflict_with_validation": 0,
            "outside_fold_forward_window": 0,
        }
        for position, row_id in enumerate(row_ids):
            if bool(validation_mask.iloc[position]):
                roles.append({"row_id": row_id, "role": "validation"})
            elif bool(train_mask.iloc[position]):
                roles.append({"row_id": row_id, "role": "train"})
            elif bool(group_conflict_mask.iloc[position]):
                roles.append({
                    "row_id": row_id,
                    "role": "excluded",
                    "reason": "group_conflict_with_validation",
                })
                exclusion_reasons["group_conflict_with_validation"] += 1
            else:
                roles.append({
                    "row_id": row_id,
                    "role": "excluded",
                    "reason": "outside_fold_forward_window",
                })
                exclusion_reasons["outside_fold_forward_window"] += 1

        train_target = target_values[train_mask]
        validation_target = target_values[validation_mask]
        _check_fold_feasibility(
            fold_index=fold_index,
            train_target=train_target,
            validation_target=validation_target,
            policy=policy_payload,
        )
        search_counts = {
            "train": int(train_mask.sum()),
            "validation": int(validation_mask.sum()),
            "excluded": int((~train_mask & ~validation_mask).sum()),
        }
        if sum(search_counts.values()) != len(frame):
            raise AssignmentViolation("ROW_ACCOUNTING_FAILURE", f"fold {fold_index} SEARCH accounting did not close")
        folds.append({
            "fold_index": fold_index,
            "train_time_values": sorted(train_times),
            "validation_time_value": validation_time,
            "row_roles": roles,
            "search_role_counts": search_counts,
            "exclusion_reason_counts": exclusion_reasons,
            "class_balance": {
                "train": _class_balance(train_target),
                "validation": _class_balance(validation_target),
            },
        })

    sealed = _sealed_accounting(dataset)
    sealed_count = sum(item["count"] for item in sealed.values())
    custody_excluded = int(
        dataset.binding.get("row_accounting", {}).get("custody_excluded_count", 0)
        if isinstance(dataset.binding.get("row_accounting", {}), Mapping)
        else 0
    )
    total = len(frame) + sealed_count + custody_excluded
    binding = {
        "dataset_digest": str(dataset.binding["search_content_digest"]),
        "ordered_row_identity_digest": canonical_digest(list(row_ids)),
        "custody_search_membership_digest": str(dataset.binding.get("search_membership_digest", "")),
        "target_name": target,
        "task_type": str(dataset.binding.get("task_type", "binary")),
        "time_column": time_column,
        "group_column": group_column,
        "time_order": list(policy_payload["ordering"]["time_values"]),
        "ordering_rule": policy_payload["ordering"]["rule"],
        "seed": policy_payload["seed"]["value"],
        "policy_version": policy_payload["policy_version"],
        "policy_digest": policy_payload["policy_digest"],
    }
    payload = {
        "schema_version": ASSIGNMENT_SCHEMA_VERSION,
        "artifact_kind": "grouped_temporal_school_robustness_assignment",
        "channel": "SECONDARY",
        "validation_semantics": "unseen_school_robustness_diagnostic_not_deployment_estimate",
        "promotion_eligible": False,
        "policy_version": POLICY_VERSION,
        "assignment_binding": binding,
        "conflict_resolution_rule": CONFLICT_RULE,
        "folds": folds,
        "non_search_roles": {
            "sealed": sealed,
            "custody_excluded": {"role": "excluded", "count": custody_excluded},
            "identity_disclosure": "sealed and non-SEARCH identities are never read or emitted",
        },
        "accounting": {
            "search_rows": len(frame),
            "sealed_rows": sealed_count,
            "custody_excluded_rows": custody_excluded,
            "total_rows": total,
            "per_fold_rule": "total = train + validation + excluded + sealed",
            "closes": all(
                total
                == fold["search_role_counts"]["train"]
                + fold["search_role_counts"]["validation"]
                + fold["search_role_counts"]["excluded"]
                + custody_excluded
                + sealed_count
                for fold in folds
            ),
        },
    }
    if not payload["accounting"]["closes"]:
        raise AssignmentViolation("ROW_ACCOUNTING_FAILURE", "assignment accounting did not close")
    receipt = ValidationAssignmentReceipt(_with_digest(payload, "assignment_digest"))
    validate_validation_assignment(receipt, dataset, policy)
    return receipt


def generate_temporal_primary_assignment(
    dataset: SearchDataset,
    policy: ValidationPolicy | None = None,
) -> TemporalPrimaryAssignmentReceipt:
    """Generate the promotion assignment: all earlier Years train the next Year."""
    policy = policy or build_study_validation_policy("v6_cls")
    policy_payload = policy.to_dict()
    if policy_payload.get("policy_digest") != canonical_digest(
        _without_digest(policy_payload, "policy_digest")
    ):
        raise ValidationPolicyError("POLICY_DIGEST_MISMATCH", "validation policy digest is invalid")
    if policy_payload["channel_emission"]["promotion_channel"] != PRIMARY_ARTIFACT_KIND:
        raise ValidationPolicyError("PROMOTION_CHANNEL_MISMATCH", "manifest promotion channel changed")
    frame = dataset.frame
    validate_selection_identity(frame, dataset.row_ids)
    validate_content_binding(
        frame,
        str(dataset.binding["search_content_digest"]),
        expected_row_ids=dataset.row_ids,
    )
    if tuple(map(str, frame["_row_id"])) != tuple(map(str, dataset.row_ids)):
        raise ValidationPolicyError(
            "ROW_IDENTITY_ORDER_MISMATCH",
            "SEARCH frame order must exactly match the custody row-identity order",
        )
    target = dataset.target
    time_column = policy_payload["columns"]["time"]
    required = {"_row_id", target, time_column}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValidationPolicyError("MISSING_POLICY_COLUMN", f"missing required columns: {missing}")
    declared_times = tuple(policy_payload["ordering"]["time_values"])
    times = _integer_times(frame[time_column], column=time_column)
    observed_times = tuple(sorted(map(int, times.unique())))
    if observed_times != declared_times:
        raise ValidationPolicyError(
            "SEARCH_TIME_DOMAIN_MISMATCH",
            f"SEARCH time domain must be {list(declared_times)}; got {list(observed_times)}",
        )
    target_values = pd.to_numeric(frame[target], errors="coerce")
    if target_values.isna().any() or set(target_values.unique()) - {0, 1}:
        raise ValidationPolicyError("INVALID_BINARY_TARGET", "target must contain only classes 0 and 1")
    target_values = target_values.astype(int)
    row_ids = tuple(map(str, dataset.row_ids))
    folds: list[dict[str, Any]] = []
    for fold_spec in policy_payload["folds"]:
        fold_index = int(fold_spec["fold_index"])
        validation_time = int(fold_spec["validation_time_value"])
        train_times = set(map(int, fold_spec["train_time_values"]))
        train_mask = times.isin(train_times)
        validation_mask = times == validation_time
        roles: list[dict[str, str]] = []
        for position, row_id in enumerate(row_ids):
            if bool(validation_mask.iloc[position]):
                roles.append({"row_id": row_id, "role": "validation"})
            elif bool(train_mask.iloc[position]):
                roles.append({"row_id": row_id, "role": "train"})
            else:
                roles.append({
                    "row_id": row_id,
                    "role": "excluded",
                    "reason": "outside_fold_forward_window",
                })
        train_target = target_values[train_mask]
        validation_target = target_values[validation_mask]
        _check_fold_feasibility(
            fold_index=fold_index,
            train_target=train_target,
            validation_target=validation_target,
            policy=policy_payload,
        )
        counts = {
            "train": int(train_mask.sum()),
            "validation": int(validation_mask.sum()),
            "excluded": int((~train_mask & ~validation_mask).sum()),
        }
        folds.append({
            "fold_index": fold_index,
            "train_time_values": sorted(train_times),
            "validation_time_value": validation_time,
            "group_constraint_applied": False,
            "row_roles": roles,
            "search_role_counts": counts,
            "exclusion_reason_counts": {
                "outside_fold_forward_window": counts["excluded"],
                "group_conflict_with_validation": 0,
            },
            "class_balance": {
                "train": _class_balance(train_target),
                "validation": _class_balance(validation_target),
            },
        })
    sealed = _sealed_accounting(dataset)
    sealed_count = sum(item["count"] for item in sealed.values())
    custody_excluded = int(
        dataset.binding.get("row_accounting", {}).get("custody_excluded_count", 0)
        if isinstance(dataset.binding.get("row_accounting", {}), Mapping)
        else 0
    )
    total = len(frame) + sealed_count + custody_excluded
    payload = {
        "schema_version": PRIMARY_ASSIGNMENT_SCHEMA_VERSION,
        "artifact_kind": "temporal_primary_validation_assignment",
        "channel": "PRIMARY",
        "validation_semantics": "deployment_estimate_and_fixed_promotion_channel",
        "promotion_eligible": True,
        "policy_version": POLICY_VERSION,
        "assignment_binding": {
            "dataset_digest": str(dataset.binding["search_content_digest"]),
            "ordered_row_identity_digest": canonical_digest(list(row_ids)),
            "custody_search_membership_digest": str(dataset.binding.get("search_membership_digest", "")),
            "target_name": target,
            "task_type": str(dataset.binding.get("task_type", "binary")),
            "time_column": time_column,
            "group_column": None,
            "time_order": list(policy_payload["ordering"]["time_values"]),
            "ordering_rule": policy_payload["ordering"]["rule"],
            "seed": policy_payload["seed"]["value"],
            "policy_version": policy_payload["policy_version"],
            "policy_digest": policy_payload["policy_digest"],
        },
        "folds": folds,
        "non_search_roles": {
            "sealed": sealed,
            "custody_excluded": {"role": "excluded", "count": custody_excluded},
            "identity_disclosure": "sealed and non-SEARCH identities are never read or emitted",
        },
        "accounting": {
            "search_rows": len(frame),
            "sealed_rows": sealed_count,
            "custody_excluded_rows": custody_excluded,
            "total_rows": total,
            "per_fold_rule": "total = train + validation + excluded + sealed",
            "closes": all(
                total
                == fold["search_role_counts"]["train"]
                + fold["search_role_counts"]["validation"]
                + fold["search_role_counts"]["excluded"]
                + custody_excluded
                + sealed_count
                for fold in folds
            ),
        },
    }
    receipt = TemporalPrimaryAssignmentReceipt(_with_digest(payload, "assignment_digest"))
    validate_temporal_primary_assignment(receipt, dataset, policy)
    return receipt


def _fold_role_ids(fold: Mapping[str, Any], role: str) -> tuple[str, ...]:
    return tuple(
        str(item["row_id"])
        for item in fold["row_roles"]
        if item.get("role") == role
    )


def validate_validation_assignment(
    receipt: ValidationAssignmentReceipt,
    dataset: SearchDataset,
    policy: ValidationPolicy,
) -> None:
    """Validate semantic invariants before validating the self-digest."""
    payload = receipt.to_dict()
    if payload.get("artifact_kind") != "grouped_temporal_school_robustness_assignment":
        raise AssignmentViolation("WRONG_ASSIGNMENT_ARTIFACT", "not a School-robustness assignment")
    if payload.get("channel") != "SECONDARY" or payload.get("promotion_eligible") is not False:
        raise AssignmentViolation("PROMOTION_CHANNEL_MISMATCH", "School robustness cannot be promoted")
    policy_payload = policy.to_dict()
    expected_policy_digest = canonical_digest(_without_digest(policy_payload, "policy_digest"))
    if policy_payload.get("policy_digest") != expected_policy_digest:
        raise AssignmentViolation("POLICY_DIGEST_MISMATCH", "validation policy digest is invalid")
    validate_selection_identity(dataset.frame, dataset.row_ids)
    validate_content_binding(
        dataset.frame,
        str(dataset.binding["search_content_digest"]),
        expected_row_ids=dataset.row_ids,
    )
    binding = payload.get("assignment_binding", {})
    expected_binding = {
        "dataset_digest": str(dataset.binding["search_content_digest"]),
        "ordered_row_identity_digest": canonical_digest(list(map(str, dataset.row_ids))),
        "custody_search_membership_digest": str(dataset.binding.get("search_membership_digest", "")),
        "target_name": dataset.target,
        "task_type": str(dataset.binding.get("task_type", "binary")),
        "time_column": policy_payload["columns"]["time"],
        "group_column": policy_payload["columns"]["secondary_group"],
        "time_order": list(policy_payload["ordering"]["time_values"]),
        "ordering_rule": policy_payload["ordering"]["rule"],
        "seed": policy_payload["seed"]["value"],
        "policy_version": policy_payload["policy_version"],
        "policy_digest": policy_payload["policy_digest"],
    }
    if binding != expected_binding:
        raise AssignmentViolation("ASSIGNMENT_BINDING_MISMATCH", "assignment binding does not match dataset and policy")

    indexed = dataset.frame.set_index("_row_id", drop=False, verify_integrity=True)
    all_ids = tuple(map(str, dataset.row_ids))
    time_column = str(binding["time_column"])
    group_column = str(binding["group_column"])
    target_values = pd.to_numeric(indexed[dataset.target], errors="coerce").astype(int)
    folds = payload.get("folds", [])
    if len(folds) != len(policy_payload["folds"]):
        raise AssignmentViolation("FOLD_SET_MISMATCH", "assignment does not contain the six policy folds")
    for fold, fold_spec in zip(folds, policy_payload["folds"], strict=True):
        fold_index = int(fold["fold_index"])
        expected_fold_header = {
            "fold_index": int(fold_spec["fold_index"]),
            "train_time_values": list(fold_spec["train_time_values"]),
            "validation_time_value": int(fold_spec["validation_time_value"]),
        }
        observed_fold_header = {
            "fold_index": fold_index,
            "train_time_values": fold.get("train_time_values"),
            "validation_time_value": fold.get("validation_time_value"),
        }
        if observed_fold_header != expected_fold_header:
            raise AssignmentViolation(
                "FOLD_WINDOW_MISMATCH",
                f"fold {fold_index} does not match its versioned forward window",
            )
        roles = fold.get("row_roles", [])
        role_ids = tuple(str(item.get("row_id")) for item in roles)
        if role_ids != all_ids or len(set(role_ids)) != len(all_ids):
            raise AssignmentViolation(
                "ROW_ROLE_ACCOUNTING_FAILURE",
                f"fold {fold_index} does not assign every SEARCH identity exactly once in custody order",
            )
        train_ids = _fold_role_ids(fold, "train")
        validation_ids = _fold_role_ids(fold, "validation")
        train_times = _integer_times(indexed.loc[list(train_ids), time_column], column=time_column)
        validation_times = _integer_times(indexed.loc[list(validation_ids), time_column], column=time_column)
        if len(train_times) and len(validation_times) and int(train_times.max()) >= int(validation_times.min()):
            raise AssignmentViolation(
                "TIME_LEAKAGE_DETECTED",
                f"fold {fold_index} has training time >= validation time",
            )
        train_groups = set(indexed.loc[list(train_ids), group_column].map(_normalized_scalar))
        validation_groups = set(indexed.loc[list(validation_ids), group_column].map(_normalized_scalar))
        overlap = train_groups & validation_groups
        if overlap:
            raise AssignmentViolation(
                "GROUP_LEAKAGE_DETECTED",
                f"fold {fold_index} has {len(overlap)} normalized groups crossing train/validation",
            )
        validation_group_set = validation_groups
        train_time_set = set(map(int, fold_spec["train_time_values"]))
        validation_time = int(fold_spec["validation_time_value"])
        expected_roles: list[dict[str, str]] = []
        for row_id in all_ids:
            row = indexed.loc[row_id]
            row_time = int(row[time_column])
            row_group = _normalized_scalar(row[group_column])
            if row_time == validation_time:
                expected_roles.append({"row_id": row_id, "role": "validation"})
            elif row_time in train_time_set and row_group not in validation_group_set:
                expected_roles.append({"row_id": row_id, "role": "train"})
            elif row_time in train_time_set:
                expected_roles.append({
                    "row_id": row_id,
                    "role": "excluded",
                    "reason": "group_conflict_with_validation",
                })
            else:
                expected_roles.append({
                    "row_id": row_id,
                    "role": "excluded",
                    "reason": "outside_fold_forward_window",
                })
        if roles != expected_roles:
            raise AssignmentViolation(
                "ASSIGNMENT_RULE_MISMATCH",
                f"fold {fold_index} roles differ from the deterministic conflict rule",
            )
        observed_counts = {
            role: sum(item.get("role") == role for item in roles)
            for role in ("train", "validation", "excluded")
        }
        if observed_counts != fold.get("search_role_counts"):
            raise AssignmentViolation(
                "ROW_ROLE_COUNT_MISMATCH",
                f"fold {fold_index} stored role counts do not match its assignments",
            )
        expected_reasons = {
            reason: sum(item.get("reason") == reason for item in roles)
            for reason in ("group_conflict_with_validation", "outside_fold_forward_window")
        }
        if expected_reasons != fold.get("exclusion_reason_counts"):
            raise AssignmentViolation(
                "EXCLUSION_REASON_COUNT_MISMATCH",
                f"fold {fold_index} exclusion-reason counts are invalid",
            )
        expected_balance = {
            "train": _class_balance(target_values.loc[list(train_ids)]),
            "validation": _class_balance(target_values.loc[list(validation_ids)]),
        }
        if expected_balance != fold.get("class_balance"):
            raise AssignmentViolation(
                "CLASS_BALANCE_MISMATCH",
                f"fold {fold_index} class-balance receipt is invalid",
            )

    sealed = _sealed_accounting(dataset)
    sealed_count = sum(item["count"] for item in sealed.values())
    custody_excluded = int(
        dataset.binding.get("row_accounting", {}).get("custody_excluded_count", 0)
        if isinstance(dataset.binding.get("row_accounting", {}), Mapping)
        else 0
    )
    expected_accounting = {
        "search_rows": len(dataset.frame),
        "sealed_rows": sealed_count,
        "custody_excluded_rows": custody_excluded,
        "total_rows": len(dataset.frame) + sealed_count + custody_excluded,
        "per_fold_rule": "total = train + validation + excluded + sealed",
        "closes": True,
    }
    if payload.get("accounting") != expected_accounting:
        raise AssignmentViolation("ROW_ACCOUNTING_FAILURE", "stored assignment accounting is invalid")
    non_search = payload.get("non_search_roles", {})
    if non_search.get("sealed") != sealed or non_search.get("custody_excluded") != {
        "role": "excluded",
        "count": custody_excluded,
    }:
        raise AssignmentViolation("NON_SEARCH_ROLE_MISMATCH", "sealed/excluded aggregate roles changed")

    expected_digest = canonical_digest(_without_digest(payload, "assignment_digest"))
    if payload.get("assignment_digest") != expected_digest:
        raise AssignmentViolation("ASSIGNMENT_DIGEST_MISMATCH", "assignment digest is invalid")


def validate_temporal_primary_assignment(
    receipt: TemporalPrimaryAssignmentReceipt,
    dataset: SearchDataset,
    policy: ValidationPolicy,
) -> None:
    """Reject time leakage, group purging, alternate windows, or stale bindings."""
    payload = receipt.to_dict()
    policy_payload = policy.to_dict()
    if payload.get("artifact_kind") != "temporal_primary_validation_assignment":
        raise AssignmentViolation("WRONG_ASSIGNMENT_ARTIFACT", "not a temporal-primary assignment")
    if payload.get("channel") != "PRIMARY" or payload.get("promotion_eligible") is not True:
        raise AssignmentViolation("PROMOTION_CHANNEL_MISMATCH", "temporal primary must remain promotion-eligible")
    if policy_payload.get("policy_digest") != canonical_digest(
        _without_digest(policy_payload, "policy_digest")
    ):
        raise AssignmentViolation("POLICY_DIGEST_MISMATCH", "validation policy digest is invalid")
    validate_selection_identity(dataset.frame, dataset.row_ids)
    validate_content_binding(
        dataset.frame,
        str(dataset.binding["search_content_digest"]),
        expected_row_ids=dataset.row_ids,
    )
    expected_binding = {
        "dataset_digest": str(dataset.binding["search_content_digest"]),
        "ordered_row_identity_digest": canonical_digest(list(map(str, dataset.row_ids))),
        "custody_search_membership_digest": str(dataset.binding.get("search_membership_digest", "")),
        "target_name": dataset.target,
        "task_type": str(dataset.binding.get("task_type", "binary")),
        "time_column": policy_payload["columns"]["time"],
        "group_column": None,
        "time_order": list(policy_payload["ordering"]["time_values"]),
        "ordering_rule": policy_payload["ordering"]["rule"],
        "seed": policy_payload["seed"]["value"],
        "policy_version": policy_payload["policy_version"],
        "policy_digest": policy_payload["policy_digest"],
    }
    if payload.get("assignment_binding") != expected_binding:
        raise AssignmentViolation("ASSIGNMENT_BINDING_MISMATCH", "primary assignment binding changed")
    indexed = dataset.frame.set_index("_row_id", drop=False, verify_integrity=True)
    all_ids = tuple(map(str, dataset.row_ids))
    target_values = pd.to_numeric(indexed[dataset.target], errors="coerce").astype(int)
    folds = payload.get("folds", [])
    if len(folds) != 6:
        raise AssignmentViolation("FOLD_SET_MISMATCH", "primary assignment must contain six folds")
    for fold, fold_spec in zip(folds, policy_payload["folds"], strict=True):
        fold_index = int(fold_spec["fold_index"])
        train_time_set = set(map(int, fold_spec["train_time_values"]))
        validation_time = int(fold_spec["validation_time_value"])
        if {
            "fold_index": fold.get("fold_index"),
            "train_time_values": fold.get("train_time_values"),
            "validation_time_value": fold.get("validation_time_value"),
        } != {
            "fold_index": fold_index,
            "train_time_values": list(fold_spec["train_time_values"]),
            "validation_time_value": validation_time,
        }:
            raise AssignmentViolation("FOLD_WINDOW_MISMATCH", f"fold {fold_index} header changed")
        if fold.get("group_constraint_applied") is not False:
            raise AssignmentViolation("PRIMARY_GROUP_CONSTRAINT_DETECTED", "primary must not purge groups")
        roles = fold.get("row_roles", [])
        if tuple(str(item.get("row_id")) for item in roles) != all_ids:
            raise AssignmentViolation("ROW_ROLE_ACCOUNTING_FAILURE", f"fold {fold_index} identities changed")
        train_ids = _fold_role_ids(fold, "train")
        validation_ids = _fold_role_ids(fold, "validation")
        train_times = _integer_times(indexed.loc[list(train_ids), expected_binding["time_column"]], column=expected_binding["time_column"])
        validation_times = _integer_times(indexed.loc[list(validation_ids), expected_binding["time_column"]], column=expected_binding["time_column"])
        if len(train_times) and len(validation_times) and int(train_times.max()) >= int(validation_times.min()):
            raise AssignmentViolation("TIME_LEAKAGE_DETECTED", f"fold {fold_index} has training time >= validation time")
        expected_roles: list[dict[str, str]] = []
        for row_id in all_ids:
            row_time = int(indexed.loc[row_id, expected_binding["time_column"]])
            if row_time == validation_time:
                expected_roles.append({"row_id": row_id, "role": "validation"})
            elif row_time in train_time_set:
                expected_roles.append({"row_id": row_id, "role": "train"})
            else:
                expected_roles.append({"row_id": row_id, "role": "excluded", "reason": "outside_fold_forward_window"})
        if roles != expected_roles:
            raise AssignmentViolation("ASSIGNMENT_RULE_MISMATCH", f"fold {fold_index} is not temporal-only")
        counts = {
            role: sum(item.get("role") == role for item in roles)
            for role in ("train", "validation", "excluded")
        }
        if counts != fold.get("search_role_counts"):
            raise AssignmentViolation("ROW_ROLE_COUNT_MISMATCH", f"fold {fold_index} counts changed")
        if fold.get("exclusion_reason_counts") != {
            "outside_fold_forward_window": counts["excluded"],
            "group_conflict_with_validation": 0,
        }:
            raise AssignmentViolation("PRIMARY_GROUP_CONSTRAINT_DETECTED", "primary records a group purge")
        expected_balance = {
            "train": _class_balance(target_values.loc[list(train_ids)]),
            "validation": _class_balance(target_values.loc[list(validation_ids)]),
        }
        if fold.get("class_balance") != expected_balance:
            raise AssignmentViolation("CLASS_BALANCE_MISMATCH", f"fold {fold_index} balance changed")
    sealed = _sealed_accounting(dataset)
    sealed_count = sum(item["count"] for item in sealed.values())
    custody_excluded = int(
        dataset.binding.get("row_accounting", {}).get("custody_excluded_count", 0)
        if isinstance(dataset.binding.get("row_accounting", {}), Mapping)
        else 0
    )
    expected_accounting = {
        "search_rows": len(dataset.frame),
        "sealed_rows": sealed_count,
        "custody_excluded_rows": custody_excluded,
        "total_rows": len(dataset.frame) + sealed_count + custody_excluded,
        "per_fold_rule": "total = train + validation + excluded + sealed",
        "closes": True,
    }
    if payload.get("accounting") != expected_accounting:
        raise AssignmentViolation("ROW_ACCOUNTING_FAILURE", "primary accounting changed")
    non_search = payload.get("non_search_roles", {})
    if non_search.get("sealed") != sealed or non_search.get("custody_excluded") != {
        "role": "excluded",
        "count": custody_excluded,
    }:
        raise AssignmentViolation("NON_SEARCH_ROLE_MISMATCH", "primary non-SEARCH roles changed")
    expected_digest = canonical_digest(_without_digest(payload, "assignment_digest"))
    if payload.get("assignment_digest") != expected_digest:
        raise AssignmentViolation("ASSIGNMENT_DIGEST_MISMATCH", "primary assignment digest is invalid")


def audit_transform_training_boundaries(
    dataset: SearchDataset,
    candidate: CandidateSpec,
    assignment: ValidationAssignmentReceipt | TemporalPrimaryAssignmentReceipt,
    policy: ValidationPolicy,
    *,
    model_seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """Fit preprocessing/model pipelines on train rows only; compute no score."""
    from sklearn.pipeline import Pipeline

    if isinstance(assignment, TemporalPrimaryAssignmentReceipt):
        validate_temporal_primary_assignment(assignment, dataset, policy)
    elif isinstance(assignment, ValidationAssignmentReceipt):
        validate_validation_assignment(assignment, dataset, policy)
    else:
        raise ArtifactTypeError("NON_SUBSTITUTABLE_VALIDATION_ARTIFACT", "unknown assignment type")
    positions = {str(row_id): index for index, row_id in enumerate(dataset.row_ids)}
    features = v6_arms._feature_frame(dataset.frame, dataset.target).copy()
    features.index = pd.Index(dataset.row_ids, name="_row_id")
    target = dataset.frame[dataset.target].copy()
    target.index = features.index
    audits: list[dict[str, Any]] = []
    for fold in assignment.payload["folds"]:
        fold_index = int(fold["fold_index"])
        train_ids = _fold_role_ids(fold, "train")
        train_idx = [positions[row_id] for row_id in train_ids]
        audit = _assert_fit_search_subset(
            train_ids,
            dataset.row_ids,
            candidate_id=candidate.candidate_id,
            pair_id=f"fit-boundary/fold-{fold_index}",
        )
        train_features = features.iloc[train_idx]
        pipeline = Pipeline([
            ("preprocess", v6_arms._build_preprocessor(train_features)),
            ("model", candidate.estimator_factory(model_seed)),
        ])
        pipeline.fit(train_features, target.iloc[train_idx])
        audits.append(audit)
    return audits


def _iid_variance_channel(dataset: SearchDataset, candidate_id: str, policy: ValidationPolicy) -> IIDVarianceDiagnosticArtifact:
    from sklearn.model_selection import StratifiedKFold

    target = dataset.frame[dataset.target].astype(int)
    repeats: list[dict[str, Any]] = []
    for repeat_index, fold_seed in enumerate(DEFAULT_FOLD_SEED_SCHEDULE):
        splitter = StratifiedKFold(n_splits=5, shuffle=True, random_state=fold_seed)
        folds: list[dict[str, Any]] = []
        for fold_index, (train_idx, validation_idx) in enumerate(
            splitter.split(np.zeros(len(target)), target), start=1
        ):
            train_ids = [str(dataset.row_ids[index]) for index in train_idx]
            validation_ids = [str(dataset.row_ids[index]) for index in validation_idx]
            folds.append({
                "fold_index": fold_index,
                "train_identity_digest": canonical_digest(train_ids),
                "validation_identity_digest": canonical_digest(validation_ids),
                "train_rows": len(train_ids),
                "validation_rows": len(validation_ids),
            })
        repeats.append({"repeat_index": repeat_index, "fold_seed": fold_seed, "folds": folds})
    payload = {
        "schema_version": IID_ARTIFACT_SCHEMA_VERSION,
        "artifact_kind": IID_ARTIFACT_KIND,
        "channel": "DIAGNOSTIC",
        "candidate_id": candidate_id,
        "policy_digest": policy.payload["policy_digest"],
        "dataset_digest": str(dataset.binding["search_content_digest"]),
        "purpose": "IID_repeated_CV_variance_only",
        "promotion_eligible": False,
        "score_computation_permitted_in_phase2": False,
        "phase1_measurement_schema": "vixana.accuracy.measurement.1",
        "design": {
            "k_folds": 5,
            "fold_seeds": list(DEFAULT_FOLD_SEED_SCHEDULE),
            "model_seeds": list(DEFAULT_MODEL_SEED_SCHEDULE),
            "seed_axes_independent": True,
            "shuffle": True,
        },
        "repeat_assignments": repeats,
    }
    return IIDVarianceDiagnosticArtifact(_with_digest(payload, "artifact_digest"))


def build_candidate_validation_channels(
    dataset: SearchDataset,
    candidate_id: str,
    *,
    policy: ValidationPolicy | None = None,
    temporal_primary: TemporalPrimaryAssignmentReceipt | None = None,
    school_robustness: ValidationAssignmentReceipt | None = None,
) -> CandidateValidationChannels:
    """Emit all three score-free channels; partial or per-candidate selection has no API."""
    if not candidate_id:
        raise ValidationPolicyError("INVALID_CANDIDATE_ID", "candidate_id must be non-empty")
    policy = policy or build_study_validation_policy("v6_cls")
    temporal_primary = temporal_primary or generate_temporal_primary_assignment(dataset, policy)
    school_robustness = school_robustness or generate_validation_assignment(dataset, policy)
    validate_temporal_primary_assignment(temporal_primary, dataset, policy)
    validate_validation_assignment(school_robustness, dataset, policy)
    common = {
        "candidate_id": candidate_id,
        "policy_version": policy.payload["policy_version"],
        "policy_digest": policy.payload["policy_digest"],
        "dataset_digest": str(dataset.binding["search_content_digest"]),
        "score_computed": False,
        "score_fields_permitted": False,
    }
    primary = TemporalPromotionArtifact(_with_digest({
        "schema_version": PRIMARY_ARTIFACT_SCHEMA_VERSION,
        "artifact_kind": PRIMARY_ARTIFACT_KIND,
        "channel": "PRIMARY",
        "promotion_eligible": True,
        "assignment_digest": temporal_primary.payload["assignment_digest"],
        **common,
    }, "artifact_digest"))
    robustness = SchoolRobustnessArtifact(_with_digest({
        "schema_version": ROBUSTNESS_ARTIFACT_SCHEMA_VERSION,
        "artifact_kind": ROBUSTNESS_ARTIFACT_KIND,
        "channel": "SECONDARY",
        "promotion_eligible": False,
        "question": "generalize_to_schools_never_seen_in_training",
        "assignment_digest": school_robustness.payload["assignment_digest"],
        **common,
    }, "artifact_digest"))
    iid = _iid_variance_channel(dataset, candidate_id, policy)
    bundle = CandidateValidationChannels(primary, robustness, iid, str(policy.payload["policy_digest"]))
    validate_candidate_validation_channels(bundle, policy)
    return bundle


def validate_channel_artifact_type(artifact: Any, expected_kind: str) -> None:
    expected = {
        PRIMARY_ARTIFACT_KIND: (TemporalPromotionArtifact, PRIMARY_ARTIFACT_SCHEMA_VERSION, True),
        ROBUSTNESS_ARTIFACT_KIND: (SchoolRobustnessArtifact, ROBUSTNESS_ARTIFACT_SCHEMA_VERSION, False),
        IID_ARTIFACT_KIND: (IIDVarianceDiagnosticArtifact, IID_ARTIFACT_SCHEMA_VERSION, False),
    }
    expected_contract = expected.get(expected_kind)
    if expected_contract is None:
        raise ArtifactTypeError("NON_SUBSTITUTABLE_VALIDATION_ARTIFACT", f"unknown channel {expected_kind}")
    expected_type, expected_schema, promotion_eligible = expected_contract
    if (
        not isinstance(artifact, expected_type)
        or artifact.payload.get("artifact_kind") != expected_kind
        or artifact.payload.get("schema_version") != expected_schema
        or artifact.payload.get("promotion_eligible") is not promotion_eligible
    ):
        raise ArtifactTypeError(
            "NON_SUBSTITUTABLE_VALIDATION_ARTIFACT",
            f"artifact cannot substitute for {expected_kind}",
        )
    if artifact.payload.get("artifact_digest") != canonical_digest(
        _without_digest(artifact.payload, "artifact_digest")
    ):
        raise ArtifactTypeError("ARTIFACT_DIGEST_MISMATCH", f"{expected_kind} digest is invalid")


def validate_candidate_validation_channels(bundle: CandidateValidationChannels, policy: ValidationPolicy) -> None:
    if not isinstance(bundle, CandidateValidationChannels):
        raise ArtifactTypeError("PARTIAL_CHANNEL_EMISSION_REFUSED", "all three validation channels are required")
    validate_channel_artifact_type(bundle.temporal_primary, PRIMARY_ARTIFACT_KIND)
    validate_channel_artifact_type(bundle.school_robustness, ROBUSTNESS_ARTIFACT_KIND)
    validate_channel_artifact_type(bundle.iid_variance_diagnostic, IID_ARTIFACT_KIND)
    artifacts = (bundle.temporal_primary, bundle.school_robustness, bundle.iid_variance_diagnostic)
    candidate_ids = {str(artifact.payload.get("candidate_id")) for artifact in artifacts}
    policy_digests = {str(artifact.payload.get("policy_digest")) for artifact in artifacts}
    if len(candidate_ids) != 1 or policy_digests != {str(policy.payload["policy_digest"])}:
        raise ArtifactTypeError("PARTIAL_CHANNEL_EMISSION_REFUSED", "channels do not bind one candidate and policy")
    if policy.payload["channel_emission"]["promotion_channel"] != PRIMARY_ARTIFACT_KIND:
        raise ArtifactTypeError("PROMOTION_CHANNEL_MISMATCH", "promotion channel is not manifest-fixed")
    if any(key in artifact.payload for artifact in artifacts for key in ("score", "scores", "balanced_accuracy", "descriptive_mean")):
        raise ArtifactTypeError("SCORE_FIELD_PROHIBITED", "Phase-2 channel artifacts cannot contain scores")


def _write_typed_artifact(payload: Mapping[str, Any], path: str | Path) -> bytes:
    serialized = canonical_json_bytes(payload, pretty=True)
    Path(path).write_bytes(serialized)
    return serialized


def write_candidate_validation_channels(
    bundle: CandidateValidationChannels,
    policy: ValidationPolicy,
    output_paths: Mapping[str, str | Path],
) -> dict[str, str]:
    """Write all three channels and their index, or write nothing."""
    required = {"temporal_primary", "school_robustness", "iid_variance_diagnostic", "index"}
    if set(output_paths) != required:
        raise ArtifactTypeError(
            "PARTIAL_CHANNEL_EMISSION_REFUSED",
            f"output paths must contain exactly {sorted(required)}",
        )
    validate_candidate_validation_channels(bundle, policy)
    payloads = {
        "temporal_primary": bundle.temporal_primary.to_dict(),
        "school_robustness": bundle.school_robustness.to_dict(),
        "iid_variance_diagnostic": bundle.iid_variance_diagnostic.to_dict(),
        "index": _with_digest(bundle.to_dict(), "index_digest"),
    }
    serialized = {key: canonical_json_bytes(value, pretty=True) for key, value in payloads.items()}
    for key in ("temporal_primary", "school_robustness", "iid_variance_diagnostic", "index"):
        Path(output_paths[key]).write_bytes(serialized[key])
    return {key: sha256(value).hexdigest() for key, value in serialized.items()}


def mutated_receipt_with_digest(payload: Mapping[str, Any]) -> ValidationAssignmentReceipt:
    """Test/evidence helper: bind a controlled semantic mutation to its own digest."""
    return ValidationAssignmentReceipt(
        _with_digest(_without_digest(payload, "assignment_digest"), "assignment_digest")
    )


def mutated_primary_receipt_with_digest(payload: Mapping[str, Any]) -> TemporalPrimaryAssignmentReceipt:
    return TemporalPrimaryAssignmentReceipt(
        _with_digest(_without_digest(payload, "assignment_digest"), "assignment_digest")
    )


def build_controlled_mutation_evidence(
    dataset: SearchDataset,
    policy: ValidationPolicy,
    primary_assignment: TemporalPrimaryAssignmentReceipt,
    robustness_assignment: ValidationAssignmentReceipt,
) -> dict[str, Any]:
    """Prove primary TIME plus secondary TIME/GROUP controls and restoration."""
    primary_original = primary_assignment.to_dict()
    primary_original_bytes = canonical_json_bytes(primary_original, pretty=True)
    primary_time_payload = deepcopy(primary_original)
    primary_time_victim = next(
        item
        for fold in primary_time_payload["folds"]
        for item in fold["row_roles"]
        if item["role"] == "validation"
    )
    primary_time_victim["role"] = "train"
    primary_time_mutation = mutated_primary_receipt_with_digest(primary_time_payload)
    try:
        validate_temporal_primary_assignment(primary_time_mutation, dataset, policy)
    except AssignmentViolation as exc:
        primary_time_failure = exc.code
    else:  # pragma: no cover
        raise AssertionError("controlled primary TIME leakage mutation was accepted")

    original = robustness_assignment.to_dict()
    original_bytes = canonical_json_bytes(original, pretty=True)

    time_payload = deepcopy(original)
    time_victim = next(
        item
        for fold in time_payload["folds"]
        for item in fold["row_roles"]
        if item["role"] == "validation"
    )
    time_victim["role"] = "train"
    time_mutation = mutated_receipt_with_digest(time_payload)
    try:
        validate_validation_assignment(time_mutation, dataset, policy)
    except AssignmentViolation as exc:
        time_failure = exc.code
    else:  # pragma: no cover - a broken negative control
        raise AssertionError("controlled TIME leakage mutation was accepted")

    group_payload = deepcopy(original)
    group_victim = next(
        item
        for fold in group_payload["folds"]
        for item in fold["row_roles"]
        if item.get("reason") == "group_conflict_with_validation"
    )
    group_victim["role"] = "train"
    group_victim.pop("reason")
    group_mutation = mutated_receipt_with_digest(group_payload)
    try:
        validate_validation_assignment(group_mutation, dataset, policy)
    except AssignmentViolation as exc:
        group_failure = exc.code
    else:  # pragma: no cover - a broken negative control
        raise AssertionError("controlled GROUP leakage mutation was accepted")

    primary_restored = generate_temporal_primary_assignment(dataset, policy)
    primary_restored_bytes = canonical_json_bytes(primary_restored.to_dict(), pretty=True)
    restored = generate_validation_assignment(dataset, policy)
    restored_bytes = canonical_json_bytes(restored.to_dict(), pretty=True)
    evidence = {
        "schema_version": "vixana.accuracy.validation-mutation-evidence.2",
        "artifact_kind": "controlled_validation_policy_mutations",
        "temporal_primary_original": {
            "assignment_digest": primary_original["assignment_digest"],
            "byte_sha256": sha256(primary_original_bytes).hexdigest(),
        },
        "temporal_primary_time_leakage_mutation": {
            "mutation": "change one primary validation-year row role from validation to train",
            "mutated_assignment_digest": primary_time_mutation.payload["assignment_digest"],
            "failure_reason": primary_time_failure,
        },
        "temporal_primary_restoration": {
            "assignment_digest": primary_restored.payload["assignment_digest"],
            "byte_sha256": sha256(primary_restored_bytes).hexdigest(),
            "byte_identical": primary_restored_bytes == primary_original_bytes,
        },
        "school_robustness_original": {
            "assignment_digest": original["assignment_digest"],
            "byte_sha256": sha256(original_bytes).hexdigest(),
        },
        "school_robustness_time_leakage_mutation": {
            "mutation": "change one validation-year row role from validation to train",
            "mutated_assignment_digest": time_mutation.payload["assignment_digest"],
            "failure_reason": time_failure,
        },
        "school_robustness_group_leakage_mutation": {
            "mutation": "change one group-conflict exclusion role from excluded to train",
            "mutated_assignment_digest": group_mutation.payload["assignment_digest"],
            "failure_reason": group_failure,
        },
        "school_robustness_restoration": {
            "assignment_digest": restored.payload["assignment_digest"],
            "byte_sha256": sha256(restored_bytes).hexdigest(),
            "byte_identical": restored_bytes == original_bytes,
        },
    }
    if primary_time_failure != "TIME_LEAKAGE_DETECTED":
        raise AssertionError(f"primary TIME mutation failed for wrong reason: {primary_time_failure}")
    if time_failure != "TIME_LEAKAGE_DETECTED":
        raise AssertionError(f"TIME mutation failed for wrong reason: {time_failure}")
    if group_failure != "GROUP_LEAKAGE_DETECTED":
        raise AssertionError(f"GROUP mutation failed for wrong reason: {group_failure}")
    if not evidence["temporal_primary_restoration"]["byte_identical"]:
        raise AssertionError("primary assignment restoration was not byte-identical")
    if not evidence["school_robustness_restoration"]["byte_identical"]:
        raise AssertionError("School-robustness restoration was not byte-identical")
    return _with_digest(evidence, "evidence_digest")


def write_phase2_policy_artifacts(
    *,
    repo_root: str | Path,
    policy_path: str | Path,
    primary_assignment_path: str | Path,
    robustness_assignment_path: str | Path,
    mutation_path: str | Path,
    study_id: str = "v6_cls",
) -> dict[str, Any]:
    """Generate policy, both non-IID assignments, and score-free mutation evidence."""
    from backend.accuracy.measurement import load_v6_classification_search

    dataset = load_v6_classification_search(repo_root=repo_root)
    policy = build_study_validation_policy(study_id, repo_root=repo_root)
    primary = generate_temporal_primary_assignment(dataset, policy)
    robustness = generate_validation_assignment(dataset, policy)
    mutations = build_controlled_mutation_evidence(dataset, policy, primary, robustness)
    policy_bytes = _write_typed_artifact(policy.to_dict(), policy_path)
    primary_bytes = _write_typed_artifact(primary.to_dict(), primary_assignment_path)
    robustness_bytes = _write_typed_artifact(robustness.to_dict(), robustness_assignment_path)
    mutation_bytes = _write_typed_artifact(mutations, mutation_path)
    return {
        "policy_path": str(policy_path),
        "policy_sha256": sha256(policy_bytes).hexdigest(),
        "primary_assignment_path": str(primary_assignment_path),
        "primary_assignment_sha256": sha256(primary_bytes).hexdigest(),
        "primary_assignment_digest": primary.payload["assignment_digest"],
        "robustness_assignment_path": str(robustness_assignment_path),
        "robustness_assignment_sha256": sha256(robustness_bytes).hexdigest(),
        "robustness_assignment_digest": robustness.payload["assignment_digest"],
        "mutation_path": str(mutation_path),
        "mutation_sha256": sha256(mutation_bytes).hexdigest(),
        "primary_folds": [
            {
                "fold_index": fold["fold_index"],
                "train": fold["search_role_counts"]["train"],
                "validation": fold["search_role_counts"]["validation"],
                "excluded": fold["search_role_counts"]["excluded"],
                "exclusion_reasons": fold["exclusion_reason_counts"],
                "class_balance": fold["class_balance"],
            }
            for fold in primary.payload["folds"]
        ],
        "robustness_folds": [
            {
                "fold_index": fold["fold_index"],
                "train": fold["search_role_counts"]["train"],
                "validation": fold["search_role_counts"]["validation"],
                "excluded": fold["search_role_counts"]["excluded"],
                "exclusion_reasons": fold["exclusion_reason_counts"],
                "class_balance": fold["class_balance"],
            }
            for fold in robustness.payload["folds"]
        ],
        "accounting": primary.payload["accounting"],
        "mutations": {
            "primary_time": mutations["temporal_primary_time_leakage_mutation"],
            "primary_restoration": mutations["temporal_primary_restoration"],
            "robustness_time": mutations["school_robustness_time_leakage_mutation"],
            "robustness_group": mutations["school_robustness_group_leakage_mutation"],
            "robustness_restoration": mutations["school_robustness_restoration"],
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import json

    from backend.runtime_paths import REPO_ROOT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--policy-output",
        type=Path,
        default=REPO_ROOT / "docs/accuracy/phase2_validation_policy.json",
    )
    parser.add_argument(
        "--primary-assignment-output",
        type=Path,
        default=REPO_ROOT / "docs/accuracy/phase2_temporal_primary_assignment_receipt.json",
    )
    parser.add_argument(
        "--robustness-assignment-output",
        type=Path,
        default=REPO_ROOT / "docs/accuracy/phase2_validation_assignment_receipt.json",
    )
    parser.add_argument(
        "--mutation-output",
        type=Path,
        default=REPO_ROOT / "docs/accuracy/phase2_validation_mutation_receipt.json",
    )
    args = parser.parse_args(argv)
    summary = write_phase2_policy_artifacts(
        repo_root=REPO_ROOT,
        policy_path=args.policy_output,
        primary_assignment_path=args.primary_assignment_output,
        robustness_assignment_path=args.robustness_assignment_output,
        mutation_path=args.mutation_output,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
