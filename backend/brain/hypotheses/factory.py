from __future__ import annotations

from typing import Any

from backend.brain.hypotheses.executable import ExecutableHypothesis


class HypothesisFactory:
    """Converts advisory Stage A signals into bounded trainable hypotheses."""

    def create(
        self,
        *,
        profile: dict[str, Any],
        tool_decisions: list[dict[str, Any]],
        kb_usage: dict[str, Any] | None = None,
        skills_matched: list[dict[str, Any]] | None = None,
        search_recommendations: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> list[ExecutableHypothesis]:
        task_type = str(profile.get("task_type", "classification"))
        hypotheses: list[ExecutableHypothesis] = []
        selected_tools = [item for item in tool_decisions if self._is_selected(item)]
        for decision in selected_tools:
            tool = str(decision.get("tool", ""))
            if tool == "MissingDataTool":
                hypotheses.append(self._missing_data(profile, decision))
            elif tool == "EncodingTool":
                hypotheses.append(self._encoding(profile, decision))
            elif tool == "ImbalanceTool" and task_type == "classification":
                hypotheses.append(self._imbalance(profile, decision))
            elif tool == "FeatureSearchTool":
                hypotheses.append(self._feature_search(profile, decision))
            elif tool == "PhysicsMathTool":
                hypotheses.append(self._physics(profile, decision))
            elif tool == "NeuralFallbackTool":
                hypotheses.append(self._neural(profile, decision))

        for skill in skills_matched or []:
            model_name = str(skill.get("model", "")).strip()
            if not model_name:
                continue
            hypotheses.append(
                ExecutableHypothesis(
                    id=f"skill_{self._slug(skill.get('name', 'candidate'))}_{self._slug(model_name)}",
                    source=f"skill:{skill.get('name', 'skill')}",
                    tool_name="SkillInjector",
                    model_name=self._normalize_model(model_name, task_type),
                    model_family=self._normalize_model(model_name, task_type),
                    feature_strategy="skill_guided",
                    hpo_space=dict(skill.get("hyperparams", {}) or {}),
                    priority=0.68 + float(skill.get("confidence_boost", 0.0) or 0.0),
                    risk_level=str(skill.get("risk_level") or "safe"),
                    expected_gain=float(skill.get("confidence_boost", 0.0) or 0.0),
                    reason=str(skill.get("notes") or "Skill matched this dataset profile."),
                )
            )

        hypotheses.extend(self.from_search(search_recommendations or {}, profile=profile, limit=limit))
        deduped = self._dedupe(hypotheses)
        deduped.sort(key=lambda item: (item.must_train, item.priority, item.expected_gain), reverse=True)
        return deduped[:limit] if limit else deduped

    def from_search(
        self,
        search_recommendations: dict[str, Any],
        *,
        profile: dict[str, Any],
        limit: int | None = None,
    ) -> list[ExecutableHypothesis]:
        task_type = str(profile.get("task_type", "classification"))
        candidates = list(search_recommendations.get("new_hypotheses", []) or [])
        hypotheses: list[ExecutableHypothesis] = []
        for index, candidate in enumerate(candidates, start=1):
            if not isinstance(candidate, dict):
                continue
            model_name = self._normalize_model(str(candidate.get("model") or candidate.get("model_name") or ""), task_type)
            if not model_name:
                continue
            processing = candidate.get("processing", [])
            if not isinstance(processing, list):
                processing = [str(processing)]
            hypotheses.append(
                ExecutableHypothesis(
                    id=f"search_retry_{index:02d}_{self._slug(model_name)}",
                    source="search_retry",
                    tool_name="WebResearchTool",
                    model_name=model_name,
                    model_family=model_name,
                    feature_strategy="search_guided",
                    transform_recipe={"processing": [str(item) for item in processing]},
                    hpo_space=dict(candidate.get("hpo_space", {}) or candidate.get("hyperparams", {}) or {}),
                    priority=float(candidate.get("confidence", 0.55) or 0.55),
                    risk_level="careful",
                    expected_gain=float(candidate.get("expected_gain", 0.01) or 0.01),
                    reason=str(candidate.get("reason") or candidate.get("name") or "Search-derived retry hypothesis."),
                )
            )
        return hypotheses[:limit] if limit else hypotheses

    def _missing_data(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        model = self._tree_default(profile)
        return ExecutableHypothesis(
            id=f"tool_missing_data_{self._slug(model)}",
            source="tool:missing_data",
            tool_name="MissingDataTool",
            model_name=model,
            model_family=model,
            feature_strategy="impute_with_null_indicators",
            transform_recipe={"missing_strategy": "median_or_mode", "add_null_indicators": True},
            priority=0.7,
            risk_level=str(decision.get("risk_level") or "safe"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            reason=str(decision.get("reason") or "Missing data tool selected."),
        )

    def _encoding(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        model = self._normalize_model("CatBoost" if profile.get("task_type") == "classification" else "CatBoostRegressor", str(profile.get("task_type", "classification")))
        return ExecutableHypothesis(
            id=f"tool_encoding_{self._slug(model)}",
            source="tool:encoding",
            tool_name="EncodingTool",
            model_name=model,
            model_family=model,
            feature_strategy="model_aware_categorical_encoding",
            transform_recipe={"categorical_strategy": "native_or_ordinal", "avoid_leaky_target_encoding": True},
            priority=0.74,
            risk_level=str(decision.get("risk_level") or "careful"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            reason=str(decision.get("reason") or "Encoding tool selected."),
        )

    def _imbalance(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        return ExecutableHypothesis(
            id="tool_imbalance_xgboost",
            source="tool:imbalance",
            tool_name="ImbalanceTool",
            model_name="XGBoost",
            model_family="XGBoost",
            feature_strategy="class_weight_or_scale_pos_weight",
            transform_recipe={"imbalance_strategy": "class_weight_first", "sampler": "disabled_until_guarded"},
            hpo_space={"scale_pos_weight": "auto"},
            priority=0.76,
            risk_level=str(decision.get("risk_level") or "careful"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            reason=str(decision.get("reason") or "Imbalance tool selected."),
        )

    def _feature_search(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        model = self._normalize_model("ExtraTrees" if profile.get("task_type") == "classification" else "ExtraTreesRegressor", str(profile.get("task_type", "classification")))
        return ExecutableHypothesis(
            id=f"tool_feature_search_{self._slug(model)}",
            source="tool:feature_search",
            tool_name="FeatureSearchTool",
            model_name=model,
            model_family=model,
            feature_strategy="tree_importance_feature_search",
            transform_recipe={"feature_selection": "tree_importance", "max_features": "auto"},
            priority=0.62,
            risk_level=str(decision.get("risk_level") or "careful"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            reason=str(decision.get("reason") or "Feature search tool selected."),
        )

    def _physics(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        model = self._tree_default(profile)
        return ExecutableHypothesis(
            id="tool_physics_math_features",
            source="tool:physics_math",
            tool_name="PhysicsMathTool",
            model_name=model,
            model_family=model,
            feature_strategy="physics_math_ablation",
            transform_recipe={"physics_math": "add_domain_features_then_ablate"},
            priority=0.78,
            risk_level=str(decision.get("risk_level") or "safe"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            reason=str(decision.get("reason") or "Physics/math signal selected."),
            action="add_physics_features",
            branch="physics_math",
        )

    def _neural(self, profile: dict[str, Any], decision: dict[str, Any]) -> ExecutableHypothesis:
        task_type = str(profile.get("task_type", "classification"))
        model = "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"
        return ExecutableHypothesis(
            id="tool_neural_fallback_protected",
            source="plateau_stuck_override",
            tool_name="NeuralFallbackTool",
            model_name=model,
            model_family=model,
            feature_strategy="tabular_neural_fallback",
            transform_recipe={"neural_stack": "vixana_tabular_nn"},
            priority=0.66,
            risk_level=str(decision.get("risk_level") or "careful"),
            expected_gain=float(decision.get("expected_gain", 0.0) or 0.0),
            must_train=True,
            force_neural=True,
            protected_candidate=True,
            reason=str(decision.get("reason") or "Neural fallback selected."),
            action="force_neural_fallback",
        )

    def _tree_default(self, profile: dict[str, Any]) -> str:
        return "LightGBM" if profile.get("task_type") == "classification" else "LightGBMRegressor"

    def _normalize_model(self, model_name: str, task_type: str) -> str:
        if not model_name:
            return ""
        if task_type == "classification":
            return model_name.replace("Regressor", "")
        regression_map = {
            "LightGBM": "LightGBMRegressor",
            "XGBoost": "XGBoostRegressor",
            "CatBoost": "CatBoostRegressor",
            "HistGradientBoosting": "HistGradientBoostingRegressor",
            "RandomForest": "RandomForestRegressor",
            "ExtraTrees": "ExtraTreesRegressor",
            "VixanaTabularNNClassifier": "VixanaTabularNNRegressor",
        }
        return regression_map.get(model_name, model_name)

    def _is_selected(self, decision: dict[str, Any]) -> bool:
        return bool(decision.get("use", decision.get("decision") == "selected"))

    def _dedupe(self, hypotheses: list[ExecutableHypothesis]) -> list[ExecutableHypothesis]:
        deduped: list[ExecutableHypothesis] = []
        seen: set[str] = set()
        for hypothesis in hypotheses:
            key = f"{hypothesis.action}:{hypothesis.model_name}:{hypothesis.feature_strategy}:{hypothesis.source}"
            if key in seen and not hypothesis.must_train:
                continue
            seen.add(key)
            deduped.append(hypothesis)
        return deduped

    def _slug(self, value: Any) -> str:
        cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in str(value).strip())
        return "_".join(part for part in cleaned.split("_") if part) or "candidate"
