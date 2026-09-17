from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.linear_model import LogisticRegression

from backend.accuracy.measurement import (
    CandidateSpec,
    MeasurementConfig,
    MeasurementError,
    SearchDataset,
    VARIANCE_CORRECTION,
    _assert_fit_search_subset,
    canonical_json_bytes,
    corrected_resampled_interval,
    effect_conclusion,
    load_v6_classification_search,
    minimum_detectable_effect,
    naive_t_interval,
    run_measurement,
    validate_content_binding,
    validate_selection_identity,
)
from backend.brain.v5 import v6_arms
from backend.brain.v5.split_policy import _dataset_content_digest, generate_split


REPO = Path(v6_arms.__file__).resolve().parents[3]
CUSTODY_PATH = REPO / "docs/v6/custody/v6_cls_search_membership.json"


class SeedSensitiveClassifier(ClassifierMixin, BaseEstimator):
    """Small seeded test estimator whose stochastic axis is easy to discriminate."""

    def __init__(self, *, random_state: int):
        self.random_state = random_state

    def fit(self, X, y):  # noqa: N803 - sklearn estimator protocol
        values = np.asarray(X, dtype=float)
        self.classes_ = np.array([0, 1])
        rng = np.random.RandomState(self.random_state)
        self.coef_ = rng.normal(size=values.shape[1])
        self.offset_ = float(rng.normal())
        return self

    def predict_proba(self, X):  # noqa: N803 - sklearn estimator protocol
        logits = np.asarray(X, dtype=float) @ self.coef_ + self.offset_
        probabilities = 1.0 / (1.0 + np.exp(-np.clip(logits, -20.0, 20.0)))
        return np.column_stack([1.0 - probabilities, probabilities])

    def predict(self, X):  # noqa: N803 - sklearn estimator protocol
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)


@pytest.fixture(scope="module")
def real_search_dataset() -> SearchDataset:
    return load_v6_classification_search(repo_root=REPO)


@pytest.fixture
def synthetic_dataset() -> SearchDataset:
    rng = np.random.RandomState(123)
    size = 96
    numeric = rng.normal(size=size)
    category = np.where(np.arange(size) % 3 == 0, "a", "b")
    target = ((numeric + 0.45 * (category == "a") + rng.normal(scale=0.7, size=size)) > 0).astype(int)
    frame = pd.DataFrame({
        "numeric": numeric,
        "category": category,
        "Drafted": target,
        "_row_id": [f"s{index}" for index in range(size)],
    })
    row_ids = tuple(frame["_row_id"])
    content_digest = _dataset_content_digest(frame)
    return SearchDataset(
        frame=frame,
        target="Drafted",
        row_ids=row_ids,
        binding={
            "search_content_digest": content_digest,
            "target": "Drafted",
            "task_type": "binary",
            "search_membership_digest": sha256(canonical_json_bytes(sorted(row_ids))).hexdigest(),
        },
    )


@pytest.fixture
def test_candidates() -> tuple[CandidateSpec, CandidateSpec]:
    return (
        CandidateSpec(
            "linear",
            lambda model_seed: LogisticRegression(
                max_iter=300,
                solver="liblinear",
                random_state=model_seed,
            ),
            {"solver": "liblinear", "max_iter": 300},
        ),
        CandidateSpec(
            "seed_sensitive",
            lambda model_seed: SeedSensitiveClassifier(random_state=model_seed),
            {"kind": "test_seed_sensitive"},
        ),
    )


def _config(*, fold_seeds=(11, 29), model_seeds=(3, 17)) -> MeasurementConfig:
    return MeasurementConfig(
        k_folds=3,
        fold_seed_schedule=tuple(fold_seeds),
        model_seed_schedule=tuple(model_seeds),
    )


def test_t1_identical_inputs_produce_byte_identical_receipt(
    synthetic_dataset, test_candidates
):
    first = run_measurement(synthetic_dataset, test_candidates, config=_config())
    second = run_measurement(synthetic_dataset, test_candidates, config=_config())
    assert canonical_json_bytes(first, pretty=True) == canonical_json_bytes(second, pretty=True)
    unsigned = {key: value for key, value in first.items() if key != "receipt_digest"}
    from backend.accuracy.phase0_harness import canonical_digest

    assert first["receipt_digest"] == canonical_digest(unsigned)


def test_t2_model_seed_only_changes_model_variance_not_fold_assignment(
    synthetic_dataset, test_candidates
):
    first = run_measurement(
        synthetic_dataset,
        test_candidates,
        config=_config(model_seeds=(3, 17)),
    )
    second = run_measurement(
        synthetic_dataset,
        test_candidates,
        config=_config(model_seeds=(3, 41)),
    )
    assert first["fold_assignments"] == second["fold_assignments"]
    first_variances = [
        first["metrics"][metric]["candidates"]["seed_sensitive"]["variance_components"][
            "model_seed_variance"
        ]
        for metric in first["design"]["metrics"]
    ]
    second_variances = [
        second["metrics"][metric]["candidates"]["seed_sensitive"]["variance_components"][
            "model_seed_variance"
        ]
        for metric in second["design"]["metrics"]
    ]
    assert first_variances != second_variances


def test_t3_fold_seed_only_changes_fold_assignment(synthetic_dataset, test_candidates):
    first = run_measurement(
        synthetic_dataset,
        test_candidates,
        config=_config(fold_seeds=(11, 29)),
    )
    second = run_measurement(
        synthetic_dataset,
        test_candidates,
        config=_config(fold_seeds=(13, 31)),
    )
    first_digests = [repeat["assignment_digest"] for repeat in first["fold_assignments"]]
    second_digests = [repeat["assignment_digest"] for repeat in second["fold_assignments"]]
    assert first_digests != second_digests
    assert first["design"]["seed_schedule"]["model_seeds"] == second["design"]["seed_schedule"]["model_seeds"]


def test_t4_pairing_uses_one_structural_fold_for_both_candidates(
    synthetic_dataset, test_candidates
):
    receipt = run_measurement(synthetic_dataset, test_candidates, config=_config())
    candidate_ids = {candidate.candidate_id for candidate in test_candidates}
    expected_pairs = (
        receipt["design"]["repeats"]
        * receipt["design"]["model_seed_count"]
        * receipt["design"]["k_folds"]
    )
    assert len(receipt["paired_observations"]) == expected_pairs
    assert len({record["pair_id"] for record in receipt["paired_observations"]}) == expected_pairs
    for record in receipt["paired_observations"]:
        assert set(record["candidate_scores"]) == candidate_ids
        repeat_fold = receipt["fold_assignments"][record["repeat_index"]]["folds"][record["fold_index"]]
        assert record["validation_identity_digest"] == repeat_fold["validation_identity_digest"]


def test_t5_nadeau_bengio_interval_is_strictly_wider_than_naive_interval():
    deltas = [0.01, -0.02, 0.04, 0.03, -0.01, 0.05, 0.02, -0.03, 0.06, 0.01]
    corrected = corrected_resampled_interval(deltas, k_folds=5, alpha=0.05)
    naive = naive_t_interval(deltas, alpha=0.05)
    corrected_width = corrected["upper"] - corrected["lower"]
    naive_width = naive["upper"] - naive["lower"]
    assert corrected["variance_correction"] == VARIANCE_CORRECTION
    assert corrected_width > naive_width


def test_t6_mde_doubles_when_standard_error_doubles():
    first = minimum_detectable_effect(0.0125, alpha=0.05, power=0.80)
    second = minimum_detectable_effect(0.025, alpha=0.05, power=0.80)
    assert second == pytest.approx(2.0 * first)


def test_t7_delta_below_mde_is_not_distinguished_never_improved():
    conclusion = effect_conclusion(
        0.019,
        mde=0.020,
        improvement_ci_lower=0.010,
        improvement_ci_upper=0.028,
    )
    assert conclusion == "not distinguished"
    assert conclusion != "improved"


def test_p1_actual_fit_frame_is_exactly_the_1820_custody_search_identities(
    real_search_dataset,
):
    custody = json.loads(CUSTODY_PATH.read_text(encoding="utf-8"))
    proof = validate_selection_identity(real_search_dataset.frame, custody["search"]["row_ids"])
    assert proof["actual_count"] == 1820
    assert proof["expected_count"] == 1820
    assert proof["set_equality"] is True


def test_p2_actual_fit_frame_reproduces_custody_search_content_digest(
    real_search_dataset,
):
    custody = json.loads(CUSTODY_PATH.read_text(encoding="utf-8"))
    proof = validate_content_binding(
        real_search_dataset.frame,
        custody["search"]["content_digest"],
        expected_row_ids=custody["search"]["row_ids"],
    )
    assert proof["actual_content_digest"] == custody["search"]["content_digest"]
    assert proof["matches"] is True


def test_p3_confirmation_identity_intrusion_fails_identity_and_content_checks(
    real_search_dataset,
):
    custody = json.loads(CUSTODY_PATH.read_text(encoding="utf-8"))
    source, target = v6_arms._committed_source_frame("v6_cls")
    regenerated = generate_split(
        source,
        target_col=target,
        task_type="binary",
        policy="TEMPORAL_HOLDOUT",
        time_key="Year",
        time_direction="ascending",
        seed=42,
        row_id_col="_row_id",
    )
    assert set(regenerated.search_row_ids) == set(custody["search"]["row_ids"])
    intruding_identity = str(regenerated.confirmation_row_ids[0])
    intruder = source.loc[source["_row_id"] == intruding_identity]
    assert len(intruder) == 1
    before = canonical_json_bytes(real_search_dataset.frame.to_dict(orient="split"))
    mutated = pd.concat([real_search_dataset.frame, intruder], ignore_index=True)

    with pytest.raises(MeasurementError, match=intruding_identity):
        validate_selection_identity(mutated, custody["search"]["row_ids"])
    with pytest.raises(MeasurementError, match=intruding_identity):
        validate_content_binding(
            mutated,
            custody["search"]["content_digest"],
            expected_row_ids=custody["search"]["row_ids"],
        )

    after = canonical_json_bytes(real_search_dataset.frame.to_dict(orient="split"))
    assert sha256(before).hexdigest() == sha256(after).hexdigest()


def test_p4_every_estimator_fit_is_guarded_as_a_search_subset(
    synthetic_dataset, test_candidates
):
    receipt = run_measurement(synthetic_dataset, test_candidates, config=_config())
    expected_audits = (
        receipt["design"]["repeats"]
        * receipt["design"]["model_seed_count"]
        * receipt["design"]["k_folds"]
    )
    for candidate_audits in receipt["fit_audit"].values():
        assert len(candidate_audits) == expected_audits
        assert all(audit["fit_is_search_subset"] is True for audit in candidate_audits)

    with pytest.raises(MeasurementError, match="confirmation-intruder"):
        _assert_fit_search_subset(
            [synthetic_dataset.row_ids[0], "confirmation-intruder"],
            synthetic_dataset.row_ids,
            candidate_id="must_not_fit",
            pair_id="negative-control",
        )

