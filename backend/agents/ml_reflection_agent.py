from __future__ import annotations

from typing import Any

from backend.hypotheses import MLHypothesis, ReflectionReview, deduplicate_hypotheses


class MLReflectionAgent:
    """Reviews generated hypotheses before Vixana spends serious compute on them."""

    def review(
        self,
        hypotheses: list[MLHypothesis],
        *,
        profile: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        available_models: list[str],
        prior_failed_signatures: set[tuple[str, str, tuple[str, ...], str]] | None = None,
    ) -> tuple[list[MLHypothesis], list[dict[str, Any]]]:
        prior_failed_signatures = prior_failed_signatures or set()
        deduplicated, duplicate_ids = deduplicate_hypotheses(hypotheses)
        duplicate_set = set(duplicate_ids)
        reviewed: list[MLHypothesis] = []
        review_payloads: list[dict[str, Any]] = []
        avoid_terms = {
            str(item.get("approach", "")).lower()
            for item in sherlock_deduction.get("approaches_to_avoid", [])
            if isinstance(item, dict)
        }

        for hypothesis in hypotheses:
            strengths: list[str] = []
            risks: list[str] = []
            required_fixes: list[str] = []
            validation_requirements: list[str] = []
            review_status = "pass"

            if hypothesis.hypothesis_id in duplicate_set:
                review_status = "reject"
                risks.append("duplicate_hypothesis")
                hypothesis.status = "rejected"
                hypothesis.trust_flags.append("duplicate_hypothesis")
            if hypothesis.pipeline_plan.model not in available_models:
                review_status = "reject"
                risks.append("unavailable_model")
                hypothesis.status = "rejected"
                hypothesis.trust_flags.append("unavailable_model")

            lowered_claim = hypothesis.claim.lower()
            lowered_preprocessor = hypothesis.pipeline_plan.preprocessor.lower()
            lowered_model = hypothesis.pipeline_plan.model.lower()
            for avoid_term in avoid_terms:
                if avoid_term and (avoid_term in lowered_claim or avoid_term in lowered_preprocessor or avoid_term in lowered_model):
                    review_status = "reject"
                    risks.append(f"forbidden_by_sherlock:{avoid_term}")
                    hypothesis.status = "rejected"
                    hypothesis.trust_flags.append(f"avoid_{avoid_term}")

            signature = (
                hypothesis.pipeline_plan.model,
                hypothesis.pipeline_plan.preprocessor,
                tuple(sorted(hypothesis.pipeline_plan.feature_engineering)),
                hypothesis.pipeline_plan.validation,
            )
            if signature in prior_failed_signatures:
                review_status = "reject"
                risks.append("repeats_failed_direction")
                hypothesis.status = "rejected"
                hypothesis.trust_flags.append("repeat_failure")

            if profile.get("requires_group_validation"):
                validation_requirements.append("group_safe_validation_required")
                if hypothesis.pipeline_plan.validation == "standard_holdout":
                    hypothesis.pipeline_plan.validation = "group_shuffle_split"
                    review_status = "revise" if review_status == "pass" else review_status
                    required_fixes.append("validation updated to group-safe split")
            if sherlock_deduction.get("time_series_profile", {}).get("is_time_series"):
                validation_requirements.append("chronological_validation_required")
                if hypothesis.pipeline_plan.validation == "standard_holdout":
                    hypothesis.pipeline_plan.validation = "chronological_split"
                    review_status = "revise" if review_status == "pass" else review_status
                    required_fixes.append("validation updated to chronological split")
            if hypothesis.pipeline_plan.preprocessor == "native_categorical_boosting" and "catboost" not in lowered_model:
                hypothesis.pipeline_plan.preprocessor = "categorical_signal_focus"
                review_status = "revise" if review_status == "pass" else review_status
                required_fixes.append("native categorical preprocessing revised for a non-CatBoost model")

            if review_status in {"pass", "revise"}:
                strengths.append("candidate survived safety and availability checks")
                hypothesis.status = "reflected"
            priority = 0.5 + (0.15 if review_status == "pass" else 0.05)
            priority += max(0.0, float(hypothesis.confidence) - 0.5) * 0.3
            priority -= 0.05 * len(risks)
            review = ReflectionReview(
                hypothesis_id=hypothesis.hypothesis_id,
                review_status=review_status,
                strengths=strengths,
                risks=risks,
                required_fixes=required_fixes,
                validation_requirements=validation_requirements,
                estimated_priority=max(0.0, min(1.0, priority)),
                notes="Reviewed for trust, runtime availability, validation safety, and redundancy.",
            )
            hypothesis.review = review
            review_payloads.append(review.model_dump(mode="json"))
            reviewed.append(hypothesis)

        return reviewed, review_payloads
