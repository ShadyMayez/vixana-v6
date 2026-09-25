from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_datasets import (
    DatasetAccessKind,
    DatasetAccessLedger,
    DatasetAccessReceipt,
    DatasetRoleAssignment,
    DatasetSnapshotManifest,
    DevelopmentNestedSplitManifest,
    DevelopmentSplitUsagePurpose,
    IsolationException,
    PreregistrationDatasetView,
    SplitManifest,
    TaskManifest,
    assert_locked_isolation,
    is_inner_search_usage_permitted,
    is_outer_evaluation_usage_permitted,
    validate_development_nested_split_lineage,
    validate_paired_task_split_manifest_agreement,
    validate_role_transition,
)
from backend.automl.v6.gate6_types import (
    ContaminationState,
    DatasetRole,
)


def _digest(label: str) -> str:
    return canonical_digest({"label": label})


def _valid_snapshot(
    *,
    dataset_id: str = "ds_01",
    snapshot_id: str = "snap_01",
    dataset_family_id: str = "fam_01",
    content_digest: str | None = None,
    parent_snapshot_ids: tuple[str, ...] = (),
) -> DatasetSnapshotManifest:
    return DatasetSnapshotManifest(
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        dataset_family_id=dataset_family_id,
        content_digest=content_digest or _digest(f"content_{snapshot_id}"),
        schema_digest=_digest(f"schema_{snapshot_id}"),
        unordered_row_membership_digest=_digest(f"rows_{snapshot_id}"),
        ordered_row_digest=_digest(f"ordered_{snapshot_id}"),
        feature_identities=("feat_a", "feat_b"),
        target_bearing_columns=("target",),
        row_count=100,
        feature_count=2,
        source_provenance="local_repo",
        privacy_classification="PUBLIC",
        parent_snapshot_ids=parent_snapshot_ids,
    )


def _valid_task(
    *,
    task_id: str = "task_01",
    task_version: str = "1.0.0",
    snapshot_id: str = "snap_01",
    snapshot_digest: str | None = None,
    target_identity: str = "target",
    task_type: str = "binary",
    class_vocabulary: tuple[str, ...] = ("0", "1"),
) -> TaskManifest:
    return TaskManifest(
        task_id=task_id,
        task_version=task_version,
        snapshot_id=snapshot_id,
        snapshot_digest=snapshot_digest or _digest(snapshot_id),
        target_identity=target_identity,
        task_type=task_type,
        class_vocabulary=class_vocabulary,
        eligible_metrics=("roc_auc", "log_loss"),
        population_policy_digest=_digest("pop_policy"),
        grouping_policy_digest=_digest("group_policy"),
        preprocessing_boundary_digest=_digest("prep_boundary"),
    )


def _valid_split(
    *,
    split_id: str = "split_01",
    task_manifest_digest: str | None = None,
    search_ordered_rows_digest: str | None = None,
    promotion_ordered_rows_digest: str | None = None,
    promotion_membership_digest: str | None = None,
) -> SplitManifest:
    return SplitManifest(
        split_id=split_id,
        task_manifest_digest=task_manifest_digest or _digest("task_01"),
        split_policy_digest=_digest("split_policy"),
        seed=42,
        search_ordered_rows_digest=search_ordered_rows_digest or _digest("search_ordered"),
        search_membership_digest=_digest("search_membership"),
        promotion_ordered_rows_digest=promotion_ordered_rows_digest,
        promotion_membership_digest=promotion_membership_digest,
        terminal_ordered_rows_digest=None,
        terminal_membership_digest=None,
        overlap_validation_digest=_digest("overlap_valid"),
    )


def _valid_role_assignment(
    *,
    assignment_id: str = "role_assign_01",
    task_manifest_digest: str | None = None,
    snapshot_digest: str | None = None,
    dataset_family_id: str = "fam_01",
    role: DatasetRole = DatasetRole.DEVELOPMENT,
    contamination_state: ContaminationState = ContaminationState.DEVELOPMENT_EXPOSED,
    sequence: int = 0,
    previous_assignment_digest: str | None = None,
) -> DatasetRoleAssignment:
    return DatasetRoleAssignment(
        assignment_id=assignment_id,
        task_manifest_digest=task_manifest_digest or _digest("task_01"),
        snapshot_digest=snapshot_digest or _digest("snap_01"),
        dataset_family_id=dataset_family_id,
        role=role,
        contamination_state=contamination_state,
        permitted_tiers=("TIER_A", "TIER_B") if role is DatasetRole.DEVELOPMENT else ("TIER_E",),
        permitted_claims=("DEV_CLAIM",) if role is DatasetRole.DEVELOPMENT else ("LOCKED_CLAIM",),
        forbidden_downstream_uses=("LOCKED_EVALUATION",) if role is DatasetRole.DEVELOPMENT else (),
        sequence=sequence,
        previous_assignment_digest=previous_assignment_digest,
    )


def _valid_exception(
    *,
    exception_id: str = "ex_01",
    first_family_id: str = "fam_01",
    first_snapshot_digest: str = "a" * 64,
    second_family_id: str = "fam_02",
    second_snapshot_digest: str = "b" * 64,
    committed_before_access_sequence: int = 0,
) -> IsolationException:
    return IsolationException(
        exception_id=exception_id,
        first_family_id=first_family_id,
        first_snapshot_digest=first_snapshot_digest,
        second_family_id=second_family_id,
        second_snapshot_digest=second_snapshot_digest,
        relationship_policy_digest=_digest("rel_policy"),
        evidence_digest=_digest("evidence"),
        committed_before_access_sequence=committed_before_access_sequence,
    )


def _valid_nested_split(
    *,
    split_id: str = "split_nested_01",
    task_manifest_digest: str | None = None,
    snapshot_manifest_digest: str | None = None,
    dataset_role_assignment_digest: str | None = None,
    role: DatasetRole = DatasetRole.DEVELOPMENT,
    openml_task_id: int = 168757,
    estimation_procedure: str = "10-fold Crossvalidation",
    outer_policy_id: str = "OPENML_REPEAT0_FOLD0_V1",
    outer_policy_version: str = "1.0.0",
    outer_repeat: int = 0,
    outer_fold: int = 0,
    inner_policy_id: str = "TIER_C_INNER_STRATIFIED_SPLIT_V1",
    inner_policy_version: str = "1.0.0",
    inner_seed: int = 42,
    stable_hash_algorithm: str = "SHA-256",
    outer_train_row_ids: tuple[str, ...] = (
        "row_0", "row_1", "row_2", "row_3", "row_4",
        "row_5", "row_6", "row_7", "row_8", "row_9",
    ),
    outer_evaluation_row_ids: tuple[str, ...] = ("row_10", "row_11"),
    inner_fit_row_ids: tuple[str, ...] = (
        "row_0", "row_1", "row_2", "row_3", "row_4", "row_5", "row_6", "row_7",
    ),
    inner_search_validation_row_ids: tuple[str, ...] = ("row_8", "row_9"),
    lineage_digest: str | None = None,
    schema_version: str = "vixana.v6.development-nested-split-manifest/1.0",
) -> DevelopmentNestedSplitManifest:
    outer_train_digest = canonical_digest({"rows": outer_train_row_ids})
    outer_eval_digest = canonical_digest({"rows": outer_evaluation_row_ids})
    inner_fit_digest = canonical_digest({"rows": inner_fit_row_ids})
    inner_val_digest = canonical_digest({"rows": inner_search_validation_row_ids})

    return DevelopmentNestedSplitManifest(
        split_id=split_id,
        task_manifest_digest=task_manifest_digest or _digest("task_01"),
        snapshot_manifest_digest=snapshot_manifest_digest or _digest("snap_01"),
        dataset_role_assignment_digest=dataset_role_assignment_digest or _digest("role_assign_01"),
        role=role,
        openml_task_id=openml_task_id,
        estimation_procedure=estimation_procedure,
        outer_policy_id=outer_policy_id,
        outer_policy_version=outer_policy_version,
        outer_repeat=outer_repeat,
        outer_fold=outer_fold,
        inner_policy_id=inner_policy_id,
        inner_policy_version=inner_policy_version,
        inner_seed=inner_seed,
        stable_hash_algorithm=stable_hash_algorithm,
        outer_train_ordered_rows_digest=outer_train_digest,
        outer_train_row_count=len(outer_train_row_ids),
        outer_evaluation_ordered_rows_digest=outer_eval_digest,
        outer_evaluation_row_count=len(outer_evaluation_row_ids),
        inner_fit_ordered_rows_digest=inner_fit_digest,
        inner_fit_row_count=len(inner_fit_row_ids),
        inner_search_validation_ordered_rows_digest=inner_val_digest,
        inner_search_validation_row_count=len(inner_search_validation_row_ids),
        lineage_digest=lineage_digest or _digest("nested_lineage"),
        outer_train_row_ids=outer_train_row_ids,
        outer_evaluation_row_ids=outer_evaluation_row_ids,
        inner_fit_row_ids=inner_fit_row_ids,
        inner_search_validation_row_ids=inner_search_validation_row_ids,
        schema_version=schema_version,
    )


# A. Dataset Snapshot Identity
def test_dataset_snapshot_manifest_identity_and_immutability() -> None:
    snap1 = _valid_snapshot()
    snap2 = _valid_snapshot()
    snap3 = _valid_snapshot(content_digest=_digest("different_content"))

    assert snap1.digest == snap2.digest
    assert snap1.digest != snap3.digest

    with pytest.raises(FrozenInstanceError):
        snap1.dataset_id = "mutated"  # type: ignore[misc]

    # Snapshot cannot be its own parent
    with pytest.raises(ValueError, match="dataset snapshot cannot be its own parent"):
        _valid_snapshot(snapshot_id="snap_x", parent_snapshot_ids=("snap_x",))

    # Feature count mismatch
    with pytest.raises(ValueError, match="feature identity count does not match feature_count"):
        DatasetSnapshotManifest(
            dataset_id="ds_bad",
            snapshot_id="snap_bad",
            dataset_family_id="fam_bad",
            content_digest=_digest("c"),
            schema_digest=_digest("s"),
            unordered_row_membership_digest=_digest("u"),
            ordered_row_digest=_digest("o"),
            feature_identities=("f1",),
            target_bearing_columns=("target",),
            row_count=10,
            feature_count=2,
            source_provenance="provenance",
            privacy_classification="PUBLIC",
        )

    # Non-positive dimensions
    with pytest.raises(ValueError, match="dataset dimensions must be positive"):
        DatasetSnapshotManifest(
            dataset_id="ds_bad",
            snapshot_id="snap_bad",
            dataset_family_id="fam_bad",
            content_digest=_digest("c"),
            schema_digest=_digest("s"),
            unordered_row_membership_digest=_digest("u"),
            ordered_row_digest=_digest("o"),
            feature_identities=("f1",),
            target_bearing_columns=("target",),
            row_count=0,
            feature_count=1,
            source_provenance="provenance",
            privacy_classification="PUBLIC",
        )


# B. Task Identity
def test_task_manifest_identity_and_semantics() -> None:
    task1 = _valid_task(target_identity="target_a", task_type="binary")
    task2 = _valid_task(target_identity="target_a", task_type="binary")
    task_target_diff = _valid_task(target_identity="target_b", task_type="binary")
    task_type_diff = _valid_task(target_identity="target_a", task_type="multiclass")
    task_vocab_diff = _valid_task(class_vocabulary=("A", "B"))

    assert task1.identity == "task_01@1.0.0"
    assert task1.digest == task2.digest
    assert task1.digest != task_target_diff.digest
    assert task1.digest != task_type_diff.digest
    assert task1.digest != task_vocab_diff.digest

    with pytest.raises(ValueError, match="class_vocabulary must be unique"):
        _valid_task(class_vocabulary=("0", "0"))

    with pytest.raises(ValueError, match="task must declare eligible metrics"):
        TaskManifest(
            task_id="t_bad",
            task_version="1.0.0",
            snapshot_id="snap_1",
            snapshot_digest=_digest("s"),
            target_identity="t",
            task_type="binary",
            class_vocabulary=("0", "1"),
            eligible_metrics=(),
            population_policy_digest=_digest("p"),
            grouping_policy_digest=_digest("g"),
            preprocessing_boundary_digest=_digest("b"),
        )


# C. Split Identity and Exact Custody
def test_split_manifest_identity_and_exact_custody() -> None:
    split1 = _valid_split(search_ordered_rows_digest=_digest("rows_a"))
    split2 = _valid_split(search_ordered_rows_digest=_digest("rows_a"))
    split3 = _valid_split(search_ordered_rows_digest=_digest("rows_b"))

    assert split1.digest == split2.digest
    assert split1.digest != split3.digest
    assert not split1.protected

    split_promo = _valid_split(
        promotion_ordered_rows_digest=_digest("promo_ordered"),
        promotion_membership_digest=_digest("promo_membership"),
    )
    assert split_promo.protected

    # Promotion ordered without membership must fail
    with pytest.raises(ValueError, match="protected split order and membership must appear together"):
        _valid_split(
            promotion_ordered_rows_digest=_digest("promo_ordered"),
            promotion_membership_digest=None,
        )

    # Promotion membership without ordered must fail
    with pytest.raises(ValueError, match="protected split order and membership must appear together"):
        _valid_split(
            promotion_ordered_rows_digest=None,
            promotion_membership_digest=_digest("promo_membership"),
        )


# D. Primary Dataset Role and Immutability
def test_dataset_role_assignment_primary_role_and_immutability() -> None:
    role_assign = _valid_role_assignment()
    assert role_assign.role is DatasetRole.DEVELOPMENT

    with pytest.raises(FrozenInstanceError):
        role_assign.role = DatasetRole.LOCKED_EVALUATION  # type: ignore[misc]

    with pytest.raises(ValueError, match="assignment sequence cannot be negative"):
        _valid_role_assignment(sequence=-1)


# E. Scientific Privilege and Contamination Monotonicity
def test_scientific_privilege_and_contamination_monotonicity() -> None:
    r0 = _valid_role_assignment(
        assignment_id="a0",
        contamination_state=ContaminationState.PRISTINE,
        sequence=0,
    )
    r1 = _valid_role_assignment(
        assignment_id="a1",
        contamination_state=ContaminationState.METADATA_EXPOSED,
        sequence=1,
        previous_assignment_digest=r0.digest,
    )
    r2 = _valid_role_assignment(
        assignment_id="a2",
        contamination_state=ContaminationState.DEVELOPMENT_EXPOSED,
        sequence=2,
        previous_assignment_digest=r1.digest,
    )
    r3 = _valid_role_assignment(
        assignment_id="a3",
        contamination_state=ContaminationState.PROTECTED_ACCESSED,
        sequence=3,
        previous_assignment_digest=r2.digest,
    )
    r4 = _valid_role_assignment(
        assignment_id="a4",
        contamination_state=ContaminationState.CONTAMINATED,
        sequence=4,
        previous_assignment_digest=r3.digest,
    )

    validate_role_transition(r0, r1)
    validate_role_transition(r1, r2)
    validate_role_transition(r2, r3)
    validate_role_transition(r3, r4)

    # Contamination cannot decrease
    r_regress = _valid_role_assignment(
        assignment_id="a_regress",
        contamination_state=ContaminationState.PRISTINE,
        sequence=3,
        previous_assignment_digest=r2.digest,
    )
    with pytest.raises(ValueError, match="contamination state cannot decrease"):
        validate_role_transition(r2, r_regress)

    # Non-monotonic sequence fails
    r_bad_seq = _valid_role_assignment(
        assignment_id="a_bad_seq",
        contamination_state=ContaminationState.DEVELOPMENT_EXPOSED,
        sequence=5,
        previous_assignment_digest=r1.digest,
    )
    with pytest.raises(ValueError, match="role transition sequence is not monotonic"):
        validate_role_transition(r1, r_bad_seq)

    # Detached prior assignment fails
    r_detached = _valid_role_assignment(
        assignment_id="a_detached",
        contamination_state=ContaminationState.DEVELOPMENT_EXPOSED,
        sequence=2,
        previous_assignment_digest=_digest("unrelated_digest"),
    )
    with pytest.raises(ValueError, match="role transition is detached from prior assignment"):
        validate_role_transition(r1, r_detached)


# F. Development -> Locked Escalation Fails Closed
def test_development_to_locked_escalation_fails_closed() -> None:
    # Cannot construct a LOCKED_EVALUATION role assignment if contamination is DEVELOPMENT_EXPOSED
    with pytest.raises(ValueError, match="exposed data cannot be assigned LOCKED_EVALUATION"):
        _valid_role_assignment(
            role=DatasetRole.LOCKED_EVALUATION,
            contamination_state=ContaminationState.DEVELOPMENT_EXPOSED,
        )

    # Cannot transition from DEVELOPMENT role to LOCKED_EVALUATION role
    r_dev = _valid_role_assignment(
        assignment_id="r_dev",
        role=DatasetRole.DEVELOPMENT,
        contamination_state=ContaminationState.METADATA_EXPOSED,
        sequence=0,
    )
    r_locked = _valid_role_assignment(
        assignment_id="r_locked",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.METADATA_EXPOSED,
        sequence=1,
        previous_assignment_digest=r_dev.digest,
    )
    with pytest.raises(ValueError, match="scientific privilege cannot increase to LOCKED_EVALUATION"):
        validate_role_transition(r_dev, r_locked)


# K. Dataset Access Ledger
def test_dataset_access_ledger_append_only_and_hash_chaining() -> None:
    ledger = DatasetAccessLedger()
    r0 = ledger.record(
        task_manifest_digest=_digest("task_0"),
        role_assignment_digest=_digest("role_0"),
        access_kind=DatasetAccessKind.DEVELOPMENT,
        requested_artifact_digest=_digest("art_0"),
        allowed=True,
        reason_code="AUTHORIZED_DEV_ACCESS",
    )
    assert r0.sequence == 0
    assert r0.previous_receipt_digest is None

    r1 = ledger.record(
        task_manifest_digest=_digest("task_1"),
        role_assignment_digest=_digest("role_1"),
        access_kind=DatasetAccessKind.REFUSED,
        requested_artifact_digest=_digest("art_1"),
        allowed=False,
        reason_code="POLICY_REFUSAL",
    )
    assert r1.sequence == 1
    assert r1.previous_receipt_digest == r0.digest
    assert len(ledger.receipts) == 2

    # Replay reconstruction preserves chain
    replayed = DatasetAccessLedger(ledger.receipts)
    assert len(replayed.receipts) == 2
    assert replayed.receipts[0].digest == r0.digest
    assert replayed.receipts[1].digest == r1.digest

    # Out of order sequence in reconstruction fails
    with pytest.raises(ValueError, match="dataset access ledger sequence is incomplete"):
        DatasetAccessLedger([r1])

    # Refused access marked allowed=True fails
    with pytest.raises(ValueError, match="refused dataset access cannot be allowed"):
        DatasetAccessReceipt(
            sequence=0,
            task_manifest_digest=_digest("t"),
            role_assignment_digest=_digest("r"),
            access_kind=DatasetAccessKind.REFUSED,
            requested_artifact_digest=_digest("a"),
            allowed=True,
            reason_code="CONTRADICTION",
            previous_receipt_digest=None,
        )


# L. Preregistration Dataset View
def test_preregistration_dataset_view_bounded_fields() -> None:
    view = PreregistrationDatasetView(
        view_id="view_01",
        task_manifest_digest=_digest("task_manifest"),
        context_policy_digest=_digest("context_policy"),
        task_type="binary",
        metric_eligibility=("roc_auc", "log_loss"),
        coarse_size_bucket="10k_to_100k",
        coarse_class_bucket="BALANCED",
        exposed_fields=("task_type", "metric_eligibility", "coarse_size_bucket"),
    )
    assert view.task_type == "binary"
    assert len(view.digest) == 64

    # Exposing a forbidden/raw field must fail
    with pytest.raises(ValueError, match="preregistration view exposes a forbidden field"):
        PreregistrationDatasetView(
            view_id="view_bad",
            task_manifest_digest=_digest("task_manifest"),
            context_policy_digest=_digest("context_policy"),
            task_type="binary",
            metric_eligibility=("roc_auc",),
            coarse_size_bucket="10k",
            coarse_class_bucket="BALANCED",
            exposed_fields=("task_type", "raw_target_values"),
        )


# M & N. IsolationException Endpoint Distinction and Identity
def test_isolation_exception_endpoints_distinction_and_identity() -> None:
    digest_a = "a" * 64
    digest_b = "b" * 64

    # Same family with different snapshots is valid
    ex_same_fam = _valid_exception(
        first_family_id="fam_alpha",
        first_snapshot_digest=digest_a,
        second_family_id="fam_alpha",
        second_snapshot_digest=digest_b,
    )
    assert ex_same_fam.schema_version == "vixana.v6.dataset-isolation-exception/2.0"
    assert len(ex_same_fam.digest) == 64

    # Identical family + snapshot endpoint pair is invalid
    with pytest.raises(ValueError, match="isolation exception endpoints must be distinct"):
        _valid_exception(
            first_family_id="fam_alpha",
            first_snapshot_digest=digest_a,
            second_family_id="fam_alpha",
            second_snapshot_digest=digest_a,
        )

    # Changing either endpoint changes digest
    ex_alt_snap = _valid_exception(
        first_family_id="fam_alpha",
        first_snapshot_digest="c" * 64,
        second_family_id="fam_alpha",
        second_snapshot_digest=digest_b,
    )
    assert ex_same_fam.digest != ex_alt_snap.digest


# Isolation Validator Tests (A through L)
def test_isolation_caller_and_task_invariants() -> None:
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_l")
    snap_other = _valid_snapshot(snapshot_id="s_other", dataset_family_id="fam_o")
    manifests = [snap_locked, snap_other]

    locked = _valid_role_assignment(
        assignment_id="a_locked",
        task_manifest_digest=_digest("task_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_l",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        assignment_id="a_dev",
        task_manifest_digest=_digest("task_dev"),
        snapshot_digest=snap_other.digest,
        dataset_family_id="fam_o",
        role=DatasetRole.DEVELOPMENT,
    )

    # Caller must be LOCKED_EVALUATION
    with pytest.raises(ValueError, match="isolation check requires a locked role assignment"):
        assert_locked_isolation(dev, [locked], snapshot_manifests=manifests)

    # Multiple primary roles for same task version must fail
    dup_task = _valid_role_assignment(
        assignment_id="a_dup",
        task_manifest_digest=locked.task_manifest_digest,
        snapshot_digest=snap_other.digest,
        dataset_family_id="fam_o",
        role=DatasetRole.DEVELOPMENT,
    )
    with pytest.raises(ValueError, match="one task version cannot have multiple primary roles"):
        assert_locked_isolation(locked, [dup_task], snapshot_manifests=manifests)


def test_isolation_same_family_without_exception_rejected() -> None:
    # A. Same-family without exception: REJECT
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_shared")
    snap_dev = _valid_snapshot(snapshot_id="s_dev", dataset_family_id="fam_shared")
    manifests = [snap_locked, snap_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_dev.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="dataset family overlap"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_same_family_with_exact_preregistered_exception_passes() -> None:
    # B. Same-family with exact preregistered exception: PASS
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_shared")
    snap_dev = _valid_snapshot(snapshot_id="s_dev", dataset_family_id="fam_shared")
    manifests = [snap_locked, snap_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_dev.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )
    ex = _valid_exception(
        first_family_id="fam_shared",
        first_snapshot_digest=snap_locked.digest,
        second_family_id="fam_shared",
        second_snapshot_digest=snap_dev.digest,
        committed_before_access_sequence=5,
    )

    assert_locked_isolation(
        locked,
        [dev],
        snapshot_manifests=manifests,
        exceptions=[ex],
        first_access_sequence=10,
    )


def test_isolation_same_family_wrong_snapshot_exception_rejected() -> None:
    # C. Same-family wrong-snapshot exception: REJECT (exceptions cannot be reused)
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_shared")
    snap_dev = _valid_snapshot(snapshot_id="s_dev", dataset_family_id="fam_shared")
    manifests = [snap_locked, snap_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_dev.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )
    # Exception binds snap_locked to a different snapshot digest
    ex_wrong = _valid_exception(
        first_family_id="fam_shared",
        first_snapshot_digest=snap_locked.digest,
        second_family_id="fam_shared",
        second_snapshot_digest="f" * 64,
        committed_before_access_sequence=5,
    )

    with pytest.raises(ValueError, match="dataset family overlap"):
        assert_locked_isolation(
            locked,
            [dev],
            snapshot_manifests=manifests,
            exceptions=[ex_wrong],
            first_access_sequence=10,
        )


def test_isolation_same_family_post_hoc_exception_rejected() -> None:
    # D. Same-family post-hoc exception: REJECT
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_shared")
    snap_dev = _valid_snapshot(snapshot_id="s_dev", dataset_family_id="fam_shared")
    manifests = [snap_locked, snap_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_dev.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )
    ex_post_hoc = _valid_exception(
        first_family_id="fam_shared",
        first_snapshot_digest=snap_locked.digest,
        second_family_id="fam_shared",
        second_snapshot_digest=snap_dev.digest,
        committed_before_access_sequence=15,  # >= first_access_sequence (10)
    )

    with pytest.raises(ValueError, match="dataset isolation exception was not preregistered"):
        assert_locked_isolation(
            locked,
            [dev],
            snapshot_manifests=manifests,
            exceptions=[ex_post_hoc],
            first_access_sequence=10,
        )


def test_isolation_missing_timing_evidence_rejected() -> None:
    # E. Missing timing evidence (first_access_sequence is None): REJECT
    snap_locked = _valid_snapshot(snapshot_id="s_locked", dataset_family_id="fam_shared")
    snap_dev = _valid_snapshot(snapshot_id="s_dev", dataset_family_id="fam_shared")
    manifests = [snap_locked, snap_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_locked.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_dev.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )
    ex = _valid_exception(
        first_family_id="fam_shared",
        first_snapshot_digest=snap_locked.digest,
        second_family_id="fam_shared",
        second_snapshot_digest=snap_dev.digest,
        committed_before_access_sequence=5,
    )

    with pytest.raises(ValueError, match="first_access_sequence is required"):
        assert_locked_isolation(
            locked,
            [dev],
            snapshot_manifests=manifests,
            exceptions=[ex],
            first_access_sequence=None,
        )


def test_isolation_parent_child_derivation_without_exception_rejected() -> None:
    # F. Parent -> child derivation without exception: REJECT
    parent_snap = _valid_snapshot(snapshot_id="s_parent", dataset_family_id="fam_parent")
    child_snap = _valid_snapshot(
        snapshot_id="s_child",
        dataset_family_id="fam_child",
        parent_snapshot_ids=("s_parent",),
    )
    manifests = [parent_snap, child_snap]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=child_snap.digest,
        dataset_family_id="fam_child",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=parent_snap.digest,
        dataset_family_id="fam_parent",
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="derivation ancestry overlap"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_parent_child_derivation_with_exact_exception_passes() -> None:
    # G. Parent -> child derivation with exact preregistered exception: PASS
    parent_snap = _valid_snapshot(snapshot_id="s_parent", dataset_family_id="fam_parent")
    child_snap = _valid_snapshot(
        snapshot_id="s_child",
        dataset_family_id="fam_child",
        parent_snapshot_ids=("s_parent",),
    )
    manifests = [parent_snap, child_snap]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=child_snap.digest,
        dataset_family_id="fam_child",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=parent_snap.digest,
        dataset_family_id="fam_parent",
        role=DatasetRole.DEVELOPMENT,
    )
    ex = _valid_exception(
        first_family_id="fam_child",
        first_snapshot_digest=child_snap.digest,
        second_family_id="fam_parent",
        second_snapshot_digest=parent_snap.digest,
        committed_before_access_sequence=1,
    )

    assert_locked_isolation(
        locked,
        [dev],
        snapshot_manifests=manifests,
        exceptions=[ex],
        first_access_sequence=5,
    )


def test_isolation_shared_transitive_ancestor_without_exception_rejected() -> None:
    # H. Shared transitive ancestor: REJECT
    root_snap = _valid_snapshot(snapshot_id="s_root", dataset_family_id="fam_root")
    branch_a = _valid_snapshot(
        snapshot_id="s_branch_a",
        dataset_family_id="fam_a",
        parent_snapshot_ids=("s_root",),
    )
    branch_b = _valid_snapshot(
        snapshot_id="s_branch_b",
        dataset_family_id="fam_b",
        parent_snapshot_ids=("s_root",),
    )
    leaf_locked = _valid_snapshot(
        snapshot_id="s_leaf_locked",
        dataset_family_id="fam_locked",
        parent_snapshot_ids=("s_branch_a",),
    )
    leaf_dev = _valid_snapshot(
        snapshot_id="s_leaf_dev",
        dataset_family_id="fam_dev",
        parent_snapshot_ids=("s_branch_b",),
    )
    manifests = [root_snap, branch_a, branch_b, leaf_locked, leaf_dev]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=leaf_locked.digest,
        dataset_family_id="fam_locked",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=leaf_dev.digest,
        dataset_family_id="fam_dev",
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="derivation ancestry overlap"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_unrelated_distinct_families_passes_without_exception() -> None:
    # I. Unrelated distinct families: PASS
    snap_a = _valid_snapshot(snapshot_id="s_a", dataset_family_id="fam_a")
    snap_b = _valid_snapshot(snapshot_id="s_b", dataset_family_id="fam_b")
    manifests = [snap_a, snap_b]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_a.digest,
        dataset_family_id="fam_a",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_b.digest,
        dataset_family_id="fam_b",
        role=DatasetRole.DEVELOPMENT,
    )

    assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_exact_same_snapshot_unconditionally_rejected() -> None:
    # J. Exact same snapshot: REJECT (even with fabricated exception attempt)
    snap = _valid_snapshot(snapshot_id="s_shared", dataset_family_id="fam_shared")
    manifests = [snap]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap.digest,
        dataset_family_id="fam_shared",
        role=DatasetRole.DEVELOPMENT,
    )
    ex = _valid_exception(
        first_family_id="fam_shared",
        first_snapshot_digest=snap.digest,
        second_family_id="fam_diff",
        second_snapshot_digest=snap.digest,
        committed_before_access_sequence=0,
    )

    with pytest.raises(ValueError, match="locked and non-locked tasks share a data snapshot"):
        assert_locked_isolation(
            locked,
            [dev],
            snapshot_manifests=manifests,
            exceptions=[ex],
            first_access_sequence=10,
        )


def test_isolation_missing_parent_manifest_fails_closed() -> None:
    # K. Missing parent manifest: REJECT
    child_snap = _valid_snapshot(
        snapshot_id="s_child",
        dataset_family_id="fam_c",
        parent_snapshot_ids=("s_missing_parent",),
    )
    snap_other = _valid_snapshot(snapshot_id="s_other", dataset_family_id="fam_o")
    manifests = [child_snap, snap_other]  # s_missing_parent omitted

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=child_snap.digest,
        dataset_family_id="fam_c",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_other.digest,
        dataset_family_id="fam_o",
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="referenced parent snapshot ID s_missing_parent not found"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_lineage_cycle_fails_closed() -> None:
    # L. Lineage cycle: REJECT
    snap_a = _valid_snapshot(snapshot_id="s_a", parent_snapshot_ids=("s_b",))
    snap_b = _valid_snapshot(snapshot_id="s_b", parent_snapshot_ids=("s_a",))
    manifests = [snap_a, snap_b]

    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_locked"),
        snapshot_digest=snap_a.digest,
        dataset_family_id="fam_a",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_dev"),
        snapshot_digest=snap_b.digest,
        dataset_family_id="fam_b",
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="lineage contains a cycle"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=manifests)


def test_isolation_unresolved_snapshot_digest_fails_closed() -> None:
    snap_known = _valid_snapshot(snapshot_id="s_known")
    locked = _valid_role_assignment(
        task_manifest_digest=_digest("t_l"),
        snapshot_digest=_digest("unresolved_snapshot"),
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    dev = _valid_role_assignment(
        task_manifest_digest=_digest("t_d"),
        snapshot_digest=snap_known.digest,
        role=DatasetRole.DEVELOPMENT,
    )

    with pytest.raises(ValueError, match="not found in manifests"):
        assert_locked_isolation(locked, [dev], snapshot_manifests=[snap_known])


# ============================================================================
# Section 25: Tests for DevelopmentNestedSplitManifest Positive Invariants
# ============================================================================


def test_section25_immutable_manifest() -> None:
    """1. manifest is strictly immutable."""
    manifest = _valid_nested_split()
    with pytest.raises(FrozenInstanceError):
        manifest.split_id = "mutated"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        manifest.outer_repeat = 1  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        manifest.role = DatasetRole.LOCKED_EVALUATION  # type: ignore[misc]


def test_section25_deterministic_digest() -> None:
    """2. manifest digest is deterministic SHA-256."""
    manifest1 = _valid_nested_split()
    manifest2 = _valid_nested_split()
    assert manifest1.digest == manifest2.digest
    assert len(manifest1.digest) == 64
    assert all(c in "0123456789abcdef" for c in manifest1.digest)


def test_section25_development_role_accepted() -> None:
    """3. DEVELOPMENT role is explicitly accepted."""
    manifest = _valid_nested_split(role=DatasetRole.DEVELOPMENT)
    assert manifest.role is DatasetRole.DEVELOPMENT


def test_section25_four_partitions_represented() -> None:
    """4. all four partition identities are represented with positive row counts."""
    manifest = _valid_nested_split()
    assert len(manifest.outer_train_ordered_rows_digest) == 64
    assert len(manifest.outer_evaluation_ordered_rows_digest) == 64
    assert len(manifest.inner_fit_ordered_rows_digest) == 64
    assert len(manifest.inner_search_validation_ordered_rows_digest) == 64

    assert manifest.outer_train_row_count == 10
    assert manifest.outer_evaluation_row_count == 2
    assert manifest.inner_fit_row_count == 8
    assert manifest.inner_search_validation_row_count == 2
    assert manifest.total_task_row_count == 12


def test_section25_inner_partitions_exactly_partition_outer_train() -> None:
    """5. inner partitions exactly partition outer-train without omission or overlap."""
    manifest = _valid_nested_split()
    assert manifest.inner_fit_row_count + manifest.inner_search_validation_row_count == manifest.outer_train_row_count
    s_fit = set(manifest.inner_fit_row_ids)
    s_val = set(manifest.inner_search_validation_row_ids)
    s_outer_train = set(manifest.outer_train_row_ids)

    assert s_fit.union(s_val) == s_outer_train
    assert s_fit.isdisjoint(s_val)


def test_section25_outer_train_and_evaluation_disjoint() -> None:
    """6. outer train and outer evaluation partitions are disjoint."""
    manifest = _valid_nested_split()
    s_outer_train = set(manifest.outer_train_row_ids)
    s_outer_eval = set(manifest.outer_evaluation_row_ids)
    assert s_outer_train.isdisjoint(s_outer_eval)


def test_section25_outer_evaluation_excluded_from_both_inner_partitions() -> None:
    """7. outer evaluation is excluded from both inner partitions."""
    manifest = _valid_nested_split()
    s_outer_eval = set(manifest.outer_evaluation_row_ids)
    s_fit = set(manifest.inner_fit_row_ids)
    s_val = set(manifest.inner_search_validation_row_ids)
    assert s_outer_eval.isdisjoint(s_fit)
    assert s_outer_eval.isdisjoint(s_val)


def test_section25_same_manifest_usable_by_both_arms() -> None:
    """8. same manifest is required and usable by both Arm 2 and Arm 3."""
    manifest = _valid_nested_split()
    validate_paired_task_split_manifest_agreement(manifest.digest, manifest.digest)
    validate_paired_task_split_manifest_agreement(
        manifest.digest, manifest.digest, expected_split_manifest_digest=manifest.digest
    )
    manifest.check_arm_manifest_agreement(manifest.digest)


def test_section25_openml_repeat_fold_bound() -> None:
    """9. OpenML repeat, fold, task ID, and estimation procedure are bound."""
    manifest = _valid_nested_split(
        openml_task_id=168757,
        outer_repeat=0,
        outer_fold=0,
        estimation_procedure="10-fold Crossvalidation",
        outer_policy_id="OPENML_REPEAT0_FOLD0_V1",
        outer_policy_version="1.0.0",
    )
    assert manifest.openml_task_id == 168757
    assert manifest.outer_repeat == 0
    assert manifest.outer_fold == 0
    assert manifest.estimation_procedure == "10-fold Crossvalidation"
    assert manifest.outer_policy_id == "OPENML_REPEAT0_FOLD0_V1"
    assert manifest.outer_policy_version == "1.0.0"


def test_section25_inner_seed_bound() -> None:
    """10. inner seed is bound."""
    manifest = _valid_nested_split(inner_seed=42)
    assert manifest.inner_seed == 42


def test_section25_sha256_policy_bound() -> None:
    """11. SHA-256 stable hash policy is bound."""
    manifest = _valid_nested_split(stable_hash_algorithm="SHA-256")
    assert manifest.stable_hash_algorithm == "SHA-256"


def test_section25_lineage_deterministic_and_valid() -> None:
    """12. lineage verification accepts valid parent manifests."""
    snap = _valid_snapshot()
    task = _valid_task(snapshot_id=snap.snapshot_id, snapshot_digest=snap.digest)
    role = _valid_role_assignment(
        task_manifest_digest=task.digest,
        snapshot_digest=snap.digest,
        role=DatasetRole.DEVELOPMENT,
    )
    manifest = _valid_nested_split(
        task_manifest_digest=task.digest,
        snapshot_manifest_digest=snap.digest,
        dataset_role_assignment_digest=role.digest,
    )
    validate_development_nested_split_lineage(
        manifest=manifest,
        task_manifest=task,
        snapshot_manifest=snap,
        role_assignment=role,
    )


def test_section25_digest_sensitivity_to_row_membership() -> None:
    """13. changing any row membership changes manifest digest."""
    m_base = _valid_nested_split()
    m_diff_train = _valid_nested_split(
        outer_train_row_ids=("row_0", "row_1", "row_2", "row_3", "row_4", "row_5", "row_6", "row_7", "row_8", "row_diff"),
        inner_search_validation_row_ids=("row_8", "row_diff"),
    )
    m_diff_eval = _valid_nested_split(
        outer_evaluation_row_ids=("row_10", "row_diff_eval"),
    )
    m_diff_fit = _valid_nested_split(
        inner_fit_row_ids=("row_0", "row_1", "row_2", "row_3", "row_4", "row_5", "row_6", "row_8"),
        inner_search_validation_row_ids=("row_7", "row_9"),
    )
    assert m_base.digest != m_diff_train.digest
    assert m_base.digest != m_diff_eval.digest
    assert m_base.digest != m_diff_fit.digest


def test_section25_digest_sensitivity_to_repeat_and_fold() -> None:
    """14. changing repeat or fold changes manifest digest."""
    m_base = _valid_nested_split(outer_repeat=0, outer_fold=0)
    m_rep1 = _valid_nested_split(outer_repeat=1, outer_fold=0)
    m_fold1 = _valid_nested_split(outer_repeat=0, outer_fold=1)
    assert m_base.digest != m_rep1.digest
    assert m_base.digest != m_fold1.digest


def test_section25_digest_sensitivity_to_inner_seed() -> None:
    """15. changing inner seed changes manifest digest."""
    m_base = _valid_nested_split(inner_seed=42)
    m_diff_seed = _valid_nested_split(inner_seed=999)
    assert m_base.digest != m_diff_seed.digest


def test_section25_digest_sensitivity_to_snapshot_identity() -> None:
    """16. changing snapshot identity changes manifest digest."""
    m_base = _valid_nested_split(snapshot_manifest_digest=_digest("snap_a"))
    m_diff_snap = _valid_nested_split(snapshot_manifest_digest=_digest("snap_b"))
    assert m_base.digest != m_diff_snap.digest


def test_section25_outer_evaluation_usage_purposes() -> None:
    """17. outer evaluation usage purposes strictly enforce final scoring only."""
    manifest = _valid_nested_split()
    # Permitted
    manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION)
    manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_METRIC_SCORING)
    assert is_outer_evaluation_usage_permitted(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION)
    assert is_outer_evaluation_usage_permitted("FINAL_DEVELOPMENT_METRIC_SCORING")

    # Forbidden
    forbidden = [
        DevelopmentSplitUsagePurpose.PROPOSAL_GENERATION,
        DevelopmentSplitUsagePurpose.AGENT_CONTEXT,
        DevelopmentSplitUsagePurpose.PROGRAM_SCORING,
        DevelopmentSplitUsagePurpose.FEATURE_SELECTION,
        DevelopmentSplitUsagePurpose.INTERMEDIATE_TUNING,
        DevelopmentSplitUsagePurpose.RESIDUAL_FEEDBACK,
        DevelopmentSplitUsagePurpose.PROMPT_CONSTRUCTION,
    ]
    for p in forbidden:
        with pytest.raises(ValueError, match="outer_evaluation access is strictly forbidden"):
            manifest.check_outer_evaluation_access(p)
        assert not is_outer_evaluation_usage_permitted(p)


def test_section25_inner_search_usage_purposes() -> None:
    """18. inner search usage purposes strictly enforce search/tuning purposes only."""
    manifest = _valid_nested_split()
    # Permitted
    permitted = [
        DevelopmentSplitUsagePurpose.PROPOSAL_GENERATION,
        DevelopmentSplitUsagePurpose.AGENT_CONTEXT,
        DevelopmentSplitUsagePurpose.PROGRAM_SCORING,
        DevelopmentSplitUsagePurpose.FEATURE_SELECTION,
        DevelopmentSplitUsagePurpose.INTERMEDIATE_TUNING,
    ]
    for p in permitted:
        manifest.check_inner_search_access(p)
        assert is_inner_search_usage_permitted(p)

    # Forbidden
    for p in [DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION, DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_METRIC_SCORING]:
        with pytest.raises(ValueError, match="inner search access is not permitted"):
            manifest.check_inner_search_access(p)
        assert not is_inner_search_usage_permitted(p)


# ============================================================================
# Section 26: Tests for DevelopmentNestedSplitManifest Negative Rejections
# ============================================================================


def test_section26_rejects_duplicate_row_in_partition() -> None:
    """Reject: duplicated row in partition."""
    # Duplicate in outer_train
    with pytest.raises(ValueError, match="outer_train_row_ids must be unique"):
        _valid_nested_split(
            outer_train_row_ids=("r0", "r0", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9"),
            inner_fit_row_ids=("r0", "r0", "r2", "r3", "r4", "r5", "r6", "r7"),
        )
    # Duplicate in outer_evaluation
    with pytest.raises(ValueError, match="outer_evaluation_row_ids must be unique"):
        _valid_nested_split(outer_evaluation_row_ids=("r10", "r10"))
    # Duplicate in inner_fit
    with pytest.raises(ValueError, match="inner_fit_row_ids must be unique"):
        _valid_nested_split(inner_fit_row_ids=("r0", "r0", "r2", "r3", "r4", "r5", "r6", "r7"))
    # Duplicate in inner_search_validation
    with pytest.raises(ValueError, match="inner_search_validation_row_ids must be unique"):
        _valid_nested_split(inner_search_validation_row_ids=("r8", "r8"))


def test_section26_rejects_overlap_outer_train_and_eval() -> None:
    """Reject: overlap outer train/eval."""
    with pytest.raises(ValueError, match="outer_train and outer_evaluation partitions must be disjoint"):
        _valid_nested_split(
            outer_train_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9"),
            outer_evaluation_row_ids=("r0", "r11"),
            inner_fit_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7"),
            inner_search_validation_row_ids=("r8", "r9"),
        )


def test_section26_rejects_inner_row_outside_outer_train() -> None:
    """Reject: inner row outside outer-train."""
    with pytest.raises(ValueError, match="inner_fit union inner_search_validation must exactly equal outer_train"):
        _valid_nested_split(
            outer_train_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9"),
            inner_fit_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r_alien"),
            inner_search_validation_row_ids=("r8", "r9"),
        )


def test_section26_rejects_overlap_inner_fit_and_val() -> None:
    """Reject: overlap inner fit/validation."""
    with pytest.raises(ValueError, match="inner_fit and inner_search_validation partitions must be disjoint"):
        _valid_nested_split(
            outer_train_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9"),
            inner_fit_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r8"),
            inner_search_validation_row_ids=("r8", "r9"),
        )


def test_section26_rejects_incomplete_inner_partition_of_outer_train() -> None:
    """Reject: incomplete inner partition of outer-train."""
    with pytest.raises(ValueError, match="must exactly equal outer_train_row_count"):
        _valid_nested_split(
            inner_fit_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6"),
            inner_search_validation_row_ids=("r8", "r9"),
        )


def test_section26_rejects_outer_eval_row_in_inner_partition() -> None:
    """Reject: outer evaluation row appearing in inner partition."""
    with pytest.raises(ValueError, match="outer_train and outer_evaluation partitions must be disjoint|outer_evaluation rows must not appear in inner_fit"):
        _valid_nested_split(
            outer_train_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r10"),
            outer_evaluation_row_ids=("r10", "r11"),
            inner_fit_row_ids=("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r10"),
            inner_search_validation_row_ids=("r7", "r8"),
        )


def test_section26_rejects_promotion_role() -> None:
    """Reject: Promotion role."""
    with pytest.raises(ValueError, match="DevelopmentNestedSplitManifest role must be DatasetRole.DEVELOPMENT, got PROMOTION"):
        _valid_nested_split(role="PROMOTION")  # type: ignore[arg-type]


def test_section26_rejects_terminal_role() -> None:
    """Reject: Terminal role."""
    with pytest.raises(ValueError, match="DevelopmentNestedSplitManifest role must be DatasetRole.DEVELOPMENT, got TERMINAL"):
        _valid_nested_split(role="TERMINAL")  # type: ignore[arg-type]


def test_section26_rejects_locked_evaluation_role() -> None:
    """Reject: LOCKED_EVALUATION role."""
    with pytest.raises(ValueError, match="DevelopmentNestedSplitManifest role must be DatasetRole.DEVELOPMENT, got DatasetRole.LOCKED_EVALUATION"):
        _valid_nested_split(role=DatasetRole.LOCKED_EVALUATION)


def test_section26_rejects_mismatched_snapshot_and_task_lineage() -> None:
    """Reject: mismatched snapshot/task lineage."""
    snap = _valid_snapshot()
    task = _valid_task(snapshot_id=snap.snapshot_id, snapshot_digest=snap.digest)
    role = _valid_role_assignment(task_manifest_digest=task.digest, snapshot_digest=snap.digest, role=DatasetRole.DEVELOPMENT)
    manifest = _valid_nested_split(task_manifest_digest=task.digest, snapshot_manifest_digest=snap.digest, dataset_role_assignment_digest=role.digest)

    # Task mismatch
    other_task = _valid_task(task_id="other_task", snapshot_id=snap.snapshot_id, snapshot_digest=snap.digest)
    with pytest.raises(ValueError, match="task manifest digest mismatch"):
        validate_development_nested_split_lineage(manifest=manifest, task_manifest=other_task)

    # Snapshot mismatch
    other_snap = _valid_snapshot(snapshot_id="other_snap")
    with pytest.raises(ValueError, match="snapshot manifest digest mismatch"):
        validate_development_nested_split_lineage(manifest=manifest, snapshot_manifest=other_snap)

    # Role assignment mismatch
    other_role = _valid_role_assignment(assignment_id="other_role", task_manifest_digest=task.digest, snapshot_digest=snap.digest)
    with pytest.raises(ValueError, match="role assignment digest mismatch"):
        validate_development_nested_split_lineage(manifest=manifest, role_assignment=other_role)

    # Non-DEVELOPMENT role assignment
    bad_role_assign = _valid_role_assignment(
        task_manifest_digest=task.digest,
        snapshot_digest=snap.digest,
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
    )
    manifest_for_bad_role = _valid_nested_split(
        task_manifest_digest=task.digest,
        snapshot_manifest_digest=snap.digest,
        dataset_role_assignment_digest=bad_role_assign.digest,
    )
    with pytest.raises(ValueError, match="role assignment role must be DEVELOPMENT"):
        validate_development_nested_split_lineage(manifest=manifest_for_bad_role, role_assignment=bad_role_assign)


def test_section26_rejects_malformed_digest_and_identity() -> None:
    """Reject: malformed digest/identity."""
    with pytest.raises(ValueError, match="task_manifest_digest must be a lowercase SHA-256 digest"):
        _valid_nested_split(task_manifest_digest="not-a-sha256")
    with pytest.raises(ValueError, match="split_id is required"):
        _valid_nested_split(split_id="")
    with pytest.raises(ValueError, match="openml_task_id must be positive"):
        _valid_nested_split(openml_task_id=-1)
    with pytest.raises(ValueError, match="outer_repeat and outer_fold cannot be negative"):
        _valid_nested_split(outer_repeat=-1)
    with pytest.raises(ValueError, match="inner_seed cannot be negative"):
        _valid_nested_split(inner_seed=-5)
    with pytest.raises(ValueError, match="outer_policy_id is required"):
        _valid_nested_split(outer_policy_id="")
    with pytest.raises(ValueError, match="inner_policy_id is required"):
        _valid_nested_split(inner_policy_id="")



def test_section26_rejects_arm_split_digest_mismatch() -> None:
    """Reject: same task contrast binding different Arm 2/Arm 3 split identity where guard is available."""
    d1 = _digest("arm2_split")
    d2 = _digest("arm3_split")
    with pytest.raises(ValueError, match="arm split digest mismatch"):
        validate_paired_task_split_manifest_agreement(d1, d2)
    manifest = _valid_nested_split()
    with pytest.raises(ValueError, match="arm split digest mismatch"):
        manifest.check_arm_manifest_agreement(d2)


def test_section26_rejects_unexpected_expected_split_digest() -> None:
    """Reject: arm split digest does not match expected split digest."""
    d1 = _digest("arm_split")
    d_expected = _digest("other_expected")
    with pytest.raises(ValueError, match="does not match expected manifest digest"):
        validate_paired_task_split_manifest_agreement(d1, d1, expected_split_manifest_digest=d_expected)

