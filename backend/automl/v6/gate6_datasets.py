"""Dataset lineage, role, contamination, and access custody for Gate 6."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from .canonical import canonical_digest
from .gate6_types import (
    CONTAMINATION_ORDER,
    ContaminationState,
    DatasetRole,
    require_digest,
    require_identity,
    require_unique,
)


class DatasetAccessKind(str, Enum):
    PREREGISTRATION_METADATA = "PREREGISTRATION_METADATA"
    DEVELOPMENT = "DEVELOPMENT"
    PROTECTED_PROMOTION = "PROTECTED_PROMOTION"
    PROTECTED_TERMINAL = "PROTECTED_TERMINAL"
    REFUSED = "REFUSED"


@dataclass(frozen=True, slots=True)
class DatasetSnapshotManifest:
    dataset_id: str
    snapshot_id: str
    dataset_family_id: str
    content_digest: str
    schema_digest: str
    unordered_row_membership_digest: str
    ordered_row_digest: str
    feature_identities: tuple[str, ...]
    target_bearing_columns: tuple[str, ...]
    row_count: int
    feature_count: int
    source_provenance: str
    privacy_classification: str
    parent_snapshot_ids: tuple[str, ...] = ()
    schema_version: str = "vixana.v6.dataset-snapshot/1.0"

    def __post_init__(self) -> None:
        for value, name in (
            (self.dataset_id, "dataset_id"),
            (self.snapshot_id, "snapshot_id"),
            (self.dataset_family_id, "dataset_family_id"),
            (self.source_provenance, "source_provenance"),
            (self.privacy_classification, "privacy_classification"),
        ):
            require_identity(value, name)
        for value, name in (
            (self.content_digest, "content_digest"),
            (self.schema_digest, "schema_digest"),
            (self.unordered_row_membership_digest, "unordered_row_membership_digest"),
            (self.ordered_row_digest, "ordered_row_digest"),
        ):
            require_digest(value, name)
        if self.row_count <= 0 or self.feature_count <= 0:
            raise ValueError("dataset dimensions must be positive")
        if len(self.feature_identities) != self.feature_count:
            raise ValueError("feature identity count does not match feature_count")
        require_unique(self.feature_identities, "feature_identities")
        require_unique(self.target_bearing_columns, "target_bearing_columns")
        require_unique(self.parent_snapshot_ids, "parent_snapshot_ids")
        if self.snapshot_id in self.parent_snapshot_ids:
            raise ValueError("dataset snapshot cannot be its own parent")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TaskManifest:
    task_id: str
    task_version: str
    snapshot_id: str
    snapshot_digest: str
    target_identity: str
    task_type: str
    class_vocabulary: tuple[str, ...]
    eligible_metrics: tuple[str, ...]
    population_policy_digest: str
    grouping_policy_digest: str
    preprocessing_boundary_digest: str
    schema_version: str = "vixana.v6.task-manifest/1.0"

    def __post_init__(self) -> None:
        for value, name in (
            (self.task_id, "task_id"),
            (self.task_version, "task_version"),
            (self.snapshot_id, "snapshot_id"),
            (self.target_identity, "target_identity"),
            (self.task_type, "task_type"),
        ):
            require_identity(value, name)
        for value, name in (
            (self.snapshot_digest, "snapshot_digest"),
            (self.population_policy_digest, "population_policy_digest"),
            (self.grouping_policy_digest, "grouping_policy_digest"),
            (self.preprocessing_boundary_digest, "preprocessing_boundary_digest"),
        ):
            require_digest(value, name)
        if not self.eligible_metrics:
            raise ValueError("task must declare eligible metrics")
        require_unique(self.eligible_metrics, "eligible_metrics")
        require_unique(self.class_vocabulary, "class_vocabulary")

    @property
    def identity(self) -> str:
        return f"{self.task_id}@{self.task_version}"

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class SplitManifest:
    split_id: str
    task_manifest_digest: str
    split_policy_digest: str
    seed: int
    search_ordered_rows_digest: str
    search_membership_digest: str
    promotion_ordered_rows_digest: str | None
    promotion_membership_digest: str | None
    terminal_ordered_rows_digest: str | None
    terminal_membership_digest: str | None
    overlap_validation_digest: str
    schema_version: str = "vixana.v6.split-manifest/1.0"

    def __post_init__(self) -> None:
        require_identity(self.split_id, "split_id")
        for value, name in (
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.split_policy_digest, "split_policy_digest"),
            (self.search_ordered_rows_digest, "search_ordered_rows_digest"),
            (self.search_membership_digest, "search_membership_digest"),
            (self.overlap_validation_digest, "overlap_validation_digest"),
        ):
            require_digest(value, name)
        pairs = (
            (self.promotion_ordered_rows_digest, self.promotion_membership_digest),
            (self.terminal_ordered_rows_digest, self.terminal_membership_digest),
        )
        for ordered, membership in pairs:
            if (ordered is None) != (membership is None):
                raise ValueError("protected split order and membership must appear together")
            if ordered is not None:
                require_digest(ordered, "protected ordered rows digest")
                require_digest(membership or "", "protected membership digest")

    @property
    def protected(self) -> bool:
        return self.promotion_membership_digest is not None

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class DatasetRoleAssignment:
    assignment_id: str
    task_manifest_digest: str
    snapshot_digest: str
    dataset_family_id: str
    role: DatasetRole
    contamination_state: ContaminationState
    permitted_tiers: tuple[str, ...]
    permitted_claims: tuple[str, ...]
    forbidden_downstream_uses: tuple[str, ...]
    sequence: int
    previous_assignment_digest: str | None = None
    schema_version: str = "vixana.v6.dataset-role/1.0"

    def __post_init__(self) -> None:
        require_identity(self.assignment_id, "assignment_id")
        require_identity(self.dataset_family_id, "dataset_family_id")
        require_digest(self.task_manifest_digest, "task_manifest_digest")
        require_digest(self.snapshot_digest, "snapshot_digest")
        if self.sequence < 0:
            raise ValueError("assignment sequence cannot be negative")
        if not self.permitted_tiers or not self.permitted_claims:
            raise ValueError("role assignment requires tiers and claims")
        require_unique(self.permitted_tiers, "permitted_tiers")
        require_unique(self.permitted_claims, "permitted_claims")
        require_unique(self.forbidden_downstream_uses, "forbidden_downstream_uses")
        if self.previous_assignment_digest is not None:
            require_digest(self.previous_assignment_digest, "previous_assignment_digest")
        if self.role is DatasetRole.LOCKED_EVALUATION and self.contamination_state not in {
            ContaminationState.PRISTINE,
            ContaminationState.METADATA_EXPOSED,
        }:
            raise ValueError("exposed data cannot be assigned LOCKED_EVALUATION")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def validate_role_transition(
    previous: DatasetRoleAssignment,
    current: DatasetRoleAssignment,
) -> None:
    if current.previous_assignment_digest != previous.digest:
        raise ValueError("role transition is detached from prior assignment")
    if current.sequence != previous.sequence + 1:
        raise ValueError("role transition sequence is not monotonic")
    if current.task_manifest_digest != previous.task_manifest_digest:
        raise ValueError("role transition cannot change task identity")
    if CONTAMINATION_ORDER[current.contamination_state] < CONTAMINATION_ORDER[
        previous.contamination_state
    ]:
        raise ValueError("contamination state cannot decrease")
    if current.role is DatasetRole.LOCKED_EVALUATION and previous.role is not current.role:
        raise ValueError("scientific privilege cannot increase to LOCKED_EVALUATION")


class DevelopmentSplitUsagePurpose(str, Enum):
    """Allowed and forbidden usage purposes for development split partitions."""

    FINAL_DEVELOPMENT_PREDICTION = "FINAL_DEVELOPMENT_PREDICTION"
    FINAL_DEVELOPMENT_METRIC_SCORING = "FINAL_DEVELOPMENT_METRIC_SCORING"
    PROPOSAL_GENERATION = "PROPOSAL_GENERATION"
    AGENT_CONTEXT = "AGENT_CONTEXT"
    PROGRAM_SCORING = "PROGRAM_SCORING"
    FEATURE_SELECTION = "FEATURE_SELECTION"
    INTERMEDIATE_TUNING = "INTERMEDIATE_TUNING"
    RESIDUAL_FEEDBACK = "RESIDUAL_FEEDBACK"
    PROMPT_CONSTRUCTION = "PROMPT_CONSTRUCTION"


def is_outer_evaluation_usage_permitted(purpose: DevelopmentSplitUsagePurpose | str) -> bool:
    """Returns True iff the purpose is permitted to access outer evaluation rows."""
    if isinstance(purpose, str):
        purpose = DevelopmentSplitUsagePurpose(purpose)
    return purpose in {
        DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION,
        DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_METRIC_SCORING,
    }


def is_inner_search_usage_permitted(purpose: DevelopmentSplitUsagePurpose | str) -> bool:
    """Returns True iff the purpose is permitted to access inner search rows."""
    if isinstance(purpose, str):
        purpose = DevelopmentSplitUsagePurpose(purpose)
    return purpose in {
        DevelopmentSplitUsagePurpose.PROPOSAL_GENERATION,
        DevelopmentSplitUsagePurpose.AGENT_CONTEXT,
        DevelopmentSplitUsagePurpose.PROGRAM_SCORING,
        DevelopmentSplitUsagePurpose.FEATURE_SELECTION,
        DevelopmentSplitUsagePurpose.INTERMEDIATE_TUNING,
    }


def validate_paired_task_split_manifest_agreement(
    arm2_split_manifest_digest: str,
    arm3_split_manifest_digest: str,
    expected_split_manifest_digest: str | None = None,
) -> None:
    """Ensures Arm 2 and Arm 3 reference the exact same DevelopmentNestedSplitManifest digest."""
    require_digest(arm2_split_manifest_digest, "arm2_split_manifest_digest")
    require_digest(arm3_split_manifest_digest, "arm3_split_manifest_digest")
    if arm2_split_manifest_digest != arm3_split_manifest_digest:
        raise ValueError(
            f"arm split digest mismatch: Arm 2 ({arm2_split_manifest_digest}) and Arm 3 ({arm3_split_manifest_digest}) "
            f"must bind the exact same DevelopmentNestedSplitManifest digest"
        )
    if expected_split_manifest_digest is not None:
        require_digest(expected_split_manifest_digest, "expected_split_manifest_digest")
        if arm2_split_manifest_digest != expected_split_manifest_digest:
            raise ValueError(
                f"arm split digest {arm2_split_manifest_digest} does not match expected manifest digest {expected_split_manifest_digest}"
            )


@dataclass(frozen=True, slots=True)
class DevelopmentNestedSplitManifest:
    """Explicit typed custody manifest representing DEVELOPMENT-only nested partitions and lineage.

    Protects against overloading Gate 3 protected search/promotion/terminal semantics by
    formally separating development evaluation holdouts from search partitions and strictly
    forbidding Promotion, Terminal, or LOCKED_EVALUATION roles.
    """

    split_id: str
    task_manifest_digest: str
    snapshot_manifest_digest: str
    dataset_role_assignment_digest: str
    role: DatasetRole
    openml_task_id: int
    estimation_procedure: str
    outer_policy_id: str
    outer_policy_version: str
    outer_repeat: int
    outer_fold: int
    inner_policy_id: str
    inner_policy_version: str
    inner_seed: int
    stable_hash_algorithm: str
    outer_train_ordered_rows_digest: str
    outer_train_row_count: int
    outer_evaluation_ordered_rows_digest: str
    outer_evaluation_row_count: int
    inner_fit_ordered_rows_digest: str
    inner_fit_row_count: int
    inner_search_validation_ordered_rows_digest: str
    inner_search_validation_row_count: int
    lineage_digest: str
    outer_train_row_ids: tuple[str, ...] = ()
    outer_evaluation_row_ids: tuple[str, ...] = ()
    inner_fit_row_ids: tuple[str, ...] = ()
    inner_search_validation_row_ids: tuple[str, ...] = ()
    schema_version: str = "vixana.v6.development-nested-split-manifest/1.0"

    def __post_init__(self) -> None:
        require_identity(self.split_id, "split_id")
        require_identity(self.estimation_procedure, "estimation_procedure")
        require_identity(self.outer_policy_id, "outer_policy_id")
        require_identity(self.outer_policy_version, "outer_policy_version")
        require_identity(self.inner_policy_id, "inner_policy_id")
        require_identity(self.inner_policy_version, "inner_policy_version")
        require_identity(self.stable_hash_algorithm, "stable_hash_algorithm")
        require_identity(self.schema_version, "schema_version")

        for value, name in (
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.snapshot_manifest_digest, "snapshot_manifest_digest"),
            (self.dataset_role_assignment_digest, "dataset_role_assignment_digest"),
            (self.outer_train_ordered_rows_digest, "outer_train_ordered_rows_digest"),
            (self.outer_evaluation_ordered_rows_digest, "outer_evaluation_ordered_rows_digest"),
            (self.inner_fit_ordered_rows_digest, "inner_fit_ordered_rows_digest"),
            (self.inner_search_validation_ordered_rows_digest, "inner_search_validation_ordered_rows_digest"),
            (self.lineage_digest, "lineage_digest"),
        ):
            require_digest(value, name)

        # Section 14: Development role only
        if self.role is not DatasetRole.DEVELOPMENT:
            raise ValueError(
                f"DevelopmentNestedSplitManifest role must be DatasetRole.DEVELOPMENT, got {self.role}. "
                f"Promotion, Terminal, LOCKED_EVALUATION, and protected roles are strictly forbidden."
            )

        if self.openml_task_id <= 0:
            raise ValueError("openml_task_id must be positive")
        if self.outer_repeat < 0 or self.outer_fold < 0:
            raise ValueError("outer_repeat and outer_fold cannot be negative")
        if self.inner_seed < 0:
            raise ValueError("inner_seed cannot be negative")

        for count, name in (
            (self.outer_train_row_count, "outer_train_row_count"),
            (self.outer_evaluation_row_count, "outer_evaluation_row_count"),
            (self.inner_fit_row_count, "inner_fit_row_count"),
            (self.inner_search_validation_row_count, "inner_search_validation_row_count"),
        ):
            if count <= 0:
                raise ValueError(f"{name} must be positive, got {count}")

        # Section 11: Inner lineage row counts: inner_fit + inner_search_val == outer_train
        if self.inner_fit_row_count + self.inner_search_validation_row_count != self.outer_train_row_count:
            raise ValueError(
                f"inner partition row counts ({self.inner_fit_row_count} + {self.inner_search_validation_row_count} = "
                f"{self.inner_fit_row_count + self.inner_search_validation_row_count}) must exactly equal outer_train_row_count ({self.outer_train_row_count})"
            )

        if self.outer_train_ordered_rows_digest == self.outer_evaluation_ordered_rows_digest:
            raise ValueError("outer_train and outer_evaluation digests must be distinct")
        if self.inner_fit_ordered_rows_digest == self.inner_search_validation_ordered_rows_digest:
            raise ValueError("inner_fit and inner_search_validation digests must be distinct")

        # Invariant checks when row IDs are provided
        if self.outer_train_row_ids or self.outer_evaluation_row_ids or self.inner_fit_row_ids or self.inner_search_validation_row_ids:
            if len(self.outer_train_row_ids) != self.outer_train_row_count:
                raise ValueError("outer_train_row_ids length must match outer_train_row_count")
            if len(self.outer_evaluation_row_ids) != self.outer_evaluation_row_count:
                raise ValueError("outer_evaluation_row_ids length must match outer_evaluation_row_count")
            if len(self.inner_fit_row_ids) != self.inner_fit_row_count:
                raise ValueError("inner_fit_row_ids length must match inner_fit_row_count")
            if len(self.inner_search_validation_row_ids) != self.inner_search_validation_row_count:
                raise ValueError("inner_search_validation_row_ids length must match inner_search_validation_row_count")

            require_unique(self.outer_train_row_ids, "outer_train_row_ids")
            require_unique(self.outer_evaluation_row_ids, "outer_evaluation_row_ids")
            require_unique(self.inner_fit_row_ids, "inner_fit_row_ids")
            require_unique(self.inner_search_validation_row_ids, "inner_search_validation_row_ids")

            s_outer_train = set(self.outer_train_row_ids)
            s_outer_eval = set(self.outer_evaluation_row_ids)
            s_inner_fit = set(self.inner_fit_row_ids)
            s_inner_val = set(self.inner_search_validation_row_ids)

            # Section 10: outer_train ∩ outer_evaluation = ∅
            if not s_outer_train.isdisjoint(s_outer_eval):
                raise ValueError("outer_train and outer_evaluation partitions must be disjoint")

            # Section 11: inner_fit ∩ inner_search_validation = ∅
            if not s_inner_fit.isdisjoint(s_inner_val):
                raise ValueError("inner_fit and inner_search_validation partitions must be disjoint")

            # Section 11: inner_fit ∪ inner_search_validation = outer_train
            if s_inner_fit.union(s_inner_val) != s_outer_train:
                raise ValueError("inner_fit union inner_search_validation must exactly equal outer_train")

            # Section 12: outer_evaluation isolation from both inner partitions
            if not s_outer_eval.isdisjoint(s_inner_fit):
                raise ValueError("outer_evaluation rows must not appear in inner_fit")
            if not s_outer_eval.isdisjoint(s_inner_val):
                raise ValueError("outer_evaluation rows must not appear in inner_search_validation")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def total_task_row_count(self) -> int:
        return self.outer_train_row_count + self.outer_evaluation_row_count

    def check_outer_evaluation_access(self, purpose: DevelopmentSplitUsagePurpose | str) -> None:
        """Enforces that outer evaluation rows are accessed strictly for final prediction and scoring."""
        if isinstance(purpose, str):
            purpose = DevelopmentSplitUsagePurpose(purpose)
        if not is_outer_evaluation_usage_permitted(purpose):
            raise ValueError(
                f"outer_evaluation access is strictly forbidden for purpose {purpose.value}. "
                f"Outer evaluation rows may only be accessed for final DEVELOPMENT prediction and scoring."
            )

    def check_inner_search_access(self, purpose: DevelopmentSplitUsagePurpose | str) -> None:
        """Enforces that inner search rows are accessed strictly for search/treatment construction."""
        if isinstance(purpose, str):
            purpose = DevelopmentSplitUsagePurpose(purpose)
        if not is_inner_search_usage_permitted(purpose):
            raise ValueError(
                f"inner search access is not permitted for purpose {purpose.value}."
            )

    def check_arm_manifest_agreement(self, other_manifest_digest: str) -> None:
        """Ensures this manifest digest matches the paired arm's split manifest digest."""
        require_digest(other_manifest_digest, "other_manifest_digest")
        if other_manifest_digest != self.digest:
            raise ValueError(
                f"arm split digest mismatch: expected {self.digest}, got {other_manifest_digest}"
            )


def validate_development_nested_split_lineage(
    *,
    manifest: DevelopmentNestedSplitManifest,
    task_manifest: TaskManifest | None = None,
    snapshot_manifest: DatasetSnapshotManifest | None = None,
    role_assignment: DatasetRoleAssignment | None = None,
) -> None:
    """Validates lineage bindings between a DevelopmentNestedSplitManifest and its parent manifests."""
    if manifest.role is not DatasetRole.DEVELOPMENT:
        raise ValueError(f"manifest role must be DEVELOPMENT, got {manifest.role}")
    if task_manifest is not None:
        if manifest.task_manifest_digest != task_manifest.digest:
            raise ValueError(
                f"task manifest digest mismatch: manifest binds {manifest.task_manifest_digest}, "
                f"provided task manifest has {task_manifest.digest}"
            )
    if snapshot_manifest is not None:
        if manifest.snapshot_manifest_digest != snapshot_manifest.digest:
            raise ValueError(
                f"snapshot manifest digest mismatch: manifest binds {manifest.snapshot_manifest_digest}, "
                f"provided snapshot has {snapshot_manifest.digest}"
            )
    if role_assignment is not None:
        if manifest.dataset_role_assignment_digest != role_assignment.digest:
            raise ValueError(
                f"role assignment digest mismatch: manifest binds {manifest.dataset_role_assignment_digest}, "
                f"provided role assignment has {role_assignment.digest}"
            )
        if role_assignment.role is not DatasetRole.DEVELOPMENT:
            raise ValueError(
                f"role assignment role must be DEVELOPMENT, got {role_assignment.role}"
            )
        if role_assignment.task_manifest_digest != manifest.task_manifest_digest:
            raise ValueError("role assignment task manifest digest mismatch")
        if role_assignment.snapshot_digest != manifest.snapshot_manifest_digest:
            raise ValueError("role assignment snapshot digest mismatch")


@dataclass(frozen=True, slots=True)
class IsolationException:
    exception_id: str
    first_family_id: str
    first_snapshot_digest: str
    second_family_id: str
    second_snapshot_digest: str
    relationship_policy_digest: str
    evidence_digest: str
    committed_before_access_sequence: int
    schema_version: str = "vixana.v6.dataset-isolation-exception/2.0"

    def __post_init__(self) -> None:
        require_identity(self.exception_id, "exception_id")
        for value, name in (
            (self.first_family_id, "first_family_id"),
            (self.second_family_id, "second_family_id"),
        ):
            require_identity(value, name)
        for value, name in (
            (self.first_snapshot_digest, "first_snapshot_digest"),
            (self.second_snapshot_digest, "second_snapshot_digest"),
            (self.relationship_policy_digest, "relationship_policy_digest"),
            (self.evidence_digest, "evidence_digest"),
        ):
            require_digest(value, name)
        endpoint1 = (self.first_family_id, self.first_snapshot_digest)
        endpoint2 = (self.second_family_id, self.second_snapshot_digest)
        if endpoint1 == endpoint2:
            raise ValueError("isolation exception endpoints must be distinct")
        if self.committed_before_access_sequence < 0:
            raise ValueError("isolation exception sequence cannot be negative")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PreregistrationDatasetView:
    view_id: str
    task_manifest_digest: str
    context_policy_digest: str
    task_type: str
    metric_eligibility: tuple[str, ...]
    coarse_size_bucket: str
    coarse_class_bucket: str
    exposed_fields: tuple[str, ...]
    schema_version: str = "vixana.v6.preregistration-dataset-view/1.0"

    def __post_init__(self) -> None:
        require_identity(self.view_id, "view_id")
        require_digest(self.task_manifest_digest, "task_manifest_digest")
        require_digest(self.context_policy_digest, "context_policy_digest")
        for value in (self.task_type, self.coarse_size_bucket, self.coarse_class_bucket):
            require_identity(value, "bounded preregistration field")
        allowed = {
            "task_type",
            "metric_eligibility",
            "coarse_size_bucket",
            "coarse_class_bucket",
        }
        if not set(self.exposed_fields).issubset(allowed):
            raise ValueError("preregistration view exposes a forbidden field")
        require_unique(self.exposed_fields, "exposed_fields")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class DatasetAccessReceipt:
    sequence: int
    task_manifest_digest: str
    role_assignment_digest: str
    access_kind: DatasetAccessKind
    requested_artifact_digest: str
    allowed: bool
    reason_code: str
    previous_receipt_digest: str | None
    schema_version: str = "vixana.v6.dataset-access-receipt/1.0"

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("access sequence cannot be negative")
        for value, name in (
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.role_assignment_digest, "role_assignment_digest"),
            (self.requested_artifact_digest, "requested_artifact_digest"),
        ):
            require_digest(value, name)
        require_identity(self.reason_code, "reason_code")
        if self.previous_receipt_digest is not None:
            require_digest(self.previous_receipt_digest, "previous_receipt_digest")
        if self.access_kind is DatasetAccessKind.REFUSED and self.allowed:
            raise ValueError("refused dataset access cannot be allowed")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class DatasetAccessLedger:
    def __init__(self, receipts: Iterable[DatasetAccessReceipt] = ()) -> None:
        self._receipts: list[DatasetAccessReceipt] = []
        for receipt in receipts:
            self._append_existing(receipt)

    @property
    def receipts(self) -> tuple[DatasetAccessReceipt, ...]:
        return tuple(self._receipts)

    def record(
        self,
        *,
        task_manifest_digest: str,
        role_assignment_digest: str,
        access_kind: DatasetAccessKind,
        requested_artifact_digest: str,
        allowed: bool,
        reason_code: str,
    ) -> DatasetAccessReceipt:
        receipt = DatasetAccessReceipt(
            sequence=len(self._receipts),
            task_manifest_digest=task_manifest_digest,
            role_assignment_digest=role_assignment_digest,
            access_kind=access_kind,
            requested_artifact_digest=requested_artifact_digest,
            allowed=allowed,
            reason_code=reason_code,
            previous_receipt_digest=(
                self._receipts[-1].digest if self._receipts else None
            ),
        )
        self._receipts.append(receipt)
        return receipt

    def _append_existing(self, receipt: DatasetAccessReceipt) -> None:
        expected_sequence = len(self._receipts)
        expected_previous = self._receipts[-1].digest if self._receipts else None
        if receipt.sequence != expected_sequence:
            raise ValueError("dataset access ledger sequence is incomplete")
        if receipt.previous_receipt_digest != expected_previous:
            raise ValueError("dataset access ledger chain is broken")
        self._receipts.append(receipt)


def _resolve_transitive_ancestor_ids(
    manifests_by_id: dict[str, DatasetSnapshotManifest],
) -> dict[str, set[str]]:
    ancestors_by_id: dict[str, set[str]] = {}

    def get_ancestors(snapshot_id: str, path: tuple[str, ...]) -> set[str]:
        if snapshot_id in ancestors_by_id:
            return ancestors_by_id[snapshot_id]
        if snapshot_id in path:
            cycle_str = " -> ".join(path + (snapshot_id,))
            raise ValueError(f"lineage contains a cycle: {cycle_str}")
        manifest = manifests_by_id.get(snapshot_id)
        if manifest is None:
            raise ValueError(f"referenced parent snapshot ID {snapshot_id} not found in manifests")
        ancestors: set[str] = set()
        for parent_id in manifest.parent_snapshot_ids:
            ancestors.add(parent_id)
            ancestors.update(get_ancestors(parent_id, path + (snapshot_id,)))
        ancestors_by_id[snapshot_id] = ancestors
        return ancestors

    for snap_id in manifests_by_id:
        get_ancestors(snap_id, ())
    return ancestors_by_id


def assert_locked_isolation(
    locked: DatasetRoleAssignment,
    others: Iterable[DatasetRoleAssignment],
    *,
    snapshot_manifests: Iterable[DatasetSnapshotManifest],
    exceptions: Iterable[IsolationException] = (),
    first_access_sequence: int | None = None,
) -> None:
    if locked.role is not DatasetRole.LOCKED_EVALUATION:
        raise ValueError("isolation check requires a locked role assignment")

    manifests_by_id: dict[str, DatasetSnapshotManifest] = {}
    manifests_by_digest: dict[str, DatasetSnapshotManifest] = {}

    for manifest in snapshot_manifests:
        existing_id = manifests_by_id.get(manifest.snapshot_id)
        if existing_id is not None and existing_id.digest != manifest.digest:
            raise ValueError(f"inconsistent snapshot manifests for snapshot_id {manifest.snapshot_id}")
        manifests_by_id[manifest.snapshot_id] = manifest

        existing_digest = manifests_by_digest.get(manifest.digest)
        if existing_digest is not None and existing_digest.snapshot_id != manifest.snapshot_id:
            raise ValueError(f"incompatible snapshot manifests for digest {manifest.digest}")
        manifests_by_digest[manifest.digest] = manifest

    locked_snapshot = manifests_by_digest.get(locked.snapshot_digest)
    if locked_snapshot is None:
        raise ValueError(f"locked assignment snapshot digest {locked.snapshot_digest} not found in manifests")

    ancestors_by_id = _resolve_transitive_ancestor_ids(manifests_by_id)

    exception_map = {
        frozenset({
            (ex.first_family_id, ex.first_snapshot_digest),
            (ex.second_family_id, ex.second_snapshot_digest),
        }): ex
        for ex in exceptions
    }

    for other in others:
        if other.task_manifest_digest == locked.task_manifest_digest:
            raise ValueError("one task version cannot have multiple primary roles")
        if other.snapshot_digest == locked.snapshot_digest:
            raise ValueError("locked and non-locked tasks share a data snapshot")

        other_snapshot = manifests_by_digest.get(other.snapshot_digest)
        if other_snapshot is None:
            raise ValueError(f"exposed assignment snapshot digest {other.snapshot_digest} not found in manifests")

        family_overlap = (other.dataset_family_id == locked.dataset_family_id)

        locked_ancestors = ancestors_by_id[locked_snapshot.snapshot_id]
        other_ancestors = ancestors_by_id[other_snapshot.snapshot_id]
        lineage_overlap = (
            other_snapshot.snapshot_id in locked_ancestors
            or locked_snapshot.snapshot_id in other_ancestors
            or bool(locked_ancestors & other_ancestors)
        )

        if not family_overlap and not lineage_overlap:
            continue

        endpoint_pair = frozenset({
            (locked.dataset_family_id, locked.snapshot_digest),
            (other.dataset_family_id, other.snapshot_digest),
        })
        exception = exception_map.get(endpoint_pair)
        if exception is None:
            if family_overlap and lineage_overlap:
                reason = "dataset family and derivation ancestry overlap"
            elif family_overlap:
                reason = "dataset family overlap"
            else:
                reason = "derivation ancestry overlap"
            raise ValueError(
                f"locked task overlaps an exposed dataset ({reason}) without an exact isolation exception"
            )

        if first_access_sequence is None:
            raise ValueError(
                "dataset isolation exception timing is unverified: first_access_sequence is required"
            )
        if exception.committed_before_access_sequence >= first_access_sequence:
            raise ValueError("dataset isolation exception was not preregistered")
