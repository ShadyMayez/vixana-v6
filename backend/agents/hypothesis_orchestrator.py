from __future__ import annotations

from typing import Any
from backend.llm import AgentModelRole, SharedOllamaClient, get_default_reasoning_model

CLASSIFICATION_MODELS = {
    "XGBoost": {
        "class": "XGBClassifier",
        "hpo_space": {
            "n_estimators": [100, 200, 300],
            "learning_rate": [0.01, 0.1, 0.2],
            "max_depth": [3, 6, 8]
        }
    },
    "LightGBM": {
        "class": "LGBMClassifier",
        "hpo_space": {
            "n_estimators": [100, 200, 300],
            "learning_rate": [0.01, 0.1, 0.2],
            "max_depth": [3, 6, 8]
        }
    },
    "HistGradientBoosting": {
        "class": "HistGradientBoostingClassifier",
        "hpo_space": {
            "max_iter": [100, 200],
            "learning_rate": [0.01, 0.1],
            "max_depth": [3, 6, 10]
        }
    },
    "LinearSVC": {
        "class": "LinearSVC",
        "hpo_space": {"C": [0.1, 1.0, 10.0]}
    },
    "RandomForest": {
        "class": "RandomForestClassifier",
        "hpo_space": {
            "n_estimators": [100, 200, 300, 500],
            "max_depth": [5, 10, 15, 20, None],
            "min_samples_split": [2, 5, 10],
            "max_features": ["sqrt", "log2"]
        }
    },
    "ExtraTrees": {
        "class": "ExtraTreesClassifier",
        "hpo_space": {"n_estimators": [100, 200], "max_depth": [10, 20, None]}
    },
    "CatBoost": {
        "class": "CatBoostClassifier",
        "hpo_space": {"iterations": [100, 200], "depth": [4, 6, 8], "learning_rate": [0.01, 0.05, 0.1]}
    },
    "AdaBoost": {
        "class": "AdaBoostClassifier",
        "hpo_space": {"n_estimators": [50, 100, 200], "learning_rate": [0.1, 0.5, 1.0]}
    },
    "GradientBoosting": {
        "class": "GradientBoostingClassifier",
        "hpo_space": {"n_estimators": [100, 200], "learning_rate": [0.01, 0.1], "max_depth": [3, 5]}
    },
    "LogisticRegression": {
        "class": "LogisticRegression",
        "hpo_space": {"C": [0.01, 0.1, 1, 10], "penalty": ["l1", "l2"], "solver": ["saga"]}
    },
    "SVC": {
        "class": "SVC",
        "hpo_space": {"C": [0.1, 1, 10], "kernel": ["rbf", "poly"], "gamma": ["scale", "auto"]}
    },
    "KNeighbors": {
        "class": "KNeighborsClassifier",
        "hpo_space": {"n_neighbors": [3, 5, 7, 11], "weights": ["uniform", "distance"]}
    },
    "GaussianNB": {"class": "GaussianNB", "hpo_space": {}},
    "MLPClassifier": {
        "class": "MLPClassifier",
        "hpo_space": {"hidden_layer_sizes": [(50,), (100,), (100, 50)], "alpha": [0.0001, 0.001]}
    },
    "VixanaTabularNNClassifier": {
        "class": "VixanaTabularNNClassifier",
        "hpo_space": {
            "hidden_layer_sizes": [(192, 96), (256, 128), (256, 128, 64)],
            "learning_rate": [0.0005, 0.001, 0.002],
            "dropout": [0.0, 0.1, 0.2],
            "weight_decay": [1e-5, 1e-4, 5e-4],
            "batch_size": [64, 128, 256],
            "max_epochs": [24, 32, 40]
        }
    },
    "BaggingClassifier": {
        "class": "BaggingClassifier",
        "hpo_space": {"n_estimators": [10, 50, 100], "max_samples": [0.5, 0.7, 1.0]}
    },
    "RidgeClassifier": {
        "class": "RidgeClassifier",
        "hpo_space": {"alpha": [0.01, 0.1, 1, 10]}
    }
}

REGRESSION_MODELS = {
    "XGBoostRegressor": {
        "class": "XGBRegressor",
        "hpo_space": {
            "n_estimators": [100, 200, 300],
            "learning_rate": [0.01, 0.1, 0.2],
            "max_depth": [3, 6, 8]
        }
    },
    "LightGBMRegressor": {
        "class": "LGBMRegressor",
        "hpo_space": {
            "n_estimators": [100, 200, 300],
            "learning_rate": [0.01, 0.1, 0.2],
            "max_depth": [3, 6, 8]
        }
    },
    "HistGradientBoostingRegressor": {
        "class": "HistGradientBoostingRegressor",
        "hpo_space": {
            "max_iter": [100, 200],
            "learning_rate": [0.01, 0.1],
            "max_depth": [3, 6, 10]
        }
    },
    "Ridge": {
        "class": "Ridge",
        "hpo_space": {"alpha": [0.01, 0.1, 1, 10]}
    },
    "RandomForestRegressor": {
        "class": "RandomForestRegressor",
        "hpo_space": {
            "n_estimators": [100, 200, 300, 500],
            "max_depth": [5, 10, 15, 20, None],
            "min_samples_split": [2, 5, 10],
            "max_features": ["sqrt", "log2"]
        }
    },
    "ExtraTreesRegressor": {
        "class": "ExtraTreesRegressor",
        "hpo_space": {"n_estimators": [100, 200], "max_depth": [10, 20, None]}
    },
    "CatBoostRegressor": {
        "class": "CatBoostRegressor",
        "hpo_space": {"iterations": [100, 200], "depth": [4, 6, 8], "learning_rate": [0.01, 0.05, 0.1]}
    },
    "AdaBoostRegressor": {
        "class": "AdaBoostRegressor",
        "hpo_space": {"n_estimators": [50, 100, 200], "learning_rate": [0.1, 0.5, 1.0]}
    },
    "GradientBoostingRegressor": {
        "class": "GradientBoostingRegressor",
        "hpo_space": {"n_estimators": [100, 200], "learning_rate": [0.01, 0.1], "max_depth": [3, 5]}
    },
    "ElasticNet": {
        "class": "ElasticNet",
        "hpo_space": {"alpha": [0.01, 0.1, 1, 10], "l1_ratio": [0.2, 0.5, 0.8]}
    },
    "SVR": {
        "class": "SVR",
        "hpo_space": {"C": [0.1, 1, 10], "kernel": ["rbf", "poly"], "gamma": ["scale", "auto"]}
    },
    "KNeighborsRegressor": {
        "class": "KNeighborsRegressor",
        "hpo_space": {"n_neighbors": [3, 5, 7, 11], "weights": ["uniform", "distance"]}
    },
    "GaussianProcessRegressor": {"class": "GaussianProcessRegressor", "hpo_space": {}},
    "MLPRegressor": {
        "class": "MLPRegressor",
        "hpo_space": {"hidden_layer_sizes": [(50,), (100,), (100, 50)], "alpha": [0.0001, 0.001]}
    },
    "VixanaTabularNNRegressor": {
        "class": "VixanaTabularNNRegressor",
        "hpo_space": {
            "hidden_layer_sizes": [(192, 96), (256, 128), (256, 128, 64)],
            "learning_rate": [0.0005, 0.001, 0.002],
            "dropout": [0.0, 0.1, 0.2],
            "weight_decay": [1e-5, 1e-4, 5e-4],
            "batch_size": [64, 128, 256],
            "max_epochs": [24, 32, 40]
        }
    },
    "BaggingRegressor": {
        "class": "BaggingRegressor",
        "hpo_space": {"n_estimators": [10, 50, 100], "max_samples": [0.5, 0.7, 1.0]}
    }
}

PREPROCESSING_STRATEGIES = {
    "auto_pipeline": {"scaler": None, "categorical": "policy_driven"},
    "linear_signal_probe": {"scaler": "StandardScaler", "categorical": "policy_driven"},
    "outlier_robust": {"scaler": "RobustScaler", "categorical": "policy_driven"},
    "bounded_numeric_signal": {"scaler": "MinMaxScaler", "categorical": "policy_driven"},
    "distribution_normalized": {"scaler": "QuantileTransformer", "categorical": "policy_driven"},
    "skew_aware_signal": {"scaler": "PowerTransformer", "categorical": "policy_driven"},
    "magnitude_invariant": {"scaler": "Normalizer", "categorical": "policy_driven"},
    "compressed_categorical_signal": {"scaler": "StandardScaler", "categorical": "policy_driven"},
    "dimension_control": {
        "scaler": "StandardScaler",
        "dim_reduction": "PCA",
        "n_components": 0.95,
        "categorical": "policy_driven"
    },
    "signal_selective": {
        "scaler": "StandardScaler",
        "feature_selection": "SelectKBest",
        "k": "auto",
        "categorical": "policy_driven"
    },
    "interaction_probe": {
        "scaler": "StandardScaler",
        "polynomial": True,
        "degree": 2,
        "categorical": "policy_driven"
    },
    "tree_shape_focus": {"scaler": None, "categorical": "policy_driven"},
    "categorical_signal_focus": {"scaler": None, "categorical": "policy_driven"},
    "native_categorical_boosting": {"scaler": None, "categorical": None},
    "time_aware_pipeline": {"scaler": None, "categorical": "policy_driven"},
}

LEGACY_PREPROCESSOR_ALIASES = {
    "standard_ohe": "linear_signal_probe",
    "standard_target": "categorical_signal_focus",
    "robust_ohe": "outlier_robust",
    "minmax_ohe": "bounded_numeric_signal",
    "quantile_ohe": "distribution_normalized",
    "power_target": "skew_aware_signal",
    "normalizer_ohe": "magnitude_invariant",
    "standard_ordinal": "compressed_categorical_signal",
    "pca_standard_ohe": "dimension_control",
    "kbest_target": "signal_selective",
    "polynomial_standard": "interaction_probe",
    "no_scaling_ohe": "tree_shape_focus",
    "no_scaling_target": "categorical_signal_focus",
    "no_scaling_catboost": "native_categorical_boosting",
    "scaled_baseline": "linear_signal_probe",
    "skill_pipeline": "auto_pipeline",
    "llm_augmented_pipeline": "auto_pipeline",
    "memory_warm_start": "auto_pipeline",
}


class HypothesisOrchestrator:
    def __init__(self, ollama_url: str = "http://localhost:11434/api/generate", model_name: str | None = None) -> None:
        self.ollama_url = ollama_url
        self.model_name = model_name or get_default_reasoning_model()
        self.ollama_client = SharedOllamaClient(ollama_url=ollama_url, timeout=10.0)

    def generate(
        self,
        profile: dict[str, Any],
        skills: list[dict[str, Any]],
        similar_runs: list[dict[str, Any]],
        sherlock_deduction: dict[str, Any] | None = None,
        search_recommendations: dict[str, Any] | None = None,
        plateau_escapes: list[dict[str, Any]] | None = None,
        time_series_profile: dict[str, Any] | None = None,
        active_swarm_stage: str = "normal",
        current_clue: dict[str, Any] | None = None,
        clue_ledger: list[dict[str, Any]] | None = None,
        clue_follow_up_hypotheses: list[dict[str, Any]] | None = None,
        kb_experiments: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        task_type = profile["task_type"]
        sherlock_deduction = sherlock_deduction or {}
        search_recommendations = search_recommendations or {}
        plateau_escapes = plateau_escapes or []
        time_series_profile = time_series_profile or sherlock_deduction.get("time_series_profile", {}) or {}
        current_clue = current_clue or {}
        clue_ledger = clue_ledger or []
        clue_follow_up_hypotheses = clue_follow_up_hypotheses or []
        kb_experiments = kb_experiments or []
        avoid_approaches = {
            item.get("approach", "").lower()
            for item in sherlock_deduction.get("approaches_to_avoid", [])
            if isinstance(item, dict)
        }
        if profile.get("target_guard", {}).get("target_status") == "suspicious":
            return []
        if profile.get("id_like_columns"):
            avoid_approaches.update({"id", "identifier", "row index", "one hot id"})

        if kb_experiments:
            for experiment in kb_experiments:
                pipeline_changes = experiment.get("pipeline_changes", {})
                candidates.append(
                    {
                        "name": experiment.get("experiment_id", f"kb::{experiment.get('source_card', 'experiment')}"),
                        "preprocessor": self._normalize_kb_preprocessor(pipeline_changes.get("preprocessing", [])),
                        "model": pipeline_changes.get(
                            "model",
                            "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor",
                        ),
                        "hpo_space": pipeline_changes.get("hpo", {}),
                        "confidence": 0.94 if experiment.get("expected_lift") == "high" else 0.89,
                        "reason": f"Knowledge base: {experiment.get('hypothesis', 'Recovered from target-not-met analysis.')}",
                        "feature_engineering": pipeline_changes.get("feature_engineering", []),
                    }
                )

        if clue_follow_up_hypotheses:
            for hypothesis in clue_follow_up_hypotheses:
                candidates.append(
                    {
                        "preprocessor": (hypothesis.get("preprocessing") or ["auto_pipeline"])[0],
                        "model": hypothesis.get("model", "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor"),
                        "hpo_space": hypothesis.get("hpo_space", {}),
                        "confidence": 0.96,
                        "reason": hypothesis.get(
                            "reason",
                            f"Clue-aware escalation prioritized this {active_swarm_stage} hypothesis.",
                        ),
                        "feature_engineering": hypothesis.get("feature_engineering", []),
                    }
                )

        if current_clue and current_clue.get("delta_level") in {"strong", "breakthrough"}:
            clue_model = "CatBoost" if task_type == "classification" else "CatBoostRegressor"
            candidates.append(
                {
                    "preprocessor": "categorical_signal_focus",
                    "model": clue_model,
                    "hpo_space": {},
                    "confidence": 0.95,
                    "reason": f"Deepen the strongest clue direction: {current_clue.get('change_name', 'representation_signal')}",
                    "feature_engineering": current_clue.get("follow_up_experiments", []),
                }
            )

        # Rule 0: Memory-based warm start
        for memory in similar_runs:
            pipeline = memory.get("pipeline", {})
            metric_value = float(memory.get("metric_value", 0.0) or 0.0)
            if task_type == "classification" and metric_value < 0.65:
                continue
            if task_type == "regression" and metric_value < 0.05:
                continue
            if pipeline.get("model"):
                confidence = min(0.94, max(0.72, 0.68 + metric_value * 0.22))
                candidates.append(
                    {
                        "preprocessor": pipeline.get("preprocessor", "auto_pipeline"),
                        "model": pipeline["model"],
                        "hpo_space": pipeline.get("hpo_space", {}),
                        "confidence": confidence,
                        "reason": f"Warm-started from high-performing similar run {memory['run_id']} (metric={metric_value:.4f})",
                    }
                )

        for model_hint in sherlock_deduction.get("model_hypotheses", []):
            model_name = self._map_model_family(model_hint.get("model_family", ""), task_type, time_series_profile)
            if not model_name:
                continue
            preprocessor = self._pick_sherlock_preprocessor(
                sherlock_deduction.get("preprocessing_hypotheses", []),
                sherlock_deduction.get("feature_engineering_hypotheses", []),
                time_series_profile,
            )
            candidates.append(
                self._candidate(
                    model_name,
                    preprocessor,
                    0.93 + float(model_hint.get("confidence", 0.0)) * 0.05,
                    f"Sherlock: {model_hint.get('why', 'Model family suggested by Sherlock.')}",
                )
            )

        for search_hypothesis in search_recommendations.get("new_hypotheses", []):
            model_name = self._normalize_model(search_hypothesis.get("model", ""), task_type)
            if model_name not in CLASSIFICATION_MODELS and model_name not in REGRESSION_MODELS:
                continue
            preprocessor = self._pick_search_preprocessor(search_hypothesis.get("processing", []), time_series_profile)
            candidates.append(
                self._candidate(
                    model_name,
                    preprocessor,
                    0.9 + float(search_hypothesis.get("confidence", 0.0)) * 0.04,
                    f"Search lead: {search_hypothesis.get('reason', 'External search suggested this path.')}",
                )
            )

        if time_series_profile.get("is_time_series"):
            ts_models = ["LightGBM", "XGBoost", "RandomForest"] if task_type == "classification" else ["LightGBMRegressor", "XGBoostRegressor", "RandomForestRegressor"]
            for model in ts_models:
                candidates.append(
                    self._candidate(
                        model,
                        "time_aware_pipeline",
                        0.91,
                        "Time-aware path: lagged tabular baseline with chronological validation.",
                    )
                )

        # Rule 1: Tree models -> no scaling needed
        n_features = profile.get("n_features", profile.get("n_cols", 1) - 1)
        if n_features < 100:
            models = (
                ["RandomForest", "ExtraTrees", "XGBoost", "LightGBM", "CatBoost"]
                if task_type == "classification"
                else ["RandomForestRegressor", "ExtraTreesRegressor", "XGBoostRegressor", "LightGBMRegressor", "CatBoostRegressor"]
            )
            for model in models:
                candidates.append({
                    "preprocessor": "tree_shape_focus" if not profile.get("high_cardinality_cols") else "categorical_signal_focus",
                    "model": model,
                    "confidence": 0.85,
                    "reason": "Tree model, no scaling needed"
                })

        # Rule 2: Imbalanced (>5:1) -> models with class_weight support
        if task_type == "classification" and profile.get("imbalance_ratio", 1.0) > 5:
            for model in ["XGBoost", "LightGBM", "RandomForest", "LogisticRegression"]:
                candidates.append({
                    "preprocessor": "categorical_signal_focus" if profile.get("high_cardinality_cols") else "auto_pipeline",
                    "model": model,
                    "confidence": 0.90,
                    "reason": f"Imbalance {profile['imbalance_ratio']:.1f}:1"
                })

        # Rule 3: Small dataset (<1000) -> simpler models
        if profile["n_rows"] < 1000:
            models = (
                ["RidgeClassifier", "KNeighbors", "GaussianNB"]
                if task_type == "classification"
                else ["Ridge", "KNeighborsRegressor", "GaussianProcessRegressor"]
            )
            for model in models:
                candidates.append({
                    "preprocessor": "outlier_robust",
                    "model": model,
                    "confidence": 0.80,
                    "reason": "Small data, avoid overfitting"
                })

        # Rule 4: High-dimensional (>50 features) -> dim reduction
        if n_features > 50:
            models = (
                ["LogisticRegression", "SVC", "MLPClassifier"]
                if task_type == "classification"
                else ["ElasticNet", "SVR", "MLPRegressor"]
            )
            for model in models:
                candidates.append({
                    "preprocessor": "dimension_control",
                    "model": model,
                    "confidence": 0.78,
                    "reason": "High-dim, PCA may help"
                })

        # Rule 5: Large dataset (>10k rows) -> fast boosting
        if profile["n_rows"] > 10000:
            models = (
                ["LightGBM", "HistGradientBoosting", "CatBoost"]
                if task_type == "classification"
                else ["LightGBMRegressor", "HistGradientBoostingRegressor", "CatBoostRegressor"]
            )
            for model in models:
                candidates.append({
                    "preprocessor": "tree_shape_focus" if not profile.get("high_cardinality_cols") else "categorical_signal_focus",
                    "model": model,
                    "confidence": 0.87,
                    "reason": "Large data, fast boosting"
                })

        # Rule 6: Moderate dataset -> ensemble-friendly models
        models = (
            ["BaggingClassifier", "ExtraTrees", "GradientBoosting"]
            if task_type == "classification"
            else ["BaggingRegressor", "ExtraTreesRegressor", "GradientBoostingRegressor"]
        )
        for model in models:
            candidates.append({
                "preprocessor": "tree_shape_focus" if model.lower().startswith(("bagging", "extratrees", "gradientboosting")) else "auto_pipeline",
                "model": model,
                "confidence": 0.70,
                "reason": "Ensemble diversity"
            })

        # Include fallback defaults just in case
        defaults = [
            ("LightGBM" if task_type == "classification" else "LightGBMRegressor", "auto_pipeline"),
            ("XGBoost" if task_type == "classification" else "XGBoostRegressor", "auto_pipeline"),
            ("HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor", "auto_pipeline"),
            ("RandomForest" if task_type == "classification" else "RandomForestRegressor", "auto_pipeline"),
            ("ExtraTrees" if task_type == "classification" else "ExtraTreesRegressor", "auto_pipeline"),
            ("LogisticRegression" if task_type == "classification" else "ElasticNet", "linear_signal_probe"),
            ("LinearSVC" if task_type == "classification" else "Ridge", "linear_signal_probe"),
        ]
        for model_name, preprocessor in defaults:
            candidates.append(self._candidate(model_name, preprocessor, 0.75, f"Default ranked candidate for {task_type}."))

        # Skills matching
        for skill in skills:
            normalized_model = self._normalize_model(skill.get("model", defaults[0][0]), task_type)
            candidates.append(
                self._candidate(
                    normalized_model,
                    ",".join(skill.get("preprocessing", [])) or "auto_pipeline",
                    0.8 + float(skill.get("confidence_boost", 0.0)),
                    skill.get("notes", "Skill-matched candidate."),
                    skill.get("hyperparams", {}),
                )
            )

        for event in plateau_escapes:
            for hypothesis in event.get("new_hypotheses", []):
                model_name = self._normalize_model(hypothesis.get("model", defaults[0][0]), task_type)
                candidates.append(
                    self._candidate(
                        model_name,
                        self._pick_search_preprocessor(hypothesis.get("preprocessing", []), time_series_profile),
                        0.88,
                        f"Plateau escape: {hypothesis.get('reason', 'Escape strategy generated a new hypothesis.')}",
                        hypothesis.get("hpo_space", {}),
                    )
                )

        # Inject HPO space if missing from the candidate but defined in registries
        for candidate in candidates:
            m_name = candidate["model"]
            if not candidate.get("hpo_space"):
                space = {}
                if task_type == "classification" and m_name in CLASSIFICATION_MODELS:
                    space = CLASSIFICATION_MODELS[m_name]["hpo_space"]
                elif task_type == "regression" and m_name in REGRESSION_MODELS:
                    space = REGRESSION_MODELS[m_name]["hpo_space"]
                candidate["hpo_space"] = space

        # Deduplicate candidates by (model, preprocessor)
        deduped: dict[tuple[str, str], dict[str, Any]] = {}
        for candidate in candidates:
            candidate = {
                **candidate,
                "preprocessor": self._adapt_preprocessor_for_model(
                    candidate.get("model", ""),
                    self._canonicalize_preprocessor(candidate.get("preprocessor", "auto_pipeline")),
                ),
            }
            if self._should_deprioritize(candidate, avoid_approaches):
                candidate = {**candidate, "confidence": round(max(0.2, candidate["confidence"] - 0.22), 4)}
            key = (candidate["model"], candidate["preprocessor"])
            existing = deduped.get(key)
            if existing is None or candidate["confidence"] > existing["confidence"]:
                deduped[key] = candidate

        # Sort by confidence descending, return top 15
        ordered = sorted(
            deduped.values(),
            key=lambda item: (
                item["reason"].startswith("Sherlock:"),
                item["reason"].startswith("Search lead:"),
                "Time-aware path" in item["reason"],
                item["model"] in {"LightGBM", "XGBoost", "HistGradientBoosting", "LightGBMRegressor", "XGBoostRegressor", "HistGradientBoostingRegressor"},
                item["confidence"],
            ),
            reverse=True,
        )
        if len(ordered) < 3:
            llm_reason = self._llm_supplement(profile)
            ordered.append(
                self._candidate(
                    defaults[0][0],
                    "auto_pipeline",
                    0.6,
                    llm_reason or "LLM augmentation unavailable; using fallback candidate.",
                )
            )
        return ordered[:15]

    def _normalize_kb_preprocessor(self, preprocessing_steps: list[str]) -> str:
        joined = " ".join(str(step).lower() for step in preprocessing_steps)
        if "catboost" in joined:
            return "native_categorical_boosting"
        if "target" in joined or "frequency" in joined or "count" in joined or "hash" in joined:
            return "categorical_signal_focus"
        if "pca" in joined:
            return "dimension_control"
        if "select" in joined:
            return "signal_selective"
        if "robust" in joined or "outlier" in joined:
            return "outlier_robust"
        return "auto_pipeline"

    def _candidate(
        self,
        model: str,
        preprocessor: str,
        confidence: float,
        reason: str,
        hpo_space: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "preprocessor": self._adapt_preprocessor_for_model(model, self._canonicalize_preprocessor(preprocessor)),
            "model": model,
            "hpo_space": hpo_space or {},
            "confidence": round(float(confidence), 4),
            "reason": reason,
        }

    def _llm_supplement(self, profile: dict[str, Any]) -> str | None:
        prompt = (
            "Suggest one concise AutoML hypothesis for a tabular dataset. "
            f"Profile: rows={profile['n_rows']}, cols={profile['n_cols']}, task={profile['task_type']}, "
            f"imbalance={profile['imbalance_ratio']:.2f}, high_cardinality={len(profile['high_cardinality_cols'])}."
        )
        try:
            response = self.ollama_client.generate_text(
                prompt=prompt,
                role=AgentModelRole.HYPOTHESIS_REASONING,
                caller_name="HypothesisOrchestrator.llm_supplement",
                preferred_model=self.model_name,
                temperature=0.2,
                max_tokens=256,
                request_timeout=10,
            )
            return response.text.strip()
        except Exception:
            return None

    def _normalize_model(self, model_name: str, task_type: str) -> str:
        if task_type == "classification":
            if model_name in {"Ridge", "ElasticNet", "RandomForestRegressor", "XGBoostRegressor", "LightGBMRegressor"}:
                return {
                    "Ridge": "LinearSVC",
                    "ElasticNet": "LogisticRegression",
                    "RandomForestRegressor": "RandomForest",
                    "XGBoostRegressor": "XGBoost",
                    "LightGBMRegressor": "LightGBM",
                }[model_name]
            return model_name
        if model_name in {"LinearSVC", "LogisticRegression", "RandomForest", "XGBoost", "LightGBM"}:
            return {
                "LinearSVC": "Ridge",
                "LogisticRegression": "ElasticNet",
                "RandomForest": "RandomForestRegressor",
                "XGBoost": "XGBoostRegressor",
                "LightGBM": "LightGBMRegressor",
            }[model_name]
        return model_name

    def _map_model_family(self, model_family: str, task_type: str, time_series_profile: dict[str, Any]) -> str | None:
        family = (model_family or "").lower()
        if task_type == "classification":
            mapping = {
                "gradient_boosting": "LightGBM",
                "lightgbm_ts": "LightGBM",
                "xgboost_ts": "XGBoost",
                "tree_ensemble": "RandomForest",
                "linear": "LogisticRegression",
                "linear_margin": "LinearSVC",
                "kernel": "SVC",
                "catboost": "CatBoost",
            }
        else:
            mapping = {
                "gradient_boosting": "LightGBMRegressor",
                "lightgbm_ts": "LightGBMRegressor",
                "xgboost_ts": "XGBoostRegressor",
                "tree_ensemble": "RandomForestRegressor",
                "linear": "Ridge",
                "kernel": "SVR",
                "catboost": "CatBoostRegressor",
            }
        if family in mapping:
            return mapping[family]
        normalized = self._normalize_model(model_family, task_type)
        registries = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
        if normalized in registries:
            return normalized
        if time_series_profile.get("is_time_series") and family == "random_forest_ts":
            return "RandomForest" if task_type == "classification" else "RandomForestRegressor"
        return None

    def _pick_sherlock_preprocessor(
        self,
        preprocessing_hypotheses: list[dict[str, Any]],
        feature_hypotheses: list[dict[str, Any]],
        time_series_profile: dict[str, Any],
    ) -> str:
        text = " ".join(item.get("name", "").lower() for item in preprocessing_hypotheses + feature_hypotheses)
        if time_series_profile.get("is_time_series"):
            return "time_aware_pipeline"
        if "neural" in text or "quantile" in text:
            return "distribution_normalized"
        if "catboost" in text or "native categorical" in text:
            return "native_categorical_boosting"
        if "target" in text or "frequency" in text or "categorical" in text:
            return "categorical_signal_focus"
        if "pca" in text:
            return "dimension_control"
        if "selectkbest" in text or "feature selection" in text:
            return "signal_selective"
        if "robust" in text or "outlier" in text:
            return "outlier_robust"
        if "linear" in text or "scaled" in text:
            return "linear_signal_probe"
        return "auto_pipeline"

    def _pick_search_preprocessor(self, processing: list[str], time_series_profile: dict[str, Any]) -> str:
        text = " ".join(processing).lower()
        if time_series_profile.get("is_time_series"):
            return "time_aware_pipeline"
        if "catboost" in text or "native categorical" in text:
            return "native_categorical_boosting"
        if "target" in text or "frequency" in text or "hash" in text or "lag" in text or "calendar" in text:
            return "categorical_signal_focus"
        if "pca" in text:
            return "dimension_control"
        if "robust" in text or "outlier" in text:
            return "outlier_robust"
        return "auto_pipeline"

    def _canonicalize_preprocessor(self, preprocessor: str) -> str:
        if not preprocessor:
            return "auto_pipeline"
        if preprocessor in PREPROCESSING_STRATEGIES:
            return preprocessor
        return LEGACY_PREPROCESSOR_ALIASES.get(preprocessor, "auto_pipeline")

    def _adapt_preprocessor_for_model(self, model: str, preprocessor: str) -> str:
        if "catboost" in model.lower():
            return "native_categorical_boosting"
        return preprocessor

    def _should_deprioritize(self, candidate: dict[str, Any], avoid_approaches: set[str]) -> bool:
        model_name = candidate.get("model", "").lower()
        preprocessor = candidate.get("preprocessor", "").lower()
        if "random split" in avoid_approaches and candidate.get("reason", "").lower().startswith("default ranked"):
            return True
        if "accuracy_only_optimization" in avoid_approaches and model_name in {"linearsvc", "ridgeclassifier"}:
            return True
        if "trusting_high_scores_without_leakage_review" in avoid_approaches and preprocessor in {"categorical_signal_focus", "native_categorical_boosting"}:
            return True
        return False
