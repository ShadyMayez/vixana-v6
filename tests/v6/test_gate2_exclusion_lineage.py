from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.calibration import (
    CalibrationLineage,
    CalibrationState,
    CalibratorKind,
    ScriptedCalibrator,
)
from backend.automl.v6.ensemble import GreedyWeightedEnsemble
from backend.automl.v6.feature_views import (
    FeatureViewKind,
    FeatureViewTransformer,
)
from backend.automl.v6.lineage import (
    ExclusionEvidence,
    ExclusionLineageAuthority,
    ExclusionProofStatus,
    FitStageKind,
    LineageProofError,
    RowSetIdentity,
)
from backend.automl.v6.metrics import TargetBlock
from backend.automl.v6.predictions import PredictionContext, PredictionStore
from tests.v6.gate2_fixtures import (
    ROWS,
    binary_task,
    digest,
    fitted_view,
    prediction_block,
)


EVALUATION_ROWS = ("r1", "r2", "r3")
TRAINING_ROWS = ("train_1", "train_2", "train_3")


def direct_evidence(
    subject: str,
    *,
    excluded_rows: tuple[str, ...] = EVALUATION_ROWS,
    training_rows: tuple[str, ...] = TRAINING_ROWS,
    stages: tuple[FitStageKind, ...] = (
        FitStageKind.PREPROCESSING,
        FitStageKind.LEARNER,
    ),
) -> ExclusionEvidence:
    return ExclusionLineageAuthority().direct(
        subject_id=subject,
        stages=tuple(
            (
                f"{subject}:{stage.value.lower()}",
                stage,
                excluded_rows,
                training_rows,
            )
            for stage in stages
        ),
    )


def with_evidence(
    block,
    evidence: ExclusionEvidence | None,
):
    training_digest = (
        evidence.stages[0].training_membership_digest
        if evidence is not None
        else block.fit_lineage.training_membership_digest
    )
    excluded_digest = (
        evidence.excluded_row_set_digests[0]
        if evidence is not None and len(evidence.excluded_row_set_digests) == 1
        else None
    )
    lineage = replace(
        block.fit_lineage,
        training_membership_digest=training_digest,
        excluded_row_ids_digest=excluded_digest,
        exclusion_evidence=evidence,
    )
    return replace(
        block,
        fit_lineage=lineage,
        training_partition_digest=training_digest,
    )


def calibration_state(block, calibrator_evidence: ExclusionEvidence) -> CalibrationState:
    return CalibrationState(
        calibration_id="calibration_crossfit",
        kind=CalibratorKind.TEMPERATURE,
        parameters=(("temperature", 1.5),),
        lineage=CalibrationLineage(
            training_membership_digest=(
                calibrator_evidence.stages[0].training_membership_digest
            ),
            evaluated_rows=RowSetIdentity.from_rows(block.row_ids),
            calibrator_exclusion_evidence=calibrator_evidence,
            cross_fitted=True,
        ),
        source_prediction_digest=block.digest,
    )


def ensemble_inputs():
    first = prediction_block(
        "lineage_a",
        ((0.99, 0.01), (0.01, 0.99), (0.90, 0.10)),
        learner_id="catboost",
    )
    second = prediction_block(
        "lineage_b",
        ((0.10, 0.90), (0.01, 0.99), (0.01, 0.99)),
        learner_id="lightgbm",
    )
    targets = TargetBlock(EVALUATION_ROWS, ("no", "yes", "yes"))
    weights = direct_evidence(
        "ensemble-weights", stages=(FitStageKind.ENSEMBLE_WEIGHT,)
    )
    return first, second, targets, weights


def test_calibrator_rejects_valid_child_exclusion_with_invalid_parent() -> None:
    source = prediction_block(
        "cal_parent_invalid", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    source = with_evidence(
        source,
        direct_evidence("invalid-parent", excluded_rows=("other_1", "other_2")),
    )
    calibrator = direct_evidence(
        "valid-calibrator", stages=(FitStageKind.CALIBRATOR,)
    )

    with pytest.raises(LineageProofError, match="LINEAGE_CONFLICT"):
        ScriptedCalibrator().apply(source, calibration_state(source, calibrator))


def test_calibrator_rejects_missing_parent_exclusion_lineage() -> None:
    source = prediction_block(
        "cal_parent_missing", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    source = with_evidence(source, None)
    calibrator = direct_evidence(
        "valid-calibrator", stages=(FitStageKind.CALIBRATOR,)
    )

    with pytest.raises(LineageProofError, match="INSUFFICIENT_LINEAGE"):
        ScriptedCalibrator().apply(source, calibration_state(source, calibrator))


def test_calibrator_rejects_partial_parent_exclusion() -> None:
    source = prediction_block(
        "cal_parent_partial", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    source = with_evidence(
        source,
        direct_evidence("partial-parent", excluded_rows=("r1", "r2")),
    )
    calibrator = direct_evidence(
        "valid-calibrator", stages=(FitStageKind.CALIBRATOR,)
    )

    with pytest.raises(LineageProofError):
        ScriptedCalibrator().apply(source, calibration_state(source, calibrator))


def test_calibrator_accepts_exact_fully_proven_lineage() -> None:
    source = prediction_block(
        "cal_parent_valid", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    calibrator = direct_evidence(
        "valid-calibrator", stages=(FitStageKind.CALIBRATOR,)
    )

    state = calibration_state(source, calibrator)
    restored_state = CalibrationState.from_dict(state.to_dict())
    result = ScriptedCalibrator().apply(source, restored_state)
    decision = ExclusionLineageAuthority().require(
        result.fit_lineage.exclusion_evidence, result.row_ids
    )

    assert decision.status is ExclusionProofStatus.PROVEN_CROSS_FITTED
    assert restored_state.digest == state.digest
    assert len(result.fit_lineage.exclusion_evidence.stages) == 3  # type: ignore[union-attr]


@pytest.mark.parametrize("invalid_mode", ["missing", "partial", "wrong"])
def test_ensemble_rejects_invalid_nonzero_parent_crossfit_claim(
    invalid_mode: str,
) -> None:
    first, second, targets, weights = ensemble_inputs()
    if invalid_mode == "missing":
        second = with_evidence(second, None)
    elif invalid_mode == "partial":
        second = with_evidence(
            second,
            direct_evidence("ensemble-partial", excluded_rows=("r1", "r2")),
        )
    else:
        second = with_evidence(
            second,
            direct_evidence("ensemble-wrong", excluded_rows=("other_1", "other_2")),
        )

    with pytest.raises(LineageProofError):
        GreedyWeightedEnsemble().build(
            blocks=(first, second),
            targets=targets,
            metric=binary_task().metric,
            weight_exclusion_evidence=weights,
            require_cross_fitted=True,
        )


def test_zero_weight_invalid_parent_does_not_contaminate_ensemble_proof() -> None:
    first, second, targets, weights = ensemble_inputs()
    unused = prediction_block(
        "lineage_unused",
        first.values,
        learner_id="xgboost",
    )
    unused = with_evidence(unused, None)

    result = GreedyWeightedEnsemble().build(
        blocks=(first, second, unused),
        targets=targets,
        metric=binary_task().metric,
        weight_exclusion_evidence=weights,
        require_cross_fitted=True,
    )

    assert "pred_lineage_unused" not in result.selection_sequence
    assert unused.digest not in result.prediction_block.parent_prediction_digests
    assert result.exclusion_status is ExclusionProofStatus.PROVEN_CROSS_FITTED


def test_all_contributing_ensemble_parents_and_weights_prove_exclusion() -> None:
    first, second, targets, weights = ensemble_inputs()
    result = GreedyWeightedEnsemble().build(
        blocks=(first, second),
        targets=targets,
        metric=binary_task().metric,
        weight_exclusion_evidence=weights,
        require_cross_fitted=True,
    )

    assert result.exclusion_status is ExclusionProofStatus.PROVEN_CROSS_FITTED
    assert ExclusionLineageAuthority().require(
        result.prediction_block.fit_lineage.exclusion_evidence,
        targets.row_ids,
    ).status is ExclusionProofStatus.PROVEN_CROSS_FITTED


def test_target_encoding_correct_fold_proof_passes() -> None:
    view = fitted_view(FeatureViewKind.ENHANCED_BOOSTING, "correct-fold")
    matrix = FeatureViewTransformer(view).transform(
        row_ids=EVALUATION_ROWS,
        rows=ROWS,
        require_cross_fitted=True,
    )
    assert matrix.fitted_state_digest == view.digest


def test_target_encoding_wrong_fold_or_partial_exclusion_fails() -> None:
    view = fitted_view(FeatureViewKind.ENHANCED_BOOSTING, "wrong-fold")
    wrong = direct_evidence(
        "wrong-fold-view",
        excluded_rows=("other_1", "other_2"),
        stages=(FitStageKind.PREPROCESSING, FitStageKind.TARGET_ENCODING),
    )
    view = replace(
        view,
        training_partition_digest=wrong.stages[0].training_membership_digest,
        excluded_row_ids_digest=wrong.excluded_row_set_digests[0],
        exclusion_evidence=wrong,
    )

    with pytest.raises(LineageProofError, match="NOT_CROSS_FITTED"):
        FeatureViewTransformer(view).transform(
            row_ids=EVALUATION_ROWS,
            rows=ROWS,
            require_cross_fitted=True,
        )


def test_target_encoding_evaluation_rows_cannot_also_be_training_rows() -> None:
    with pytest.raises(ValueError, match="both train on and exclude"):
        direct_evidence(
            "leaking-target-state",
            excluded_rows=EVALUATION_ROWS,
            training_rows=("r1", "train_2"),
            stages=(FitStageKind.TARGET_ENCODING,),
        )


def test_target_encoding_digest_conflict_and_missing_proof_fail_closed() -> None:
    view = fitted_view(FeatureViewKind.ENHANCED_BOOSTING, "conflict")
    with pytest.raises(ValueError, match="conflicts with authoritative"):
        replace(view, excluded_row_ids_digest=digest("caller-supplied-label"))
    with pytest.raises(ValueError, match="requires authoritative"):
        replace(view, excluded_row_ids_digest=None, exclusion_evidence=None)


def test_target_encoding_remains_available_for_legitimate_unseen_inference() -> None:
    view = fitted_view(FeatureViewKind.ENHANCED_BOOSTING, "inference")
    matrix = FeatureViewTransformer(view).transform(
        row_ids=("new_1", "new_2", "new_3"),
        rows=ROWS,
        require_cross_fitted=False,
    )
    assert matrix.row_ids == ("new_1", "new_2", "new_3")


def test_exclusion_evidence_survives_prediction_store_round_trip() -> None:
    block = prediction_block(
        "persisted", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    context = PredictionContext(
        row_ids=block.row_ids,
        prediction_kind=block.effective_kind,
        class_order=block.class_order,
        evaluation_scope=block.evaluation_scope,
        partition_id=block.partition_id or "",
        fold_id=block.fold_id,
    )
    store = PredictionStore(context)
    store.add(block)

    restored = PredictionStore.from_dict(store.to_dict()).get(block.block_id)

    assert restored.fit_lineage.exclusion_evidence is not None
    assert ExclusionLineageAuthority().require(
        restored.fit_lineage.exclusion_evidence, restored.row_ids
    ).status is ExclusionProofStatus.PROVEN_CROSS_FITTED


def test_corrupt_deserialized_parent_cannot_be_upgraded_by_crossfit_flag() -> None:
    block = prediction_block(
        "corrupt", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))
    )
    context = PredictionContext(
        row_ids=block.row_ids,
        prediction_kind=block.effective_kind,
        class_order=block.class_order,
        evaluation_scope=block.evaluation_scope,
        partition_id=block.partition_id or "",
        fold_id=block.fold_id,
    )
    store = PredictionStore(context)
    store.add(block)
    payload = store.to_dict()
    payload["blocks"][0]["fit_lineage"]["exclusion_evidence"] = None
    payload["blocks"][0]["fit_lineage"]["excluded_row_ids_digest"] = None
    payload["blocks"][0]["cross_fitted"] = True
    restored = PredictionStore.from_dict(payload).get(block.block_id)
    calibrator = direct_evidence(
        "persisted-calibrator", stages=(FitStageKind.CALIBRATOR,)
    )

    with pytest.raises(LineageProofError, match="INSUFFICIENT_LINEAGE"):
        ScriptedCalibrator().apply(
            restored,
            calibration_state(restored, calibrator),
        )
