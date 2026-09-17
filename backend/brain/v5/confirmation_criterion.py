"""Committed, metric-aware confirmation acceptance criteria.

The criterion is data frozen in the benchmark manifest.  Evaluation is kept
outside ``V5Pipeline`` so the object being judged cannot supply its own
acceptance rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Mapping


_DIRECTIONS = frozenset({"MAXIMIZE", "MINIMIZE"})
_COMPARISON_MODES = frozenset({"ABSOLUTE", "BASELINE_RELATIVE", "NONINFERIORITY"})
# ⛔ One value per legitimate origin of a committed floor. `test` is retained
# because fixtures legitimately author criteria; it must never appear on a
# production run, which is what makes the distinction auditable.
_DERIVATION_METHODS = frozenset({"test", "operator_preregistered", "agent_proposed"})


@dataclass(frozen=True)
class ConfirmationCriterion:
    """The pre-committed rule by which a confirmation score is judged."""

    criterion_id: str
    schema_version: str
    study_digest: str
    metric_id: str
    metric_version: str
    metric_params: Mapping[str, Any]
    direction: str
    comparison_mode: str
    threshold_value: float
    baseline_artifact_digest: str | None
    uncertainty_method: str
    confidence_level: float
    margin: float
    aggregation_policy: str
    slice_policy: str
    derivation_method: str
    evidence_ids: tuple[str, ...]
    development_closure_receipt: str
    committed_by: str
    commitment_digest: str

    def __post_init__(self) -> None:
        for field_name in (
            "criterion_id", "schema_version", "study_digest", "metric_id",
            "metric_version", "uncertainty_method", "aggregation_policy",
            "slice_policy", "derivation_method", "development_closure_receipt",
            "committed_by", "commitment_digest",
        ):
            if not isinstance(getattr(self, field_name), str) or not getattr(self, field_name):
                raise ValueError(f"ConfirmationCriterion.{field_name} is required.")
        if not isinstance(self.metric_params, Mapping):
            raise ValueError("ConfirmationCriterion.metric_params must be a mapping.")
        if self.direction not in _DIRECTIONS:
            raise ValueError(f"ConfirmationCriterion.direction must be one of {sorted(_DIRECTIONS)}.")
        if self.derivation_method not in _DERIVATION_METHODS:
            # ⛔ CLOSED ENUM, ruled 2026-08-15. One value per legitimate origin, and an
            # unrecognised value is a VALIDATION FAILURE rather than a passthrough:
            # a provenance field that accepts anything records nothing.
            raise ValueError(
                f"ConfirmationCriterion.derivation_method must be one of "
                f"{sorted(_DERIVATION_METHODS)}; got {self.derivation_method!r}."
            )
        if self.comparison_mode not in _COMPARISON_MODES:
            raise ValueError(
                f"ConfirmationCriterion.comparison_mode must be one of {sorted(_COMPARISON_MODES)}."
            )
        if not isinstance(self.threshold_value, (int, float)) or not isfinite(self.threshold_value):
            raise ValueError("ConfirmationCriterion.threshold_value must be finite.")
        if not isinstance(self.margin, (int, float)) or not isfinite(self.margin) or self.margin < 0:
            raise ValueError("ConfirmationCriterion.margin must be a finite non-negative number.")
        if not isinstance(self.confidence_level, (int, float)) or not 0 < self.confidence_level <= 1:
            raise ValueError("ConfirmationCriterion.confidence_level must be in (0, 1].")
        if self.comparison_mode == "ABSOLUTE" and self.baseline_artifact_digest is not None:
            raise ValueError("baseline_artifact_digest is only allowed for non-ABSOLUTE criteria.")
        if self.comparison_mode != "ABSOLUTE" and not self.baseline_artifact_digest:
            raise ValueError("baseline_artifact_digest is required for non-ABSOLUTE criteria.")
        if not isinstance(self.evidence_ids, tuple) or not all(isinstance(item, str) and item for item in self.evidence_ids):
            raise ValueError("ConfirmationCriterion.evidence_ids must be a tuple of non-empty strings.")

    @classmethod
    def from_mapping(cls, value: "ConfirmationCriterion | Mapping[str, Any]") -> "ConfirmationCriterion":
        if isinstance(value, cls):
            return value
        if not isinstance(value, Mapping):
            raise ValueError("A committed confirmation criterion must be a mapping or ConfirmationCriterion.")
        payload = dict(value)
        if "evidence_ids" in payload and not isinstance(payload["evidence_ids"], tuple):
            payload["evidence_ids"] = tuple(payload["evidence_ids"])
        return cls(**payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "criterion_id": self.criterion_id,
            "schema_version": self.schema_version,
            "study_digest": self.study_digest,
            "metric_id": self.metric_id,
            "metric_version": self.metric_version,
            "metric_params": dict(self.metric_params),
            "direction": self.direction,
            "comparison_mode": self.comparison_mode,
            "threshold_value": self.threshold_value,
            "baseline_artifact_digest": self.baseline_artifact_digest,
            "uncertainty_method": self.uncertainty_method,
            "confidence_level": self.confidence_level,
            "margin": self.margin,
            "aggregation_policy": self.aggregation_policy,
            "slice_policy": self.slice_policy,
            "derivation_method": self.derivation_method,
            "evidence_ids": list(self.evidence_ids),
            "development_closure_receipt": self.development_closure_receipt,
            "committed_by": self.committed_by,
            "commitment_digest": self.commitment_digest,
        }


@dataclass(frozen=True)
class ConfirmationVerdict:
    outcome: str
    reason: str | None = None


def _baseline_score(uncertainty: Any) -> float | None:
    if not isinstance(uncertainty, Mapping):
        return None
    value = uncertainty.get("baseline_score")
    if isinstance(value, (int, float)) and isfinite(value):
        return float(value)
    return None


def evaluate_confirmation(
    criterion: ConfirmationCriterion | None,
    score: float,
    uncertainty: Any = None,
    observed_metric_id: str | None = None,
) -> ConfirmationVerdict:
    """Evaluate a score using only the committed criterion and supplied evidence."""
    if criterion is None:
        return ConfirmationVerdict("INCONCLUSIVE", "CONFIRMATION_CRITERION_MISSING")
    if not isinstance(criterion, ConfirmationCriterion):
        try:
            criterion = ConfirmationCriterion.from_mapping(criterion)
        except (TypeError, ValueError) as exc:
            return ConfirmationVerdict("INCONCLUSIVE", f"CONFIRMATION_CRITERION_INVALID: {exc}")
    if observed_metric_id is not None and observed_metric_id != criterion.metric_id:
        return ConfirmationVerdict("INCONCLUSIVE", "CONFIRMATION_METRIC_MISMATCH")
    if not isinstance(score, (int, float)) or not isfinite(score):
        return ConfirmationVerdict("INCONCLUSIVE", "CONFIRMATION_SCORE_NOT_FINITE")

    observed = float(score)
    if criterion.comparison_mode == "ABSOLUTE":
        boundary = float(criterion.threshold_value)
        if criterion.direction == "MAXIMIZE":
            passed = observed >= boundary + float(criterion.margin)
        else:
            passed = observed <= boundary - float(criterion.margin)
    else:
        baseline = _baseline_score(uncertainty)
        if baseline is None:
            return ConfirmationVerdict("INCONCLUSIVE", "CONFIRMATION_BASELINE_SCORE_MISSING")
        if criterion.comparison_mode == "BASELINE_RELATIVE":
            improvement = observed - baseline if criterion.direction == "MAXIMIZE" else baseline - observed
            passed = improvement >= float(criterion.threshold_value) + float(criterion.margin)
        else:  # NONINFERIORITY
            passed = (
                observed >= baseline - float(criterion.margin)
                if criterion.direction == "MAXIMIZE"
                else observed <= baseline + float(criterion.margin)
            )
    return ConfirmationVerdict("PASS" if passed else "FAIL")
