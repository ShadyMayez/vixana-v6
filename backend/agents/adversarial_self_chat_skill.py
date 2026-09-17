from __future__ import annotations

import json
from typing import Any

from backend.llm import AgentModelRole, SharedOllamaClient, get_default_reasoning_model


class ProposerAgent:
    def argue(self, checkpoint: str, options: list[dict[str, Any]]) -> dict[str, Any]:
        ranked = sorted(
            options,
            key=lambda item: (
                float(item.get("support_score", 0.0)) - float(item.get("complexity_cost", 0.0)),
                float(item.get("expected_lift", 0.0)),
            ),
            reverse=True,
        )
        proposal = dict(ranked[0] if ranked else {})
        proposal["role"] = "ProposerAgent"
        proposal["checkpoint"] = checkpoint
        return proposal


class SkepticAgent:
    def challenge(self, checkpoint: str, proposal: dict[str, Any], options: list[dict[str, Any]]) -> dict[str, Any]:
        competing = [item for item in options if item.get("action") != proposal.get("action")]
        best_competing = sorted(
            competing,
            key=lambda item: (
                float(item.get("support_score", 0.0)) - float(item.get("complexity_cost", 0.0)),
                float(item.get("expected_lift", 0.0)),
            ),
            reverse=True,
        )
        challenger = dict(best_competing[0] if best_competing else proposal)
        challenger["role"] = "SkepticAgent"
        challenger["checkpoint"] = checkpoint
        return challenger


class AdversarialSelfChatSkill:
    """Hybrid debate controller for lean tabular runs."""

    MODEL_COMPLEXITY = {
        "LogisticRegression": 0.15,
        "LinearSVC": 0.18,
        "Ridge": 0.15,
        "ElasticNet": 0.18,
        "HistGradientBoosting": 0.25,
        "HistGradientBoostingRegressor": 0.25,
        "RandomForest": 0.28,
        "RandomForestRegressor": 0.28,
        "ExtraTrees": 0.3,
        "ExtraTreesRegressor": 0.3,
        "GradientBoosting": 0.35,
        "GradientBoostingRegressor": 0.35,
        "LightGBM": 0.4,
        "LightGBMRegressor": 0.4,
        "XGBoost": 0.44,
        "XGBoostRegressor": 0.44,
        "CatBoost": 0.5,
        "CatBoostRegressor": 0.5,
        "SVC": 0.38,
        "SVR": 0.38,
        "MLPClassifier": 0.8,
        "MLPRegressor": 0.8,
    }

    ACTION_COMPLEXITY = {
        "lean_feature_branch": 0.1,
        "keep_pipeline_simple": 0.12,
        "follow_strongest_clues": 0.18,
        "switch_family": 0.2,
        "simplify_and_retry": 0.15,
        "reseed_next_cycle": 0.35,
        "stop_target_not_met": 0.1,
        "external_search_branch": 0.7,
        "broaden_feature_search": 0.62,
        "heavy_plateau_escalation": 0.9,
        "custom_neural_branch": 0.95,
        "experimental_export_only": 0.08,
        "declare_success": 0.95,
        "skip_family": 0.05,
    }

    def __init__(
        self,
        *,
        model_name: str | None = None,
        ollama_url: str = "http://127.0.0.1:11434/api/generate",
    ) -> None:
        self.model_name = model_name or get_default_reasoning_model()
        self.ollama_url = ollama_url
        self.ollama_client = SharedOllamaClient(ollama_url=ollama_url, timeout=8.0)
        self.proposer = ProposerAgent()
        self.skeptic = SkepticAgent()

    def should_enable(self, profile: dict[str, Any], sherlock_deduction: dict[str, Any]) -> bool:
        task_type = str(profile.get("task_type") or sherlock_deduction.get("task_type") or "").lower()
        is_time_series = bool(sherlock_deduction.get("time_series_profile", {}).get("is_time_series"))
        text_like_cols = sherlock_deduction.get("text_like_cols") or profile.get("text_like_cols") or []
        return task_type in {"classification", "regression"} and not is_time_series and not text_like_cols

    def prioritize_feature_hypotheses(self, hypotheses: list[dict[str, Any]]) -> list[dict[str, Any]]:
        priority = {
            "missingness_signal": 4,
            "athletic_composite": 3,
            "position_aware_normalization": 2,
            "year_aware_trend": 1,
            "encoding_strategy_tournament": 5,
        }
        ordered = sorted(hypotheses, key=lambda item: priority.get(item.get("name", ""), 0), reverse=True)
        selected: list[dict[str, Any]] = []
        non_encoding = 0
        for item in ordered:
            if item.get("name") == "encoding_strategy_tournament":
                selected.append(item)
                continue
            if non_encoding >= 2:
                continue
            selected.append(item)
            non_encoding += 1
        return selected

    def select_encoding_branches(self, encoding_report: dict[str, Any]) -> dict[str, Any]:
        scores = dict(encoding_report.get("score_by_strategy", {}))
        ordered = sorted(scores.items(), key=lambda item: float(item[1]), reverse=True)
        best_strategy = encoding_report.get("best_strategy", "") or (ordered[0][0] if ordered else "")
        fallback_strategy = ordered[1][0] if len(ordered) > 1 else ""
        return {
            "best_strategy": best_strategy,
            "fallback_strategy": fallback_strategy,
            "selected_strategies": [item for item in [best_strategy, fallback_strategy] if item],
        }

    def select_feature_results(
        self,
        results: list[dict[str, Any]],
        *,
        min_positive_delta: float = 0.002,
        near_zero_delta: float = 0.001,
    ) -> dict[str, Any]:
        positives = [item for item in results if float(item.get("score_delta", 0.0)) >= min_positive_delta]
        positives = sorted(positives, key=lambda item: float(item.get("score_delta", 0.0)), reverse=True)
        selected = positives[:2]
        selected_names = {item.get("feature_family", "") for item in selected}
        harmful = [item.get("feature_family", "") for item in results if float(item.get("score_delta", 0.0)) < 0.0]
        near_zero = [
            item.get("feature_family", "")
            for item in results
            if abs(float(item.get("score_delta", 0.0))) < near_zero_delta and item.get("feature_family", "") not in selected_names
        ]
        return {
            "selected": selected,
            "selected_names": [item.get("feature_family", "") for item in selected],
            "harmful_names": harmful,
            "near_zero_names": near_zero,
        }

    def filter_followup_experiments(self, experiments: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ranked = sorted(
            experiments,
            key=lambda item: (
                -self._action_complexity(item.get("pipeline_changes", {}).get("model_family") or item.get("pipeline_changes", {}).get("model", "")),
                str(item.get("expected_lift", "")) != "high",
            ),
        )
        filtered: list[dict[str, Any]] = []
        seen_models: set[str] = set()
        for item in ranked:
            model = item.get("pipeline_changes", {}).get("model_family") or item.get("pipeline_changes", {}).get("model", "")
            if model in seen_models:
                continue
            seen_models.add(model)
            filtered.append(item)
            if len(filtered) >= 4:
                break
        return filtered

    def debate(self, checkpoint: str, context: dict[str, Any]) -> dict[str, Any]:
        options = self._options_for_checkpoint(checkpoint, context)
        proposal = self.proposer.argue(checkpoint, options)
        challenge = self.skeptic.challenge(checkpoint, proposal, options)
        proposer_summary = self._llm_summary("proposer", checkpoint, proposal, context)
        skeptic_summary = self._llm_summary("skeptic", checkpoint, challenge, context)
        decision = self._resolve(checkpoint, proposal, challenge, options, context)
        decision["proposer_turn"] = {
            "role": "ProposerAgent",
            "action": proposal.get("action", ""),
            "summary": proposer_summary or proposal.get("reason", ""),
        }
        decision["skeptic_turn"] = {
            "role": "SkepticAgent",
            "action": challenge.get("action", ""),
            "summary": skeptic_summary or challenge.get("reason", ""),
        }
        return decision

    def _resolve(
        self,
        checkpoint: str,
        proposal: dict[str, Any],
        challenge: dict[str, Any],
        options: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        target_gap = float(context.get("target_gap", 0.0) or 0.0)
        if proposal.get("action") == challenge.get("action"):
            winner = "converged"
            chosen = proposal
        else:
            proposal_margin = float(proposal.get("support_score", 0.0)) - float(proposal.get("complexity_cost", 0.0))
            challenge_margin = float(challenge.get("support_score", 0.0)) - float(challenge.get("complexity_cost", 0.0))
            if abs(proposal_margin - challenge_margin) <= 0.005:
                chosen = proposal if float(proposal.get("complexity_cost", 0.0)) <= float(challenge.get("complexity_cost", 0.0)) else challenge
            else:
                chosen = proposal if proposal_margin > challenge_margin else challenge
            winner = "ProposerAgent" if chosen is proposal else "SkepticAgent"

        safe_to_continue = bool(chosen.get("safe_to_continue", True))
        if checkpoint == "export_trust" and target_gap > 0:
            safe_to_continue = False
        if checkpoint == "plateau_escalation" and target_gap >= 0.05 and chosen.get("action") in {"heavy_plateau_escalation", "custom_neural_branch"}:
            chosen = self._fallback_option(options, "simplify_and_retry")
            winner = "SkepticAgent"
            safe_to_continue = True
        if checkpoint == "family_promotion" and float(context.get("candidate_cv_score", 0.0) or 0.0) + 0.005 < float(context.get("best_cv_score", 0.0) or 0.0):
            chosen = self._fallback_option(options, "skip_family")
            winner = "SkepticAgent"
            safe_to_continue = False

        return {
            "checkpoint": checkpoint,
            "recommended_action": chosen.get("action", ""),
            "rejected_action": challenge.get("action", "") if chosen is proposal else proposal.get("action", ""),
            "reason_for_rejection": challenge.get("reason", "") if chosen is proposal else proposal.get("reason", ""),
            "evidence_used": list(chosen.get("evidence_used", [])),
            "confidence": round(float(chosen.get("confidence", 0.0)), 4),
            "complexity_cost": round(float(chosen.get("complexity_cost", 0.0)), 4),
            "expected_lift": round(float(chosen.get("expected_lift", 0.0)), 4),
            "safe_to_continue": safe_to_continue,
            "winner": winner,
            "target_gap": target_gap,
        }

    def _options_for_checkpoint(self, checkpoint: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        if checkpoint == "post_profile":
            return self._post_profile_options(context)
        if checkpoint == "pre_supervisor":
            return self._pre_supervisor_options(context)
        if checkpoint == "family_promotion":
            return self._family_promotion_options(context)
        if checkpoint == "cycle_transition":
            return self._cycle_transition_options(context)
        if checkpoint == "plateau_escalation":
            return self._plateau_options(context)
        if checkpoint == "target_not_met_followup":
            return self._followup_options(context)
        if checkpoint == "export_trust":
            return self._export_options(context)
        return [
            {
                "action": "keep_pipeline_simple",
                "reason": "Fallback debate option.",
                "evidence_used": [],
                "support_score": 0.5,
                "confidence": 0.5,
                "complexity_cost": self._action_complexity("keep_pipeline_simple"),
                "expected_lift": 0.1,
                "safe_to_continue": True,
            }
        ]

    def _post_profile_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        lean_mode = bool(context.get("lean_tabular_mode"))
        search_needed = bool(context.get("search_needed"))
        options = [
            {
                "action": "lean_feature_branch",
                "reason": "Standard tabular data should prefer the lower-complexity branch first.",
                "evidence_used": ["standard_tabular", "no_text_like_cols", "no_time_series"],
                "support_score": 0.86 if lean_mode else 0.45,
                "confidence": 0.86 if lean_mode else 0.45,
                "complexity_cost": self._action_complexity("lean_feature_branch"),
                "expected_lift": 0.22,
                "safe_to_continue": True,
            },
            {
                "action": "external_search_branch",
                "reason": "Search is only justified when text or temporal novelty dominates the run.",
                "evidence_used": ["search_needed"] if search_needed else [],
                "support_score": 0.72 if search_needed and not lean_mode else 0.2,
                "confidence": 0.72 if search_needed and not lean_mode else 0.2,
                "complexity_cost": self._action_complexity("external_search_branch"),
                "expected_lift": 0.08,
                "safe_to_continue": not lean_mode,
            },
        ]
        return options

    def _pre_supervisor_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        strongest_delta = float(context.get("strongest_feature_delta", 0.0) or 0.0)
        best_strategy = str(context.get("best_encoding_strategy", ""))
        return [
            {
                "action": "follow_strongest_clues",
                "reason": f"Feature deltas and encoding evidence favor a narrow search around {best_strategy or 'the current encoding winner'}.",
                "evidence_used": [best_strategy] if best_strategy else [],
                "support_score": 0.83 if strongest_delta >= 0.01 else 0.66,
                "confidence": 0.83 if strongest_delta >= 0.01 else 0.66,
                "complexity_cost": self._action_complexity("follow_strongest_clues"),
                "expected_lift": max(0.12, min(0.3, strongest_delta * 4)),
                "safe_to_continue": True,
            },
            {
                "action": "keep_pipeline_simple",
                "reason": "If no feature family clearly helps, preserve the raw baseline and avoid extra branching.",
                "evidence_used": ["weak_feature_signal"],
                "support_score": 0.81 if strongest_delta < 0.01 else 0.58,
                "confidence": 0.81 if strongest_delta < 0.01 else 0.58,
                "complexity_cost": self._action_complexity("keep_pipeline_simple"),
                "expected_lift": 0.08,
                "safe_to_continue": True,
            },
            {
                "action": "broaden_feature_search",
                "reason": "A broader feature expansion adds complexity and should be a last resort in lean mode.",
                "evidence_used": ["broad_search"],
                "support_score": 0.24,
                "confidence": 0.24,
                "complexity_cost": self._action_complexity("broaden_feature_search"),
                "expected_lift": 0.1,
                "safe_to_continue": False,
            },
        ]

    def _family_promotion_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        model_name = str(context.get("candidate_model", ""))
        candidate_cv = float(context.get("candidate_cv_score", 0.0) or 0.0)
        best_cv = float(context.get("best_cv_score", 0.0) or 0.0)
        family_trials = int(context.get("family_trials", 0) or 0)
        plateaued = bool(context.get("plateaued"))
        if candidate_cv <= 0.0 and family_trials == 0:
            candidate_cv = max(candidate_cv, best_cv, 0.72)
        complexity_cost = self._action_complexity(model_name)
        promote_score = candidate_cv + 0.12 - complexity_cost
        skip_bias = 0.22 if plateaued else 0.05
        return [
            {
                "action": model_name or "promote_family",
                "reason": f"{model_name or 'Candidate family'} has the strongest remaining evidence to justify full promotion.",
                "evidence_used": [model_name, f"cv={candidate_cv:.4f}", f"best_cv={best_cv:.4f}"],
                "support_score": promote_score,
                "confidence": max(0.2, min(0.95, 0.55 + candidate_cv - best_cv + 0.3)),
                "complexity_cost": complexity_cost,
                "expected_lift": max(0.0, candidate_cv - best_cv + 0.02),
                "safe_to_continue": not (plateaued and family_trials >= 12 and candidate_cv + 0.003 < best_cv),
            },
            {
                "action": "skip_family",
                "reason": "The current family is too complex or too weak relative to a stronger stable branch.",
                "evidence_used": [model_name, f"trials={family_trials}", f"plateaued={plateaued}"],
                "support_score": max(0.0, (best_cv - candidate_cv) * 4.0) + skip_bias,
                "confidence": 0.82 if plateaued or candidate_cv + 0.005 < best_cv else 0.4,
                "complexity_cost": self._action_complexity("skip_family"),
                "expected_lift": 0.02,
                "safe_to_continue": False,
            },
        ]

    def _cycle_transition_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        target_gap = float(context.get("target_gap", 0.0) or 0.0)
        recent_delta = float(context.get("recent_family_delta", 0.0) or 0.0)
        positive_features = int(context.get("positive_feature_count", 0) or 0)
        return [
            {
                "action": "reseed_next_cycle",
                "reason": "Families plateaued and the run should retry with only the strongest retained clues.",
                "evidence_used": [f"target_gap={target_gap:.4f}", f"recent_family_delta={recent_delta:.4f}"],
                "support_score": 0.84 if target_gap >= 0.05 and recent_delta < 0.005 else 0.46,
                "confidence": 0.84 if target_gap >= 0.05 and recent_delta < 0.005 else 0.46,
                "complexity_cost": self._action_complexity("reseed_next_cycle"),
                "expected_lift": 0.1 + min(0.1, positive_features * 0.02),
                "safe_to_continue": True,
            },
            {
                "action": "stop_target_not_met",
                "reason": "The run has insufficient remaining evidence for another cycle and should exit honestly.",
                "evidence_used": [f"positive_features={positive_features}"],
                "support_score": 0.78 if target_gap >= 0.08 and positive_features == 0 else 0.35,
                "confidence": 0.78 if target_gap >= 0.08 and positive_features == 0 else 0.35,
                "complexity_cost": self._action_complexity("stop_target_not_met"),
                "expected_lift": 0.01,
                "safe_to_continue": False,
            },
            {
                "action": "simplify_and_retry",
                "reason": "A simpler retry is better than opening another broad exploration branch.",
                "evidence_used": ["lean_retry"],
                "support_score": 0.74 if positive_features > 0 else 0.42,
                "confidence": 0.74 if positive_features > 0 else 0.42,
                "complexity_cost": self._action_complexity("simplify_and_retry"),
                "expected_lift": 0.06,
                "safe_to_continue": True,
            },
        ]

    def _plateau_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        target_gap = float(context.get("target_gap", 0.0) or 0.0)
        return [
            {
                "action": "simplify_and_retry",
                "reason": "Plateau recovery in lean mode should simplify before escalating.",
                "evidence_used": [f"target_gap={target_gap:.4f}"],
                "support_score": 0.82 if target_gap >= 0.03 else 0.6,
                "confidence": 0.82 if target_gap >= 0.03 else 0.6,
                "complexity_cost": self._action_complexity("simplify_and_retry"),
                "expected_lift": 0.06,
                "safe_to_continue": True,
            },
            {
                "action": "heavy_plateau_escalation",
                "reason": "Swarm/custom escalation is intentionally deprioritized in lean tabular mode.",
                "evidence_used": ["high_complexity_escalation"],
                "support_score": 0.2,
                "confidence": 0.2,
                "complexity_cost": self._action_complexity("heavy_plateau_escalation"),
                "expected_lift": 0.08,
                "safe_to_continue": False,
            },
        ]

    def _followup_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        experiment_count = int(context.get("experiment_count", 0) or 0)
        return [
            {
                "action": "follow_strongest_clues",
                "reason": "Target-not-met follow-ups should remain limited to the strongest low-complexity experiments.",
                "evidence_used": [f"experiments={experiment_count}"],
                "support_score": 0.8,
                "confidence": 0.8,
                "complexity_cost": self._action_complexity("follow_strongest_clues"),
                "expected_lift": 0.08,
                "safe_to_continue": True,
            },
            {
                "action": "broaden_feature_search",
                "reason": "Broad post-failure expansion would reintroduce the same complexity problem.",
                "evidence_used": [f"experiments={experiment_count}"],
                "support_score": 0.28,
                "confidence": 0.28,
                "complexity_cost": self._action_complexity("broaden_feature_search"),
                "expected_lift": 0.04,
                "safe_to_continue": False,
            },
        ]

    def _export_options(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        target_gap = float(context.get("target_gap", 0.0) or 0.0)
        return [
            {
                "action": "experimental_export_only",
                "reason": "Below-target runs should not be framed as successful final exports.",
                "evidence_used": [f"target_gap={target_gap:.4f}"],
                "support_score": 0.9 if target_gap > 0 else 0.3,
                "confidence": 0.9 if target_gap > 0 else 0.3,
                "complexity_cost": self._action_complexity("experimental_export_only"),
                "expected_lift": 0.01,
                "safe_to_continue": False,
            },
            {
                "action": "declare_success",
                "reason": "Success requires hitting the requested target.",
                "evidence_used": [f"target_gap={target_gap:.4f}"],
                "support_score": 0.1 if target_gap > 0 else 0.95,
                "confidence": 0.1 if target_gap > 0 else 0.95,
                "complexity_cost": self._action_complexity("declare_success"),
                "expected_lift": 0.0,
                "safe_to_continue": target_gap <= 0,
            },
        ]

    def _fallback_option(self, options: list[dict[str, Any]], action: str) -> dict[str, Any]:
        for item in options:
            if item.get("action") == action:
                return item
        return options[0] if options else {}

    def _action_complexity(self, action_or_model: str) -> float:
        if action_or_model in self.ACTION_COMPLEXITY:
            return float(self.ACTION_COMPLEXITY[action_or_model])
        return float(self.MODEL_COMPLEXITY.get(action_or_model, 0.35))

    def _llm_summary(
        self,
        role: str,
        checkpoint: str,
        choice: dict[str, Any],
        context: dict[str, Any],
    ) -> str:
        if not self.model_name:
            return ""
        prompt = {
            "role": role,
            "checkpoint": checkpoint,
            "choice": choice.get("action", ""),
            "reason": choice.get("reason", ""),
            "evidence": choice.get("evidence_used", []),
            "target_gap": context.get("target_gap", 0.0),
        }
        try:
            response = self.ollama_client.generate_text(
                prompt=(
                    "Return a one-sentence JSON object with key 'summary'. "
                    f"Debate context: {json.dumps(prompt, default=str)}"
                ),
                role=AgentModelRole.DEFAULT_REASONING,
                caller_name="AdversarialSelfChatSkill.summary",
                preferred_model=self.model_name,
                temperature=0.0,
                max_tokens=256,
                request_timeout=(3, 8),
            )
            raw = response.text.strip()
            start = raw.find("{")
            end = raw.rfind("}")
            if start == -1 or end == -1 or end <= start:
                return ""
            payload = json.loads(raw[start : end + 1])
            return str(payload.get("summary", ""))[:240]
        except Exception:
            return ""
