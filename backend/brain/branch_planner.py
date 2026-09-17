from __future__ import annotations

from typing import Any

from backend.brain.data_router import FUTURE_BRANCHES, experimental_multimodal_enabled


class BranchPlanner:
    def create_plan(
        self,
        ranked_branches: list[dict[str, Any]],
        arc_decision: dict[str, Any],
        profile: dict[str, Any],
        memory_matches: list[dict[str, Any]] | None = None,
        skills_matched: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        allow_future = experimental_multimodal_enabled()
        selected = [
            item["branch"]
            for item in ranked_branches
            if float(item.get("priority", 0.0)) >= 0.5 and (allow_future or item["branch"] not in FUTURE_BRANCHES)
        ]
        arc = str(arc_decision.get("arc", "simple"))
        steps: list[dict[str, Any]] = []
        must_train: list[str] = []
        must_not_drop: list[str] = []
        step_index = 1
        if any(item["branch"] == "dirty_data" and float(item.get("priority", 0.0)) >= 0.75 for item in ranked_branches):
            steps.append(self._step(step_index, "dirty_data", arc, "repair_data_quality", protected=True))
            step_index += 1
        if any(item["branch"] == "physics_math" and float(item.get("priority", 0.0)) > 0.6 for item in ranked_branches):
            steps.append(self._step(step_index, "physics_math", arc, "add_physics_features", protected=True))
            must_not_drop.append("physics_math_features")
            step_index += 1
        if "timeseries" in selected:
            steps.append(self._step(step_index, "timeseries", arc, "create_lag_rolling_calendar_features"))
            step_index += 1
        if "text" in selected:
            steps.append(self._step(step_index, "text", arc, "create_tfidf_or_embedding_features"))
            step_index += 1
        if "image" in selected:
            steps.append(self._step(step_index, "image", arc, "extract_image_embeddings"))
            step_index += 1
        if "multimodal" in selected:
            steps.append(self._step(step_index, "multimodal", arc, "combine_modality_features"))
            step_index += 1
        if "tabular" in selected or not steps:
            steps.append(self._step(step_index, "tabular", arc, "train_family", model_family=self._default_family(profile, arc)))
            step_index += 1
        if arc == "advanced":
            nn_model = "VixanaTabularNNClassifier" if str(profile.get("task_type", "")).endswith("classification") else "VixanaTabularNNRegressor"
            steps.append(
                self._step(
                    step_index,
                    "tabular",
                    arc,
                    "force_neural_fallback",
                    model_family=nn_model,
                    model_name=nn_model,
                    protected=True,
                    force_neural=True,
                    protected_candidate=True,
                    must_train=True,
                    source="plateau_stuck_override",
                )
            )
            must_train.append(nn_model)
            must_not_drop.append(nn_model)
        return {
            "selected_branches": selected,
            "steps": steps,
            "must_train": must_train,
            "must_not_drop": must_not_drop,
            "memory_match_count": len(memory_matches or []),
            "skill_match_count": len(skills_matched or []),
        }

    def _step(
        self,
        index: int,
        branch: str,
        arc: str,
        action: str,
        *,
        model_family: str = "",
        model_name: str = "",
        protected: bool = False,
        force_neural: bool = False,
        protected_candidate: bool = False,
        must_train: bool = False,
        source: str = "",
    ) -> dict[str, Any]:
        return {
            "step_id": f"{branch}_{index:02d}_{action}",
            "branch": branch,
            "arc": arc,
            "action": action,
            "model_family": model_family,
            "model_name": model_name or model_family,
            "protected": protected,
            "force_neural": force_neural,
            "protected_candidate": protected_candidate,
            "must_train": must_train,
            "source": source,
        }

    def _default_family(self, profile: dict[str, Any], arc: str) -> str:
        if arc in {"medium", "advanced"}:
            return "CatBoost" if profile.get("high_cardinality_columns") else "LightGBM"
        return "HistGradientBoosting"
