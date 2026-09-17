from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.dummy import DummyClassifier

from backend.accuracy.measurement import (
    CandidateSpec,
    SearchDataset,
    canonical_json_bytes,
    load_v6_classification_search,
)
from backend.accuracy.validation_policy import (
    ArtifactTypeError,
    AssignmentViolation,
    CONFLICT_RULE,
    IID_ARTIFACT_KIND,
    InfeasibleValidationPolicy,
    POLICY_VERSION,
    PRIMARY_ARTIFACT_KIND,
    ROBUSTNESS_ARTIFACT_KIND,
    ValidationPolicyError,
    audit_transform_training_boundaries,
    build_candidate_validation_channels,
    build_controlled_mutation_evidence,
    build_study_validation_policy,
    generate_temporal_primary_assignment,
    generate_validation_assignment,
    mutated_primary_receipt_with_digest,
    mutated_receipt_with_digest,
    validate_candidate_validation_channels,
    validate_channel_artifact_type,
    validate_temporal_primary_assignment,
    validate_validation_assignment,
    write_candidate_validation_channels,
)
from backend.brain.v5 import v6_arms
from backend.brain.v5.split_policy import _dataset_content_digest


REPO = Path(v6_arms.__file__).resolve().parents[3]


def _synthetic_dataset() -> SearchDataset:
    rows: list[dict[str, object]] = []
    row_number = 0
    for year in range(2009, 2016):
        for offset in range(48):
            # Eight schools deliberately recur in every year; the other forty
            # are unique to a year.  Both classes occur in every slice.
            school = f"recurring-{offset}" if offset < 8 else f"school-{year}-{offset}"
            rows.append({
                "Year": year,
                "Age": 20 + (offset % 4),
                "School": school,
                "numeric": float(offset) + (year - 2009) / 10.0,
                "Drafted": (offset + year) % 2,
                "_row_id": f"s{row_number}",
            })
            row_number += 1
    frame = pd.DataFrame(rows)
    row_ids = tuple(frame["_row_id"].astype(str))
    return SearchDataset(
        frame=frame,
        target="Drafted",
        row_ids=row_ids,
        binding={
            "search_content_digest": _dataset_content_digest(frame),
            "search_membership_digest": sha256(
                canonical_json_bytes(sorted(row_ids))
            ).hexdigest(),
            "target": "Drafted",
            "task_type": "binary",
            "sealed_commitments_read_only": {
                "confirmation": {"sealed": True, "count": 5, "content_digest": "a" * 64},
                "terminal": {"sealed": True, "count": 4, "content_digest": "b" * 64},
            },
            "row_accounting": {"custody_excluded_count": 0},
        },
    )


@pytest.fixture
def synthetic_dataset() -> SearchDataset:
    return _synthetic_dataset()


@pytest.fixture
def policy():
    return build_study_validation_policy("v6_cls")


def _fold_roles(fold: dict, role: str) -> list[str]:
    return [item["row_id"] for item in fold["row_roles"] if item["role"] == role]


def _replace_dataset_frame(dataset: SearchDataset, frame: pd.DataFrame) -> SearchDataset:
    binding = dict(dataset.binding)
    binding["search_content_digest"] = _dataset_content_digest(frame)
    return SearchDataset(
        frame=frame,
        target=dataset.target,
        row_ids=tuple(frame["_row_id"].astype(str)),
        binding=binding,
    )


def test_vp01_same_policy_and_assignment_are_byte_identical(synthetic_dataset, policy):
    first_policy = build_study_validation_policy("v6_cls")
    second_policy = build_study_validation_policy("v6_cls")
    assert canonical_json_bytes(first_policy.to_dict(), pretty=True) == canonical_json_bytes(
        second_policy.to_dict(), pretty=True
    )

    first = generate_validation_assignment(synthetic_dataset, policy)
    second = generate_validation_assignment(synthetic_dataset, policy)
    assert canonical_json_bytes(first.to_dict(), pretty=True) == canonical_json_bytes(
        second.to_dict(), pretty=True
    )
    assert first.payload["assignment_binding"]["policy_version"] == POLICY_VERSION
    first_primary = generate_temporal_primary_assignment(synthetic_dataset, policy)
    second_primary = generate_temporal_primary_assignment(synthetic_dataset, policy)
    assert canonical_json_bytes(first_primary.to_dict(), pretty=True) == canonical_json_bytes(
        second_primary.to_dict(), pretty=True
    )


def test_vp02_changed_time_order_is_invalidated():
    with pytest.raises(ValidationPolicyError) as failure:
        build_study_validation_policy("v6_cls", time_order=(2009, 2011, 2010, 2012, 2013, 2014, 2015))
    assert failure.value.code == "INVALID_TIME_ORDERING"


def test_vp03_training_always_precedes_validation(synthetic_dataset, policy):
    receipt = generate_validation_assignment(synthetic_dataset, policy).to_dict()
    indexed = synthetic_dataset.frame.set_index("_row_id")
    for fold in receipt["folds"]:
        train_times = indexed.loc[_fold_roles(fold, "train"), "Year"]
        validation_times = indexed.loc[_fold_roles(fold, "validation"), "Year"]
        assert train_times.max() < validation_times.min()


def test_vp04_school_never_crosses_train_validation(synthetic_dataset, policy):
    receipt = generate_validation_assignment(synthetic_dataset, policy).to_dict()
    indexed = synthetic_dataset.frame.set_index("_row_id")
    for fold in receipt["folds"]:
        train_groups = set(indexed.loc[_fold_roles(fold, "train"), "School"])
        validation_groups = set(indexed.loc[_fold_roles(fold, "validation"), "School"])
        assert train_groups.isdisjoint(validation_groups)
        assert fold["exclusion_reason_counts"]["group_conflict_with_validation"] > 0
    assert receipt["conflict_resolution_rule"] == CONFLICT_RULE


def test_vp05_future_active_source_cannot_trigger_random_fallback(synthetic_dataset, policy):
    frame = synthetic_dataset.frame.copy()
    frame.loc[frame.index[-1], "Year"] = 2016
    future_dataset = _replace_dataset_frame(synthetic_dataset, frame)
    with pytest.raises(ValidationPolicyError) as failure:
        generate_validation_assignment(future_dataset, policy)
    assert failure.value.code == "SEARCH_TIME_DOMAIN_MISMATCH"

    with pytest.raises(ValidationPolicyError) as bypass:
        generate_validation_assignment(
            future_dataset,
            policy,
            requested_strategy="stratified-random",
        )
    assert bypass.value.code == "VALIDATION_POLICY_BYPASS_REFUSED"


class RecordingPreprocessor(TransformerMixin, BaseEstimator):
    def __init__(self, fitted_id_sets: list[set[str]]):
        self.fitted_id_sets = fitted_id_sets

    def fit(self, X, y=None):  # noqa: N803 - sklearn transformer protocol
        self.fitted_id_sets.append(set(map(str, X.index)))
        return self

    def transform(self, X):  # noqa: N803 - sklearn transformer protocol
        return np.zeros((len(X), 1), dtype=float)


def test_vp06_transform_fit_is_training_fold_only(
    synthetic_dataset,
    policy,
    monkeypatch: pytest.MonkeyPatch,
):
    receipt = generate_validation_assignment(synthetic_dataset, policy)
    fitted_id_sets: list[set[str]] = []
    monkeypatch.setattr(
        v6_arms,
        "_build_preprocessor",
        lambda _train: RecordingPreprocessor(fitted_id_sets),
    )
    candidate = CandidateSpec(
        "dummy",
        lambda _seed: DummyClassifier(strategy="most_frequent"),
        {"strategy": "most_frequent"},
    )
    audit_transform_training_boundaries(synthetic_dataset, candidate, receipt, policy)
    expected = [
        set(_fold_roles(fold, "train"))
        for fold in receipt.to_dict()["folds"]
    ]
    assert fitted_id_sets == expected


def test_vp07_infeasible_fold_has_typed_disposition_without_fallback(synthetic_dataset):
    frame = synthetic_dataset.frame.copy()
    frame.loc[frame["Year"] == 2010, "Drafted"] = 1
    infeasible = _replace_dataset_frame(synthetic_dataset, frame)
    with pytest.raises(InfeasibleValidationPolicy) as failure:
        generate_validation_assignment(infeasible, build_study_validation_policy("v6_cls"))
    assert failure.value.code == "INFEASIBLE_VALIDATION_POLICY"
    assert failure.value.disposition == "INFEASIBLE_VALIDATION_POLICY"
    assert failure.value.fold_index == 1
    assert failure.value.reason == "VALIDATION_MISSING_CLASS"


def test_vp08_all_three_artifact_kinds_are_mutually_non_substitutable(
    synthetic_dataset,
    policy,
):
    bundle = build_candidate_validation_channels(synthetic_dataset, "candidate-a", policy=policy)
    artifacts = {
        PRIMARY_ARTIFACT_KIND: bundle.temporal_primary,
        ROBUSTNESS_ARTIFACT_KIND: bundle.school_robustness,
        IID_ARTIFACT_KIND: bundle.iid_variance_diagnostic,
    }
    for actual_kind, artifact in artifacts.items():
        validate_channel_artifact_type(artifact, actual_kind)
        for expected_kind in set(artifacts) - {actual_kind}:
            with pytest.raises(ArtifactTypeError) as failure:
                validate_channel_artifact_type(artifact, expected_kind)
            assert failure.value.code == "NON_SUBSTITUTABLE_VALIDATION_ARTIFACT"


def test_vp09_time_mutation_fails_then_restores_byte_identically(synthetic_dataset, policy):
    original = generate_validation_assignment(synthetic_dataset, policy)
    original_bytes = canonical_json_bytes(original.to_dict(), pretty=True)
    mutation = deepcopy(original.to_dict())
    victim = next(
        item for item in mutation["folds"][0]["row_roles"] if item["role"] == "validation"
    )
    victim["role"] = "train"
    time_mutation = mutated_receipt_with_digest(mutation)
    with pytest.raises(AssignmentViolation) as failure:
        validate_validation_assignment(time_mutation, synthetic_dataset, policy)
    assert failure.value.code == "TIME_LEAKAGE_DETECTED"

    restored = generate_validation_assignment(synthetic_dataset, policy)
    assert canonical_json_bytes(restored.to_dict(), pretty=True) == original_bytes
    assert restored.payload["assignment_digest"] == original.payload["assignment_digest"]
    assert time_mutation.payload["assignment_digest"] != original.payload["assignment_digest"]


def test_vp10_group_mutation_fails_then_restores_byte_identically(synthetic_dataset, policy):
    original = generate_validation_assignment(synthetic_dataset, policy)
    original_bytes = canonical_json_bytes(original.to_dict(), pretty=True)
    mutation = deepcopy(original.to_dict())
    victim = next(
        item
        for item in mutation["folds"][0]["row_roles"]
        if item.get("reason") == "group_conflict_with_validation"
    )
    victim["role"] = "train"
    victim.pop("reason")
    group_mutation = mutated_receipt_with_digest(mutation)
    with pytest.raises(AssignmentViolation) as failure:
        validate_validation_assignment(group_mutation, synthetic_dataset, policy)
    assert failure.value.code == "GROUP_LEAKAGE_DETECTED"

    restored = generate_validation_assignment(synthetic_dataset, policy)
    assert canonical_json_bytes(restored.to_dict(), pretty=True) == original_bytes
    assert restored.payload["assignment_digest"] == original.payload["assignment_digest"]
    assert group_mutation.payload["assignment_digest"] != original.payload["assignment_digest"]


def test_vp11_assignment_is_bound_to_dataset_rows_target_task_columns_order_seed_version(
    synthetic_dataset,
    policy,
):
    binding = generate_validation_assignment(synthetic_dataset, policy).payload[
        "assignment_binding"
    ]
    assert set(binding) == {
        "dataset_digest",
        "ordered_row_identity_digest",
        "custody_search_membership_digest",
        "target_name",
        "task_type",
        "time_column",
        "group_column",
        "time_order",
        "ordering_rule",
        "seed",
        "policy_version",
        "policy_digest",
    }
    assert binding["time_column"] == "Year"
    assert binding["group_column"] == "School"
    assert binding["target_name"] == "Drafted"
    assert binding["task_type"] == "binary"
    assert binding["seed"] == 42
    assert binding["policy_version"] == POLICY_VERSION


def test_vp12_real_search_accounting_closes_and_all_six_folds_are_feasible():
    dataset = load_v6_classification_search(repo_root=REPO)
    receipt = generate_validation_assignment(dataset, build_study_validation_policy("v6_cls")).to_dict()
    assert receipt["accounting"]["search_rows"] == 1820
    assert receipt["accounting"]["closes"] is True
    assert len(receipt["folds"]) == 6
    for fold in receipt["folds"]:
        counts = fold["search_role_counts"]
        assert sum(counts.values()) == 1820
        assert all(fold["class_balance"][side]["class_counts"][label] > 0
                   for side in ("train", "validation") for label in ("0", "1"))


def test_vp13_checked_in_policy_assignment_and_mutations_regenerate_byte_identically():
    dataset = load_v6_classification_search(repo_root=REPO)
    policy = build_study_validation_policy("v6_cls")
    primary = generate_temporal_primary_assignment(dataset, policy)
    assignment = generate_validation_assignment(dataset, policy)
    mutations = build_controlled_mutation_evidence(dataset, policy, primary, assignment)
    expected = {
        REPO / "docs/accuracy/phase2_validation_policy.json": policy.to_dict(),
        REPO / "docs/accuracy/phase2_temporal_primary_assignment_receipt.json": primary.to_dict(),
        REPO / "docs/accuracy/phase2_validation_assignment_receipt.json": assignment.to_dict(),
        REPO / "docs/accuracy/phase2_validation_mutation_receipt.json": mutations,
    }
    for path, payload in expected.items():
        assert path.read_bytes() == canonical_json_bytes(payload, pretty=True)
    assert mutations["temporal_primary_time_leakage_mutation"]["failure_reason"] == "TIME_LEAKAGE_DETECTED"
    assert mutations["school_robustness_time_leakage_mutation"]["failure_reason"] == "TIME_LEAKAGE_DETECTED"
    assert mutations["school_robustness_group_leakage_mutation"]["failure_reason"] == "GROUP_LEAKAGE_DETECTED"
    assert mutations["temporal_primary_restoration"]["byte_identical"] is True
    assert mutations["school_robustness_restoration"]["byte_identical"] is True


def test_vp14_temporal_primary_has_precedence_and_no_group_constraint(synthetic_dataset, policy):
    receipt = generate_temporal_primary_assignment(synthetic_dataset, policy).to_dict()
    indexed = synthetic_dataset.frame.set_index("_row_id")
    for fold in receipt["folds"]:
        train_ids = _fold_roles(fold, "train")
        validation_ids = _fold_roles(fold, "validation")
        assert indexed.loc[train_ids, "Year"].max() < indexed.loc[validation_ids, "Year"].min()
        assert fold["group_constraint_applied"] is False
        assert fold["exclusion_reason_counts"]["group_conflict_with_validation"] == 0
        # Recurring schools deliberately cross this primary boundary.
        assert set(indexed.loc[train_ids, "School"]) & set(indexed.loc[validation_ids, "School"])


def test_vp15_all_three_channels_emit_together_and_partial_emission_is_refused(
    synthetic_dataset,
    policy,
    tmp_path: Path,
):
    bundle = build_candidate_validation_channels(synthetic_dataset, "candidate-a", policy=policy)
    validate_candidate_validation_channels(bundle, policy)
    output_paths = {
        "temporal_primary": tmp_path / "primary.json",
        "school_robustness": tmp_path / "robustness.json",
        "iid_variance_diagnostic": tmp_path / "iid.json",
        "index": tmp_path / "index.json",
    }
    digests = write_candidate_validation_channels(bundle, policy, output_paths)
    assert set(digests) == set(output_paths)
    assert all(path.is_file() for path in output_paths.values())
    with pytest.raises(ArtifactTypeError) as failure:
        write_candidate_validation_channels(
            bundle,
            policy,
            {"temporal_primary": tmp_path / "only-primary.json"},
        )
    assert failure.value.code == "PARTIAL_CHANNEL_EMISSION_REFUSED"


def test_vp16_promotion_channel_is_manifest_fixed_not_candidate_selectable(
    synthetic_dataset,
    policy,
):
    first = build_candidate_validation_channels(synthetic_dataset, "candidate-a", policy=policy)
    second = build_candidate_validation_channels(synthetic_dataset, "candidate-b", policy=policy)
    for bundle in (first, second):
        index = bundle.to_dict()
        assert index["promotion_channel_fixed_by_manifest"] == PRIMARY_ARTIFACT_KIND
        assert bundle.temporal_primary.payload["promotion_eligible"] is True
        assert bundle.school_robustness.payload["promotion_eligible"] is False
        assert bundle.iid_variance_diagnostic.payload["promotion_eligible"] is False
    assert policy.payload["channel_emission"]["per_candidate_channel_selection_permitted"] is False


def test_vp17_primary_time_mutation_fails_and_restores_byte_identically(
    synthetic_dataset,
    policy,
):
    original = generate_temporal_primary_assignment(synthetic_dataset, policy)
    original_bytes = canonical_json_bytes(original.to_dict(), pretty=True)
    mutation = deepcopy(original.to_dict())
    victim = next(item for item in mutation["folds"][0]["row_roles"] if item["role"] == "validation")
    victim["role"] = "train"
    mutated = mutated_primary_receipt_with_digest(mutation)
    with pytest.raises(AssignmentViolation) as failure:
        validate_temporal_primary_assignment(mutated, synthetic_dataset, policy)
    assert failure.value.code == "TIME_LEAKAGE_DETECTED"
    restored = generate_temporal_primary_assignment(synthetic_dataset, policy)
    assert canonical_json_bytes(restored.to_dict(), pretty=True) == original_bytes
    assert restored.payload["assignment_digest"] == original.payload["assignment_digest"]
    assert mutated.payload["assignment_digest"] != original.payload["assignment_digest"]


def test_vp18_manifest_pins_exact_entity_and_seen_school_evidence():
    evidence = build_study_validation_policy("v6_cls").payload["policy_reassignment_evidence"]
    assert evidence["search_rows"] == 1820
    assert evidence["distinct_unit_of_prediction_ids"] == 1820
    assert evidence["recurrent_unit_of_prediction_ids"] == 0
    observed = [
        (
            item["fold_index"],
            item["validation_year"],
            item["seen_school_validation_rows"],
            item["validation_rows"],
            item["seen_school_rate"],
        )
        for item in evidence["seen_school_validation_evidence"]
    ]
    assert observed == [
        (1, 2010, 222, 262, 222 / 262),
        (2, 2011, 260, 278, 260 / 278),
        (3, 2012, 241, 261, 241 / 261),
        (4, 2013, 236, 256, 236 / 256),
        (5, 2014, 247, 260, 247 / 260),
        (6, 2015, 239, 250, 239 / 250),
    ]
    assert evidence["score_observed_before_reassignment"] is False
