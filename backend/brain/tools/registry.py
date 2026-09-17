from __future__ import annotations

import os
from dataclasses import asdict
from typing import Any

from backend.brain.executor import physics_signal_score
from backend.brain.tools.base import ToolDecision, ToolResult


class ToolRegistry:
    _TOOL_DESCRIPTIONS = {
        "ValidationTool": "Always-on target, leakage, and schema validation summary.",
        "MissingDataTool": "Advises imputation and null-indicator hypotheses.",
        "EncodingTool": "Advises model-aware categorical encoding hypotheses.",
        "ImbalanceTool": "Advises class weighting and guarded imbalance strategies.",
        "PhysicsMathTool": "Advises physics/math feature ablation when domain signal is strong.",
        "FeatureSearchTool": "Advises bounded feature selection/search hypotheses.",
        "NeuralFallbackTool": "Advises protected Stage 3 neural fallback only when gated.",
        "WebResearchTool": "Optional privacy-safe research hints; disabled by default.",
        "ExportTool": "Records keeper-only export authority.",
        "ContextManifestBuilderTool": "Governance tool that inventories safe context fragments.",
        "ContextProvenanceLedgerTool": "Governance tool that checks context source trust and provenance.",
        "ContextBudgetOptimizerTool": "Governance tool that recommends context compression and prioritization.",
        "ContextIsolationGuardTool": "Governance tool that enforces stage, role, and privacy boundaries.",
        "ContextCompilerTool": "Governance tool that compiles stage/role-scoped context summaries.",
        "ContextQualityScorerTool": "Governance tool that scores relevance, sufficiency, isolation, economy, and provenance.",
        "ContextRotDetectorTool": "Governance tool that detects context poisoning, distraction, confusion, and clash.",
        "AgentLoopStateMachineTool": "Governance tool that records loop state and safe next action.",
        "LoopProgressEvaluatorTool": "Governance tool that checks whether the current loop is making progress.",
        "LoopTerminationGuardTool": "Governance tool that recommends continue, repair, stop, or approval wait states.",
        "SpecificationCorpusValidatorTool": "Governance tool that validates durable safety/specification policy when needed.",
        "ContextLoopCapabilityCatalog": "Governance catalog for Context/Loop/Intent/Specification capabilities.",
    }

    def decide(self, context: dict[str, Any]) -> list[ToolDecision]:
        profile = dict(context.get("profile", {}) or {})
        df = context.get("dataframe")
        skills = list(context.get("skills_matched", []) or [])
        kb_usage = dict(context.get("kb_usage", {}) or {})
        executor_profile = str(context.get("executor_profile", "safe"))
        decisions = [
            self._validation_decision(profile),
            self._missing_data_decision(profile),
            self._encoding_decision(profile, skills),
            self._imbalance_decision(profile, skills),
            self._physics_decision(profile, df),
            self._feature_search_decision(profile, kb_usage),
            self._neural_decision(executor_profile, kb_usage),
            self._search_decision(),
            ToolDecision(tool="ExportTool", use=True, confidence=1.0, reason="Final export is allowed only from BestModelKeeper.", expected_gain=0.0),
        ]
        if bool(context.get("include_context_loop_governance_tools", False)):
            decisions.extend(self._context_loop_governance_decisions())
        return decisions

    def as_records(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        return [decision.to_dict() for decision in self.decide(context)]

    def run_selected(self, context: dict[str, Any]) -> list[ToolResult]:
        results: list[ToolResult] = []
        for decision in self.decide(context):
            result = self._run_decision(decision, context)
            if result is not None:
                results.append(result)
        return results

    def result_records(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        return [asdict(result) for result in self.run_selected(context)]

    def _run_decision(self, decision: ToolDecision, context: dict[str, Any]) -> ToolResult | None:
        profile = dict(context.get("profile", {}) or {})
        payload = decision.to_dict()
        base_trace = {
            "decision": payload["decision"],
            "confidence": decision.confidence,
            "reason": decision.reason,
            "description": self._TOOL_DESCRIPTIONS.get(decision.tool, ""),
        }
        if decision.tool == "ValidationTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                artifacts={"checks": ["target_guard", "data_quality_guard", "leakage_screen"]},
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "MissingDataTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_missing_data_strategy",
                        "source": "tool:missing_data",
                        "tool_name": "MissingDataTool",
                        "feature_strategy": "impute_with_null_indicators",
                        "transform_recipe": {"missing_strategy": "median_or_mode", "add_null_indicators": True},
                        "priority": 0.7,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "EncodingTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_encoding_strategy",
                        "source": "tool:encoding",
                        "tool_name": "EncodingTool",
                        "feature_strategy": "model_aware_categorical_encoding",
                        "transform_recipe": {"categorical_strategy": "native_or_ordinal", "avoid_leaky_target_encoding": True},
                        "priority": 0.74,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "ImbalanceTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_imbalance_strategy",
                        "source": "tool:imbalance",
                        "tool_name": "ImbalanceTool",
                        "model_name": "XGBoost" if profile.get("task_type") == "classification" else "XGBoostRegressor",
                        "model_family": "XGBoost" if profile.get("task_type") == "classification" else "XGBoostRegressor",
                        "feature_strategy": "class_weight_or_scale_pos_weight",
                        "hpo_space": {"scale_pos_weight": "auto"},
                        "priority": 0.76,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "PhysicsMathTool":
            signal = physics_signal_score(profile, context.get("dataframe"))
            return ToolResult(
                success=True,
                tool=decision.tool,
                artifacts={"physics_signal": signal},
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_physics_math_features",
                        "source": "tool:physics_math",
                        "tool_name": "PhysicsMathTool",
                        "feature_strategy": "physics_math_ablation",
                        "transform_recipe": {"physics_math": "add_domain_features_then_ablate"},
                        "action": "add_physics_features",
                        "branch": "physics_math",
                        "priority": 0.78,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace={**base_trace, "physics_signal": signal},
            )
        if decision.tool == "FeatureSearchTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_feature_search_strategy",
                        "source": "tool:feature_search",
                        "tool_name": "FeatureSearchTool",
                        "feature_strategy": "tree_importance_feature_search",
                        "transform_recipe": {"feature_selection": "tree_importance", "max_features": "auto"},
                        "priority": 0.62,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "NeuralFallbackTool":
            task_type = str(profile.get("task_type", "classification"))
            model_name = "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"
            return ToolResult(
                success=True,
                tool=decision.tool,
                new_hypotheses=self._hypothesis_if_selected(
                    decision,
                    {
                        "id": "tool_neural_fallback_protected",
                        "source": "plateau_stuck_override",
                        "tool_name": "NeuralFallbackTool",
                        "model_name": model_name,
                        "model_family": model_name,
                        "feature_strategy": "tabular_neural_fallback",
                        "transform_recipe": {"neural_stack": "vixana_tabular_nn"},
                        "action": "force_neural_fallback",
                        "must_train": True,
                        "force_neural": True,
                        "protected_candidate": True,
                        "priority": 0.66,
                        "reason": decision.reason,
                    },
                ),
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "WebResearchTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                artifacts={"enabled": decision.use, "privacy_scope": "profile_metadata_only"},
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool == "ExportTool":
            return ToolResult(
                success=True,
                tool=decision.tool,
                artifacts={"authority": "BestModelKeeper", "can_mutate_keeper": False},
                warnings=decision.warnings,
                trace=base_trace,
            )
        if decision.tool in self._context_loop_governance_tool_names():
            return ToolResult(
                success=True,
                tool=decision.tool,
                artifacts={
                    "governance_only": True,
                    "authority": "advisory_report_only",
                    "description": self._TOOL_DESCRIPTIONS.get(decision.tool, ""),
                    "promotion_rule": "BestModelKeeper only",
                },
                warnings=decision.warnings,
                trace=base_trace,
            )
        return None

    def _context_loop_governance_tool_names(self) -> list[str]:
        return [
            "ContextManifestBuilderTool",
            "ContextProvenanceLedgerTool",
            "ContextBudgetOptimizerTool",
            "ContextIsolationGuardTool",
            "ContextCompilerTool",
            "ContextQualityScorerTool",
            "ContextRotDetectorTool",
            "AgentLoopStateMachineTool",
            "LoopProgressEvaluatorTool",
            "LoopTerminationGuardTool",
            "SpecificationCorpusValidatorTool",
            "ContextLoopCapabilityCatalog",
        ]

    def _context_loop_governance_decisions(self) -> list[ToolDecision]:
        return [
            ToolDecision(
                tool=tool_name,
                use=True,
                confidence=1.0,
                reason="Context/Loop/Intent/Specification governance capability is registered as advisory-only.",
                expected_gain=0.0,
                risk_level="safe",
            )
            for tool_name in self._context_loop_governance_tool_names()
        ]

    def _hypothesis_if_selected(self, decision: ToolDecision, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if not decision.use:
            return []
        return [{**payload, "expected_gain": decision.expected_gain, "risk_level": decision.risk_level}]

    def _validation_decision(self, profile: dict[str, Any]) -> ToolDecision:
        return ToolDecision(tool="ValidationTool", use=True, confidence=1.0, reason="Target, leakage, and schema validation are always required.")

    def _missing_data_decision(self, profile: dict[str, Any]) -> ToolDecision:
        missing_pct = profile.get("missing_pct", {})
        if isinstance(missing_pct, dict):
            missing = max([float(value or 0.0) for value in missing_pct.values()] or [0.0])
        else:
            missing = float(missing_pct or 0.0)
        return ToolDecision(
            tool="MissingDataTool",
            use=missing > 0.02 or "high_missingness" in set(profile.get("risk_flags", [])),
            confidence=min(1.0, max(0.2, missing)),
            reason="Missingness detected." if missing > 0.02 else "No meaningful missingness signal.",
            expected_gain=0.01 if missing > 0.02 else 0.0,
        )

    def _encoding_decision(self, profile: dict[str, Any], skills: list[dict[str, Any]]) -> ToolDecision:
        high_card = bool(profile.get("high_cardinality_cols") or profile.get("high_cardinality_columns"))
        skill_hit = any(skill.get("name") == "high_cardinality_categoricals" for skill in skills)
        return ToolDecision(
            tool="EncodingTool",
            use=high_card or skill_hit,
            confidence=0.85 if high_card or skill_hit else 0.25,
            reason="High-cardinality categoricals or encoding skill matched." if high_card or skill_hit else "Native/default encoding is sufficient for now.",
            expected_gain=0.02 if high_card or skill_hit else 0.0,
            risk_level="careful" if high_card or skill_hit else "safe",
        )

    def _imbalance_decision(self, profile: dict[str, Any], skills: list[dict[str, Any]]) -> ToolDecision:
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        skill_hit = any(skill.get("name") == "imbalanced_classification" for skill in skills)
        use = profile.get("task_type") == "classification" and (imbalance < 0.25 or skill_hit)
        return ToolDecision(
            tool="ImbalanceTool",
            use=use,
            confidence=0.8 if use else 0.3,
            reason="Class imbalance detected; prefer class weights before samplers." if use else "No strong imbalance signal.",
            expected_gain=0.02 if use else 0.0,
            risk_level="careful" if use else "safe",
        )

    def _physics_decision(self, profile: dict[str, Any], df: Any) -> ToolDecision:
        signal = physics_signal_score(profile, df)
        return ToolDecision(
            tool="PhysicsMathTool",
            use=bool(signal["selected"]),
            confidence=min(1.0, float(signal["score"]) / 3.0),
            reason=str(signal["reason"]),
            expected_gain=0.02 if signal["selected"] else 0.0,
            warnings=[] if signal["selected"] else ["Requires at least two strong measurement signals."],
        )

    def _feature_search_decision(self, profile: dict[str, Any], kb_usage: dict[str, Any]) -> ToolDecision:
        many_features = int(profile.get("n_cols", 0) or 0) > 80
        kb_feature_hint = any("feature" in str(card).lower() for card in kb_usage.get("matched_cards", []) or [])
        use = many_features or kb_feature_hint
        return ToolDecision(
            tool="FeatureSearchTool",
            use=use,
            confidence=0.7 if use else 0.25,
            reason="Feature search is justified by feature count or KB guidance." if use else "Feature search deferred until plateau evidence.",
            expected_gain=0.015 if use else 0.0,
            cost_level="medium",
            risk_level="careful" if use else "safe",
        )

    def _neural_decision(self, executor_profile: str, kb_usage: dict[str, Any]) -> ToolDecision:
        kb_neural_hint = any("neural" in str(card).lower() or "tabular" in str(card).lower() for card in kb_usage.get("matched_cards", []) or [])
        use = executor_profile in {"aggressive", "debug"} or kb_neural_hint
        return ToolDecision(
            tool="NeuralFallbackTool",
            use=use,
            confidence=0.65 if use else 0.2,
            reason="Neural fallback allowed by profile or KB guidance." if use else "Neural fallback waits for plateau evidence.",
            expected_gain=0.02 if use else 0.0,
            cost_level="expensive",
            risk_level="careful",
        )

    def _search_decision(self) -> ToolDecision:
        enabled = os.getenv("VIXANA_SEARCH_ENABLED", os.getenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "false")).strip().lower() in {"1", "true", "yes", "on"}
        return ToolDecision(
            tool="WebResearchTool",
            use=enabled,
            confidence=0.7 if enabled else 1.0,
            reason="Search explicitly enabled." if enabled else "Search disabled by environment.",
            cost_level="medium",
            risk_level="careful",
            requires_external_access=True,
        )
