"""Characterization tests for Gate 6 statistical custody contracts and scripted evaluator."""

from __future__ import annotations

import math
from dataclasses import FrozenInstanceError
from typing import Any

import pytest
from scipy.stats import nct as student_nct, t as student_t

from backend.automl.v6.canonical import canonical_bytes, canonical_digest, to_primitive
from backend.automl.v6.contracts import (
    EvaluationScope,
    FitLineage,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
)
from backend.automl.v6.gate6_authority import AttemptOutcome, FitAttemptReceipt
from backend.automl.v6.gate6_datasets import (
    DatasetRoleAssignment,
    SplitManifest,
    TaskManifest,
)
from backend.automl.v6.gate6_types import (
    ClaimScope,
    ContaminationState,
    DatasetRole,
    ExperimentalTier,
)
from backend.automl.v6.gate6_worker import (
    MemoryMeasurementScope,
    ResourceObservation,
    WorkerExecutionEvidence,
)
from backend.automl.v6.metrics import TargetBlock, score_predictions
from backend.automl.v6.gate6_statistics import (
    EffectScaleId,
    EmpiricalTaskMeanTEvaluator,
    Gate6ComparisonEvidence,
    Gate6MetricEvidence,
    Gate6MetricScoringAuthorization,
    Gate6MetricScoringService,
    Gate6PowerAdequacyPlanner,
    HypothesisIntent,
    MdeAvailability,
    MetricScoringError,
    PairingIdentity,
    PlanningDispersionAssumption,
    PlanningDispersionProvenance,
    PowerAdequacyPlan,
    PowerAdequacyResult,
    PowerPlanningOutcome,
    ScriptedStatisticalEvaluator,
    StatisticalEvaluationPlan,
    StatisticalEvaluatorAuthorization,
    StatisticalMethodOutcome,
    TASK_EFFECT_AGGREGATION_DIGEST,
    TOST_POWER_PLANNING,
    TaskEffectBuildResult,
    TaskEffectBuildStatus,
    TaskEffectBuilder,
    TaskEffectBuilderAuthorization,
    TaskEffectEvidence,
    compute_target_block_digest,
)

_UNSET: Any = object()


def _digest(tag: str) -> str:
    return canonical_digest({"tag": tag})


def _valid_plan(
    *,
    plan_id: str = "plan_01",
    hypothesis_intent: HypothesisIntent = HypothesisIntent.SUPERIORITY,
    metric_id: str = "roc_auc",
    metric_direction: str = "FAVOR_HIGHER",
    experimental_unit: str = "TASK_VERSION",
    pairing_policy_digest: str | None = None,
    within_task_aggregation_digest: str | None = None,
    across_task_method_id: str = "paired_permutation",
    method_config_digest: str | None = None,
    uncertainty_method: str = "bootstrap_ci",
    confidence_level: float = 0.95,
    alpha: float = 0.05,
    practical_effect_threshold: float = 0.01,
    noninferiority_or_equivalence_margin: Any = _UNSET,
    hypothesis_family_id: str = "family_main",
    multiplicity_method: str = "HOLM",
    missing_result_policy_digest: str | None = None,
    required_assumptions: tuple[str, ...] = ("exchangeability", "finite_variance"),
    power_target: float = 0.80,
    mde_availability: MdeAvailability = MdeAvailability.UNAVAILABLE,
    mde_value: Any = _UNSET,
    mde_variance_source: Any = _UNSET,
    mde_assumptions: Any = _UNSET,
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
) -> StatisticalEvaluationPlan:
    if noninferiority_or_equivalence_margin is _UNSET:
        if hypothesis_intent in (HypothesisIntent.NON_INFERIORITY, HypothesisIntent.EQUIVALENCE):
            noninferiority_or_equivalence_margin = 0.005
        else:
            noninferiority_or_equivalence_margin = None

    if mde_availability != MdeAvailability.UNAVAILABLE:
        if mde_value is _UNSET:
            mde_value = 0.02
        if mde_variance_source is _UNSET:
            mde_variance_source = "historical_benchmark_variance"
        if mde_assumptions is _UNSET:
            mde_assumptions = ("normal_difference", "homoscedasticity")
    else:
        if mde_value is _UNSET:
            mde_value = None
        if mde_variance_source is _UNSET:
            mde_variance_source = None
        if mde_assumptions is _UNSET:
            mde_assumptions = ()

    return StatisticalEvaluationPlan(
        plan_id=plan_id,
        hypothesis_intent=hypothesis_intent,
        metric_id=metric_id,
        metric_direction=metric_direction,
        experimental_unit=experimental_unit,
        pairing_policy_digest=_digest("pairing_policy") if pairing_policy_digest is None else pairing_policy_digest,
        within_task_aggregation_digest=_digest("within_task_agg") if within_task_aggregation_digest is None else within_task_aggregation_digest,
        across_task_method_id=across_task_method_id,
        method_config_digest=_digest("method_config") if method_config_digest is None else method_config_digest,
        uncertainty_method=uncertainty_method,
        confidence_level=confidence_level,
        alpha=alpha,
        practical_effect_threshold=practical_effect_threshold,
        noninferiority_or_equivalence_margin=noninferiority_or_equivalence_margin,
        hypothesis_family_id=hypothesis_family_id,
        multiplicity_method=multiplicity_method,
        missing_result_policy_digest=_digest("missing_policy") if missing_result_policy_digest is None else missing_result_policy_digest,
        required_assumptions=required_assumptions,
        power_target=power_target,
        mde_availability=mde_availability,
        mde_value=mde_value,
        mde_variance_source=mde_variance_source,
        mde_assumptions=mde_assumptions,
        effect_scale_id=effect_scale_id,
    )


def _valid_pairing(
    *,
    task_version_id: str = "task_openml_01_v1",
    incumbent_execution_digest: str | None = None,
    challenger_execution_digest: str | None = None,
    split_manifest_digest: str | None = None,
    seed_structure_digest: str | None = None,
    repetition_structure_digest: str | None = None,
) -> PairingIdentity:
    return PairingIdentity(
        task_version_id=task_version_id,
        incumbent_execution_digest=_digest("incumbent_run") if incumbent_execution_digest is None else incumbent_execution_digest,
        challenger_execution_digest=_digest("challenger_run") if challenger_execution_digest is None else challenger_execution_digest,
        split_manifest_digest=_digest("split_manifest") if split_manifest_digest is None else split_manifest_digest,
        seed_structure_digest=_digest("seed_structure") if seed_structure_digest is None else seed_structure_digest,
        repetition_structure_digest=_digest("repetition_structure") if repetition_structure_digest is None else repetition_structure_digest,
    )


def _valid_task_effect(
    *,
    task_version_id: str = "task_openml_01_v1",
    pairing_identity_digest: str | None = None,
    within_task_aggregation_digest: str | None = None,
    effect_estimate: float = 0.035,
    uncertainty: float | None = 0.008,
    valid_repetition_count: int = 10,
    source_metric_evidence_digests: tuple[str, ...] | None = None,
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
    metric_id: str = "roc_auc",
    metric_spec_digest: str | None = None,
) -> TaskEffectEvidence:
    return TaskEffectEvidence(
        task_version_id=task_version_id,
        pairing_identity_digest=(
            _digest(f"pairing_{task_version_id}")
            if pairing_identity_digest is None
            else pairing_identity_digest
        ),
        within_task_aggregation_digest=_digest("within_task_agg") if within_task_aggregation_digest is None else within_task_aggregation_digest,
        effect_estimate=effect_estimate,
        uncertainty=uncertainty,
        valid_repetition_count=valid_repetition_count,
        source_metric_evidence_digests=(
            (_digest("metric_rep_01"), _digest("metric_rep_02"))
            if source_metric_evidence_digests is None
            else source_metric_evidence_digests
        ),
        effect_scale_id=effect_scale_id,
        metric_id=metric_id,
        metric_spec_digest=_digest("metric_spec_roc_auc") if metric_spec_digest is None else metric_spec_digest,
    )


def _valid_authorization(
    *,
    authorization_id: str = "auth_stat_01",
    experiment_specification_digest: str | None = None,
    statistical_plan_digest: str | None = None,
    evaluator_implementation_digest: str | None = None,
    exact_input_evidence_digests: tuple[str, ...] | None = None,
    may_read_real_outcomes: bool = False,
    may_read_protected_rows: bool = False,
    user_authorized: bool = False,
    evidence_ref: str = "ref_stat_eval_01",
) -> StatisticalEvaluatorAuthorization:
    return StatisticalEvaluatorAuthorization(
        authorization_id=authorization_id,
        experiment_specification_digest=_digest("exp_spec") if experiment_specification_digest is None else experiment_specification_digest,
        statistical_plan_digest=_digest("stat_plan") if statistical_plan_digest is None else statistical_plan_digest,
        evaluator_implementation_digest=(
            evaluator_implementation_digest
            if evaluator_implementation_digest is not None
            else ScriptedStatisticalEvaluator.IMPLEMENTATION_DIGEST
        ),
        exact_input_evidence_digests=(
            (_digest("input_eff_01"), _digest("input_eff_02"))
            if exact_input_evidence_digests is None
            else exact_input_evidence_digests
        ),
        may_read_real_outcomes=may_read_real_outcomes,
        may_read_protected_rows=may_read_protected_rows,
        user_authorized=user_authorized,
        evidence_ref=evidence_ref,
    )


def _valid_comparison_evidence(
    *,
    comparison_id: str = "comp_01",
    hypothesis_family_id: str = "family_main",
    statistical_plan_digest: str | None = None,
    evaluator_authorization_digest: str | None = None,
    task_effects: tuple[TaskEffectEvidence, ...] | None = None,
    method_outcome: StatisticalMethodOutcome = StatisticalMethodOutcome.VALID,
    aggregate_effect: Any = _UNSET,
    uncertainty_representation: Any = _UNSET,
    confidence_interval: Any = _UNSET,
    raw_p_value: Any = _UNSET,
    diagnostic_codes: tuple[str, ...] = ("OK",),
    alpha: float = 0.05,
    practical_effect_threshold: float = 0.01,
    noninferiority_or_equivalence_margin: float | None = None,
    scientific_evidence: bool = False,
) -> Gate6ComparisonEvidence:
    effs = (
        (_valid_task_effect(task_version_id="task_01"), _valid_task_effect(task_version_id="task_02"))
        if task_effects is None
        else task_effects
    )
    if aggregate_effect is _UNSET:
        aggregate_effect = 0.035 if method_outcome == StatisticalMethodOutcome.VALID else None
    if uncertainty_representation is _UNSET:
        uncertainty_representation = "bootstrap_se:0.008" if method_outcome == StatisticalMethodOutcome.VALID else None
    if confidence_interval is _UNSET:
        confidence_interval = (0.015, 0.055) if method_outcome == StatisticalMethodOutcome.VALID else None
    if raw_p_value is _UNSET:
        raw_p_value = 0.0042 if method_outcome == StatisticalMethodOutcome.VALID else None

    return Gate6ComparisonEvidence(
        comparison_id=comparison_id,
        hypothesis_family_id=hypothesis_family_id,
        statistical_plan_digest=_digest("stat_plan") if statistical_plan_digest is None else statistical_plan_digest,
        evaluator_authorization_digest=_digest("eval_auth") if evaluator_authorization_digest is None else evaluator_authorization_digest,
        task_effects=effs,
        method_outcome=method_outcome,
        aggregate_effect=aggregate_effect,
        uncertainty_representation=uncertainty_representation,
        confidence_interval=confidence_interval,
        raw_p_value=raw_p_value,
        diagnostic_codes=diagnostic_codes,
        alpha=alpha,
        practical_effect_threshold=practical_effect_threshold,
        noninferiority_or_equivalence_margin=noninferiority_or_equivalence_margin,
        scientific_evidence=scientific_evidence,
    )


# ---------------------------------------------------------------------------
# A. Enum Contracts
# ---------------------------------------------------------------------------


def test_hypothesis_intent_enum_values_and_roundtrip() -> None:
    """A1. HypothesisIntent has exact closed vocabulary and roundtrips cleanly."""
    assert HypothesisIntent.SUPERIORITY.value == "SUPERIORITY"
    assert HypothesisIntent.NON_INFERIORITY.value == "NON_INFERIORITY"
    assert HypothesisIntent.EQUIVALENCE.value == "EQUIVALENCE"
    assert set(HypothesisIntent) == {
        HypothesisIntent.SUPERIORITY,
        HypothesisIntent.NON_INFERIORITY,
        HypothesisIntent.EQUIVALENCE,
    }
    assert HypothesisIntent("SUPERIORITY") is HypothesisIntent.SUPERIORITY
    with pytest.raises(ValueError):
        HypothesisIntent("ONE_SIDED_NON_INFERIORITY")


def test_mde_availability_enum_values_and_roundtrip() -> None:
    """A2. MdeAvailability has exact closed vocabulary and roundtrips cleanly."""
    assert MdeAvailability.AVAILABLE_EMPIRICAL.value == "AVAILABLE_EMPIRICAL"
    assert MdeAvailability.AVAILABLE_ASSUMPTION_DEPENDENT.value == "AVAILABLE_ASSUMPTION_DEPENDENT"
    assert MdeAvailability.UNAVAILABLE.value == "UNAVAILABLE"
    assert set(MdeAvailability) == {
        MdeAvailability.AVAILABLE_EMPIRICAL,
        MdeAvailability.AVAILABLE_ASSUMPTION_DEPENDENT,
        MdeAvailability.UNAVAILABLE,
    }
    assert MdeAvailability("AVAILABLE_EMPIRICAL") is MdeAvailability.AVAILABLE_EMPIRICAL
    with pytest.raises(ValueError):
        MdeAvailability("AVAILABLE_FROM_ROW_COUNT")


def test_statistical_method_outcome_enum_values_and_roundtrip() -> None:
    """A3. StatisticalMethodOutcome has exact closed vocabulary and roundtrips cleanly."""
    assert StatisticalMethodOutcome.VALID.value == "VALID"
    assert StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED.value == "METHOD_ASSUMPTIONS_UNSATISFIED"
    assert StatisticalMethodOutcome.INCOMPLETE_EVIDENCE.value == "INCOMPLETE_EVIDENCE"
    assert StatisticalMethodOutcome.NUMERICAL_ERROR.value == "NUMERICAL_ERROR"
    assert StatisticalMethodOutcome.EVALUATION_ERROR.value == "EVALUATION_ERROR"
    assert set(StatisticalMethodOutcome) == {
        StatisticalMethodOutcome.VALID,
        StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
        StatisticalMethodOutcome.INCOMPLETE_EVIDENCE,
        StatisticalMethodOutcome.NUMERICAL_ERROR,
        StatisticalMethodOutcome.EVALUATION_ERROR,
    }
    assert StatisticalMethodOutcome("VALID") is StatisticalMethodOutcome.VALID
    assert StatisticalMethodOutcome("METHOD_ASSUMPTIONS_UNSATISFIED") is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert StatisticalMethodOutcome("INCOMPLETE_EVIDENCE") is StatisticalMethodOutcome.INCOMPLETE_EVIDENCE
    assert StatisticalMethodOutcome("NUMERICAL_ERROR") is StatisticalMethodOutcome.NUMERICAL_ERROR
    assert StatisticalMethodOutcome("EVALUATION_ERROR") is StatisticalMethodOutcome.EVALUATION_ERROR
    with pytest.raises(ValueError):
        StatisticalMethodOutcome("INTERPRETED_AS_INFERIOR")
    with pytest.raises(ValueError):
        StatisticalMethodOutcome("UNKNOWN_ERROR")


# ---------------------------------------------------------------------------
# B & C. StatisticalEvaluationPlan Identity & Experimental Unit
# ---------------------------------------------------------------------------


def test_plan_valid_construction_and_digest() -> None:
    """B1. Valid StatisticalEvaluationPlan produces deterministic SHA-256 canonical digest."""
    plan = _valid_plan()
    assert plan.schema_version == "vixana.v6.statistical-plan/1.1"
    assert plan.effect_scale_id == EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    digest = plan.digest
    assert isinstance(digest, str) and len(digest) == 64
    assert digest == plan.digest
    assert digest == canonical_digest(plan)


def test_plan_is_frozen_immutable() -> None:
    """B2. StatisticalEvaluationPlan is frozen and immutable."""
    plan = _valid_plan()
    with pytest.raises(FrozenInstanceError):
        plan.alpha = 0.01  # type: ignore[misc]


def test_plan_digest_changes_on_identity_field_mutation() -> None:
    """B3. Changing any identity-bearing field produces a distinct canonical digest."""
    p1 = _valid_plan(plan_id="plan_01")
    p2 = _valid_plan(plan_id="plan_02")
    p3 = _valid_plan(alpha=0.01)
    p4 = _valid_plan(metric_id="log_loss")
    digs = {p1.digest, p2.digest, p3.digest, p4.digest}
    assert len(digs) == 4


def test_plan_rejects_non_task_version_units() -> None:
    """C1. Experimental unit must be TASK_VERSION; all other units are rejected."""
    for forbidden in ("ROW", "SAMPLE", "FOLD", "SEED", "REPEAT", "PREDICTION", "DATASET"):
        with pytest.raises(ValueError, match="Gate 6 default top-level unit is TASK_VERSION"):
            _valid_plan(experimental_unit=forbidden)


def test_plan_accepts_task_version_unit_only() -> None:
    """C2. Experimental unit exactly equals TASK_VERSION."""
    plan = _valid_plan(experimental_unit="TASK_VERSION")
    assert plan.experimental_unit == "TASK_VERSION"


# ---------------------------------------------------------------------------
# D. Alpha and Confidence Validation
# ---------------------------------------------------------------------------


def test_plan_alpha_boundary_validation() -> None:
    """D1. Alpha must strictly satisfy 0 < alpha < 1; boundaries and non-finite values reject."""
    for invalid_alpha in (0.0, 1.0, -0.05, 1.05, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="alpha and confidence level must be in \\(0, 1\\)"):
            _valid_plan(alpha=invalid_alpha)


def test_plan_confidence_level_boundary_validation() -> None:
    """D2. Confidence level must strictly satisfy 0 < conf < 1; boundaries and non-finite values reject."""
    for invalid_conf in (0.0, 1.0, -0.05, 1.05, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="alpha and confidence level must be in \\(0, 1\\)"):
            _valid_plan(confidence_level=invalid_conf)


def test_plan_power_target_validation() -> None:
    """D3. Power target must strictly satisfy 0 < power < 1."""
    for invalid_power in (0.0, 1.0, -0.1, 1.1, math.nan, math.inf):
        with pytest.raises(ValueError, match="power target must be in \\(0, 1\\)"):
            _valid_plan(power_target=invalid_power)


# ---------------------------------------------------------------------------
# E. Practical Threshold Separation
# ---------------------------------------------------------------------------


def test_plan_practical_threshold_separation() -> None:
    """E1. Alpha and practical_effect_threshold are independent concepts."""
    p_baseline = _valid_plan(alpha=0.05, practical_effect_threshold=0.01)
    p_diff_thresh = _valid_plan(alpha=0.05, practical_effect_threshold=0.02)
    p_diff_alpha = _valid_plan(alpha=0.01, practical_effect_threshold=0.01)

    assert p_baseline.alpha == p_diff_thresh.alpha
    assert p_baseline.practical_effect_threshold != p_diff_thresh.practical_effect_threshold
    assert p_baseline.digest != p_diff_thresh.digest
    assert p_baseline.digest != p_diff_alpha.digest


def test_plan_practical_threshold_non_finite_rejected() -> None:
    """E2. Practical effect threshold must be finite."""
    for invalid_thresh in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="practical threshold must be finite"):
            _valid_plan(practical_effect_threshold=invalid_thresh)


# ---------------------------------------------------------------------------
# F. Hypothesis Intent & Margin Consistency
# ---------------------------------------------------------------------------


def test_plan_superiority_forbids_margin() -> None:
    """F1. Superiority hypothesis forbids noninferiority/equivalence margin."""
    with pytest.raises(ValueError, match="non-inferiority/equivalence margin does not match intent"):
        _valid_plan(
            hypothesis_intent=HypothesisIntent.SUPERIORITY,
            noninferiority_or_equivalence_margin=0.01,
        )


def test_plan_non_inferiority_requires_finite_margin() -> None:
    """F2. Non-inferiority requires an explicit finite margin."""
    # Missing margin
    with pytest.raises(ValueError, match="non-inferiority/equivalence margin does not match intent"):
        StatisticalEvaluationPlan(
            plan_id="p_ni",
            hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
            metric_id="roc_auc",
            metric_direction="FAVOR_HIGHER",
            experimental_unit="TASK_VERSION",
            pairing_policy_digest=_digest("pp"),
            within_task_aggregation_digest=_digest("wta"),
            across_task_method_id="method_ni",
            method_config_digest=_digest("mc"),
            uncertainty_method="ci",
            confidence_level=0.95,
            alpha=0.05,
            practical_effect_threshold=0.01,
            noninferiority_or_equivalence_margin=None,  # Missing!
            hypothesis_family_id="fam",
            multiplicity_method="HOLM",
            missing_result_policy_digest=_digest("mrp"),
            required_assumptions=(),
            power_target=0.8,
            mde_availability=MdeAvailability.UNAVAILABLE,
            mde_value=None,
            mde_variance_source=None,
            mde_assumptions=(),
        )

    # Non-finite margin
    with pytest.raises(ValueError, match="comparison margin must be finite"):
        _valid_plan(
            hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
            noninferiority_or_equivalence_margin=math.nan,
        )

    # Valid margin succeeds
    plan = _valid_plan(
        hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
        noninferiority_or_equivalence_margin=0.005,
    )
    assert plan.noninferiority_or_equivalence_margin == 0.005


def test_plan_equivalence_requires_finite_margin() -> None:
    """F3. Equivalence requires an explicit finite margin."""
    # Missing margin
    with pytest.raises(ValueError, match="non-inferiority/equivalence margin does not match intent"):
        StatisticalEvaluationPlan(
            plan_id="p_eq",
            hypothesis_intent=HypothesisIntent.EQUIVALENCE,
            metric_id="roc_auc",
            metric_direction="FAVOR_HIGHER",
            experimental_unit="TASK_VERSION",
            pairing_policy_digest=_digest("pp"),
            within_task_aggregation_digest=_digest("wta"),
            across_task_method_id="method_eq",
            method_config_digest=_digest("mc"),
            uncertainty_method="ci",
            confidence_level=0.95,
            alpha=0.05,
            practical_effect_threshold=0.01,
            noninferiority_or_equivalence_margin=None,  # Missing!
            hypothesis_family_id="fam",
            multiplicity_method="HOLM",
            missing_result_policy_digest=_digest("mrp"),
            required_assumptions=(),
            power_target=0.8,
            mde_availability=MdeAvailability.UNAVAILABLE,
            mde_value=None,
            mde_variance_source=None,
            mde_assumptions=(),
        )

    # Valid margin succeeds
    plan = _valid_plan(
        hypothesis_intent=HypothesisIntent.EQUIVALENCE,
        noninferiority_or_equivalence_margin=0.01,
    )
    assert plan.noninferiority_or_equivalence_margin == 0.01


# ---------------------------------------------------------------------------
# G. MDE States
# ---------------------------------------------------------------------------


def test_plan_mde_unavailable_forbids_value_and_source() -> None:
    """G1. UNAVAILABLE MDE cannot carry an MDE value or variance source."""
    with pytest.raises(ValueError, match="unavailable MDE cannot carry a value or source"):
        StatisticalEvaluationPlan(
            plan_id="p_mde_unav",
            hypothesis_intent=HypothesisIntent.SUPERIORITY,
            metric_id="roc_auc",
            metric_direction="FAVOR_HIGHER",
            experimental_unit="TASK_VERSION",
            pairing_policy_digest=_digest("pp"),
            within_task_aggregation_digest=_digest("wta"),
            across_task_method_id="method",
            method_config_digest=_digest("mc"),
            uncertainty_method="ci",
            confidence_level=0.95,
            alpha=0.05,
            practical_effect_threshold=0.01,
            noninferiority_or_equivalence_margin=None,
            hypothesis_family_id="fam",
            multiplicity_method="HOLM",
            missing_result_policy_digest=_digest("mrp"),
            required_assumptions=(),
            power_target=0.8,
            mde_availability=MdeAvailability.UNAVAILABLE,
            mde_value=0.05,  # Forbidden!
            mde_variance_source=None,
            mde_assumptions=(),
        )

    with pytest.raises(ValueError, match="unavailable MDE cannot carry a value or source"):
        StatisticalEvaluationPlan(
            plan_id="p_mde_unav",
            hypothesis_intent=HypothesisIntent.SUPERIORITY,
            metric_id="roc_auc",
            metric_direction="FAVOR_HIGHER",
            experimental_unit="TASK_VERSION",
            pairing_policy_digest=_digest("pp"),
            within_task_aggregation_digest=_digest("wta"),
            across_task_method_id="method",
            method_config_digest=_digest("mc"),
            uncertainty_method="ci",
            confidence_level=0.95,
            alpha=0.05,
            practical_effect_threshold=0.01,
            noninferiority_or_equivalence_margin=None,
            hypothesis_family_id="fam",
            multiplicity_method="HOLM",
            missing_result_policy_digest=_digest("mrp"),
            required_assumptions=(),
            power_target=0.8,
            mde_availability=MdeAvailability.UNAVAILABLE,
            mde_value=None,
            mde_variance_source="some_source",  # Forbidden!
            mde_assumptions=(),
        )


def test_plan_mde_empirical_requires_value_source_and_assumptions() -> None:
    """G2. AVAILABLE_EMPIRICAL MDE requires positive finite value, source identity, and assumptions."""
    # Row count alone cannot justify empirical MDE: source and assumptions are mandatory
    with pytest.raises(ValueError, match="available MDE requires a finite positive value"):
        _valid_plan(mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL, mde_value=None)

    with pytest.raises(ValueError, match="available MDE requires a finite positive value"):
        _valid_plan(mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL, mde_value=-0.01)

    with pytest.raises(ValueError, match="mde_variance_source is required"):
        _valid_plan(mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL, mde_variance_source="")

    with pytest.raises(ValueError, match="available MDE requires assumptions"):
        _valid_plan(mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL, mde_assumptions=())

    # Valid empirical MDE succeeds
    plan = _valid_plan(
        mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL,
        mde_value=0.015,
        mde_variance_source="empirical_cross_task_variance",
        mde_assumptions=("exchangeability", "asymptotic_normality"),
    )
    assert plan.mde_availability is MdeAvailability.AVAILABLE_EMPIRICAL
    assert plan.mde_value == 0.015


def test_plan_mde_assumption_dependent_requires_value_source_and_assumptions() -> None:
    """G3. AVAILABLE_ASSUMPTION_DEPENDENT requires explicit value, source, and assumptions."""
    plan = _valid_plan(
        mde_availability=MdeAvailability.AVAILABLE_ASSUMPTION_DEPENDENT,
        mde_value=0.02,
        mde_variance_source="assumed_variance_model",
        mde_assumptions=("normality_model",),
    )
    assert plan.mde_availability is MdeAvailability.AVAILABLE_ASSUMPTION_DEPENDENT
    assert plan.mde_value == 0.02


def test_plan_mde_digest_sensitivity() -> None:
    """G4. Plan digest is sensitive to MDE state, value, source, and assumptions."""
    p_unav = _valid_plan(mde_availability=MdeAvailability.UNAVAILABLE)
    p_emp = _valid_plan(
        mde_availability=MdeAvailability.AVAILABLE_EMPIRICAL,
        mde_value=0.02,
        mde_variance_source="source_A",
        mde_assumptions=("asm_A",),
    )
    p_assump = _valid_plan(
        mde_availability=MdeAvailability.AVAILABLE_ASSUMPTION_DEPENDENT,
        mde_value=0.02,
        mde_variance_source="source_A",
        mde_assumptions=("asm_A",),
    )
    assert len({p_unav.digest, p_emp.digest, p_assump.digest}) == 3


# ---------------------------------------------------------------------------
# H. PairingIdentity Invariants
# ---------------------------------------------------------------------------


def test_pairing_identity_construction_and_digest() -> None:
    """H1. Valid PairingIdentity produces deterministic SHA-256 canonical digest."""
    pairing = _valid_pairing()
    digest = pairing.digest
    assert isinstance(digest, str) and len(digest) == 64
    assert digest == canonical_digest(pairing)


def test_pairing_identity_is_frozen_immutable() -> None:
    """H2. PairingIdentity is frozen and immutable."""
    pairing = _valid_pairing()
    with pytest.raises(FrozenInstanceError):
        pairing.task_version_id = "other_task"  # type: ignore[misc]


def test_pairing_identity_digest_sensitivity() -> None:
    """H3. Swapping arm identities, changing task, or changing split alters the digest."""
    base = _valid_pairing()
    swapped_arms = _valid_pairing(
        incumbent_execution_digest=base.challenger_execution_digest,
        challenger_execution_digest=base.incumbent_execution_digest,
    )
    diff_task = _valid_pairing(task_version_id="task_other_v2")
    diff_split = _valid_pairing(split_manifest_digest=_digest("diff_split"))

    digs = {base.digest, swapped_arms.digest, diff_task.digest, diff_split.digest}
    assert len(digs) == 4


def test_pairing_identity_rejects_malformed_digests() -> None:
    """H4. PairingIdentity rejects non-SHA-256 digests and empty task version ID."""
    with pytest.raises(ValueError, match="task_version_id is required"):
        _valid_pairing(task_version_id="")

    with pytest.raises(ValueError, match="must be a lowercase SHA-256 digest"):
        _valid_pairing(incumbent_execution_digest="not_a_digest")


# ---------------------------------------------------------------------------
# I. TaskEffectEvidence Invariants
# ---------------------------------------------------------------------------


def test_task_effect_evidence_valid_construction_and_digest() -> None:
    """I1. Valid TaskEffectEvidence produces deterministic SHA-256 canonical digest."""
    eff = _valid_task_effect()
    assert isinstance(eff.digest, str) and len(eff.digest) == 64
    assert eff.digest == canonical_digest(eff)


def test_task_effect_evidence_is_frozen() -> None:
    """I2. TaskEffectEvidence is frozen and immutable."""
    eff = _valid_task_effect()
    with pytest.raises(FrozenInstanceError):
        eff.effect_estimate = 0.99  # type: ignore[misc]


def test_task_effect_evidence_rejects_non_finite_effect() -> None:
    """I3. TaskEffectEvidence rejects NaN and infinite effect estimates."""
    for invalid_eff in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="task effect must be finite"):
            _valid_task_effect(effect_estimate=invalid_eff)


def test_task_effect_evidence_rejects_invalid_uncertainty() -> None:
    """I4. TaskEffectEvidence rejects negative or non-finite uncertainty."""
    for invalid_unc in (-0.01, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="task uncertainty must be finite and non-negative"):
            _valid_task_effect(uncertainty=invalid_unc)
    # None and zero uncertainty are allowed
    e1 = _valid_task_effect(uncertainty=None)
    e2 = _valid_task_effect(uncertainty=0.0)
    assert e1.uncertainty is None
    assert e2.uncertainty == 0.0


def test_task_effect_evidence_rejects_zero_or_negative_repetition_count() -> None:
    """I5. TaskEffectEvidence requires at least one valid repetition."""
    for invalid_rep in (0, -1, -10):
        with pytest.raises(ValueError, match="task effect requires at least one valid repetition"):
            _valid_task_effect(valid_repetition_count=invalid_rep)


def test_task_effect_evidence_rejects_empty_source_metrics() -> None:
    """I6. TaskEffectEvidence requires at least one source metric evidence digest."""
    with pytest.raises(ValueError, match="task effect requires source metric evidence"):
        _valid_task_effect(source_metric_evidence_digests=())


# ---------------------------------------------------------------------------
# J. Effect Direction
# ---------------------------------------------------------------------------


def test_plan_metric_direction_explicit() -> None:
    """J1. Metric direction must be explicitly provided and non-empty."""
    with pytest.raises(ValueError, match="metric_direction is required"):
        _valid_plan(metric_direction="")

    with pytest.raises(ValueError, match="metric_direction is required"):
        _valid_plan(metric_direction="   ")

    p_high = _valid_plan(metric_direction="FAVOR_HIGHER")
    p_low = _valid_plan(metric_direction="FAVOR_LOWER")
    assert p_high.metric_direction == "FAVOR_HIGHER"
    assert p_low.metric_direction == "FAVOR_LOWER"
    assert p_high.digest != p_low.digest


# ---------------------------------------------------------------------------
# K & L. StatisticalEvaluatorAuthorization & Protected-Data Boundary
# ---------------------------------------------------------------------------


def test_authorization_valid_construction_and_digest() -> None:
    """K1. Valid StatisticalEvaluatorAuthorization produces deterministic SHA-256 canonical digest."""
    auth = _valid_authorization()
    assert auth.schema_version == "vixana.v6.statistical-evaluator-authorization/1.0"
    assert isinstance(auth.digest, str) and len(auth.digest) == 64
    assert auth.digest == canonical_digest(auth)


def test_authorization_is_frozen() -> None:
    """K2. StatisticalEvaluatorAuthorization is frozen and immutable."""
    auth = _valid_authorization()
    with pytest.raises(FrozenInstanceError):
        auth.user_authorized = True  # type: ignore[misc]


def test_authorization_rejects_empty_input_evidence() -> None:
    """K3. Authorization requires non-empty exact input evidence digests."""
    with pytest.raises(ValueError, match="evaluator authorization requires exact input evidence"):
        _valid_authorization(exact_input_evidence_digests=())


def test_authorization_rejects_duplicate_input_evidence() -> None:
    """K4. Authorization requires unique input evidence digests."""
    d = _digest("shared_input")
    with pytest.raises(ValueError, match="input evidence digests must be unique"):
        _valid_authorization(exact_input_evidence_digests=(d, d))


def test_authorization_forbids_unauthorized_real_or_protected_access() -> None:
    """L1. Real outcomes or protected rows cannot be enabled without explicit user authorization."""
    with pytest.raises(ValueError, match="real/protected statistical computation requires user authority"):
        _valid_authorization(may_read_real_outcomes=True, user_authorized=False)

    with pytest.raises(ValueError, match="real/protected statistical computation requires user authority"):
        _valid_authorization(may_read_protected_rows=True, user_authorized=False)

    # When user_authorized=True, the authorization object may represent the permission
    auth = _valid_authorization(may_read_real_outcomes=True, user_authorized=True)
    assert auth.may_read_real_outcomes is True


# ---------------------------------------------------------------------------
# M, O, P. Gate6ComparisonEvidence Valid Outcome & CI / P-Value Invariants
# ---------------------------------------------------------------------------


def test_comparison_evidence_valid_outcome_construction() -> None:
    """M1. Valid Gate6ComparisonEvidence constructs cleanly with scientific_evidence=False."""
    ce = _valid_comparison_evidence()
    assert ce.schema_version == "vixana.v6.comparison-evidence/1.0"
    assert ce.scientific_evidence is False
    assert isinstance(ce.digest, str) and len(ce.digest) == 64
    assert ce.digest == canonical_digest(ce)


def test_comparison_evidence_is_frozen() -> None:
    """M2. Gate6ComparisonEvidence is frozen and immutable."""
    ce = _valid_comparison_evidence()
    with pytest.raises(FrozenInstanceError):
        ce.scientific_evidence = True  # type: ignore[misc]


def test_comparison_evidence_requires_task_effects() -> None:
    """M3. Gate6ComparisonEvidence requires at least one task effect evidence."""
    with pytest.raises(ValueError, match="comparison evidence must preserve per-task effects"):
        _valid_comparison_evidence(task_effects=())


def test_comparison_evidence_rejects_duplicate_task_version_ids() -> None:
    """M4. Task version identities across task effects must be unique (no pseudo-replication)."""
    t1 = _valid_task_effect(task_version_id="task_shared")
    t2 = _valid_task_effect(task_version_id="task_shared")
    with pytest.raises(ValueError, match="task effect identities must be unique"):
        _valid_comparison_evidence(task_effects=(t1, t2))


def test_comparison_evidence_valid_requires_complete_fields() -> None:
    """M5. When outcome is VALID, all inferential fields must be non-None."""
    for field_kwarg in (
        {"aggregate_effect": None},
        {"uncertainty_representation": None},
        {"confidence_interval": None},
        {"raw_p_value": None},
    ):
        with pytest.raises(ValueError, match="valid statistical evidence is incomplete"):
            _valid_comparison_evidence(**field_kwarg)


def test_comparison_evidence_valid_ci_encloses_estimate() -> None:
    """O1. Confidence interval must enclose the aggregate effect estimate."""
    # estimate < low
    with pytest.raises(ValueError, match="confidence interval must contain aggregate effect"):
        _valid_comparison_evidence(
            aggregate_effect=0.01,
            confidence_interval=(0.02, 0.05),
        )

    # estimate > high
    with pytest.raises(ValueError, match="confidence interval must contain aggregate effect"):
        _valid_comparison_evidence(
            aggregate_effect=0.06,
            confidence_interval=(0.02, 0.05),
        )


def test_comparison_evidence_valid_ci_bounds_finite() -> None:
    """O2. Confidence interval bounds and aggregate effect must be finite."""
    for invalid_ci in ((math.nan, 0.05), (0.01, math.nan), (-math.inf, 0.05), (0.01, math.inf)):
        with pytest.raises(ValueError, match="comparison estimates must be finite"):
            _valid_comparison_evidence(
                aggregate_effect=0.03,
                confidence_interval=invalid_ci,
            )


def test_comparison_evidence_valid_raw_p_value_bounds() -> None:
    """P1. Raw p-value must be in [0, 1]; values outside or non-finite reject."""
    for invalid_p in (-0.001, 1.001, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="raw p-value must be in \\[0, 1\\]"):
            _valid_comparison_evidence(raw_p_value=invalid_p)

    # 0.0 and 1.0 are valid endpoints
    c0 = _valid_comparison_evidence(raw_p_value=0.0)
    c1 = _valid_comparison_evidence(raw_p_value=1.0)
    assert c0.raw_p_value == 0.0
    assert c1.raw_p_value == 1.0


# ---------------------------------------------------------------------------
# N. Invalid/Incomplete Method Outcomes & Nullification
# ---------------------------------------------------------------------------


def test_comparison_evidence_unresolved_outcomes_forbid_inferential_fields() -> None:
    """N1. All non-VALID outcomes strictly forbid non-None inferential estimates."""
    unresolved_outcomes = (
        StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
        StatisticalMethodOutcome.INCOMPLETE_EVIDENCE,
        StatisticalMethodOutcome.NUMERICAL_ERROR,
        StatisticalMethodOutcome.EVALUATION_ERROR,
    )
    for outcome in unresolved_outcomes:
        for kwargs in (
            {"aggregate_effect": 0.02},
            {"uncertainty_representation": "se:0.01"},
            {"confidence_interval": (0.01, 0.03)},
            {"raw_p_value": 0.05},
        ):
            with pytest.raises(ValueError, match="invalid/incomplete method outcome cannot fabricate inference"):
                Gate6ComparisonEvidence(
                    comparison_id=f"comp_{outcome.value.lower()}",
                    hypothesis_family_id="fam",
                    statistical_plan_digest=_digest("sp"),
                    evaluator_authorization_digest=_digest("ea"),
                    task_effects=(_valid_task_effect(),),
                    method_outcome=outcome,
                    diagnostic_codes=("FAILURE_TEST",),
                    alpha=0.05,
                    practical_effect_threshold=0.01,
                    noninferiority_or_equivalence_margin=None,
                    scientific_evidence=False,
                    aggregate_effect=kwargs.get("aggregate_effect"),
                    uncertainty_representation=kwargs.get("uncertainty_representation"),
                    confidence_interval=kwargs.get("confidence_interval"),
                    raw_p_value=kwargs.get("raw_p_value"),
                )


def test_comparison_evidence_unresolved_outcome_valid_construction() -> None:
    """N2. Unresolved outcomes with all nullified inferential fields succeed cleanly."""
    unresolved_outcomes = (
        StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
        StatisticalMethodOutcome.INCOMPLETE_EVIDENCE,
        StatisticalMethodOutcome.NUMERICAL_ERROR,
        StatisticalMethodOutcome.EVALUATION_ERROR,
    )
    for outcome in unresolved_outcomes:
        ce = _valid_comparison_evidence(
            method_outcome=outcome,
            diagnostic_codes=(f"CODE_{outcome.value}",),
        )
        assert ce.method_outcome is outcome
        assert ce.aggregate_effect is None
        assert ce.uncertainty_representation is None
        assert ce.confidence_interval is None
        assert ce.raw_p_value is None
        assert ce.scientific_evidence is False


def test_comparison_evidence_outcome_digests_deterministic_and_distinct() -> None:
    """N3. All five outcomes produce deterministic, distinct evidence digests."""
    digests: dict[StatisticalMethodOutcome, str] = {}
    for outcome in StatisticalMethodOutcome:
        if outcome is StatisticalMethodOutcome.VALID:
            ce = _valid_comparison_evidence(
                comparison_id="comp_same_base",
                method_outcome=outcome,
                aggregate_effect=0.02,
                uncertainty_representation="se:0.005",
                confidence_interval=(0.01, 0.03),
                raw_p_value=0.01,
                diagnostic_codes=("OK",),
            )
        else:
            ce = _valid_comparison_evidence(
                comparison_id="comp_same_base",
                method_outcome=outcome,
                diagnostic_codes=("TEST_UNRESOLVED",),
            )
        digest = ce.digest
        assert isinstance(digest, str) and len(digest) == 64
        assert digest == ce.digest  # Deterministic / reproducible
        digests[outcome] = digest

    # Verify all digests are pairwise distinct
    assert len(set(digests.values())) == len(StatisticalMethodOutcome)


def test_comparison_evidence_new_outcomes_fail_closed_on_scientific_authority() -> None:
    """N4. NUMERICAL_ERROR and EVALUATION_ERROR fail closed on require_scientific_authority."""
    for outcome in (
        StatisticalMethodOutcome.NUMERICAL_ERROR,
        StatisticalMethodOutcome.EVALUATION_ERROR,
    ):
        ce = _valid_comparison_evidence(method_outcome=outcome, scientific_evidence=False)
        assert ce.scientific_evidence is False
        with pytest.raises(PermissionError, match="scripted comparison evidence cannot enter protected scientific policy"):
            ce.require_scientific_authority()


# ---------------------------------------------------------------------------
# Q. Scientific Authority Fail-Closed
# ---------------------------------------------------------------------------


def test_comparison_evidence_require_scientific_authority_fails_closed() -> None:
    """Q1. Scripted comparison evidence (scientific_evidence=False) strictly fails closed."""
    ce = _valid_comparison_evidence(scientific_evidence=False)
    with pytest.raises(PermissionError, match="scripted comparison evidence cannot enter protected scientific policy"):
        ce.require_scientific_authority()


# ---------------------------------------------------------------------------
# R & S. ScriptedStatisticalEvaluator Execution & Fail-Closed Paths
# ---------------------------------------------------------------------------


def test_scripted_evaluator_positive_execution() -> None:
    """R1. ScriptedStatisticalEvaluator executes positive flow and emits Gate6ComparisonEvidence."""
    plan = _valid_plan()
    t1 = _valid_task_effect(task_version_id="task_01")
    t2 = _valid_task_effect(task_version_id="task_02")
    task_effects = (t1, t2)

    auth = _valid_authorization(
        statistical_plan_digest=plan.digest,
        exact_input_evidence_digests=(t1.digest, t2.digest),
    )

    evaluator = ScriptedStatisticalEvaluator()
    ce = evaluator.evaluate(
        plan=plan,
        authorization=auth,
        task_effects=task_effects,
        method_outcome=StatisticalMethodOutcome.VALID,
        aggregate_effect=0.035,
        uncertainty_representation="bootstrap_se:0.008",
        confidence_interval=(0.02, 0.05),
        raw_p_value=0.001,
        diagnostic_codes=("OK",),
    )

    assert isinstance(ce, Gate6ComparisonEvidence)
    assert ce.comparison_id.startswith("scripted_")
    assert ce.scientific_evidence is False
    assert ce.statistical_plan_digest == plan.digest
    assert ce.evaluator_authorization_digest == auth.digest
    assert ce.task_effects == task_effects
    assert ce.raw_p_value == 0.001


def test_scripted_evaluator_rejects_plan_digest_mismatch() -> None:
    """S1. Evaluator rejects authorization when statistical plan digest differs."""
    plan = _valid_plan()
    t1 = _valid_task_effect(task_version_id="task_01")
    auth = _valid_authorization(
        statistical_plan_digest=_digest("different_plan"),
        exact_input_evidence_digests=(t1.digest,),
    )
    evaluator = ScriptedStatisticalEvaluator()
    with pytest.raises(PermissionError, match="statistical authorization does not match plan"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth,
            task_effects=(t1,),
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.035,
            uncertainty_representation="se:0.01",
            confidence_interval=(0.02, 0.05),
            raw_p_value=0.01,
        )


def test_scripted_evaluator_rejects_evaluator_implementation_mismatch() -> None:
    """S2. Evaluator rejects authorization naming another evaluator implementation."""
    plan = _valid_plan()
    t1 = _valid_task_effect(task_version_id="task_01")
    auth = _valid_authorization(
        statistical_plan_digest=plan.digest,
        evaluator_implementation_digest=_digest("another_evaluator"),
        exact_input_evidence_digests=(t1.digest,),
    )
    evaluator = ScriptedStatisticalEvaluator()
    with pytest.raises(PermissionError, match="statistical authorization names another evaluator"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth,
            task_effects=(t1,),
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.035,
            uncertainty_representation="se:0.01",
            confidence_interval=(0.02, 0.05),
            raw_p_value=0.01,
        )


def test_scripted_evaluator_rejects_input_evidence_mismatch() -> None:
    """S3. Evaluator rejects input task effects not matching authorization digests."""
    plan = _valid_plan()
    t1 = _valid_task_effect(task_version_id="task_01")
    t2 = _valid_task_effect(task_version_id="task_02")
    auth = _valid_authorization(
        statistical_plan_digest=plan.digest,
        exact_input_evidence_digests=(t1.digest,),  # Missing t2!
    )
    evaluator = ScriptedStatisticalEvaluator()
    with pytest.raises(PermissionError, match="statistical inputs do not match authorization"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth,
            task_effects=(t1, t2),
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.035,
            uncertainty_representation="se:0.01",
            confidence_interval=(0.02, 0.05),
            raw_p_value=0.01,
        )


def test_scripted_evaluator_rejects_real_or_protected_capabilities() -> None:
    """S4. Scripted evaluator strictly forbids authorization with real/protected outcome access."""
    plan = _valid_plan()
    t1 = _valid_task_effect(task_version_id="task_01")
    auth_real = _valid_authorization(
        statistical_plan_digest=plan.digest,
        exact_input_evidence_digests=(t1.digest,),
        may_read_real_outcomes=True,
        user_authorized=True,
    )
    auth_prot = _valid_authorization(
        statistical_plan_digest=plan.digest,
        exact_input_evidence_digests=(t1.digest,),
        may_read_protected_rows=True,
        user_authorized=True,
    )
    evaluator = ScriptedStatisticalEvaluator()

    with pytest.raises(PermissionError, match="scripted evaluator cannot read real/protected outcomes"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_real,
            task_effects=(t1,),
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.035,
            uncertainty_representation="se:0.01",
            confidence_interval=(0.02, 0.05),
            raw_p_value=0.01,
        )

    with pytest.raises(PermissionError, match="scripted evaluator cannot read real/protected outcomes"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_prot,
            task_effects=(t1,),
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.035,
            uncertainty_representation="se:0.01",
            confidence_interval=(0.02, 0.05),
            raw_p_value=0.01,
        )


# ---------------------------------------------------------------------------
# W & X. Multiplicity & Gate 3 Boundary Invariants
# ---------------------------------------------------------------------------


def test_gate6_statistics_has_no_holm_or_decision_methods() -> None:
    """W1. gate6_statistics contains no candidate selection, winner ranking, or Holm adjustment logic."""
    import backend.automl.v6.gate6_statistics as mod

    # Verify no candidate selection / promotion decision authority exists in this module
    exported_names = set(dir(mod))
    for forbidden in (
        "select_winner",
        "rank_candidates",
        "apply_promotion_policy",
        "adjust_p_values_holm",
        "advance_candidate",
    ):
        assert forbidden not in exported_names


# ---------------------------------------------------------------------------
# T. EmpiricalTaskMeanTEvaluator Execution, Hypotheses, & Guardrails
# ---------------------------------------------------------------------------


def _empirical_plan(
    *,
    hypothesis_intent: HypothesisIntent = HypothesisIntent.SUPERIORITY,
    metric_id: str = "roc_auc",
    metric_direction: str = "FAVOR_HIGHER",
    noninferiority_or_equivalence_margin: float | None = None,
    alpha: float = 0.05,
    confidence_level: float = 0.95,
    practical_effect_threshold: float = 0.01,
    required_assumptions: tuple[str, ...] = ("task_independence", "finite_variance"),
) -> StatisticalEvaluationPlan:
    margin = noninferiority_or_equivalence_margin
    if hypothesis_intent in (HypothesisIntent.NON_INFERIORITY, HypothesisIntent.EQUIVALENCE) and margin is None:
        margin = 0.02
    return _valid_plan(
        hypothesis_intent=hypothesis_intent,
        metric_id=metric_id,
        metric_direction=metric_direction,
        across_task_method_id="PAIRED_TASK_MEAN_T",
        noninferiority_or_equivalence_margin=margin,
        alpha=alpha,
        confidence_level=confidence_level,
        practical_effect_threshold=practical_effect_threshold,
        required_assumptions=required_assumptions,
    )


def _empirical_auth(
    plan: StatisticalEvaluationPlan,
    task_effects: tuple[TaskEffectEvidence, ...],
    *,
    user_authorized: bool = True,
    may_read_real_outcomes: bool = True,
    may_read_protected_rows: bool = False,
    implementation_digest: str | None = None,
) -> StatisticalEvaluatorAuthorization:
    return StatisticalEvaluatorAuthorization(
        authorization_id="auth_emp_01",
        experiment_specification_digest=_digest("exp_spec"),
        statistical_plan_digest=plan.digest,
        evaluator_implementation_digest=implementation_digest or EmpiricalTaskMeanTEvaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=tuple(item.digest for item in task_effects),
        may_read_real_outcomes=may_read_real_outcomes,
        may_read_protected_rows=may_read_protected_rows,
        user_authorized=user_authorized,
        evidence_ref="ref_empirical_01",
    )


def test_empirical_evaluator_digest_identity() -> None:
    """T1. EmpiricalTaskMeanTEvaluator has stable, distinct implementation digest."""
    digest = EmpiricalTaskMeanTEvaluator.IMPLEMENTATION_DIGEST
    assert isinstance(digest, str) and len(digest) == 64
    assert digest != ScriptedStatisticalEvaluator.IMPLEMENTATION_DIGEST
    assert EmpiricalTaskMeanTEvaluator.MIN_TASK_COUNT == 5


def test_empirical_evaluator_superiority_positive() -> None:
    """T2. Superiority test produces valid positive challenger inference."""
    plan = _empirical_plan(hypothesis_intent=HypothesisIntent.SUPERIORITY)
    effects_raw = (0.02, 0.04, 0.03, 0.05, 0.06)
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=e)
        for i, e in enumerate(effects_raw)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    assert math.isclose(ce.aggregate_effect, 0.04, abs_tol=1e-6)
    assert ce.confidence_interval is not None
    low, high = ce.confidence_interval
    assert low < ce.aggregate_effect < high
    # Significant superiority (x_bar = 0.04 > 0, SE ≈ 0.00707, t ≈ 5.66, p ≈ 0.0024)
    assert ce.raw_p_value is not None
    assert ce.raw_p_value < 0.005
    assert ce.scientific_evidence is False
    assert ce.uncertainty_representation is not None
    assert "t_se:" in ce.uncertainty_representation
    assert ";df:4;n:5" in ce.uncertainty_representation
    assert ce.diagnostic_codes == ("OK",)


def test_empirical_evaluator_noninferiority_positive() -> None:
    """T3. Shifted non-inferiority test produces valid inference against margin."""
    plan = _empirical_plan(
        hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
        noninferiority_or_equivalence_margin=0.02,
    )
    # Mean is -0.005 (slight loss, but well above -0.02 margin)
    effects_raw = (-0.004, -0.006, -0.005, -0.003, -0.007)
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=e)
        for i, e in enumerate(effects_raw)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    assert math.isclose(ce.aggregate_effect, -0.005, abs_tol=1e-6)
    assert ce.confidence_interval is not None
    # t_stat = (-0.005 - (-0.02)) / SE = 0.015 / SE > 0 -> very significant non-inferiority
    assert ce.raw_p_value is not None
    assert ce.raw_p_value < 0.001
    assert ce.diagnostic_codes == ("OK",)


def test_empirical_evaluator_equivalence_tost_positive() -> None:
    """T4. TOST equivalence test produces max(p1, p2) without embedding floats in diagnostic codes."""
    plan = _empirical_plan(
        hypothesis_intent=HypothesisIntent.EQUIVALENCE,
        noninferiority_or_equivalence_margin=0.03,
    )
    # Mean is 0.0, tightly bounded within (-0.03, +0.03)
    effects_raw = (0.001, -0.001, 0.002, -0.002, 0.000)
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=e)
        for i, e in enumerate(effects_raw)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    assert math.isclose(ce.aggregate_effect, 0.0, abs_tol=1e-6)
    assert ce.raw_p_value is not None
    assert ce.raw_p_value < 0.001
    assert ce.diagnostic_codes == ("OK",)


def test_empirical_evaluator_low_n_fails_closed() -> None:
    """T5. Sample size n < 5 produces METHOD_ASSUMPTIONS_UNSATISFIED with TASK_COUNT_BELOW_MINIMUM."""
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02)
        for i in range(4)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce.diagnostic_codes == ("TASK_COUNT_BELOW_MINIMUM",)
    assert ce.aggregate_effect is None
    assert ce.uncertainty_representation is None
    assert ce.confidence_interval is None
    assert ce.raw_p_value is None


def test_empirical_evaluator_zero_variance_fails_closed() -> None:
    """T6. Zero variance across task effects produces METHOD_ASSUMPTIONS_UNSATISFIED with SAMPLE_VARIANCE_ZERO."""
    plan = _empirical_plan()
    # All effects identical -> sample variance is 0.0
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.035)
        for i in range(5)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce.diagnostic_codes == ("SAMPLE_VARIANCE_ZERO",)
    assert ce.aggregate_effect is None
    assert ce.uncertainty_representation is None
    assert ce.confidence_interval is None
    assert ce.raw_p_value is None


def test_empirical_evaluator_missing_preregistered_task_fails_closed() -> None:
    """T7. Missing preregistered tasks produce INCOMPLETE_EVIDENCE with MISSING_PREREGISTERED_TASK."""
    plan = _empirical_plan()
    tasks_all = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(6)
    )
    auth = _empirical_auth(plan, tasks_all)
    evaluator = EmpiricalTaskMeanTEvaluator()

    # Supply only 5 out of 6 authorized tasks
    tasks_subset = tasks_all[:5]
    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks_subset)

    assert ce.method_outcome is StatisticalMethodOutcome.INCOMPLETE_EVIDENCE
    assert ce.diagnostic_codes == ("MISSING_PREREGISTERED_TASK",)
    assert ce.aggregate_effect is None
    assert ce.uncertainty_representation is None
    assert ce.confidence_interval is None
    assert ce.raw_p_value is None


def test_empirical_evaluator_unauthorized_input_rejected() -> None:
    """T8. Supplied task effects not in authorization raise PermissionError."""
    plan = _empirical_plan()
    tasks_auth = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(5)
    )
    auth = _empirical_auth(plan, tasks_auth)
    evaluator = EmpiricalTaskMeanTEvaluator()

    alien_task = _valid_task_effect(task_version_id="alien_task", effect_estimate=0.05)
    tasks_unauthorized = tasks_auth[:4] + (alien_task,)

    with pytest.raises(PermissionError, match="statistical inputs contain unauthorized evidence"):
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks_unauthorized)


def test_empirical_evaluator_authorization_guardrails() -> None:
    """T9. Empirical evaluator enforces authorization capability guardrails."""
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(5)
    )
    evaluator = EmpiricalTaskMeanTEvaluator()

    # Protected rows forbidden
    with pytest.raises(PermissionError, match="empirical development evaluator cannot read protected rows"):
        auth = _empirical_auth(plan, tasks, may_read_protected_rows=True)
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    # Missing user authorization forbidden
    with pytest.raises(PermissionError, match="empirical evaluator requires user authority"):
        auth = _empirical_auth(plan, tasks, user_authorized=False, may_read_real_outcomes=False)
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    # Missing real outcomes capability forbidden
    with pytest.raises(PermissionError, match="empirical evaluator requires authority to read real outcomes"):
        auth = _empirical_auth(plan, tasks, user_authorized=True, may_read_real_outcomes=False)
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    # Implementation digest mismatch forbidden
    with pytest.raises(PermissionError, match="statistical authorization names another evaluator"):
        auth = _empirical_auth(plan, tasks, implementation_digest=_digest("other_evaluator"))
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)


def test_empirical_evaluator_plan_guardrails() -> None:
    """T10. Empirical evaluator rejects non-TASK_VERSION, unsupported methods, or missing independence."""
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(5)
    )
    evaluator = EmpiricalTaskMeanTEvaluator()

    # Non-TASK_VERSION rejected
    with pytest.raises(ValueError, match="Gate 6 default top-level unit is TASK_VERSION"):
        _valid_plan(experimental_unit="SPLIT_FOLD")

    # Missing task_independence assumption rejected
    plan_no_indep = _empirical_plan(required_assumptions=("finite_variance",))
    auth = _empirical_auth(plan_no_indep, tasks)
    with pytest.raises(ValueError, match="EmpiricalTaskMeanTEvaluator requires 'task_independence' assumption"):
        evaluator.evaluate(plan=plan_no_indep, authorization=auth, task_effects=tasks)


def test_empirical_evaluator_scientific_authority_fails_closed() -> None:
    """T11. Valid empirical evidence strictly maintains scientific_evidence=False and fails closed."""
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(5)
    )
    auth = _empirical_auth(plan, tasks)
    evaluator = EmpiricalTaskMeanTEvaluator()

    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    assert ce.scientific_evidence is False
    with pytest.raises(PermissionError, match="scripted comparison evidence cannot enter protected scientific policy"):
        ce.require_scientific_authority()


def test_empirical_evaluator_empty_task_effects_rejected() -> None:
    """T12. Empty task effects tuple is strictly rejected."""
    plan = _empirical_plan()
    auth = StatisticalEvaluatorAuthorization(
        authorization_id="auth_empty",
        experiment_specification_digest=_digest("exp"),
        statistical_plan_digest=plan.digest,
        evaluator_implementation_digest=EmpiricalTaskMeanTEvaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=(_digest("t1"),),
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
        user_authorized=True,
        evidence_ref="ref_01",
    )
    evaluator = EmpiricalTaskMeanTEvaluator()

    with pytest.raises(ValueError, match="comparison evidence must preserve per-task effects"):
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=())


# ---------------------------------------------------------------------------
# Section AB: EmpiricalTaskMeanTEvaluator Characterization & Verification Suite
# Points 1 through 41
# ---------------------------------------------------------------------------


def test_ab_points_01_to_12_positive_structure_and_exact_scipy_calculations() -> None:
    """AB.1-12. Positive structure: mean, sd, se, df, CI, p-values (Sup, NI, Eq), determinism."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    effects_raw = (0.10, 0.20, 0.15, 0.05, 0.25)
    n = len(effects_raw)
    tasks = tuple(
        _valid_task_effect(task_version_id=f"task_ab_{i}", effect_estimate=e)
        for i, e in enumerate(effects_raw)
    )

    # Reference calculations
    expected_mean = sum(effects_raw) / n  # 0.15
    expected_var = sum((y - expected_mean) ** 2 for y in effects_raw) / (n - 1)
    expected_sd = math.sqrt(expected_var)
    expected_se = expected_sd / math.sqrt(n)
    expected_df = n - 1

    # 1, 4, 5, 6, 7, 8, 9: Superiority path
    plan_sup = _empirical_plan(hypothesis_intent=HypothesisIntent.SUPERIORITY, confidence_level=0.95)
    auth_sup = _empirical_auth(plan_sup, tasks)
    ce_sup = evaluator.evaluate(plan=plan_sup, authorization=auth_sup, task_effects=tasks)

    assert ce_sup.method_outcome is StatisticalMethodOutcome.VALID  # Point 1
    assert math.isclose(ce_sup.aggregate_effect, expected_mean, rel_tol=1e-9)  # Point 4
    # Check uncertainty representation format and numbers
    assert ce_sup.uncertainty_representation == f"t_se:{expected_se:.8f};sd:{expected_sd:.8f};df:{expected_df};n:{n}"
    # Point 7: df matches
    assert f";df:{expected_df};" in ce_sup.uncertainty_representation
    # Point 8: Descriptive CI matches direct SciPy reference
    crit = float(student_t.ppf((1.0 + 0.95) / 2.0, expected_df))
    expected_ci = (expected_mean - crit * expected_se, expected_mean + crit * expected_se)
    assert ce_sup.confidence_interval is not None
    assert math.isclose(ce_sup.confidence_interval[0], expected_ci[0], rel_tol=1e-9)
    assert math.isclose(ce_sup.confidence_interval[1], expected_ci[1], rel_tol=1e-9)

    # Point 9: Superiority p-value matches direct SciPy reference
    t_sup = expected_mean / expected_se
    expected_p_sup = float(student_t.sf(t_sup, expected_df))
    assert ce_sup.raw_p_value is not None
    assert math.isclose(ce_sup.raw_p_value, expected_p_sup, rel_tol=1e-9)

    # 2, 10: Non-inferiority path
    delta = 0.05
    plan_ni = _empirical_plan(
        hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
        noninferiority_or_equivalence_margin=delta,
    )
    auth_ni = _empirical_auth(plan_ni, tasks)
    ce_ni = evaluator.evaluate(plan=plan_ni, authorization=auth_ni, task_effects=tasks)

    assert ce_ni.method_outcome is StatisticalMethodOutcome.VALID  # Point 2
    t_ni = (expected_mean + delta) / expected_se
    expected_p_ni = float(student_t.sf(t_ni, expected_df))
    assert ce_ni.raw_p_value is not None
    assert math.isclose(ce_ni.raw_p_value, expected_p_ni, rel_tol=1e-9)  # Point 10

    # 3, 11: Equivalence TOST path
    plan_eq = _empirical_plan(
        hypothesis_intent=HypothesisIntent.EQUIVALENCE,
        noninferiority_or_equivalence_margin=delta,
    )
    auth_eq = _empirical_auth(plan_eq, tasks)
    ce_eq = evaluator.evaluate(plan=plan_eq, authorization=auth_eq, task_effects=tasks)

    assert ce_eq.method_outcome is StatisticalMethodOutcome.VALID  # Point 3
    t_lower = (expected_mean + delta) / expected_se
    t_upper = (expected_mean - delta) / expected_se
    expected_p_eq = max(float(student_t.sf(t_lower, expected_df)), float(student_t.cdf(t_upper, expected_df)))
    assert ce_eq.raw_p_value is not None
    assert math.isclose(ce_eq.raw_p_value, expected_p_eq, rel_tol=1e-9)  # Point 11
    # Check component p-values not in diagnostic codes
    assert ce_eq.diagnostic_codes == ("OK",)

    # Point 12: Deterministic repeat execution
    ce_sup_repeat = evaluator.evaluate(plan=plan_sup, authorization=auth_sup, task_effects=tasks)
    assert ce_sup.digest == ce_sup_repeat.digest
    assert ce_sup == ce_sup_repeat


def test_ab_points_13_to_19_boundaries_and_extreme_inputs() -> None:
    """AB.13-19. Boundaries: n=5 accepted, n=4 unsatisfied, zero-variance cases, extremes, 0/1 p-values."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan()

    # Point 13: n = 5 accepted
    tasks_5 = tuple(
        _valid_task_effect(task_version_id=f"t5_{i}", effect_estimate=0.01 * (i + 1))
        for i in range(5)
    )
    auth_5 = _empirical_auth(plan, tasks_5)
    ce_5 = evaluator.evaluate(plan=plan, authorization=auth_5, task_effects=tasks_5)
    assert ce_5.method_outcome is StatisticalMethodOutcome.VALID

    # Point 14: n = 4 returns assumptions-unsatisfied
    tasks_4 = tuple(
        _valid_task_effect(task_version_id=f"t4_{i}", effect_estimate=0.01 * (i + 1))
        for i in range(4)
    )
    auth_4 = _empirical_auth(plan, tasks_4)
    ce_4 = evaluator.evaluate(plan=plan, authorization=auth_4, task_effects=tasks_4)
    assert ce_4.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce_4.diagnostic_codes == ("TASK_COUNT_BELOW_MINIMUM",)

    # Point 15: Zero-variance all zero
    tasks_zero = tuple(
        _valid_task_effect(task_version_id=f"tz_{i}", effect_estimate=0.0)
        for i in range(5)
    )
    auth_zero = _empirical_auth(plan, tasks_zero)
    ce_zero = evaluator.evaluate(plan=plan, authorization=auth_zero, task_effects=tasks_zero)
    assert ce_zero.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce_zero.diagnostic_codes == ("SAMPLE_VARIANCE_ZERO",)

    # Point 16: Zero-variance positive identical
    tasks_pos = tuple(
        _valid_task_effect(task_version_id=f"tp_{i}", effect_estimate=0.05)
        for i in range(5)
    )
    auth_pos = _empirical_auth(plan, tasks_pos)
    ce_pos = evaluator.evaluate(plan=plan, authorization=auth_pos, task_effects=tasks_pos)
    assert ce_pos.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce_pos.diagnostic_codes == ("SAMPLE_VARIANCE_ZERO",)

    # Point 17: Zero-variance negative identical
    tasks_neg = tuple(
        _valid_task_effect(task_version_id=f"tn_{i}", effect_estimate=-0.04)
        for i in range(5)
    )
    auth_neg = _empirical_auth(plan, tasks_neg)
    ce_neg = evaluator.evaluate(plan=plan, authorization=auth_neg, task_effects=tasks_neg)
    assert ce_neg.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce_neg.diagnostic_codes == ("SAMPLE_VARIANCE_ZERO",)

    # Point 18: Extreme but finite valid effects remain finite or truthfully numerical error
    tasks_extreme = tuple(
        _valid_task_effect(task_version_id=f"te_{i}", effect_estimate=0.4 * (i + 1))
        for i in range(5)
    )
    auth_extreme = _empirical_auth(plan, tasks_extreme)
    ce_extreme = evaluator.evaluate(plan=plan, authorization=auth_extreme, task_effects=tasks_extreme)
    assert ce_extreme.method_outcome in {
        StatisticalMethodOutcome.VALID,
        StatisticalMethodOutcome.NUMERICAL_ERROR,
    }
    if ce_extreme.method_outcome is StatisticalMethodOutcome.VALID:
        assert math.isfinite(ce_extreme.aggregate_effect)
        assert ce_extreme.confidence_interval is not None
        assert math.isfinite(ce_extreme.confidence_interval[0])
        assert math.isfinite(ce_extreme.confidence_interval[1])

    # Point 19: p-value 0/1 boundary behavior remains valid
    # Massive positive effect -> p-value near 0
    tasks_huge_pos = tuple(
        _valid_task_effect(task_version_id=f"thp_{i}", effect_estimate=1.8 + 0.03 * i)
        for i in range(5)
    )
    auth_huge_pos = _empirical_auth(plan, tasks_huge_pos)
    ce_huge_pos = evaluator.evaluate(plan=plan, authorization=auth_huge_pos, task_effects=tasks_huge_pos)
    assert ce_huge_pos.method_outcome is StatisticalMethodOutcome.VALID
    assert ce_huge_pos.raw_p_value is not None
    assert 0.0 <= ce_huge_pos.raw_p_value <= 1e-6

    # Massive negative effect -> p-value near 1
    tasks_huge_neg = tuple(
        _valid_task_effect(task_version_id=f"thn_{i}", effect_estimate=-1.8 - 0.03 * i)
        for i in range(5)
    )
    auth_huge_neg = _empirical_auth(plan, tasks_huge_neg)
    ce_huge_neg = evaluator.evaluate(plan=plan, authorization=auth_huge_neg, task_effects=tasks_huge_neg)
    assert ce_huge_neg.method_outcome is StatisticalMethodOutcome.VALID
    assert ce_huge_neg.raw_p_value is not None
    assert 1.0 - 1e-6 <= ce_huge_neg.raw_p_value <= 1.0


def test_ab_points_20_to_25_evidence_completeness_and_uniqueness() -> None:
    """AB.20-25. Completeness: missing task, substituted, extra, duplicates, independence flags."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"tc_{i}", effect_estimate=0.01 * (i + 1))
        for i in range(5)
    )
    auth = _empirical_auth(plan, tasks)

    # Point 20: Missing authorized task returns INCOMPLETE_EVIDENCE
    ce_missing = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks[:4])
    assert ce_missing.method_outcome is StatisticalMethodOutcome.INCOMPLETE_EVIDENCE
    assert ce_missing.diagnostic_codes == ("MISSING_PREREGISTERED_TASK",)
    assert ce_missing.aggregate_effect is None
    assert ce_missing.raw_p_value is None

    # Point 21: Unauthorized substituted evidence rejects invocation
    alien_sub = _valid_task_effect(task_version_id="alien_sub", effect_estimate=0.05)
    with pytest.raises(PermissionError, match="statistical inputs contain unauthorized evidence"):
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks[:4] + (alien_sub,))

    # Point 22: Unauthorized extra evidence rejects invocation
    alien_extra = _valid_task_effect(task_version_id="alien_extra", effect_estimate=0.06)
    with pytest.raises(PermissionError, match="statistical inputs contain unauthorized evidence"):
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks + (alien_extra,))

    # Point 23: Duplicate task identity rejected
    tasks_dup = tasks[:4] + (tasks[0],)
    with pytest.raises(ValueError, match="duplicate task_version_id in task_effects"):
        evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks_dup)

    # Point 24: Missing independence attestation returns INCOMPLETE_EVIDENCE
    ce_no_indep = evaluator.evaluate(
        plan=plan,
        authorization=auth,
        task_effects=tasks,
        independence_attestation_present=False,
    )
    assert ce_no_indep.method_outcome is StatisticalMethodOutcome.INCOMPLETE_EVIDENCE
    assert ce_no_indep.diagnostic_codes == ("MISSING_INDEPENDENCE_ATTESTATION",)

    # Point 25: Proven dependence returns METHOD_ASSUMPTIONS_UNSATISFIED
    ce_dep = evaluator.evaluate(
        plan=plan,
        authorization=auth,
        task_effects=tasks,
        task_dependence_detected=True,
    )
    assert ce_dep.method_outcome is StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED
    assert ce_dep.diagnostic_codes == ("TASK_DEPENDENCE_DETECTED",)


def test_ab_points_26_to_33_authorization_and_tier_boundaries() -> None:
    """AB.26-33. Authorization: user authority, real outcomes, protected rows, digests, scope/tier."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"ta_{i}", effect_estimate=0.01 * (i + 1))
        for i in range(5)
    )

    # Point 26: user_authorized = False rejected
    auth_no_user = _empirical_auth(plan, tasks, user_authorized=False, may_read_real_outcomes=False)
    with pytest.raises(PermissionError, match="empirical evaluator requires user authority"):
        evaluator.evaluate(plan=plan, authorization=auth_no_user, task_effects=tasks)

    # Point 27: may_read_real_outcomes = False rejected
    auth_no_real = _empirical_auth(plan, tasks, user_authorized=True, may_read_real_outcomes=False)
    with pytest.raises(PermissionError, match="empirical evaluator requires authority to read real outcomes"):
        evaluator.evaluate(plan=plan, authorization=auth_no_real, task_effects=tasks)

    # Point 28: may_read_protected_rows = True rejected
    auth_prot = _empirical_auth(plan, tasks, may_read_protected_rows=True)
    with pytest.raises(PermissionError, match="empirical development evaluator cannot read protected rows"):
        evaluator.evaluate(plan=plan, authorization=auth_prot, task_effects=tasks)

    # Point 29: Wrong plan digest rejected
    auth_wrong_plan = _valid_authorization(
        statistical_plan_digest=_digest("mismatched_plan_digest"),
        evaluator_implementation_digest=EmpiricalTaskMeanTEvaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=tuple(t.digest for t in tasks),
        may_read_real_outcomes=True,
        user_authorized=True,
    )
    with pytest.raises(PermissionError, match="statistical authorization does not match plan"):
        evaluator.evaluate(plan=plan, authorization=auth_wrong_plan, task_effects=tasks)

    # Point 30: Wrong implementation digest rejected
    auth_wrong_impl = _empirical_auth(plan, tasks, implementation_digest=_digest("foreign_evaluator"))
    with pytest.raises(PermissionError, match="statistical authorization names another evaluator"):
        evaluator.evaluate(plan=plan, authorization=auth_wrong_impl, task_effects=tasks)

    auth_valid = _empirical_auth(plan, tasks)

    # Point 31: Forbidden claim scope rejected
    for forbidden_scope in (
        ClaimScope.ENGINEERING_ONLY,
        ClaimScope.OPERATIONAL_RUNTIME,
        ClaimScope.PROTECTED_SCIENTIFIC,
        ClaimScope.ROLLOUT_REVIEW,
    ):
        with pytest.raises(PermissionError, match="forbidden claim scope"):
            evaluator.evaluate(
                plan=plan,
                authorization=auth_valid,
                task_effects=tasks,
                claim_scope=forbidden_scope,
            )

    # Point 32: Tier E rejected
    with pytest.raises(PermissionError, match="Tier E is forbidden for empirical development evaluator"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_valid,
            task_effects=tasks,
            tier=ExperimentalTier.LOCKED_PROSPECTIVE,
        )

    # Point 33: Tier A rejected
    with pytest.raises(PermissionError, match="Tier A is forbidden for inferential statistical evaluation"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_valid,
            task_effects=tasks,
            tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
        )


def test_ab_points_34_to_37_failure_semantics(monkeypatch: pytest.MonkeyPatch) -> None:
    """AB.34-37. Failure semantics: numerical failure, evaluation runtime failure, null fields."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan()
    tasks = tuple(
        _valid_task_effect(task_version_id=f"tf_{i}", effect_estimate=0.01 * (i + 1))
        for i in range(5)
    )
    auth = _empirical_auth(plan, tasks)

    # Point 34 & 35: Mocked numerical failure -> NUMERICAL_ERROR with null inferential fields
    def _mock_floating_error(*args: Any, **kwargs: Any) -> Any:
        raise FloatingPointError("numerical calculation overflow")

    monkeypatch.setattr(evaluator, "_compute_paired_task_mean_t", _mock_floating_error)
    ce_num = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce_num.method_outcome is StatisticalMethodOutcome.NUMERICAL_ERROR  # Point 34
    assert ce_num.diagnostic_codes == ("NUMERICAL_CALCULATION_FAILED",)
    assert ce_num.aggregate_effect is None  # Point 35
    assert ce_num.uncertainty_representation is None
    assert ce_num.confidence_interval is None
    assert ce_num.raw_p_value is None

    # Point 36 & 37: Controlled internal runtime failure -> EVALUATION_ERROR with null inferential fields
    def _mock_runtime_error(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("unexpected internal evaluator bug")

    monkeypatch.setattr(evaluator, "_compute_paired_task_mean_t", _mock_runtime_error)
    ce_eval = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce_eval.method_outcome is StatisticalMethodOutcome.EVALUATION_ERROR  # Point 36
    assert ce_eval.diagnostic_codes == ("EVALUATOR_RUNTIME_FAILURE",)
    assert ce_eval.aggregate_effect is None  # Point 37
    assert ce_eval.uncertainty_representation is None
    assert ce_eval.confidence_interval is None
    assert ce_eval.raw_p_value is None


def test_ab_points_38_to_41_authority_boundaries_and_practical_threshold() -> None:
    """AB.38-41. Authority: scientific_evidence=False, fails closed, no Holm, practical threshold non-gating."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan(practical_effect_threshold=0.05)
    tasks = (
        _valid_task_effect(task_version_id="tb_0", effect_estimate=0.01),
        _valid_task_effect(task_version_id="tb_1", effect_estimate=0.02),
        _valid_task_effect(task_version_id="tb_2", effect_estimate=0.03),
        _valid_task_effect(task_version_id="tb_3", effect_estimate=0.015),
        _valid_task_effect(task_version_id="tb_4", effect_estimate=0.025),
    )
    auth = _empirical_auth(plan, tasks)
    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    # Point 38: output scientific_evidence false
    assert ce.scientific_evidence is False

    # Point 39: scientific authority requirement fails closed
    with pytest.raises(PermissionError, match="scripted comparison evidence cannot enter protected scientific policy"):
        ce.require_scientific_authority()

    # Point 40: no adjusted p-value / Holm behavior
    assert ce.raw_p_value is not None
    assert not hasattr(ce, "adjusted_p_value")
    assert not hasattr(ce, "family_wise_significance")

    # Point 41: practical threshold causes no selection result
    assert ce.practical_effect_threshold == 0.05
    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    assert ce.diagnostic_codes == ("OK",)
    # Evaluator does NOT decide winner/loser or fail based on practical_effect_threshold
    assert not hasattr(ce, "is_winner")
    assert not hasattr(ce, "promotion_decision")


# ---------------------------------------------------------------------------
# Section U: Gate6MetricEvidence, Scoring Auth, Builder Auth, & Result Tests
# ---------------------------------------------------------------------------


def _valid_metric_evidence(
    *,
    metric_evidence_id: str = "mev_01",
    task_version_id: str = "task_openml_01@1.0",
    task_manifest_digest: str | None = None,
    split_manifest_digest: str | None = None,
    dataset_role_assignment_digest: str | None = None,
    dataset_role: DatasetRole = DatasetRole.DEVELOPMENT,
    arm_id: str = "challenger_rf",
    execution_receipt_digest: str | None = None,
    prediction_block_digest: str | None = None,
    target_block_digest: str | None = None,
    metric_spec_digest: str | None = None,
    metric_id: str = "roc_auc",
    metric_direction: MetricDirection = MetricDirection.MAXIMIZE,
    repetition_index: int = 0,
    seed: int = 42,
    metric_value: float = 0.85,
) -> Gate6MetricEvidence:
    return Gate6MetricEvidence(
        metric_evidence_id=metric_evidence_id,
        task_version_id=task_version_id,
        task_manifest_digest=_digest("task_manifest") if task_manifest_digest is None else task_manifest_digest,
        split_manifest_digest=_digest("split_manifest") if split_manifest_digest is None else split_manifest_digest,
        dataset_role_assignment_digest=_digest("role_assignment") if dataset_role_assignment_digest is None else dataset_role_assignment_digest,
        dataset_role=dataset_role,
        arm_id=arm_id,
        execution_receipt_digest=_digest("exec_receipt") if execution_receipt_digest is None else execution_receipt_digest,
        prediction_block_digest=_digest("prediction_block") if prediction_block_digest is None else prediction_block_digest,
        target_block_digest=_digest("target_block") if target_block_digest is None else target_block_digest,
        metric_spec_digest=_digest("metric_spec") if metric_spec_digest is None else metric_spec_digest,
        metric_id=metric_id,
        metric_direction=metric_direction,
        repetition_index=repetition_index,
        seed=seed,
        metric_value=metric_value,
    )


def _valid_scoring_authorization(
    *,
    authorization_id: str = "ms_auth_01",
    experiment_specification_digest: str | None = None,
    task_manifest_digest: str | None = None,
    split_manifest_digest: str | None = None,
    dataset_role_assignment_digest: str | None = None,
    execution_receipt_digest: str | None = None,
    prediction_block_digest: str | None = None,
    target_block_digest: str | None = None,
    metric_spec_digest: str | None = None,
    user_authorized: bool = True,
    may_read_real_outcomes: bool = True,
    may_read_protected_rows: bool = False,
) -> Gate6MetricScoringAuthorization:
    return Gate6MetricScoringAuthorization(
        authorization_id=authorization_id,
        experiment_specification_digest=_digest("exp_spec") if experiment_specification_digest is None else experiment_specification_digest,
        task_manifest_digest=_digest("task_manifest") if task_manifest_digest is None else task_manifest_digest,
        split_manifest_digest=_digest("split_manifest") if split_manifest_digest is None else split_manifest_digest,
        dataset_role_assignment_digest=_digest("role_assignment") if dataset_role_assignment_digest is None else dataset_role_assignment_digest,
        execution_receipt_digest=_digest("exec_receipt") if execution_receipt_digest is None else execution_receipt_digest,
        prediction_block_digest=_digest("pred_block") if prediction_block_digest is None else prediction_block_digest,
        target_block_digest=_digest("target_block") if target_block_digest is None else target_block_digest,
        metric_spec_digest=_digest("metric_spec") if metric_spec_digest is None else metric_spec_digest,
        user_authorized=user_authorized,
        may_read_real_outcomes=may_read_real_outcomes,
        may_read_protected_rows=may_read_protected_rows,
    )


def _valid_builder_authorization(
    *,
    authorization_id: str = "teb_auth_01",
    experiment_specification_digest: str | None = None,
    task_manifest_digest: str | None = None,
    split_manifest_digest: str | None = None,
    pairing_identity_digest: str | None = None,
    builder_implementation_digest: str | None = None,
    exact_metric_evidence_digests: tuple[str, ...] | None = None,
    user_authorized: bool = True,
    may_read_real_outcomes: bool = True,
    may_read_protected_rows: bool = False,
    incumbent_arm_id: str = "incumbent",
    challenger_arm_id: str = "challenger",
) -> TaskEffectBuilderAuthorization:
    return TaskEffectBuilderAuthorization(
        authorization_id=authorization_id,
        experiment_specification_digest=_digest("exp_spec") if experiment_specification_digest is None else experiment_specification_digest,
        task_manifest_digest=_digest("task_manifest") if task_manifest_digest is None else task_manifest_digest,
        split_manifest_digest=_digest("split_manifest") if split_manifest_digest is None else split_manifest_digest,
        pairing_identity_digest=_digest("pairing_identity") if pairing_identity_digest is None else pairing_identity_digest,
        builder_implementation_digest=_digest("builder_impl") if builder_implementation_digest is None else builder_implementation_digest,
        exact_metric_evidence_digests=(_digest("mev_inc"), _digest("mev_chal")) if exact_metric_evidence_digests is None else exact_metric_evidence_digests,
        user_authorized=user_authorized,
        may_read_real_outcomes=may_read_real_outcomes,
        may_read_protected_rows=may_read_protected_rows,
        incumbent_arm_id=incumbent_arm_id,
        challenger_arm_id=challenger_arm_id,
    )


def _valid_build_result(
    *,
    build_id: str = "build_res_01",
    status: TaskEffectBuildStatus = TaskEffectBuildStatus.SUCCESS,
    task_effect: Any = _UNSET,
    diagnostic_codes: tuple[str, ...] = ("OK",),
    builder_authorization_digest: str | None = None,
    builder_implementation_digest: str | None = None,
) -> TaskEffectBuildResult:
    if task_effect is _UNSET:
        te = _valid_task_effect() if status is TaskEffectBuildStatus.SUCCESS else None
    else:
        te = task_effect
    return TaskEffectBuildResult(
        build_id=build_id,
        status=status,
        task_effect=te,
        diagnostic_codes=diagnostic_codes,
        builder_authorization_digest=_digest("builder_auth") if builder_authorization_digest is None else builder_authorization_digest,
        builder_implementation_digest=_digest("builder_impl") if builder_implementation_digest is None else builder_implementation_digest,
    )


def test_metric_evidence_immutability_and_determinism() -> None:
    """U.1-2. Gate6MetricEvidence is frozen immutable and produces deterministic digest."""
    mev = _valid_metric_evidence()
    assert mev.schema_version == "vixana.v6.gate6-metric-evidence/1.1"
    assert isinstance(mev.digest, str) and len(mev.digest) == 64
    assert mev.digest == canonical_digest(mev)

    # Point 1: Immutability
    with pytest.raises(FrozenInstanceError):
        mev.metric_value = 0.99  # type: ignore[misc]

    # Point 2: Deterministic repeat
    mev_repeat = _valid_metric_evidence()
    assert mev.digest == mev_repeat.digest
    assert mev.pairing_coordinate == (0, 42)


def test_metric_evidence_digest_sensitivity() -> None:
    """U.3-13. Gate6MetricEvidence digest is sensitive to all constituent identities and values."""
    base = _valid_metric_evidence()

    # Point 3: task_manifest_digest
    assert base.digest != _valid_metric_evidence(task_manifest_digest=_digest("other_tm")).digest
    # Point 4: split_manifest_digest
    assert base.digest != _valid_metric_evidence(split_manifest_digest=_digest("other_sm")).digest
    # Point 5: dataset_role_assignment_digest
    assert base.digest != _valid_metric_evidence(dataset_role_assignment_digest=_digest("other_ra")).digest
    # Point 6: execution_receipt_digest
    assert base.digest != _valid_metric_evidence(execution_receipt_digest=_digest("other_er")).digest
    # Point 7: prediction_block_digest
    assert base.digest != _valid_metric_evidence(prediction_block_digest=_digest("other_pb")).digest
    # Point 8: metric_spec_digest
    assert base.digest != _valid_metric_evidence(metric_spec_digest=_digest("other_ms")).digest
    # Point 8b: target_block_digest
    assert base.digest != _valid_metric_evidence(target_block_digest=_digest("other_tb")).digest
    # Point 9: metric_id
    assert base.digest != _valid_metric_evidence(metric_id="log_loss").digest
    # Point 10: metric_direction
    assert base.digest != _valid_metric_evidence(metric_direction=MetricDirection.MINIMIZE).digest
    # Point 11: repetition_index
    assert base.digest != _valid_metric_evidence(repetition_index=1).digest
    # Point 12: seed
    assert base.digest != _valid_metric_evidence(seed=100).digest
    # Point 13: metric_value
    assert base.digest != _valid_metric_evidence(metric_value=0.86).digest


def test_metric_evidence_non_finite_rejected() -> None:
    """U.14-16. Non-finite metric values (NaN, +inf, -inf) are strictly rejected."""
    # Point 14: NaN
    with pytest.raises(ValueError, match="metric_value must be a finite float"):
        _valid_metric_evidence(metric_value=math.nan)

    # Point 15: +inf
    with pytest.raises(ValueError, match="metric_value must be a finite float"):
        _valid_metric_evidence(metric_value=math.inf)

    # Point 16: -inf
    with pytest.raises(ValueError, match="metric_value must be a finite float"):
        _valid_metric_evidence(metric_value=-math.inf)


def test_metric_evidence_role_boundaries() -> None:
    """U.17-19. Locked/protected role rejected; DEVELOPMENT and HISTORICAL_REGRESSION accepted."""
    # Point 17: LOCKED_EVALUATION rejected
    with pytest.raises(ValueError, match="dataset role must be DEVELOPMENT or HISTORICAL_REGRESSION"):
        _valid_metric_evidence(dataset_role=DatasetRole.LOCKED_EVALUATION)

    with pytest.raises(ValueError, match="dataset role must be DEVELOPMENT or HISTORICAL_REGRESSION"):
        _valid_metric_evidence(dataset_role=DatasetRole.PORTFOLIO_MINING)

    # Point 18: DEVELOPMENT accepted
    mev_dev = _valid_metric_evidence(dataset_role=DatasetRole.DEVELOPMENT)
    assert mev_dev.dataset_role is DatasetRole.DEVELOPMENT

    # Point 19: HISTORICAL_REGRESSION accepted
    mev_hist = _valid_metric_evidence(dataset_role=DatasetRole.HISTORICAL_REGRESSION)
    assert mev_hist.dataset_role is DatasetRole.HISTORICAL_REGRESSION
    assert mev_dev.digest != mev_hist.digest


def test_metric_scoring_authorization_contract() -> None:
    """U.20-24. Gate6MetricScoringAuthorization validation, capability rules, and digest sensitivity."""
    auth = _valid_scoring_authorization()
    # Point 20: Exact frozen digest
    assert isinstance(auth.digest, str) and len(auth.digest) == 64
    assert auth.digest == canonical_digest(auth)
    assert auth.schema_version == "vixana.v6.metric-scoring-authorization/1.1"
    with pytest.raises(FrozenInstanceError):
        auth.user_authorized = False  # type: ignore[misc]

    # Point 21: user authorization required
    with pytest.raises(ValueError, match="metric scoring authorization requires user authority"):
        _valid_scoring_authorization(user_authorized=False)

    # Point 22: real outcomes required
    with pytest.raises(ValueError, match="metric scoring requires authority to read real outcomes"):
        _valid_scoring_authorization(may_read_real_outcomes=False)

    # Point 23: protected rows forbidden
    with pytest.raises(ValueError, match="development/historical metric scoring cannot read protected rows"):
        _valid_scoring_authorization(may_read_protected_rows=True)

    # Point 24: exact identities participate in digest
    assert auth.digest != _valid_scoring_authorization(task_manifest_digest=_digest("other_tm")).digest
    assert auth.digest != _valid_scoring_authorization(split_manifest_digest=_digest("other_sm")).digest
    assert auth.digest != _valid_scoring_authorization(dataset_role_assignment_digest=_digest("other_ra")).digest
    assert auth.digest != _valid_scoring_authorization(target_block_digest=_digest("other_tb")).digest
    assert auth.digest != _valid_scoring_authorization(metric_spec_digest=_digest("other_ms")).digest


def test_task_effect_builder_authorization_contract() -> None:
    """U.25-30. TaskEffectBuilderAuthorization validation, closed evidence set, and capability boundaries."""
    auth = _valid_builder_authorization()
    # Point 25: Immutable and deterministic
    assert isinstance(auth.digest, str) and len(auth.digest) == 64
    assert auth.digest == canonical_digest(auth)
    with pytest.raises(FrozenInstanceError):
        auth.user_authorized = False  # type: ignore[misc]

    # Point 26 & 28: Exact metric evidence digests required (empty rejected)
    with pytest.raises(ValueError, match="task effect builder requires non-empty closed metric evidence set"):
        _valid_builder_authorization(exact_metric_evidence_digests=())

    # Point 27: Duplicate digest rejected
    d_dup = _digest("duplicate_mev")
    with pytest.raises(ValueError, match="exact_metric_evidence_digests must be unique"):
        _valid_builder_authorization(exact_metric_evidence_digests=(d_dup, d_dup))

    # Point 29: Protected capability forbidden
    with pytest.raises(ValueError, match="task effect builder cannot read protected rows"):
        _valid_builder_authorization(may_read_protected_rows=True)

    # Point 30: Exact pairing identity bound in digest
    assert auth.digest != _valid_builder_authorization(pairing_identity_digest=_digest("other_pi")).digest

    # Arm ID validation and cryptographic role binding
    assert auth.incumbent_arm_id == "incumbent"
    assert auth.challenger_arm_id == "challenger"
    with pytest.raises(ValueError, match="incumbent and challenger arm IDs must be distinct"):
        _valid_builder_authorization(incumbent_arm_id="arm_x", challenger_arm_id="arm_x")
    with pytest.raises(ValueError, match="incumbent_arm_id"):
        _valid_builder_authorization(incumbent_arm_id="")
    with pytest.raises(ValueError, match="challenger_arm_id"):
        _valid_builder_authorization(challenger_arm_id="")
    assert auth.digest != _valid_builder_authorization(incumbent_arm_id="incumbent_alt").digest
    assert auth.digest != _valid_builder_authorization(challenger_arm_id="challenger_alt").digest


def test_task_effect_build_result_contract() -> None:
    """U.31-35. TaskEffectBuildResult invariants, categorical diagnostics, and digest sensitivity."""
    # Point 31: SUCCESS requires task effect
    with pytest.raises(ValueError, match="SUCCESS build result requires valid task_effect"):
        _valid_build_result(status=TaskEffectBuildStatus.SUCCESS, task_effect=None)

    res_success = _valid_build_result(status=TaskEffectBuildStatus.SUCCESS)
    assert res_success.task_effect is not None
    assert res_success.status is TaskEffectBuildStatus.SUCCESS

    # Point 32: Non-success forbids task effect
    te = _valid_task_effect()
    for failure_status in (
        TaskEffectBuildStatus.MISSING_REPETITION,
        TaskEffectBuildStatus.FAILED_LINEAGE,
        TaskEffectBuildStatus.INCOMPATIBLE_METRICS,
        TaskEffectBuildStatus.NON_FINITE_METRIC,
        TaskEffectBuildStatus.UNAUTHORIZED_INPUT,
    ):
        with pytest.raises(ValueError, match="unsuccessful build result must not fabricate a task_effect"):
            _valid_build_result(status=failure_status, task_effect=te)

        res_fail = _valid_build_result(
            status=failure_status,
            task_effect=None,
            diagnostic_codes=(failure_status.value,),
        )
        assert res_fail.task_effect is None
        assert res_fail.status is failure_status

    # Point 33: Diagnostics categorical/deterministic (alphanumeric required)
    with pytest.raises(ValueError, match="diagnostic codes must be categorical alphanumeric tokens"):
        _valid_build_result(status=TaskEffectBuildStatus.SUCCESS, diagnostic_codes=("not alphanumeric!!",))

    # Point 34: All statuses serialize and round-trip
    for status in TaskEffectBuildStatus:
        assert TaskEffectBuildStatus(status.value) is status

    # Point 35: Status affects digest
    res1 = _valid_build_result(
        status=TaskEffectBuildStatus.MISSING_REPETITION,
        task_effect=None,
        diagnostic_codes=("MISSING_REPETITION",),
    )
    res2 = _valid_build_result(
        status=TaskEffectBuildStatus.FAILED_LINEAGE,
        task_effect=None,
        diagnostic_codes=("FAILED_LINEAGE",),
    )
    assert res1.digest != res2.digest


# ---------------------------------------------------------------------------
# Section V: Gate6MetricScoringService Synthetic Tests
# ---------------------------------------------------------------------------


def _synthetic_task_manifest(
    *,
    task_id: str = "task_openml_01",
    task_version: str = "1.0",
    class_vocabulary: tuple[str, ...] = ("0", "1"),
    eligible_metrics: tuple[str, ...] = ("accuracy", "log_loss", "rmse", "mae"),
) -> TaskManifest:
    return TaskManifest(
        task_id=task_id,
        task_version=task_version,
        snapshot_id="snap_01",
        snapshot_digest=_digest("snapshot"),
        target_identity="target_col",
        task_type="classification" if class_vocabulary else "regression",
        class_vocabulary=class_vocabulary,
        eligible_metrics=eligible_metrics,
        population_policy_digest=_digest("pop_policy"),
        grouping_policy_digest=_digest("grp_policy"),
        preprocessing_boundary_digest=_digest("prep_boundary"),
    )


def _synthetic_split_manifest(
    *,
    task_manifest_digest: str | None = None,
    split_id: str = "split_01",
) -> SplitManifest:
    return SplitManifest(
        split_id=split_id,
        task_manifest_digest=_digest("task_manifest") if task_manifest_digest is None else task_manifest_digest,
        split_policy_digest=_digest("split_policy"),
        seed=42,
        search_ordered_rows_digest=_digest("search_rows"),
        search_membership_digest=_digest("search_mem"),
        promotion_ordered_rows_digest=None,
        promotion_membership_digest=None,
        terminal_ordered_rows_digest=None,
        terminal_membership_digest=None,
        overlap_validation_digest=_digest("overlap"),
    )


def _synthetic_role_assignment(
    *,
    assignment_id: str = "assign_01",
    task_manifest_digest: str | None = None,
    role: DatasetRole = DatasetRole.DEVELOPMENT,
) -> DatasetRoleAssignment:
    return DatasetRoleAssignment(
        assignment_id=assignment_id,
        task_manifest_digest=_digest("task_manifest") if task_manifest_digest is None else task_manifest_digest,
        snapshot_digest=_digest("snapshot"),
        dataset_family_id="family_01",
        role=role,
        contamination_state=ContaminationState.PRISTINE,
        permitted_tiers=("TIER_B", "TIER_C", "TIER_D"),
        permitted_claims=("LOCAL_EXPLORATION",),
        forbidden_downstream_uses=("TIER_E",),
        sequence=0,
    )


def _synthetic_fit_receipt(
    *,
    attempt_id: str = "att_01",
    outcome: AttemptOutcome = AttemptOutcome.COMPLETED,
) -> FitAttemptReceipt:
    return FitAttemptReceipt(
        attempt_id=attempt_id,
        commitment_digest=_digest("commitment"),
        planned_fit_id="plan_fit_01",
        sequence=0,
        outcome=outcome,
        worker_identity="worker_01",
        evidence_digest=_digest("evidence"),
        previous_receipt_digest=None,
    )


def _synthetic_targets(
    *,
    row_ids: tuple[str, ...] = ("r1", "r2", "r3"),
    values: tuple[str | float, ...] = ("0", "1", "0"),
) -> TargetBlock:
    return TargetBlock(row_ids=row_ids, values=values)


def _synthetic_predictions(
    *,
    block_id: str = "pred_block_01",
    row_ids: tuple[str, ...] = ("r1", "r2", "r3"),
    values: tuple[tuple[float, ...], ...] = ((0.8, 0.2), (0.1, 0.9), (0.7, 0.3)),
    class_order: tuple[str, ...] = ("0", "1"),
    completeness_mask: tuple[bool, ...] = (True, True, True),
    evaluation_scope: EvaluationScope = EvaluationScope.SEARCH,
    prediction_kind: PredictionKind | None = None,
) -> PredictionBlock:
    lineage = FitLineage(
        training_membership_digest=_digest("training_mem"),
        preprocessing_state_digest=_digest("prep_state"),
        learner_fit_digest=_digest("learner_fit"),
    )
    return PredictionBlock(
        block_id=block_id,
        row_ids=row_ids,
        values=values,
        class_order=class_order,
        completeness_mask=completeness_mask,
        evaluation_scope=evaluation_scope,
        fit_lineage=lineage,
        prediction_kind=prediction_kind,
    )


def _synthetic_metric_spec(
    *,
    metric_id: str = "log_loss",
    direction: MetricDirection = MetricDirection.MINIMIZE,
) -> MetricSpec:
    return MetricSpec(
        metric_id=metric_id,
        direction=direction,
        objective_id="primary_obj",
        reporting_name="Log Loss" if metric_id == "log_loss" else metric_id,
    )


def _synthetic_scoring_context(
    *,
    role: DatasetRole = DatasetRole.DEVELOPMENT,
    metric_id: str = "log_loss",
    metric_direction: MetricDirection = MetricDirection.MINIMIZE,
    class_vocabulary: tuple[str, ...] = ("0", "1"),
    pred_class_order: tuple[str, ...] = ("0", "1"),
    row_ids: tuple[str, ...] = ("r1", "r2", "r3"),
    target_values: tuple[str | float, ...] = ("0", "1", "0"),
    pred_values: tuple[tuple[float, ...], ...] = ((0.8, 0.2), (0.1, 0.9), (0.7, 0.3)),
    completeness_mask: tuple[bool, ...] = (True, True, True),
    execution_outcome: AttemptOutcome = AttemptOutcome.COMPLETED,
    user_authorized: bool = True,
    may_read_real_outcomes: bool = True,
    may_read_protected_rows: bool = False,
    arm_id: str = "challenger_rf",
    repetition_index: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    task = _synthetic_task_manifest(class_vocabulary=class_vocabulary)
    split = _synthetic_split_manifest(task_manifest_digest=task.digest)
    role_assignment = _synthetic_role_assignment(task_manifest_digest=task.digest, role=role)
    exec_receipt = _synthetic_fit_receipt(outcome=execution_outcome)
    targets = _synthetic_targets(row_ids=row_ids, values=target_values)
    pred_kind = PredictionKind.PROBABILITY if pred_class_order else PredictionKind.SCALAR
    preds = _synthetic_predictions(
        row_ids=row_ids,
        values=pred_values,
        class_order=pred_class_order,
        completeness_mask=completeness_mask,
        prediction_kind=pred_kind,
    )
    metric = _synthetic_metric_spec(metric_id=metric_id, direction=metric_direction)
    auth = Gate6MetricScoringAuthorization(
        authorization_id="auth_ms_01",
        experiment_specification_digest=_digest("exp_spec"),
        task_manifest_digest=task.digest,
        split_manifest_digest=split.digest,
        dataset_role_assignment_digest=role_assignment.digest,
        execution_receipt_digest=exec_receipt.digest,
        prediction_block_digest=preds.digest,
        target_block_digest=compute_target_block_digest(targets),
        metric_spec_digest=metric.digest,
        user_authorized=user_authorized,
        may_read_real_outcomes=may_read_real_outcomes,
        may_read_protected_rows=may_read_protected_rows,
    )
    return {
        "service": Gate6MetricScoringService(),
        "auth": auth,
        "task": task,
        "split": split,
        "role_assignment": role_assignment,
        "execution": exec_receipt,
        "predictions": preds,
        "targets": targets,
        "metric": metric,
        "arm_id": arm_id,
        "repetition_index": repetition_index,
        "seed": seed,
    }


def test_metric_scoring_service_identity() -> None:
    """Service has deterministic, verifiable implementation identity."""
    svc = Gate6MetricScoringService()
    assert svc.name == "Gate6MetricScoringService"
    assert svc.version == "1.0.0"
    assert svc.scoring_kernel_id == "vixana.v6.score_predictions/1.0"
    assert svc.implementation_digest == "2447442a9519e90a574afb226a1fa7792fc03614397adb4de99b322a357b02e8"


def test_metric_scoring_positive_development_and_historical() -> None:
    """V.1-12. Valid DEVELOPMENT and HISTORICAL_REGRESSION scoring with complete lineage preservation."""
    # Point 1: DEVELOPMENT scoring
    ctx_dev = _synthetic_scoring_context(role=DatasetRole.DEVELOPMENT)
    svc = ctx_dev["service"]
    ev_dev = svc.score(
        authorization=ctx_dev["auth"],
        task_manifest=ctx_dev["task"],
        split_manifest=ctx_dev["split"],
        role_assignment=ctx_dev["role_assignment"],
        execution=ctx_dev["execution"],
        predictions=ctx_dev["predictions"],
        targets=ctx_dev["targets"],
        metric_spec=ctx_dev["metric"],
        arm_id=ctx_dev["arm_id"],
        repetition_index=ctx_dev["repetition_index"],
        seed=ctx_dev["seed"],
    )
    assert isinstance(ev_dev, Gate6MetricEvidence)
    assert ev_dev.dataset_role is DatasetRole.DEVELOPMENT

    # Point 2: HISTORICAL_REGRESSION scoring
    ctx_hist = _synthetic_scoring_context(role=DatasetRole.HISTORICAL_REGRESSION)
    ev_hist = svc.score(
        authorization=ctx_hist["auth"],
        task_manifest=ctx_hist["task"],
        split_manifest=ctx_hist["split"],
        role_assignment=ctx_hist["role_assignment"],
        execution=ctx_hist["execution"],
        predictions=ctx_hist["predictions"],
        targets=ctx_hist["targets"],
        metric_spec=ctx_hist["metric"],
        arm_id=ctx_hist["arm_id"],
        repetition_index=ctx_hist["repetition_index"],
        seed=ctx_hist["seed"],
    )
    assert ev_hist.dataset_role is DatasetRole.HISTORICAL_REGRESSION

    # Point 3: Metric value matches direct scoring kernel result
    direct_val = score_predictions(
        metric=ctx_dev["metric"],
        targets=ctx_dev["targets"],
        predictions=ctx_dev["predictions"],
    )
    assert ev_dev.metric_value == pytest.approx(direct_val)
    assert math.isfinite(ev_dev.metric_value)

    # Point 4: Deterministic evidence digest
    ev_dev2 = svc.score(
        authorization=ctx_dev["auth"],
        task_manifest=ctx_dev["task"],
        split_manifest=ctx_dev["split"],
        role_assignment=ctx_dev["role_assignment"],
        execution=ctx_dev["execution"],
        predictions=ctx_dev["predictions"],
        targets=ctx_dev["targets"],
        metric_spec=ctx_dev["metric"],
        arm_id=ctx_dev["arm_id"],
        repetition_index=ctx_dev["repetition_index"],
        seed=ctx_dev["seed"],
    )
    assert ev_dev.digest == ev_dev2.digest

    # Point 5: Exact task identity retained
    assert ev_dev.task_version_id == ctx_dev["task"].identity
    assert ev_dev.task_manifest_digest == ctx_dev["task"].digest

    # Point 6: Exact execution identity retained
    assert ev_dev.execution_receipt_digest == ctx_dev["execution"].digest

    # Point 7: Exact prediction digest retained
    assert ev_dev.prediction_block_digest == ctx_dev["predictions"].digest

    # Point 8: Exact target identity retained
    assert ev_dev.target_block_digest == compute_target_block_digest(ctx_dev["targets"])

    # Point 9: Exact metric-spec identity retained
    assert ev_dev.metric_spec_digest == ctx_dev["metric"].digest
    assert ev_dev.metric_id == "log_loss"

    # Point 10: Metric direction derived from authoritative spec
    assert ev_dev.metric_direction is MetricDirection.MINIMIZE

    # Point 11: Arm identity retained
    assert ev_dev.arm_id == "challenger_rf"

    # Point 12: Repetition and seed retained
    assert ev_dev.repetition_index == 0
    assert ev_dev.seed == 42
    assert ev_dev.pairing_coordinate == (0, 42)


def test_metric_scoring_authorization_failures() -> None:
    """V.13-15. Authorization must be explicit, granted, and forbidden for protected rows."""
    ctx = _synthetic_scoring_context()
    svc = ctx["service"]

    # Point 13: user authorization false rejected
    with pytest.raises(ValueError, match="metric scoring authorization requires user authority"):
        Gate6MetricScoringAuthorization(
            authorization_id="auth_no_user",
            experiment_specification_digest=_digest("exp_spec"),
            task_manifest_digest=ctx["task"].digest,
            split_manifest_digest=ctx["split"].digest,
            dataset_role_assignment_digest=ctx["role_assignment"].digest,
            execution_receipt_digest=ctx["execution"].digest,
            prediction_block_digest=ctx["predictions"].digest,
            target_block_digest=compute_target_block_digest(ctx["targets"]),
            metric_spec_digest=ctx["metric"].digest,
            user_authorized=False,
            may_read_real_outcomes=True,
            may_read_protected_rows=False,
        )

    # Point 14: real-outcome capability false rejected
    with pytest.raises(ValueError, match="metric scoring requires authority to read real outcomes"):
        Gate6MetricScoringAuthorization(
            authorization_id="auth_no_outcomes",
            experiment_specification_digest=_digest("exp_spec"),
            task_manifest_digest=ctx["task"].digest,
            split_manifest_digest=ctx["split"].digest,
            dataset_role_assignment_digest=ctx["role_assignment"].digest,
            execution_receipt_digest=ctx["execution"].digest,
            prediction_block_digest=ctx["predictions"].digest,
            target_block_digest=compute_target_block_digest(ctx["targets"]),
            metric_spec_digest=ctx["metric"].digest,
            user_authorized=True,
            may_read_real_outcomes=False,
            may_read_protected_rows=False,
        )

    # Point 15: protected capability true rejected
    with pytest.raises(ValueError, match="development/historical metric scoring cannot read protected rows"):
        Gate6MetricScoringAuthorization(
            authorization_id="auth_protected",
            experiment_specification_digest=_digest("exp_spec"),
            task_manifest_digest=ctx["task"].digest,
            split_manifest_digest=ctx["split"].digest,
            dataset_role_assignment_digest=ctx["role_assignment"].digest,
            execution_receipt_digest=ctx["execution"].digest,
            prediction_block_digest=ctx["predictions"].digest,
            target_block_digest=compute_target_block_digest(ctx["targets"]),
            metric_spec_digest=ctx["metric"].digest,
            user_authorized=True,
            may_read_real_outcomes=True,
            may_read_protected_rows=True,
        )


def test_metric_scoring_dataset_role_boundaries() -> None:
    """V.16-17. LOCKED_EVALUATION forbidden; role assignment mismatch strictly rejected."""
    ctx = _synthetic_scoring_context()
    svc = ctx["service"]

    # Point 16: LOCKED_EVALUATION role assignment rejected
    role_locked = DatasetRoleAssignment(
        assignment_id="assign_locked",
        task_manifest_digest=ctx["task"].digest,
        snapshot_digest=_digest("snapshot"),
        dataset_family_id="family_01",
        role=DatasetRole.LOCKED_EVALUATION,
        contamination_state=ContaminationState.PRISTINE,
        permitted_tiers=("TIER_E",),
        permitted_claims=("SCIENTIFIC_EVALUATION",),
        forbidden_downstream_uses=(),
        sequence=1,
    )
    auth_locked = Gate6MetricScoringAuthorization(
        authorization_id="auth_locked",
        experiment_specification_digest=_digest("exp_spec"),
        task_manifest_digest=ctx["task"].digest,
        split_manifest_digest=ctx["split"].digest,
        dataset_role_assignment_digest=role_locked.digest,
        execution_receipt_digest=ctx["execution"].digest,
        prediction_block_digest=ctx["predictions"].digest,
        target_block_digest=compute_target_block_digest(ctx["targets"]),
        metric_spec_digest=ctx["metric"].digest,
        user_authorized=True,
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
    )
    with pytest.raises(ValueError, match="LOCKED_EVALUATION role is strictly forbidden for Gate 6 metric scoring"):
        svc.score(
            authorization=auth_locked,
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=role_locked,
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )

    # Point 17: role assignment mismatch rejected
    other_ra = _synthetic_role_assignment(
        assignment_id="assign_other",
        task_manifest_digest=ctx["task"].digest,
        role=DatasetRole.DEVELOPMENT,
    )
    with pytest.raises(ValueError, match="dataset role assignment digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=other_ra,
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )


def test_metric_scoring_lineage_mismatches() -> None:
    """V.18-23. Digest mismatches between passed objects and authorization are fail-closed."""
    ctx = _synthetic_scoring_context()
    svc = ctx["service"]

    # Point 18: task-manifest mismatch rejected
    other_task = _synthetic_task_manifest(task_id="other_task")
    with pytest.raises(ValueError, match="task manifest digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=other_task,
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )

    # Point 19: split-manifest mismatch rejected
    other_split = _synthetic_split_manifest(task_manifest_digest=ctx["task"].digest, split_id="other_split")
    with pytest.raises(ValueError, match="split manifest digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=other_split,
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )

    # Point 20: execution identity mismatch rejected
    other_exec = _synthetic_fit_receipt(attempt_id="att_other")
    with pytest.raises(ValueError, match="execution receipt digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=other_exec,
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )

    # Point 21: prediction digest mismatch rejected
    other_preds = _synthetic_predictions(block_id="pred_other")
    with pytest.raises(ValueError, match="prediction block digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=other_preds,
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )

    # Point 22: target digest mismatch rejected
    other_targets = _synthetic_targets(values=("1", "1", "0"))
    with pytest.raises(ValueError, match="target block digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=other_targets,
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )

    # Point 23: metric-spec mismatch rejected
    other_metric = _synthetic_metric_spec(metric_id="accuracy", direction=MetricDirection.MAXIMIZE)
    with pytest.raises(ValueError, match="metric spec digest does not match authorization"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=other_metric,
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
        )


def test_metric_scoring_row_custody_and_completeness() -> None:
    """V.24-27, 34. Exact row set required: no missing, extra, duplicate, misaligned, or excluded rows."""
    ctx = _synthetic_scoring_context()
    svc = ctx["service"]

    # Point 24: Missing expected row rejected
    with pytest.raises(ValueError, match="missing expected evaluation rows"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
            expected_row_ids=("r1", "r2", "r3", "r4"),
        )

    # Point 25: Extra row rejected
    with pytest.raises(ValueError, match="extra unexpected evaluation rows"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
            expected_row_ids=("r1", "r2"),
        )

    # Point 26: Duplicate expected row rejected
    with pytest.raises(ValueError, match="expected_row_ids must contain unique identities"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
            expected_row_ids=("r1", "r1", "r2"),
        )

    # Point 27: Row-order mismatch rejected
    with pytest.raises(ValueError, match="target row ordering does not match expected row set"):
        svc.score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=ctx["execution"],
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id=ctx["arm_id"],
            repetition_index=0,
            seed=42,
            expected_row_ids=("r2", "r1", "r3"),
        )

    # Point 34: No row exclusions (completeness_mask with False rejected)
    ctx_excl = _synthetic_scoring_context(completeness_mask=(True, False, True))
    with pytest.raises(ValueError, match="incomplete predictions cannot be scored; partial scoring forbidden"):
        ctx_excl["service"].score(
            authorization=ctx_excl["auth"],
            task_manifest=ctx_excl["task"],
            split_manifest=ctx_excl["split"],
            role_assignment=ctx_excl["role_assignment"],
            execution=ctx_excl["execution"],
            predictions=ctx_excl["predictions"],
            targets=ctx_excl["targets"],
            metric_spec=ctx_excl["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )


def test_metric_scoring_class_order_and_prediction_kind() -> None:
    """V.28-29. Classification class order must match task manifest; prediction kind must match metric."""
    svc = Gate6MetricScoringService()

    # Point 28: Classification class-order mismatch rejected
    ctx_order = _synthetic_scoring_context(
        class_vocabulary=("0", "1"),
        pred_class_order=("1", "0"),
        pred_values=((0.2, 0.8), (0.9, 0.1), (0.3, 0.7)),
    )
    with pytest.raises(ValueError, match="prediction class order \\('1', '0'\\) does not match task manifest class vocabulary \\('0', '1'\\)"):
        ctx_order["service"].score(
            authorization=ctx_order["auth"],
            task_manifest=ctx_order["task"],
            split_manifest=ctx_order["split"],
            role_assignment=ctx_order["role_assignment"],
            execution=ctx_order["execution"],
            predictions=ctx_order["predictions"],
            targets=ctx_order["targets"],
            metric_spec=ctx_order["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )

    # Point 29: Wrong prediction kind rejected
    # Regression metric with scalar requirements passed probability predictions
    ctx_kind = _synthetic_scoring_context(
        metric_id="rmse",
        metric_direction=MetricDirection.MINIMIZE,
        class_vocabulary=("0", "1"),
        pred_class_order=("0", "1"),
    )
    with pytest.raises(ValueError, match="metric rmse requires scalar predictions"):
        ctx_kind["service"].score(
            authorization=ctx_kind["auth"],
            task_manifest=ctx_kind["task"],
            split_manifest=ctx_kind["split"],
            role_assignment=ctx_kind["role_assignment"],
            execution=ctx_kind["execution"],
            predictions=ctx_kind["predictions"],
            targets=ctx_kind["targets"],
            metric_spec=ctx_kind["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )


def test_metric_scoring_execution_validity_and_failures() -> None:
    """V.30-33. Failed execution, rejected artifact, non-finite outputs strictly rejected without producing evidence."""
    svc = Gate6MetricScoringService()

    # Point 31: Failed execution lineage rejected
    for failed_outcome in (
        AttemptOutcome.FIT_FAILED,
        AttemptOutcome.TIMED_OUT,
        AttemptOutcome.WORKER_LAUNCH_FAILED,
        AttemptOutcome.INTEGRITY_FAILED,
    ):
        ctx_fail = _synthetic_scoring_context(execution_outcome=failed_outcome)
        with pytest.raises(ValueError, match="execution attempt failed with outcome"):
            ctx_fail["service"].score(
                authorization=ctx_fail["auth"],
                task_manifest=ctx_fail["task"],
                split_manifest=ctx_fail["split"],
                role_assignment=ctx_fail["role_assignment"],
                execution=ctx_fail["execution"],
                predictions=ctx_fail["predictions"],
                targets=ctx_fail["targets"],
                metric_spec=ctx_fail["metric"],
                arm_id="challenger_rf",
                repetition_index=0,
                seed=42,
            )

    # Point 32: Rejected artifact in WorkerExecutionEvidence rejected
    ctx = _synthetic_scoring_context()
    started_receipt = _synthetic_fit_receipt(attempt_id="att_started", outcome=AttemptOutcome.STARTED)
    finished_receipt = ctx["execution"]
    res_obs = ResourceObservation(
        worker_identity="worker_01",
        wall_seconds=1.0,
        cpu_seconds=0.5,
        peak_rss_bytes=1024,
        memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        configured_threads=1,
        observed_max_threads=1,
        prediction_latency_seconds=0.1,
        artifact_bytes=512,
        cache_bytes=0,
        measurement_method="procfs",
        complete=True,
    )
    worker_ev_no_artifact = WorkerExecutionEvidence(
        started_receipt=started_receipt,
        finished_receipt=finished_receipt,
        outcome=AttemptOutcome.COMPLETED,
        reason_code="OK",
        resource_observation=res_obs,
        artifact_digest=None,  # Artifact rejected or unavailable
        artifact_path=None,
        worker_exit_code=0,
        fit_called=True,
    )
    with pytest.raises(ValueError, match="execution produced no artifact or artifact was rejected"):
        ctx["service"].score(
            authorization=ctx["auth"],
            task_manifest=ctx["task"],
            split_manifest=ctx["split"],
            role_assignment=ctx["role_assignment"],
            execution=worker_ev_no_artifact,
            predictions=ctx["predictions"],
            targets=ctx["targets"],
            metric_spec=ctx["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )

    # WorkerExecutionEvidence with completed outcome and valid artifact succeeds
    worker_ev_valid = WorkerExecutionEvidence(
        started_receipt=started_receipt,
        finished_receipt=finished_receipt,
        outcome=AttemptOutcome.COMPLETED,
        reason_code="OK",
        resource_observation=res_obs,
        artifact_digest=_digest("fitted_model"),
        artifact_path="/tmp/fitted_model.joblib",
        worker_exit_code=0,
        fit_called=True,
    )
    ev_worker = ctx["service"].score(
        authorization=ctx["auth"],
        task_manifest=ctx["task"],
        split_manifest=ctx["split"],
        role_assignment=ctx["role_assignment"],
        execution=worker_ev_valid,
        predictions=ctx["predictions"],
        targets=ctx["targets"],
        metric_spec=ctx["metric"],
        arm_id="challenger_rf",
        repetition_index=0,
        seed=42,
    )
    assert ev_worker.execution_receipt_digest == finished_receipt.digest

    # Point 30: Non-finite metric output rejected
    # Test with probability of zero which raises MetricScoringError (subclass of ValueError)
    ctx_zero_prob = _synthetic_scoring_context(
        pred_values=((0.0, 1.0), (0.1, 0.9), (0.7, 0.3)),  # target is '0', prob is 0.0 -> log loss undefined
    )
    with pytest.raises(MetricScoringError, match="metric scoring computation failed: log loss is undefined at zero"):
        ctx_zero_prob["service"].score(
            authorization=ctx_zero_prob["auth"],
            task_manifest=ctx_zero_prob["task"],
            split_manifest=ctx_zero_prob["split"],
            role_assignment=ctx_zero_prob["role_assignment"],
            execution=ctx_zero_prob["execution"],
            predictions=ctx_zero_prob["predictions"],
            targets=ctx_zero_prob["targets"],
            metric_spec=ctx_zero_prob["metric"],
            arm_id="challenger_rf",
            repetition_index=0,
            seed=42,
        )

    # Point 33: No evidence produced after any rejected scoring invocation
    # Proved by all above failure tests: execution terminated with exception before return.


# ---------------------------------------------------------------------------
# V. EffectScaleId and Effect Scale Contracts (G6-S10D2C-R)
# ---------------------------------------------------------------------------


def test_effect_scale_id_vocabulary_and_serialization() -> None:
    """Q1, Q2. Exact EffectScaleId vocabulary, values, and canonical RFC 8785 serialization."""
    members = tuple(EffectScaleId)
    assert members == (EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,)
    scale = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    assert scale.value == "SYMMETRIC_RELATIVE_EFFECT/v1"
    assert to_primitive(scale) == "SYMMETRIC_RELATIVE_EFFECT/v1"
    assert canonical_bytes(scale) == b'"SYMMETRIC_RELATIVE_EFFECT/v1"'


def test_task_effect_evidence_requires_scale_and_participates_in_digest() -> None:
    """Q3, Q4, Q9. TaskEffectEvidence requires scale identity, validates type, and binds into digest."""
    # Cannot construct without effect_scale_id argument
    with pytest.raises(TypeError):
        TaskEffectEvidence(  # type: ignore[call-arg]
            task_version_id="t1",
            pairing_identity_digest=_digest("pair"),
            within_task_aggregation_digest=_digest("agg"),
            effect_estimate=0.05,
            uncertainty=0.01,
            valid_repetition_count=1,
            source_metric_evidence_digests=(_digest("src"),),
            metric_id="roc_auc",
            metric_spec_digest=_digest("spec"),
        )

    # String conversion to typed enum
    eff = TaskEffectEvidence(
        task_version_id="t1",
        pairing_identity_digest=_digest("pair"),
        within_task_aggregation_digest=_digest("agg"),
        effect_estimate=0.05,
        uncertainty=0.01,
        valid_repetition_count=1,
        source_metric_evidence_digests=(_digest("src"),),
        effect_scale_id="SYMMETRIC_RELATIVE_EFFECT/v1",  # type: ignore[arg-type]
        metric_id="roc_auc",
        metric_spec_digest=_digest("spec"),
    )
    assert eff.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    assert isinstance(eff.digest, str) and len(eff.digest) == 64

    # Unknown scale rejected
    for invalid_scale in ("RAW_DIFFERENCE", "RELATIVE_IMPROVEMENT", "UNKNOWN/v1", ""):
        with pytest.raises(ValueError, match="unsupported effect scale"):
            _valid_task_effect(effect_scale_id=invalid_scale)  # type: ignore[arg-type]


def test_task_effect_evidence_bounds_validation() -> None:
    """Q5, Q6, Q7, Q8. Bounded [-2.0, 2.0] range validation for SYMMETRIC_RELATIVE_EFFECT_V1."""
    # Boundaries and interior points accepted
    eff_pos2 = _valid_task_effect(effect_estimate=2.0)
    assert eff_pos2.effect_estimate == 2.0
    eff_neg2 = _valid_task_effect(effect_estimate=-2.0)
    assert eff_neg2.effect_estimate == -2.0
    eff_zero = _valid_task_effect(effect_estimate=0.0)
    assert eff_zero.effect_estimate == 0.0

    # Values exceeding bounds rejected
    for invalid in (2.0001, 2.1, 5.0, 100.0):
        with pytest.raises(ValueError, match="out of bounds for SYMMETRIC_RELATIVE_EFFECT/v1"):
            _valid_task_effect(effect_estimate=invalid)

    for invalid in (-2.0001, -2.1, -5.0, -100.0):
        with pytest.raises(ValueError, match="out of bounds for SYMMETRIC_RELATIVE_EFFECT/v1"):
            _valid_task_effect(effect_estimate=invalid)


def test_plan_effect_scale_binding_threshold_and_margin() -> None:
    """Q10, Q11, Q12, Q13. StatisticalEvaluationPlan binds scale; threshold and margin inherit plan scale."""
    plan = _valid_plan()
    assert plan.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    assert plan.schema_version == "vixana.v6.statistical-plan/1.1"

    # Plan digest binds effect_scale_id
    plan_dict = to_primitive(plan)
    assert plan_dict["effect_scale_id"] == "SYMMETRIC_RELATIVE_EFFECT/v1"

    # Practical threshold and NI margin are expressed on plan scale
    assert plan.practical_effect_threshold == 0.01
    assert plan.effect_scale_id == EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1

    plan_ni = _valid_plan(
        hypothesis_intent=HypothesisIntent.NON_INFERIORITY,
        noninferiority_or_equivalence_margin=0.02,
    )
    assert plan_ni.noninferiority_or_equivalence_margin == 0.02
    assert plan_ni.effect_scale_id == EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1

    # Unsupported scale rejected in plan
    with pytest.raises(ValueError, match="unsupported effect scale"):
        _valid_plan(effect_scale_id="INVALID_SCALE")  # type: ignore[arg-type]


def test_empirical_evaluator_scale_guard_matching_and_rejection() -> None:
    """Q14, Q15, Q16, Q17. Empirical evaluator enforces exact scale match before arithmetic; failure is ValueError."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan()

    # 1. Matching scales accepted -> VALID outcome
    tasks_matching = tuple(
        _valid_task_effect(task_version_id=f"tm_{i}", effect_estimate=0.02 * (i + 1))
        for i in range(5)
    )
    auth_matching = _empirical_auth(plan, tasks_matching)
    ce_matching = evaluator.evaluate(
        plan=plan,
        authorization=auth_matching,
        task_effects=tasks_matching,
    )
    assert ce_matching.method_outcome is StatisticalMethodOutcome.VALID

    # 2. Mismatched scale on one task rejected before arithmetic (ValueError, NOT a method outcome)
    bad_task = _valid_task_effect(task_version_id="tm_0", effect_estimate=0.02)
    object.__setattr__(bad_task, "effect_scale_id", "ANOTHER_SCALE/v1")
    tasks_mismatched = (bad_task,) + tasks_matching[1:]
    auth_mismatched = _empirical_auth(plan, tasks_mismatched)

    with pytest.raises(ValueError, match="task effect scale ANOTHER_SCALE/v1 does not match plan effect scale SYMMETRIC_RELATIVE_EFFECT/v1"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_mismatched,
            task_effects=tasks_mismatched,
        )

    # 3. Mixed scales rejected
    task_scale_a = _valid_task_effect(task_version_id="t_a", effect_estimate=0.01)
    task_scale_b = _valid_task_effect(task_version_id="t_b", effect_estimate=0.02)
    object.__setattr__(task_scale_b, "effect_scale_id", "DIFFERENT_SCALE/v1")
    mixed_tasks = (task_scale_a, task_scale_b)
    auth_mixed = _empirical_auth(plan, mixed_tasks)
    with pytest.raises(ValueError, match="task effect scale DIFFERENT_SCALE/v1 does not match plan effect scale SYMMETRIC_RELATIVE_EFFECT/v1"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth_mixed,
            task_effects=mixed_tasks,
        )


def test_scripted_evaluator_scale_guard_and_scientific_authority() -> None:
    """Q18, Q19. ScriptedStatisticalEvaluator enforces scale match; scientific evidence remains False."""
    evaluator = ScriptedStatisticalEvaluator()
    plan = _valid_plan()

    # Mismatched scale rejected
    task1 = _valid_task_effect(task_version_id="task_01")
    task2 = _valid_task_effect(task_version_id="task_02")
    object.__setattr__(task2, "effect_scale_id", "RAW_DIFFERENCE/v1")
    tasks = (task1, task2)
    auth = StatisticalEvaluatorAuthorization(
        authorization_id="auth_scripted_scale",
        experiment_specification_digest=_digest("exp_spec"),
        statistical_plan_digest=plan.digest,
        evaluator_implementation_digest=evaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=tuple(t.digest for t in tasks),
        may_read_real_outcomes=False,
        may_read_protected_rows=False,
        user_authorized=True,
        evidence_ref="ref_scale_test",
    )
    with pytest.raises(ValueError, match="task effect scale RAW_DIFFERENCE/v1 does not match plan effect scale SYMMETRIC_RELATIVE_EFFECT/v1"):
        evaluator.evaluate(
            plan=plan,
            authorization=auth,
            task_effects=tasks,
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=0.03,
            uncertainty_representation="fixed",
            confidence_interval=(0.01, 0.05),
            raw_p_value=0.01,
        )

    # Matching scale succeeds with scientific_evidence=False
    task2_valid = _valid_task_effect(task_version_id="task_02")
    tasks_valid = (task1, task2_valid)
    auth_valid = StatisticalEvaluatorAuthorization(
        authorization_id="auth_scripted_scale_valid",
        experiment_specification_digest=_digest("exp_spec"),
        statistical_plan_digest=plan.digest,
        evaluator_implementation_digest=evaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=tuple(t.digest for t in tasks_valid),
        may_read_real_outcomes=False,
        may_read_protected_rows=False,
        user_authorized=True,
        evidence_ref="ref_scale_test_valid",
    )
    ce = evaluator.evaluate(
        plan=plan,
        authorization=auth_valid,
        task_effects=tasks_valid,
        method_outcome=StatisticalMethodOutcome.VALID,
        aggregate_effect=0.03,
        uncertainty_representation="fixed",
        confidence_interval=(0.01, 0.05),
        raw_p_value=0.01,
    )
    assert ce.scientific_evidence is False


def test_evaluator_versioning_and_scoring_service_digest_stability() -> None:
    """Q20, Q21. Metric scoring service version/digest unchanged; empirical evaluator version bumped to 1.1.0."""
    # Metric scoring service unchanged
    scoring_svc = Gate6MetricScoringService()
    assert scoring_svc.version == "1.0.0"
    assert scoring_svc.implementation_digest == "2447442a9519e90a574afb226a1fa7792fc03614397adb4de99b322a357b02e8"

    # Empirical evaluator version changed to 1.1.0 with new distinct digest
    old_digest_1_0_0 = "5a772633421ec348f95f81fc76d89261af6335f7922f1fe5f37a990687e6febb"
    current_digest = EmpiricalTaskMeanTEvaluator.IMPLEMENTATION_DIGEST
    assert isinstance(current_digest, str) and len(current_digest) == 64
    assert current_digest != old_digest_1_0_0


def test_comparison_evidence_transitive_scale_and_mathematical_integrity() -> None:
    """Q22, Q23. Transitive binding of scale; numerical Student-t math remains unchanged."""
    evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan(
        hypothesis_intent=HypothesisIntent.SUPERIORITY,
        alpha=0.05,
        confidence_level=0.95,
    )
    effects_raw = (0.02, 0.04, 0.03, 0.05, 0.06)
    tasks = tuple(
        _valid_task_effect(task_version_id=f"t_{i}", effect_estimate=e)
        for i, e in enumerate(effects_raw)
    )
    auth = _empirical_auth(plan, tasks)
    ce = evaluator.evaluate(plan=plan, authorization=auth, task_effects=tasks)

    assert ce.method_outcome is StatisticalMethodOutcome.VALID
    # Comparison evidence has no redundant effect_scale_id field
    assert not hasattr(ce, "effect_scale_id")
    # But scale is transitively bound via plan and task effects
    assert plan.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    assert all(t.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1 for t in ce.task_effects)

    # Numerical math integrity: mean = 0.04
    assert ce.aggregate_effect is not None
    assert abs(ce.aggregate_effect - 0.04) < 1e-12


# ---------------------------------------------------------------------------
# Section W: TaskEffectBuilder & Producer-Consumer Conformance Tests (G6-S10D2D)
# ---------------------------------------------------------------------------


def test_task_effect_builder_identity_and_spec() -> None:
    """TaskEffectBuilder identity, version, schema, and aggregation specification."""
    builder = TaskEffectBuilder()
    assert builder.name == "TaskEffectBuilder"
    assert builder.version == "1.0.0"
    assert builder.schema_version == "vixana.v6.task-effect-builder/1.0"
    assert isinstance(builder.implementation_digest, str) and len(builder.implementation_digest) == 64
    assert isinstance(TASK_EFFECT_AGGREGATION_DIGEST, str) and len(TASK_EFFECT_AGGREGATION_DIGEST) == 64


def test_task_effect_builder_transform_formulas() -> None:
    """P. Required transform examples: FAVOR_HIGHER, FAVOR_LOWER, parity, zero/zero, perfect challenger/incumbent."""
    builder = TaskEffectBuilder()

    def _build_pair(
        i_val: float,
        c_val: float,
        direction: MetricDirection = MetricDirection.MAXIMIZE,
        metric_id: str = "roc_auc",
    ) -> TaskEffectBuildResult:
        task_id = "task_tx_01"
        inc = _valid_metric_evidence(
            metric_evidence_id="mev_inc_0",
            task_version_id=task_id,
            arm_id="incumbent",
            metric_id=metric_id,
            metric_direction=direction,
            repetition_index=0,
            seed=100,
            metric_value=i_val,
        )
        chal = _valid_metric_evidence(
            metric_evidence_id="mev_chal_0",
            task_version_id=task_id,
            arm_id="challenger",
            metric_id=metric_id,
            metric_direction=direction,
            repetition_index=0,
            seed=100,
            metric_value=c_val,
        )
        auth = _valid_builder_authorization(
            exact_metric_evidence_digests=(inc.digest, chal.digest),
            builder_implementation_digest=builder.implementation_digest,
            incumbent_arm_id="incumbent",
            challenger_arm_id="challenger",
        )
        return builder.build(authorization=auth, metric_evidence=(inc, chal))

    # 1. FAVOR_HIGHER parity: i=0.8, c=0.8 -> E=0.0
    res = _build_pair(0.8, 0.8, MetricDirection.MAXIMIZE)
    assert res.status is TaskEffectBuildStatus.SUCCESS
    assert res.task_effect is not None
    assert abs(res.task_effect.effect_estimate - 0.0) < 1e-12

    # 2. FAVOR_HIGHER improvement: i=0.8, c=0.9 -> E = 2*(0.9-0.8)/(0.9+0.8)
    res_hi_imp = _build_pair(0.8, 0.9, MetricDirection.MAXIMIZE)
    assert res_hi_imp.status is TaskEffectBuildStatus.SUCCESS
    assert res_hi_imp.task_effect is not None
    expected_hi_imp = 2.0 * (0.9 - 0.8) / (0.9 + 0.8)
    assert abs(res_hi_imp.task_effect.effect_estimate - expected_hi_imp) < 1e-12

    # 3. FAVOR_HIGHER regression: i=0.9, c=0.8 -> negative mirror
    res_hi_reg = _build_pair(0.9, 0.8, MetricDirection.MAXIMIZE)
    assert res_hi_reg.status is TaskEffectBuildStatus.SUCCESS
    assert res_hi_reg.task_effect is not None
    assert abs(res_hi_reg.task_effect.effect_estimate - (-expected_hi_imp)) < 1e-12

    # 4. FAVOR_LOWER improvement: i=10.0, c=8.0 -> E = 2*(10.0-8.0)/(10.0+8.0)
    res_lo_imp = _build_pair(10.0, 8.0, MetricDirection.MINIMIZE, metric_id="rmse")
    assert res_lo_imp.status is TaskEffectBuildStatus.SUCCESS
    assert res_lo_imp.task_effect is not None
    expected_lo_imp = 2.0 * (10.0 - 8.0) / (10.0 + 8.0)
    assert abs(res_lo_imp.task_effect.effect_estimate - expected_lo_imp) < 1e-12

    # 5. FAVOR_LOWER regression: i=8.0, c=10.0 -> negative mirror
    res_lo_reg = _build_pair(8.0, 10.0, MetricDirection.MINIMIZE, metric_id="rmse")
    assert res_lo_reg.status is TaskEffectBuildStatus.SUCCESS
    assert res_lo_reg.task_effect is not None
    assert abs(res_lo_reg.task_effect.effect_estimate - (-expected_lo_imp)) < 1e-12

    # 6. Both zero: i=0.0, c=0.0 -> 0.0 (both directions)
    res_zero_max = _build_pair(0.0, 0.0, MetricDirection.MAXIMIZE)
    assert res_zero_max.status is TaskEffectBuildStatus.SUCCESS
    assert res_zero_max.task_effect is not None
    assert res_zero_max.task_effect.effect_estimate == 0.0

    res_zero_min = _build_pair(0.0, 0.0, MetricDirection.MINIMIZE, metric_id="rmse")
    assert res_zero_min.status is TaskEffectBuildStatus.SUCCESS
    assert res_zero_min.task_effect is not None
    assert res_zero_min.task_effect.effect_estimate == 0.0

    # 7. Loss perfect challenger: i=5.0, c=0.0 (FAVOR_LOWER) -> +2.0
    res_perf_c = _build_pair(5.0, 0.0, MetricDirection.MINIMIZE, metric_id="rmse")
    assert res_perf_c.status is TaskEffectBuildStatus.SUCCESS
    assert res_perf_c.task_effect is not None
    assert abs(res_perf_c.task_effect.effect_estimate - 2.0) < 1e-12

    # 8. Loss perfect incumbent: i=0.0, c=5.0 (FAVOR_LOWER) -> -2.0
    res_perf_i = _build_pair(0.0, 5.0, MetricDirection.MINIMIZE, metric_id="rmse")
    assert res_perf_i.status is TaskEffectBuildStatus.SUCCESS
    assert res_perf_i.task_effect is not None
    assert abs(res_perf_i.task_effect.effect_estimate - (-2.0)) < 1e-12


def test_task_effect_builder_uncertainty_k1_and_k_gte_2() -> None:
    """S. K=1 uncertainty is None; K>=2 uncertainty is sample SE of transformed paired effects."""
    builder = TaskEffectBuilder()
    task_id = "task_unc_01"

    # K=1: uncertainty must be None
    inc_k1 = _valid_metric_evidence(
        metric_evidence_id="mev_inc_k1",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=0,
        seed=42,
        metric_value=0.75,
    )
    chal_k1 = _valid_metric_evidence(
        metric_evidence_id="mev_chal_k1",
        task_version_id=task_id,
        arm_id="challenger",
        repetition_index=0,
        seed=42,
        metric_value=0.85,
    )
    auth_k1 = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc_k1.digest, chal_k1.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_k1 = builder.build(authorization=auth_k1, metric_evidence=(inc_k1, chal_k1))
    assert res_k1.status is TaskEffectBuildStatus.SUCCESS
    assert res_k1.task_effect is not None
    assert res_k1.task_effect.valid_repetition_count == 1
    assert res_k1.task_effect.uncertainty is None

    # K=3: uncertainty is sample SE
    pairs_data = [
        ((0, 10), 0.70, 0.80),
        ((1, 20), 0.72, 0.85),
        ((2, 30), 0.68, 0.82),
    ]
    inc_evs = []
    chal_evs = []
    transformed_effects = []
    for (rep, s), i_val, c_val in pairs_data:
        inc_ev = _valid_metric_evidence(
            metric_evidence_id=f"mev_inc_{rep}",
            task_version_id=task_id,
            arm_id="incumbent",
            repetition_index=rep,
            seed=s,
            metric_value=i_val,
        )
        chal_ev = _valid_metric_evidence(
            metric_evidence_id=f"mev_chal_{rep}",
            task_version_id=task_id,
            arm_id="challenger",
            repetition_index=rep,
            seed=s,
            metric_value=c_val,
        )
        inc_evs.append(inc_ev)
        chal_evs.append(chal_ev)
        transformed_effects.append(2.0 * (c_val - i_val) / (c_val + i_val))

    all_evs = tuple(inc_evs + chal_evs)
    auth_k3 = _valid_builder_authorization(
        exact_metric_evidence_digests=tuple(e.digest for e in all_evs),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_k3 = builder.build(authorization=auth_k3, metric_evidence=all_evs)
    assert res_k3.status is TaskEffectBuildStatus.SUCCESS
    assert res_k3.task_effect is not None
    assert res_k3.task_effect.valid_repetition_count == 3
    expected_mean = sum(transformed_effects) / 3
    assert abs(res_k3.task_effect.effect_estimate - expected_mean) < 1e-12
    var = sum((e - expected_mean) ** 2 for e in transformed_effects) / (3 - 1)
    expected_se = math.sqrt(var) / math.sqrt(3)
    assert res_k3.task_effect.uncertainty is not None
    assert abs(res_k3.task_effect.uncertainty - expected_se) < 1e-12

    # K=3 with zero within-task variance: identical effects yield uncertainty = 0.0 (not None)
    inc_id = [
        _valid_metric_evidence(
            metric_evidence_id=f"mev_inc_id_{r}",
            task_version_id=task_id,
            arm_id="incumbent",
            repetition_index=r,
            seed=r * 10,
            metric_value=0.75,
        )
        for r in range(3)
    ]
    chal_id = [
        _valid_metric_evidence(
            metric_evidence_id=f"mev_chal_id_{r}",
            task_version_id=task_id,
            arm_id="challenger",
            repetition_index=r,
            seed=r * 10,
            metric_value=0.85,
        )
        for r in range(3)
    ]
    all_id = tuple(inc_id + chal_id)
    auth_id = _valid_builder_authorization(
        exact_metric_evidence_digests=tuple(e.digest for e in all_id),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_id = builder.build(authorization=auth_id, metric_evidence=all_id)
    assert res_id.status is TaskEffectBuildStatus.SUCCESS
    assert res_id.task_effect is not None
    assert res_id.task_effect.uncertainty == 0.0


def test_task_effect_builder_determinism_and_source_ordering() -> None:
    """AF, U. Determinism under input permutation; canonical source digest ordering."""
    builder = TaskEffectBuilder()
    task_id = "task_det_01"

    pairs = [
        ((0, 100), 0.70, 0.80),
        ((1, 200), 0.72, 0.82),
        ((2, 300), 0.75, 0.85),
    ]
    inc_evs = []
    chal_evs = []
    for (rep, s), i_val, c_val in pairs:
        inc_evs.append(
            _valid_metric_evidence(
                metric_evidence_id=f"inc_{rep}",
                task_version_id=task_id,
                arm_id="incumbent",
                repetition_index=rep,
                seed=s,
                metric_value=i_val,
            )
        )
        chal_evs.append(
            _valid_metric_evidence(
                metric_evidence_id=f"chal_{rep}",
                task_version_id=task_id,
                arm_id="challenger",
                repetition_index=rep,
                seed=s,
                metric_value=c_val,
            )
        )

    all_evs = inc_evs + chal_evs
    auth = _valid_builder_authorization(
        exact_metric_evidence_digests=tuple(e.digest for e in all_evs),
        builder_implementation_digest=builder.implementation_digest,
    )

    # Order 1: standard
    res1 = builder.build(authorization=auth, metric_evidence=tuple(all_evs))
    # Order 2: reversed
    res2 = builder.build(authorization=auth, metric_evidence=tuple(reversed(all_evs)))
    # Order 3: interleaved
    interleaved = [inc_evs[0], chal_evs[2], inc_evs[1], chal_evs[0], inc_evs[2], chal_evs[1]]
    res3 = builder.build(authorization=auth, metric_evidence=tuple(interleaved))

    assert res1.status is TaskEffectBuildStatus.SUCCESS
    assert res2.status is TaskEffectBuildStatus.SUCCESS
    assert res3.status is TaskEffectBuildStatus.SUCCESS
    assert res1.task_effect is not None
    assert res2.task_effect is not None
    assert res3.task_effect is not None

    # Identical task effect digests and build result digests across all input orderings
    assert res1.task_effect.digest == res2.task_effect.digest == res3.task_effect.digest
    assert res1.digest == res2.digest == res3.digest

    # Exact source ordering: (inc_0, chal_0, inc_1, chal_1, inc_2, chal_2)
    expected_source_digests = (
        inc_evs[0].digest,
        chal_evs[0].digest,
        inc_evs[1].digest,
        chal_evs[1].digest,
        inc_evs[2].digest,
        chal_evs[2].digest,
    )
    assert res1.task_effect.source_metric_evidence_digests == expected_source_digests


def test_task_effect_builder_negative_cases() -> None:
    """AG. Comprehensive negative test suite for TaskEffectBuilder invariants and lineage checks."""
    builder = TaskEffectBuilder()
    task_id = "task_neg_01"

    inc = _valid_metric_evidence(
        metric_evidence_id="inc_0",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=0,
        seed=10,
        metric_value=0.70,
    )
    chal = _valid_metric_evidence(
        metric_evidence_id="chal_0",
        task_version_id=task_id,
        arm_id="challenger",
        repetition_index=0,
        seed=10,
        metric_value=0.80,
    )

    auth_valid = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )

    # Builder implementation mismatch raises PermissionError
    auth_wrong_impl = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal.digest),
        builder_implementation_digest=_digest("wrong_builder"),
    )
    with pytest.raises(PermissionError, match="authorization specifies another builder implementation"):
        builder.build(authorization=auth_wrong_impl, metric_evidence=(inc, chal))

    # Duplicate evidence in input set
    with pytest.raises(ValueError, match="duplicate metric evidence in input set"):
        builder.build(authorization=auth_valid, metric_evidence=(inc, inc))

    # Missing authorized digests
    with pytest.raises(ValueError, match="input metric evidence is missing authorized digests"):
        builder.build(authorization=auth_valid, metric_evidence=(inc,))

    # Unauthorized extra evidence
    extra_ev = _valid_metric_evidence(
        metric_evidence_id="extra_ev",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=1,
        seed=20,
    )
    with pytest.raises(PermissionError, match="input contains unauthorized metric evidence digests"):
        builder.build(authorization=auth_valid, metric_evidence=(inc, chal, extra_ev))

    # Forbidden dataset role: LOCKED_EVALUATION
    # Gate6MetricEvidence rejects LOCKED_EVALUATION at construction
    with pytest.raises(ValueError, match="dataset role must be DEVELOPMENT or HISTORICAL_REGRESSION"):
        _valid_metric_evidence(
            metric_evidence_id="inc_locked_init",
            task_version_id=task_id,
            arm_id="incumbent",
            dataset_role=DatasetRole.LOCKED_EVALUATION,
            repetition_index=0,
            seed=10,
        )
    # If tampered, TaskEffectBuilder fails closed before using evidence
    inc_locked = _valid_metric_evidence(
        metric_evidence_id="inc_locked",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=0,
        seed=10,
    )
    object.__setattr__(inc_locked, "dataset_role", DatasetRole.LOCKED_EVALUATION)
    auth_locked = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc_locked.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    with pytest.raises(PermissionError, match="LOCKED_EVALUATION role is strictly forbidden"):
        builder.build(authorization=auth_locked, metric_evidence=(inc_locked, chal))

    # Mixed task versions
    chal_diff_task = _valid_metric_evidence(
        metric_evidence_id="chal_diff_task",
        task_version_id="other_task_version",
        arm_id="challenger",
        repetition_index=0,
        seed=10,
    )
    auth_diff_task = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal_diff_task.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_task = builder.build(authorization=auth_diff_task, metric_evidence=(inc, chal_diff_task))
    assert res_diff_task.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_diff_task.task_effect is None
    assert "MIXED_TASK_VERSIONS" in res_diff_task.diagnostic_codes

    # Mixed task manifest digests
    inc_diff_tm = _valid_metric_evidence(
        metric_evidence_id="inc_diff_tm",
        task_version_id=task_id,
        arm_id="incumbent",
        task_manifest_digest=_digest("other_task_manifest"),
        repetition_index=0,
        seed=10,
    )
    auth_diff_tm = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc_diff_tm.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_tm = builder.build(authorization=auth_diff_tm, metric_evidence=(inc_diff_tm, chal))
    assert res_diff_tm.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_diff_tm.task_effect is None
    assert "TASK_MANIFEST_MISMATCH" in res_diff_tm.diagnostic_codes

    # Mixed split manifest digests
    inc_diff_sm = _valid_metric_evidence(
        metric_evidence_id="inc_diff_sm",
        task_version_id=task_id,
        arm_id="incumbent",
        split_manifest_digest=_digest("other_split_manifest"),
        repetition_index=0,
        seed=10,
    )
    auth_diff_sm = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc_diff_sm.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_sm = builder.build(authorization=auth_diff_sm, metric_evidence=(inc_diff_sm, chal))
    assert res_diff_sm.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_diff_sm.task_effect is None
    assert "SPLIT_MANIFEST_MISMATCH" in res_diff_sm.diagnostic_codes

    # Mixed dataset role assignment digests
    inc_diff_ra = _valid_metric_evidence(
        metric_evidence_id="inc_diff_ra",
        task_version_id=task_id,
        arm_id="incumbent",
        dataset_role_assignment_digest=_digest("other_role_assignment"),
        repetition_index=0,
        seed=10,
    )
    auth_diff_ra = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc_diff_ra.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_ra = builder.build(authorization=auth_diff_ra, metric_evidence=(inc_diff_ra, chal))
    assert res_diff_ra.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_diff_ra.task_effect is None
    assert "ROLE_ASSIGNMENT_MISMATCH" in res_diff_ra.diagnostic_codes

    # Mixed metric ID
    chal_diff_metric = _valid_metric_evidence(
        metric_evidence_id="chal_diff_metric",
        task_version_id=task_id,
        arm_id="challenger",
        metric_id="log_loss",
        metric_direction=MetricDirection.MINIMIZE,
        repetition_index=0,
        seed=10,
    )
    auth_diff_metric = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal_diff_metric.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_metric = builder.build(authorization=auth_diff_metric, metric_evidence=(inc, chal_diff_metric))
    assert res_diff_metric.status is TaskEffectBuildStatus.INCOMPATIBLE_METRICS
    assert res_diff_metric.task_effect is None
    assert "METRIC_MISMATCH" in res_diff_metric.diagnostic_codes

    # Duplicate coordinate inside incumbent arm
    inc_dup = _valid_metric_evidence(
        metric_evidence_id="inc_dup",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=0,
        seed=10,
        metric_value=0.72,
    )
    auth_dup_coord = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, inc_dup.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_dup_coord = builder.build(authorization=auth_dup_coord, metric_evidence=(inc, inc_dup, chal))
    assert res_dup_coord.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_dup_coord.task_effect is None
    assert "DUPLICATE_INCUMBENT_COORDINATE" in res_dup_coord.diagnostic_codes

    # Unknown arm ID
    other_arm_ev = _valid_metric_evidence(
        metric_evidence_id="other_arm_ev",
        task_version_id=task_id,
        arm_id="third_party_arm",
        repetition_index=0,
        seed=10,
    )
    auth_unknown_arm = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, other_arm_ev.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_unknown_arm = builder.build(authorization=auth_unknown_arm, metric_evidence=(inc, other_arm_ev))
    assert res_unknown_arm.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_unknown_arm.task_effect is None
    assert "UNKNOWN_ARM_ID" in res_unknown_arm.diagnostic_codes

    # Missing repetition: incumbent has (0, 10) and (1, 20); challenger only has (0, 10)
    inc_extra_rep = _valid_metric_evidence(
        metric_evidence_id="inc_extra_rep",
        task_version_id=task_id,
        arm_id="incumbent",
        repetition_index=1,
        seed=20,
    )
    auth_missing_rep = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, inc_extra_rep.digest, chal.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_missing_rep = builder.build(authorization=auth_missing_rep, metric_evidence=(inc, inc_extra_rep, chal))
    assert res_missing_rep.status is TaskEffectBuildStatus.MISSING_REPETITION
    assert res_missing_rep.task_effect is None
    assert "MISSING_REPETITION" in res_missing_rep.diagnostic_codes

    # Target block mismatch within pair
    chal_diff_tb = _valid_metric_evidence(
        metric_evidence_id="chal_diff_tb",
        task_version_id=task_id,
        arm_id="challenger",
        target_block_digest=_digest("other_target_block"),
        repetition_index=0,
        seed=10,
    )
    auth_diff_tb = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal_diff_tb.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_diff_tb = builder.build(authorization=auth_diff_tb, metric_evidence=(inc, chal_diff_tb))
    assert res_diff_tb.status is TaskEffectBuildStatus.FAILED_LINEAGE
    assert res_diff_tb.task_effect is None
    assert "TARGET_BLOCK_MISMATCH" in res_diff_tb.diagnostic_codes

    # Negative native metric value under v1 scale
    chal_negative = _valid_metric_evidence(
        metric_evidence_id="chal_negative",
        task_version_id=task_id,
        arm_id="challenger",
        metric_value=-0.05,
        repetition_index=0,
        seed=10,
    )
    auth_neg = _valid_builder_authorization(
        exact_metric_evidence_digests=(inc.digest, chal_negative.digest),
        builder_implementation_digest=builder.implementation_digest,
    )
    res_neg = builder.build(authorization=auth_neg, metric_evidence=(inc, chal_negative))
    assert res_neg.status is TaskEffectBuildStatus.INCOMPATIBLE_METRICS
    assert res_neg.task_effect is None
    assert "NEGATIVE_METRIC_VALUE" in res_neg.diagnostic_codes

    # Non-finite native metric value cannot reach successful build
    for bad_float in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="metric_value must be a finite float"):
            _valid_metric_evidence(
                metric_evidence_id="chal_nonfinite",
                task_version_id=task_id,
                arm_id="challenger",
                metric_value=bad_float,
                repetition_index=0,
                seed=10,
            )
    # If tampered, canonical digest fails closed under RFC 8785 JCS
    from backend.automl.v6.canonical import CanonicalizationError
    chal_nan = _valid_metric_evidence(
        metric_evidence_id="chal_nan",
        task_version_id=task_id,
        arm_id="challenger",
        repetition_index=0,
        seed=10,
    )
    object.__setattr__(chal_nan, "metric_value", float("nan"))
    with pytest.raises(CanonicalizationError, match="nan is not representable in JCS"):
        _ = chal_nan.digest


def test_evaluator_metric_id_guard() -> None:
    """AB. Empirical and scripted evaluators fail closed when task_effect.metric_id != plan.metric_id."""
    emp_evaluator = EmpiricalTaskMeanTEvaluator()
    plan = _empirical_plan(metric_id="roc_auc")

    # Construct 5 tasks, one has metric_id="accuracy"
    tasks = [
        _valid_task_effect(task_version_id=f"t_{i}", metric_id="roc_auc", effect_estimate=0.02 * (i + 1))
        for i in range(4)
    ]
    task_wrong_metric = _valid_task_effect(
        task_version_id="t_4",
        metric_id="accuracy",
        effect_estimate=0.10,
    )
    all_tasks = tuple(tasks + [task_wrong_metric])
    auth = _empirical_auth(plan, all_tasks)

    with pytest.raises(ValueError, match="task effect metric accuracy does not match plan metric roc_auc"):
        emp_evaluator.evaluate(plan=plan, authorization=auth, task_effects=all_tasks)

    # Scripted evaluator also fails closed
    scripted_evaluator = ScriptedStatisticalEvaluator()
    plan_scripted = _valid_plan(metric_id="roc_auc")
    auth_scripted = StatisticalEvaluatorAuthorization(
        authorization_id="auth_scripted_metric_guard",
        experiment_specification_digest=_digest("exp_spec"),
        statistical_plan_digest=plan_scripted.digest,
        evaluator_implementation_digest=scripted_evaluator.IMPLEMENTATION_DIGEST,
        exact_input_evidence_digests=tuple(t.digest for t in all_tasks),
        may_read_real_outcomes=False,
        may_read_protected_rows=False,
        user_authorized=True,
        evidence_ref="ref_metric_guard",
    )
    with pytest.raises(ValueError, match="task effect metric accuracy does not match plan metric roc_auc"):
        scripted_evaluator.evaluate(
            plan=plan_scripted,
            authorization=auth_scripted,
            task_effects=all_tasks,
            method_outcome=StatisticalMethodOutcome.VALID,
        )


def test_producer_consumer_conformance_synthetic() -> None:
    """AE. Producer->consumer conformance: Gate6MetricEvidence -> TaskEffectBuilder -> TaskEffectEvidence -> EmpiricalTaskMeanTEvaluator."""
    builder = TaskEffectBuilder()
    evaluator = EmpiricalTaskMeanTEvaluator()

    # Create 5 synthetic tasks with distinct task versions and differing performance
    task_effects: list[TaskEffectEvidence] = []
    task_configs = [
        ("task_synth_01", [(0.70, 0.80), (0.72, 0.82)]),
        ("task_synth_02", [(0.65, 0.78), (0.68, 0.80)]),
        ("task_synth_03", [(0.75, 0.82), (0.74, 0.84)]),
        ("task_synth_04", [(0.80, 0.88), (0.82, 0.90)]),
        ("task_synth_05", [(0.60, 0.75), (0.62, 0.76)]),
    ]

    for task_name, rep_values in task_configs:
        inc_evs = []
        chal_evs = []
        for rep, (i_val, c_val) in enumerate(rep_values):
            inc = _valid_metric_evidence(
                metric_evidence_id=f"inc_{task_name}_{rep}",
                task_version_id=task_name,
                arm_id="incumbent",
                metric_id="roc_auc",
                metric_direction=MetricDirection.MAXIMIZE,
                repetition_index=rep,
                seed=100 + rep,
                metric_value=i_val,
            )
            chal = _valid_metric_evidence(
                metric_evidence_id=f"chal_{task_name}_{rep}",
                task_version_id=task_name,
                arm_id="challenger",
                metric_id="roc_auc",
                metric_direction=MetricDirection.MAXIMIZE,
                repetition_index=rep,
                seed=100 + rep,
                metric_value=c_val,
            )
            inc_evs.append(inc)
            chal_evs.append(chal)

        all_ev = tuple(inc_evs + chal_evs)
        auth_teb = _valid_builder_authorization(
            authorization_id=f"auth_teb_{task_name}",
            exact_metric_evidence_digests=tuple(e.digest for e in all_ev),
            builder_implementation_digest=builder.implementation_digest,
            pairing_identity_digest=_digest(f"pairing_{task_name}"),
            incumbent_arm_id="incumbent",
            challenger_arm_id="challenger",
        )
        build_result = builder.build(authorization=auth_teb, metric_evidence=all_ev)
        assert build_result.status is TaskEffectBuildStatus.SUCCESS
        assert build_result.task_effect is not None
        assert build_result.task_effect.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
        assert build_result.task_effect.metric_id == "roc_auc"
        task_effects.append(build_result.task_effect)

    assert len(task_effects) == 5
    task_effects_tuple = tuple(task_effects)

    # Statistical plan and authorization for empirical evaluator
    plan = _empirical_plan(
        hypothesis_intent=HypothesisIntent.SUPERIORITY,
        metric_id="roc_auc",
        metric_direction="FAVOR_HIGHER",
        alpha=0.05,
        confidence_level=0.95,
        practical_effect_threshold=0.01,
    )
    auth_eval = _empirical_auth(plan, task_effects_tuple)

    # Execute empirical evaluation
    comp_evidence = evaluator.evaluate(
        plan=plan,
        authorization=auth_eval,
        task_effects=task_effects_tuple,
    )

    # Assertions
    assert comp_evidence.method_outcome is StatisticalMethodOutcome.VALID
    assert comp_evidence.task_effects == task_effects_tuple
    assert comp_evidence.scientific_evidence is False
    assert comp_evidence.aggregate_effect is not None

    expected_mean = sum(te.effect_estimate for te in task_effects_tuple) / 5
    assert abs(comp_evidence.aggregate_effect - expected_mean) < 1e-12
    assert comp_evidence.raw_p_value is not None
    assert 0.0 <= comp_evidence.raw_p_value <= 1.0
    assert comp_evidence.confidence_interval is not None
    ci_low, ci_high = comp_evidence.confidence_interval
    assert ci_low <= comp_evidence.aggregate_effect <= ci_high


# =====================================================================
# Gate 6 MDE and Power Adequacy Planning Tests (G6-S13A)
# =====================================================================

def _valid_dispersion_assumption(
    *,
    assumption_id: str = "disp_assumption_01",
    assumed_task_sd: float = 0.20,
    provenance_kind: PlanningDispersionProvenance = PlanningDispersionProvenance.EXTERNAL_ASSUMPTION,
    provenance_id: str = "pilot_benchmark_v1",
    provenance_digest: str | None = None,
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
    note: str | None = "Reference dispersion assumption for testing",
) -> PlanningDispersionAssumption:
    return PlanningDispersionAssumption(
        assumption_id=assumption_id,
        assumed_task_sd=assumed_task_sd,
        provenance_kind=provenance_kind,
        provenance_id=provenance_id,
        provenance_digest=_digest("dispersion_ref") if provenance_digest is None else provenance_digest,
        effect_scale_id=effect_scale_id,
        note=note,
    )


def _valid_power_plan(
    *,
    plan_id: str = "power_plan_01",
    alpha: float = 0.05,
    target_power: float = 0.80,
    dispersion_assumption_digest: str | None = None,
    null_boundary: float = 0.0,
    method_id: str = "PAIRED_TASK_MEAN_T",
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
    hypothesis_intent: HypothesisIntent = HypothesisIntent.SUPERIORITY,
    task_count: int | None = 15,
    target_effect: float | None = 0.20,
    max_task_count: Any = _UNSET,
    practical_effect_threshold: float | None = 0.05,
    metric_id: str | None = "roc_auc",
) -> PowerAdequacyPlan:
    resolved_max_task_count = (
        (1000 if target_effect is not None else None)
        if max_task_count is _UNSET
        else max_task_count
    )
    return PowerAdequacyPlan(
        plan_id=plan_id,
        alpha=alpha,
        target_power=target_power,
        dispersion_assumption_digest=(
            _digest("dispersion_ref")
            if dispersion_assumption_digest is None
            else dispersion_assumption_digest
        ),
        null_boundary=null_boundary,
        method_id=method_id,
        effect_scale_id=effect_scale_id,
        hypothesis_intent=hypothesis_intent,
        task_count=task_count,
        target_effect=target_effect,
        max_task_count=resolved_max_task_count,
        practical_effect_threshold=practical_effect_threshold,
        metric_id=metric_id,
    )


def _independent_reference_power(
    *,
    task_count: int,
    target_effect: float,
    assumed_task_sd: float,
    alpha: float,
    null_boundary: float = 0.0,
) -> tuple[float, float, float]:
    """Exact independent noncentral t reference calculation."""
    df = task_count - 1
    t_crit = float(student_t.ppf(1.0 - alpha, df))
    gap = target_effect - null_boundary
    ncp = (gap * math.sqrt(task_count)) / assumed_task_sd
    power = float(student_nct.sf(t_crit, df, ncp))
    return t_crit, ncp, power


def test_power_plan_deterministic_digest() -> None:
    """1. Deterministic plan digest across repeated constructions."""
    disp = _valid_dispersion_assumption()
    plan1 = _valid_power_plan(dispersion_assumption_digest=disp.digest)
    plan2 = _valid_power_plan(dispersion_assumption_digest=disp.digest)

    assert plan1.digest == plan2.digest
    assert len(plan1.digest) == 64
    assert plan1.digest == plan1.digest


def test_power_result_deterministic_digest() -> None:
    """2. Deterministic result digest across repeated planner invocations."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption()
    plan = _valid_power_plan(dispersion_assumption_digest=disp.digest)

    res1 = planner.plan(plan, disp)
    res2 = planner.plan(plan, disp)

    assert res1.outcome is PowerPlanningOutcome.VALID
    assert res1.digest == res2.digest
    assert len(res1.digest) == 64


def test_effect_scale_mismatch_rejected_before_arithmetic() -> None:
    """3. Effect-scale mismatch rejected before arithmetic."""
    planner = Gate6PowerAdequacyPlanner()

    # Invalid scale on dispersion assumption
    with pytest.raises(ValueError, match="unsupported effect scale"):
        _valid_dispersion_assumption(effect_scale_id="INVALID_SCALE")  # type: ignore[arg-type]

    # Invalid scale on power plan
    disp = _valid_dispersion_assumption()
    with pytest.raises(ValueError, match="unsupported effect scale"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, effect_scale_id="INVALID_SCALE")  # type: ignore[arg-type]


def test_dispersion_sd_zero_rejected() -> None:
    """4. Assumed SD = 0 rejected before arithmetic."""
    with pytest.raises(ValueError, match="assumed_task_sd must be a finite float > 0"):
        _valid_dispersion_assumption(assumed_task_sd=0.0)


def test_dispersion_sd_negative_rejected() -> None:
    """5. Assumed SD < 0 rejected before arithmetic."""
    with pytest.raises(ValueError, match="assumed_task_sd must be a finite float > 0"):
        _valid_dispersion_assumption(assumed_task_sd=-0.15)


def test_dispersion_sd_non_finite_rejected() -> None:
    """6. Non-finite assumed SD rejected before arithmetic."""
    with pytest.raises(ValueError, match="assumed_task_sd must be a finite float > 0"):
        _valid_dispersion_assumption(assumed_task_sd=float("nan"))

    with pytest.raises(ValueError, match="assumed_task_sd must be a finite float > 0"):
        _valid_dispersion_assumption(assumed_task_sd=float("inf"))


def test_invalid_alpha_rejected() -> None:
    """7. Invalid alpha rejected before arithmetic."""
    disp = _valid_dispersion_assumption()
    for bad_alpha in (0.0, 1.0, -0.05, 1.25, float("nan")):
        with pytest.raises(ValueError, match="alpha must be a finite float in \\(0, 1\\)"):
            _valid_power_plan(dispersion_assumption_digest=disp.digest, alpha=bad_alpha)


def test_invalid_target_power_rejected() -> None:
    """8. Invalid target power rejected before arithmetic."""
    disp = _valid_dispersion_assumption()
    for bad_power in (0.0, 1.0, -0.1, 1.5, float("nan")):
        with pytest.raises(ValueError, match="target_power must be a finite float in \\(0, 1\\)"):
            _valid_power_plan(dispersion_assumption_digest=disp.digest, target_power=bad_power)

    # target_power <= alpha rejected
    with pytest.raises(ValueError, match="must be strictly greater than alpha"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, alpha=0.05, target_power=0.05)
    with pytest.raises(ValueError, match="must be strictly greater than alpha"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, alpha=0.10, target_power=0.08)


def test_task_count_below_method_floor_rejected() -> None:
    """9. Task count below method floor (5) rejected before arithmetic."""
    disp = _valid_dispersion_assumption()
    for bad_n in (4, 3, 1, 0, -5):
        with pytest.raises(ValueError, match="task_count must be an integer >= 5"):
            _valid_power_plan(dispersion_assumption_digest=disp.digest, task_count=bad_n)


def test_target_effect_outside_scale_rejected() -> None:
    """10. Target effect outside [-2, +2] rejected before arithmetic."""
    disp = _valid_dispersion_assumption()
    with pytest.raises(ValueError, match="target_effect out of bounds"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, target_effect=2.01)
    with pytest.raises(ValueError, match="target_effect out of bounds"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, target_effect=-2.01)


def test_null_boundary_outside_scale_rejected() -> None:
    """11. Null boundary outside [-2, +2] rejected before arithmetic."""
    disp = _valid_dispersion_assumption()
    with pytest.raises(ValueError, match="null_boundary out of bounds"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, null_boundary=2.01)
    with pytest.raises(ValueError, match="null_boundary out of bounds"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, null_boundary=-2.01)


def test_unfavorable_target_effect_rejected_for_directional_superiority() -> None:
    """12. Unfavorable target effect relative to directional superiority rejected."""
    disp = _valid_dispersion_assumption()
    with pytest.raises(ValueError, match="must be strictly greater than null_boundary"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, null_boundary=0.0, target_effect=0.0)
    with pytest.raises(ValueError, match="must be strictly greater than null_boundary"):
        _valid_power_plan(dispersion_assumption_digest=disp.digest, null_boundary=0.0, target_effect=-0.05)


def test_exact_independent_noncentral_t_reference_crosscheck() -> None:
    """13. Exact independent noncentral-t reference cross-check."""
    planner = Gate6PowerAdequacyPlanner()
    fixtures = [
        (5, 0.50, 0.30, 0.05, 0.0),
        (10, 0.20, 0.20, 0.01, 0.0),
        (25, 0.10, 0.15, 0.05, 0.0),
        (50, 0.08, 0.25, 0.025, 0.0),
        (100, 0.05, 0.12, 0.001, 0.0),
        (15, 0.25, 0.18, 0.05, 0.02),  # shifted null boundary
    ]

    for n, delta, sd, alpha, mu0 in fixtures:
        ref_crit, ref_ncp, ref_power = _independent_reference_power(
            task_count=n,
            target_effect=delta,
            assumed_task_sd=sd,
            alpha=alpha,
            null_boundary=mu0,
        )
        prod_power = planner.evaluate_power(
            task_count=n,
            target_effect=delta,
            assumed_task_sd=sd,
            alpha=alpha,
            null_boundary=mu0,
        )
        assert abs(prod_power - ref_power) < 1e-14
        # Verify ncp calculation
        expected_ncp = ((delta - mu0) * math.sqrt(n)) / sd
        assert abs(ref_ncp - expected_ncp) < 1e-14


def test_power_increases_as_favorable_target_effect_increases() -> None:
    """14. Power strictly increases as favorable target effect increases."""
    planner = Gate6PowerAdequacyPlanner()
    n = 10
    sd = 0.25
    alpha = 0.05
    effects = [0.05, 0.10, 0.18, 0.25, 0.40]

    powers = [
        planner.evaluate_power(task_count=n, target_effect=e, assumed_task_sd=sd, alpha=alpha)
        for e in effects
    ]

    for i in range(len(powers) - 1):
        assert powers[i] < powers[i + 1]


def test_power_increases_as_n_increases_for_fixed_assumptions() -> None:
    """15. Power strictly increases as n increases for fixed assumptions."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.15
    sd = 0.25
    alpha = 0.05
    task_counts = [5, 8, 12, 18, 25, 40]

    powers = [
        planner.evaluate_power(task_count=n, target_effect=delta, assumed_task_sd=sd, alpha=alpha)
        for n in task_counts
    ]

    for i in range(len(powers) - 1):
        assert powers[i] < powers[i + 1]


def test_power_decreases_as_assumed_sd_increases() -> None:
    """16. Power strictly decreases as assumed SD increases."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.20
    n = 15
    alpha = 0.05
    sds = [0.10, 0.18, 0.28, 0.45, 0.70]

    powers = [
        planner.evaluate_power(task_count=n, target_effect=delta, assumed_task_sd=s, alpha=alpha)
        for s in sds
    ]

    for i in range(len(powers) - 1):
        assert powers[i] > powers[i + 1]


def test_mde_decreases_as_n_increases() -> None:
    """17. MDE strictly decreases as n increases."""
    planner = Gate6PowerAdequacyPlanner()
    sd = 0.25
    target_power = 0.80
    alpha = 0.05
    task_counts = [5, 10, 20, 40]

    mdes = []
    for n in task_counts:
        res = planner.compute_mde(task_count=n, target_power=target_power, assumed_task_sd=sd, alpha=alpha)
        assert res is not None
        mdes.append(res[0])

    for i in range(len(mdes) - 1):
        assert mdes[i] > mdes[i + 1]


def test_mde_increases_as_assumed_sd_increases() -> None:
    """18. MDE strictly increases as assumed SD increases."""
    planner = Gate6PowerAdequacyPlanner()
    n = 15
    target_power = 0.80
    alpha = 0.05
    sds = [0.10, 0.20, 0.30, 0.45]

    mdes = []
    for s in sds:
        res = planner.compute_mde(task_count=n, target_power=target_power, assumed_task_sd=s, alpha=alpha)
        assert res is not None
        mdes.append(res[0])

    for i in range(len(mdes) - 1):
        assert mdes[i] < mdes[i + 1]


def test_computed_mde_reaches_target_power() -> None:
    """19. Computed MDE reaches requested target power."""
    planner = Gate6PowerAdequacyPlanner()
    n = 12
    sd = 0.25
    target_power = 0.85
    alpha = 0.05

    res = planner.compute_mde(task_count=n, target_power=target_power, assumed_task_sd=sd, alpha=alpha)
    assert res is not None
    mde_gap, mde_abs = res

    # Power evaluated at computed MDE
    power_at_mde = planner.evaluate_power(
        task_count=n,
        target_effect=mde_abs,
        assumed_task_sd=sd,
        alpha=alpha,
        null_boundary=0.0,
    )
    assert abs(power_at_mde - target_power) < 1e-9


def test_effect_infinitesimally_below_mde_does_not_exceed_target_power() -> None:
    """20. Effect infinitesimally below computed MDE does not exceed target power."""
    planner = Gate6PowerAdequacyPlanner()
    n = 12
    sd = 0.25
    target_power = 0.85
    alpha = 0.05

    res = planner.compute_mde(task_count=n, target_power=target_power, assumed_task_sd=sd, alpha=alpha)
    assert res is not None
    mde_gap, mde_abs = res

    power_sub_mde = planner.evaluate_power(
        task_count=n,
        target_effect=mde_abs - 1e-5,
        assumed_task_sd=sd,
        alpha=alpha,
        null_boundary=0.0,
    )
    assert power_sub_mde < target_power


def test_required_task_count_is_minimal_integer() -> None:
    """21. Required task count is the minimal integer satisfying target power."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.18
    sd = 0.25
    target_power = 0.80
    alpha = 0.05

    req_n = planner.compute_required_task_count(
        target_effect=delta,
        target_power=target_power,
        assumed_task_sd=sd,
        alpha=alpha,
        max_task_count=1000,
    )
    assert req_n is not None
    assert isinstance(req_n, int)
    assert req_n >= 5

    # Target power achieved at req_n
    p_req = planner.evaluate_power(
        task_count=req_n,
        target_effect=delta,
        assumed_task_sd=sd,
        alpha=alpha,
    )
    assert p_req >= target_power


def test_n_minus_one_fails_target_where_applicable() -> None:
    """22. n - 1 fails target power where req_n > 5."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.18
    sd = 0.25
    target_power = 0.80
    alpha = 0.05

    req_n = planner.compute_required_task_count(
        target_effect=delta,
        target_power=target_power,
        assumed_task_sd=sd,
        alpha=alpha,
        max_task_count=1000,
    )
    assert req_n is not None and req_n > 5

    p_prev = planner.evaluate_power(
        task_count=req_n - 1,
        target_effect=delta,
        assumed_task_sd=sd,
        alpha=alpha,
    )
    assert p_prev < target_power


def test_bounded_scale_unattainable_returns_typed_outcome() -> None:
    """23. Bounded-scale unattainable case returns typed outcome."""
    planner = Gate6PowerAdequacyPlanner()
    # Enormous SD with small sample size and high target power
    disp = _valid_dispersion_assumption(assumed_task_sd=15.0)
    plan = _valid_power_plan(
        dispersion_assumption_digest=disp.digest,
        task_count=5,
        target_power=0.99,
        alpha=0.01,
        target_effect=None,  # MDE only
    )

    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE
    assert res.reason_code == "POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE"
    assert res.mde_gap is None
    assert res.mde_absolute_effect is None


def test_max_task_search_limit_returns_typed_outcome() -> None:
    """24. Max-task search limit returns typed outcome."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption(assumed_task_sd=0.50)
    # Tiny effect with small max_task_count
    plan = _valid_power_plan(
        dispersion_assumption_digest=disp.digest,
        task_count=None,
        target_effect=0.001,
        target_power=0.95,
        max_task_count=20,
    )

    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.TASK_COUNT_SEARCH_LIMIT_REACHED
    assert res.reason_code == "TASK_COUNT_SEARCH_LIMIT_REACHED"
    assert res.required_task_count is None


def test_no_rng_deterministic_execution() -> None:
    """25. Fully deterministic execution with zero RNG dependency."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption()
    plan = _valid_power_plan(dispersion_assumption_digest=disp.digest)

    first_res = planner.plan(plan, disp)
    for _ in range(25):
        next_res = planner.plan(plan, disp)
        assert next_res.digest == first_res.digest
        assert next_res.planned_power == first_res.planned_power
        assert next_res.mde_gap == first_res.mde_gap
        assert next_res.required_task_count == first_res.required_task_count


def test_unavailable_outputs_are_none_never_zero() -> None:
    """26. Unavailable outputs are None, never 0 or 0.0."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption()

    # Plan with task_count only (no target_effect)
    plan_mde_only = _valid_power_plan(
        dispersion_assumption_digest=disp.digest,
        task_count=15,
        target_effect=None,
    )
    res_mde = planner.plan(plan_mde_only, disp)
    assert res_mde.outcome is PowerPlanningOutcome.VALID
    assert res_mde.mde_gap is not None
    assert res_mde.mde_absolute_effect is not None
    assert res_mde.target_effect is None
    assert res_mde.planned_power is None
    assert res_mde.required_task_count is None
    assert res_mde.planned_power != 0
    assert res_mde.required_task_count != 0

    # Plan with target_effect only (no task_count)
    plan_n_only = _valid_power_plan(
        dispersion_assumption_digest=disp.digest,
        task_count=None,
        target_effect=0.20,
    )
    res_n = planner.plan(plan_n_only, disp)
    assert res_n.outcome is PowerPlanningOutcome.VALID
    assert res_n.required_task_count is not None
    assert res_n.task_count is None
    assert res_n.planned_power is None
    assert res_n.mde_gap is None
    assert res_n.mde_absolute_effect is None


def test_practical_threshold_scale_binding() -> None:
    """27. Practical threshold scale binding and distinction from MDE."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption()
    plan = _valid_power_plan(
        dispersion_assumption_digest=disp.digest,
        task_count=20,
        target_effect=0.25,
        practical_effect_threshold=0.08,
    )

    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.VALID
    assert res.practical_effect_threshold == 0.08
    assert res.mde_gap is not None
    # Practical threshold and MDE must not be conflated
    assert res.practical_effect_threshold != res.mde_gap


def test_no_task_effect_evidence_required() -> None:
    """28. Planner operates strictly without requiring TaskEffectEvidence."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption()
    plan = _valid_power_plan(dispersion_assumption_digest=disp.digest)

    # Calling plan requires only PowerAdequacyPlan and PlanningDispersionAssumption
    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.VALID


def test_observed_same_experiment_or_protected_variance_rejected() -> None:
    """29. Protected or observed same-experiment variance rejected from planning authority."""
    for bad_kind in ("PROTECTED_DATA", "TERMINAL_DISPERSION", "OBSERVED_VARIANCE"):
        with pytest.raises(ValueError, match="unsupported planning dispersion provenance kind"):
            _valid_dispersion_assumption(provenance_kind=bad_kind)  # type: ignore[arg-type]

    for bad_id in ("protected_eval_v1", "terminal_run_01", "observed_variance_same_study"):
        with pytest.raises(PermissionError, match="forbidden protected or observed-variance"):
            _valid_dispersion_assumption(provenance_id=bad_id)


def test_sensitivity_analysis_distinct_scenarios() -> None:
    """30. Sensitivity analysis supports distinct immutable scenarios without averaging."""
    planner = Gate6PowerAdequacyPlanner()

    scenarios = [
        _valid_dispersion_assumption(
            assumption_id="scenario_low",
            assumed_task_sd=0.15,
            provenance_kind=PlanningDispersionProvenance.SENSITIVITY_SCENARIO,
            provenance_id="sensitivity_low_v1",
        ),
        _valid_dispersion_assumption(
            assumption_id="scenario_central",
            assumed_task_sd=0.25,
            provenance_kind=PlanningDispersionProvenance.SENSITIVITY_SCENARIO,
            provenance_id="sensitivity_central_v1",
        ),
        _valid_dispersion_assumption(
            assumption_id="scenario_high",
            assumed_task_sd=0.40,
            provenance_kind=PlanningDispersionProvenance.SENSITIVITY_SCENARIO,
            provenance_id="sensitivity_high_v1",
        ),
    ]

    digests = {s.digest for s in scenarios}
    assert len(digests) == 3, "Each scenario must have its own distinct digest"

    results = []
    for s in scenarios:
        plan = _valid_power_plan(
            plan_id=f"plan_{s.assumption_id}",
            dispersion_assumption_digest=s.digest,
            task_count=15,
            target_effect=0.20,
        )
        res = planner.plan(plan, s)
        assert res.outcome is PowerPlanningOutcome.VALID
        results.append(res)

    # Required task count increases with SD across scenarios
    assert results[0].required_task_count < results[1].required_task_count < results[2].required_task_count
    # MDE increases with SD across scenarios
    assert results[0].mde_gap < results[1].mde_gap < results[2].mde_gap
    # Power at target_effect=0.20 decreases as SD increases
    assert results[0].planned_power > results[1].planned_power > results[2].planned_power


def test_tost_power_planning_not_implemented_by_design() -> None:
    """31. TOST equivalence power planning is explicitly NOT_IMPLEMENTED_BY_DESIGN."""
    assert TOST_POWER_PLANNING == "NOT_IMPLEMENTED_BY_DESIGN"
    disp = _valid_dispersion_assumption()

    with pytest.raises(NotImplementedError, match="TOST equivalence power planning is NOT_IMPLEMENTED_BY_DESIGN"):
        _valid_power_plan(
            dispersion_assumption_digest=disp.digest,
            hypothesis_intent=HypothesisIntent.EQUIVALENCE,
        )


def test_immutability_frozen_contracts() -> None:
    """32. Immutability: frozen dataclasses reject mutation."""
    disp = _valid_dispersion_assumption()
    plan = _valid_power_plan(dispersion_assumption_digest=disp.digest)
    planner = Gate6PowerAdequacyPlanner()
    res = planner.plan(plan, disp)

    with pytest.raises(FrozenInstanceError):
        plan.alpha = 0.01  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        disp.assumed_task_sd = 0.30  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        res.planned_power = 0.99  # type: ignore[misc]


def test_plan_dispersion_digest_mismatch_returns_invalid_plan() -> None:
    """33. Plan dispersion digest mismatch produces INVALID_PLAN outcome."""
    planner = Gate6PowerAdequacyPlanner()
    disp1 = _valid_dispersion_assumption(assumption_id="disp_01", assumed_task_sd=0.20)
    disp2 = _valid_dispersion_assumption(assumption_id="disp_02", assumed_task_sd=0.35)

    # Plan binds disp1 digest, but disp2 is passed
    plan = _valid_power_plan(dispersion_assumption_digest=disp1.digest)
    res = planner.plan(plan, disp2)

    assert res.outcome is PowerPlanningOutcome.INVALID_PLAN
    assert res.reason_code == "DISPERSION_DIGEST_MISMATCH"
    assert res.planned_power is None
    assert res.mde_gap is None


# =====================================================================
# Gate 6 S13A1 Explicit Search Bound Repair Tests
# =====================================================================

def test_s13a1_required_n_planning_without_max_task_count_rejected() -> None:
    """1. Required-n planning without max_task_count is rejected before arithmetic."""
    disp = _valid_dispersion_assumption()

    # Omission of max_task_count when target_effect is supplied
    with pytest.raises(
        ValueError,
        match="max_task_count must be explicitly specified when target_effect is provided",
    ):
        PowerAdequacyPlan(
            plan_id="plan_missing_max_n",
            alpha=0.05,
            target_power=0.80,
            dispersion_assumption_digest=disp.digest,
            target_effect=0.20,
            max_task_count=None,
        )


def test_s13a1_explicit_max_task_count_accepted() -> None:
    """2. Explicit max_task_count accepted; fixed-n plan without max_task_count accepted."""
    disp = _valid_dispersion_assumption()

    # Explicit integer bound accepted for required-n inversion
    plan_with_max_n = PowerAdequacyPlan(
        plan_id="plan_explicit_max_n",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.20,
        max_task_count=200,
    )
    assert plan_with_max_n.max_task_count == 200

    # Fixed-n plan (target_effect=None) does not require max_task_count
    plan_fixed_mde = PowerAdequacyPlan(
        plan_id="plan_fixed_mde",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        task_count=10,
        target_effect=None,
        max_task_count=None,
    )
    assert plan_fixed_mde.max_task_count is None


def test_s13a1_max_task_count_below_five_rejected() -> None:
    """3. max_task_count below method floor (5) is rejected."""
    disp = _valid_dispersion_assumption()
    planner = Gate6PowerAdequacyPlanner()

    for bad_max_n in (4, 3, 1, 0, -5):
        with pytest.raises(ValueError, match="max_task_count must be >= 5"):
            PowerAdequacyPlan(
                plan_id="plan_bad_max_n",
                alpha=0.05,
                target_power=0.80,
                dispersion_assumption_digest=disp.digest,
                target_effect=0.20,
                max_task_count=bad_max_n,
            )

        with pytest.raises(ValueError, match="cannot be below min_task_count"):
            planner.compute_required_task_count(
                target_effect=0.20,
                target_power=0.80,
                assumed_task_sd=0.25,
                alpha=0.05,
                max_task_count=bad_max_n,
            )


def test_s13a1_invalid_non_integer_max_task_count_rejected() -> None:
    """4. Non-integer values (including bool, float, str, NaN) are strictly rejected."""
    disp = _valid_dispersion_assumption()
    planner = Gate6PowerAdequacyPlanner()

    for bad_val in (True, False, 100.0, "500", float("nan"), float("inf")):
        with pytest.raises(ValueError, match="max_task_count must be an integer"):
            PowerAdequacyPlan(
                plan_id="plan_invalid_type",
                alpha=0.05,
                target_power=0.80,
                dispersion_assumption_digest=disp.digest,
                target_effect=0.20,
                max_task_count=bad_val,  # type: ignore[arg-type]
            )

        with pytest.raises(ValueError, match="max_task_count must be an integer"):
            planner.compute_required_task_count(
                target_effect=0.20,
                target_power=0.80,
                assumed_task_sd=0.25,
                alpha=0.05,
                max_task_count=bad_val,  # type: ignore[arg-type]
            )


def test_s13a1_different_max_task_count_changes_plan_digest() -> None:
    """5. Different max_task_count values produce distinct plan digests."""
    disp = _valid_dispersion_assumption()
    plan_a = PowerAdequacyPlan(
        plan_id="plan_bound",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.20,
        max_task_count=50,
    )
    plan_b = PowerAdequacyPlan(
        plan_id="plan_bound",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.20,
        max_task_count=100,
    )

    assert plan_a.digest != plan_b.digest


def test_s13a1_small_explicit_ceiling_yields_search_limit_outcome() -> None:
    """6. Small explicit search ceiling yields TASK_COUNT_SEARCH_LIMIT_REACHED."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption(assumed_task_sd=0.30)
    plan = PowerAdequacyPlan(
        plan_id="plan_small_ceiling",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.05,
        max_task_count=20,
    )

    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.TASK_COUNT_SEARCH_LIMIT_REACHED
    assert res.reason_code == "TASK_COUNT_SEARCH_LIMIT_REACHED"
    assert res.required_task_count is None


def test_s13a1_larger_explicit_ceiling_finds_valid_n() -> None:
    """7. Larger explicit ceiling finds valid n where applicable."""
    planner = Gate6PowerAdequacyPlanner()
    disp = _valid_dispersion_assumption(assumed_task_sd=0.30)
    plan = PowerAdequacyPlan(
        plan_id="plan_large_ceiling",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.05,
        max_task_count=500,
    )

    res = planner.plan(plan, disp)
    assert res.outcome is PowerPlanningOutcome.VALID
    assert res.reason_code == "OK"
    assert res.required_task_count is not None
    assert res.required_task_count > 20


def test_s13a1_required_n_remains_minimal() -> None:
    """8. Required n remains minimal: power(n) >= target and power(n-1) < target."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.12
    sd = 0.25
    alpha = 0.05
    target_power = 0.85
    max_n = 300

    n = planner.compute_required_task_count(
        target_effect=delta,
        target_power=target_power,
        assumed_task_sd=sd,
        alpha=alpha,
        max_task_count=max_n,
    )
    assert n is not None and n > 5

    p_n = planner.evaluate_power(task_count=n, target_effect=delta, assumed_task_sd=sd, alpha=alpha)
    p_prev = planner.evaluate_power(task_count=n - 1, target_effect=delta, assumed_task_sd=sd, alpha=alpha)

    assert p_n >= target_power
    assert p_prev < target_power


def test_s13a1_explicit_max_task_count_1000_reproduces_s13a_numerical_result() -> None:
    """9. Explicit max_task_count=1000 reproduces previous S13A numerical result exactly."""
    planner = Gate6PowerAdequacyPlanner()
    delta = 0.18
    sd = 0.25
    alpha = 0.05
    target_power = 0.80

    req_n = planner.compute_required_task_count(
        target_effect=delta,
        target_power=target_power,
        assumed_task_sd=sd,
        alpha=alpha,
        max_task_count=1000,
    )
    assert req_n == 14


def test_s13a1_alpha_still_has_no_default() -> None:
    """10. Alpha still has no default and must be explicitly provided."""
    disp = _valid_dispersion_assumption()
    with pytest.raises(TypeError):
        PowerAdequacyPlan(  # type: ignore[call-arg]
            plan_id="plan_no_alpha",
            target_power=0.80,
            dispersion_assumption_digest=disp.digest,
            target_effect=0.20,
            max_task_count=100,
        )


def test_s13a1_target_power_still_has_no_default() -> None:
    """11. Target power still has no default and must be explicitly provided."""
    disp = _valid_dispersion_assumption()
    with pytest.raises(TypeError):
        PowerAdequacyPlan(  # type: ignore[call-arg]
            plan_id="plan_no_power",
            alpha=0.05,
            dispersion_assumption_digest=disp.digest,
            target_effect=0.20,
            max_task_count=100,
        )


def test_s13a1_sd_still_has_no_default() -> None:
    """12. Dispersion SD still has no default and must be explicitly provided."""
    with pytest.raises(TypeError):
        PlanningDispersionAssumption(  # type: ignore[call-arg]
            assumption_id="disp_no_sd",
            provenance_kind=PlanningDispersionProvenance.EXTERNAL_ASSUMPTION,
            provenance_id="prov_01",
            provenance_digest=_digest("prov_01"),
        )


def test_s13a1_final_tier_c_n_still_has_no_default() -> None:
    """13. Tier C task_count still has no default (None when omitted)."""
    disp = _valid_dispersion_assumption()
    plan = PowerAdequacyPlan(
        plan_id="plan_no_task_count",
        alpha=0.05,
        target_power=0.80,
        dispersion_assumption_digest=disp.digest,
        target_effect=0.20,
        max_task_count=100,
    )
    assert plan.task_count is None


def test_s13a1_fixed_n_design_power_mathematics_unchanged() -> None:
    """14. Fixed-n design power mathematics remain unchanged."""
    planner = Gate6PowerAdequacyPlanner()
    p = planner.evaluate_power(
        task_count=10,
        target_effect=0.20,
        assumed_task_sd=0.20,
        alpha=0.05,
        null_boundary=0.0,
    )
    assert abs(p - 0.8975169943396828) < 1e-14


def test_s13a1_fixed_n_mde_mathematics_unchanged() -> None:
    """15. Fixed-n MDE mathematics remain unchanged."""
    planner = Gate6PowerAdequacyPlanner()
    res = planner.compute_mde(
        task_count=10,
        target_power=0.80,
        assumed_task_sd=0.30,
        alpha=0.05,
        null_boundary=0.0,
    )
    assert res is not None
    mde_gap, mde_abs = res
    assert abs(mde_gap - 0.2558512536715808) < 1e-10
    assert abs(mde_abs - 0.2558512536715808) < 1e-10


def test_s13a1_independent_noncentral_t_cross_check_still_passes() -> None:
    """16. Independent noncentral-t reference cross-check still passes."""
    planner = Gate6PowerAdequacyPlanner()
    ref_crit, ref_ncp, ref_power = _independent_reference_power(
        task_count=15,
        target_effect=0.25,
        assumed_task_sd=0.18,
        alpha=0.05,
        null_boundary=0.02,
    )
    prod_power = planner.evaluate_power(
        task_count=15,
        target_effect=0.25,
        assumed_task_sd=0.18,
        alpha=0.05,
        null_boundary=0.02,
    )
    assert abs(prod_power - ref_power) < 1e-14





