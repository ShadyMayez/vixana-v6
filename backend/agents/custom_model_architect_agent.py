from __future__ import annotations

from typing import Any

from backend.knowledge_base.neural_network_kb import should_try_neural_network


class CustomModelArchitectAgent:
    def plan(
        self,
        clue_map: dict[str, Any],
        strongest_feature_families: list[dict[str, Any]],
        strongest_encodings: list[dict[str, Any]],
        metric_findings: dict[str, Any],
        trust_gate: dict[str, Any],
        task_type: str,
        dataset_profile: dict[str, Any] | None = None,
        current_best_score: float = 0.0,
    ) -> dict[str, Any]:
        dataset_profile = self._normalize_profile(dataset_profile or {}, task_type)
        decision = should_try_neural_network(dataset_profile, current_best_score)
        if not decision.get("try_nn", False):
            return {
                "architecture_candidates": [],
                "clues_used": clue_map.get("winning_directions", []),
                "architecture_reason": f"Neural handoff skipped by KB gate: {decision.get('reason', 'not eligible')}.",
                "hpo_space": {},
                "training_budget": {"max_trials": 0, "early_stopping": True},
                "fallback_plan": {"keep_best_classical": True},
                "export_status": "skipped",
                "decision": decision,
            }

        clue_names = clue_map.get("winning_directions", []) or [item.get("family", "") for item in strongest_feature_families[:2]]
        architecture_family = self._select_supported_architecture(decision.get("architectures", []), strongest_encodings)
        reason = (
            f"Clue-conditioned neural handoff driven by {', '.join(clue_names[:3]) or 'persistent tabular signal'}."
        )
        model_name = "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"
        primary_preprocessing = ["neural_quantile_pipeline", "missingness_branch", "variance_filter"]
        if strongest_encodings:
            primary_preprocessing.insert(0, strongest_encodings[0].get("column_group", "encoding_tournament"))
        return {
            "architecture_candidates": [
                {
                    "name": "clue_conditioned_tabular_nn",
                    "model": model_name,
                    "preprocessing": primary_preprocessing,
                    "architecture_family": architecture_family,
                }
            ],
            "clues_used": clue_names,
            "architecture_reason": f"{reason} KB decision: {decision.get('reason', '')}. Selected architecture family: {architecture_family}.",
            "hpo_space": self._hpo_space_for_architecture(architecture_family),
            "training_budget": {
                "max_trials": min(8, int(decision.get("n_trials", 3) or 3)),
                "timeout_seconds": min(300, int(decision.get("timeout_seconds", 120) or 120)),
                "early_stopping": True,
            },
            "fallback_plan": {"keep_best_classical": True},
            "export_status": "experimental" if not trust_gate.get("production_ready", False) else "production_ready",
            "decision": decision,
        }

    def _normalize_profile(self, profile: dict[str, Any], task_type: str) -> dict[str, Any]:
        normalized = dict(profile)
        dtypes = {str(key): str(value).lower() for key, value in normalized.get("dtypes", {}).items()}
        target_col = normalized.get("target_col")
        inferred_numeric = [
            column
            for column, dtype in dtypes.items()
            if column != target_col and any(token in dtype for token in ("int", "float", "bool"))
        ]
        inferred_categorical = [
            column
            for column, dtype in dtypes.items()
            if column != target_col and column not in inferred_numeric
        ]
        normalized["categorical_cols"] = list(
            normalized.get("categorical_cols")
            or normalized.get("high_cardinality_cols")
            or inferred_categorical
            or []
        )
        normalized["numeric_cols"] = list(normalized.get("numeric_cols") or normalized.get("numeric_columns") or inferred_numeric or [])
        normalized["task_type"] = (
            "binary_classification"
            if task_type == "classification"
            else normalized.get("task_type", "regression")
        )
        if "n_cols" not in normalized:
            normalized["n_cols"] = int(normalized.get("n_features", 0) or len(normalized["categorical_cols"]) + len(normalized["numeric_cols"]))
        if "n_rows" not in normalized:
            normalized["n_rows"] = 5000
        if "gpu_available" not in normalized:
            normalized["gpu_available"] = False
        return normalized

    def _select_supported_architecture(self, architectures: list[str], strongest_encodings: list[dict[str, Any]]) -> str:
        for architecture in architectures:
            if architecture in {"MLP_BASELINE", "RESIDUAL_MLP"}:
                return architecture
        return "WIDE_AND_DEEP" if strongest_encodings else "MLP_BASELINE"

    def _hpo_space_for_architecture(self, architecture: str) -> dict[str, Any]:
        if architecture == "RESIDUAL_MLP":
            hidden_sizes = [(256, 128), (256, 128, 64), (512, 256, 128)]
        else:
            hidden_sizes = [(128, 64), (256, 128), (256, 128, 64)]
        return {
            "hidden_layer_sizes": hidden_sizes,
            "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-2, "log": True},
            "dropout": {"type": "float", "low": 0.0, "high": 0.5},
            "weight_decay": {"type": "float", "low": 1e-6, "high": 1e-2, "log": True},
            "batch_size": [64, 128, 256],
            "max_epochs": [80, 120, 200],
        }
