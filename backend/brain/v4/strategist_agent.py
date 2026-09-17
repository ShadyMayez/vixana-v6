"""StrategistAgent — The Senior ML Engineer.

Reviews baseline results + Sherlock clues and creates an experiment plan.
This is where the LLM earns its keep: reasoning about SPECIFIC data
patterns and SPECIFIC errors to propose TARGETED experiments.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from backend.brain.v4.experiment import (
    Experiment,
    ExperimentResult,
    ExperimentSource,
)
from backend.brain.v4.capability_brief import build_agent_capability_brief
from backend.brain.v4.experiment_templates import get_template
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v4.template_selector import TemplateSelectionResult
from backend.brain.v4.execution_compiler import ExecutionCompiler

logger = logging.getLogger(__name__)
STRUCTURED_REASONING_TIMEOUT = (10.0, 45.0)
STRUCTURED_REASONING_MAX_TOKENS = 768

STRATEGIST_SYSTEM = """You are a senior ML engineer planning experiments for a tabular dataset.
You have just seen the baseline results — untuned models fitted to the data.
Your job is to propose the TOP 4 most impactful experiments to try, ordered by expected lift.

Rules:
1. CHEAP experiments first (feature selection, better encoding) before EXPENSIVE ones (neural nets, ensembles).
2. Every experiment must address a SPECIFIC weakness you see in the baseline diagnostics.
3. Never propose something the baseline already does well.
4. If class imbalance is an issue, address it FIRST — nothing else matters until recall is reasonable.
5. If overfitting gap > 0.05, address regularization before adding more features.
6. Think like a Kaggle grandmaster: what would they try FIRST on this data?
7. ONLY use models from this list: {available_models}
8. Try NOVEL combinations of models × preprocessing that aren't obvious.
9. Consider advanced preprocessing: knn_impute_tree, iterative_impute_linear, polynomial_interaction_tree.
10. Consider advanced balancing: smote, adasyn, class_weight.
11. Return compact JSON only. No markdown, no prose, no code fences."""

STRATEGIST_SCHEMA = {
    "reasoning": "str — your step-by-step analysis of the baseline results",
    "experiments": "list[dict] — ordered list of experiments to try",
    "do_not_try": "list[str] — approaches that would waste time on this data",
}

TEMPLATE_RANKER_SYSTEM = """You are a senior ML engineer ranking deterministic experiment templates for a tabular dataset.
You do not invent new preprocessing pipelines.
You only rank the eligible template IDs that are already available.

Rules:
1. Prefer the most evidence-backed template first.
2. Use dataset weaknesses and baseline gaps, not generic model popularity.
3. Do not propose template IDs outside the allowed list.
4. Keep HPO bounded and cheap-to-moderate.
5. Return compact JSON only. No markdown, no prose, no code fences."""

TEMPLATE_RANKER_SCHEMA = {
    "reasoning": "str — short analysis of why the ranking fits the current data",
    "ranked_templates": "list[dict] — ordered list of eligible template ids with bounded overrides",
    "do_not_try": "list[str] — blocked or low-value template ids",
}


def _get_available_models(task_type: str) -> list[str]:
    """Get list of actually-installed model names."""
    try:
        from backend.agents import CLASSIFICATION_MODELS, REGRESSION_MODELS
        registry = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
        return [name for name, cls in registry.items() if cls is not None]
    except ImportError:
        return ["RandomForest", "HistGradientBoosting", "LogisticRegression", "ExtraTrees"]


class StrategistAgent:
    """Plans experiment queue from baseline results + data profile."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain or OllamaBrain()

    def plan(
        self,
        *,
        profile: dict[str, Any],
        clues: dict[str, Any],
        deduction: dict[str, Any],
        baseline_results: list[ExperimentResult],
        memory_hints: list[dict[str, Any]] | None = None,
        template_selection: TemplateSelectionResult | None = None,
        skill_hints: list[dict[str, Any]] | None = None,
        kb_hints: list[dict[str, Any]] | None = None,
    ) -> list[Experiment]:
        """Create an experiment plan from baseline diagnostics."""
        task_type = profile.get("task_type", "classification")
        available = _get_available_models(task_type)
        capability_brief = build_agent_capability_brief(
            skill_hints=skill_hints or (template_selection.skill_hints if template_selection is not None else []),
            kb_hints=kb_hints or (template_selection.kb_hints if template_selection is not None else []),
        )
        if task_type == "classification" and template_selection is not None and template_selection.eligible_templates:
            ranked = self._plan_from_templates(
                profile=profile,
                clues=clues,
                deduction=deduction,
                baseline_results=baseline_results,
                template_selection=template_selection,
                available_models=available,
                capability_brief=capability_brief.to_dict(),
            )
            if ranked:
                return ranked

        # Build context for the LLM
        best_baseline = max(baseline_results, key=lambda r: r.score) if baseline_results else None
        baseline_summary = self._summarize_baselines(baseline_results)

        system_prompt = STRATEGIST_SYSTEM.replace("{available_models}", ", ".join(available))

        prompt = (
            f"## Dataset Profile\n"
            f"- Rows: {profile.get('n_rows', '?')}, Columns: {profile.get('n_cols', '?')}\n"
            f"- Task: {task_type}\n"
            f"- Imbalance ratio: {profile.get('imbalance_ratio', 1.0):.1f}:1\n"
            f"- Missing data: {profile.get('missing_pct_summary', 'unknown')}\n"
            f"- High cardinality columns: {profile.get('high_cardinality_cols', [])}\n"
            f"\n## Available Models\n{', '.join(available)}\n"
            f"\n## Sherlock Analysis\n"
            f"- Data nature: {deduction.get('data_nature', 'unknown')}\n"
            f"- Key pathologies: {deduction.get('data_pathologies', [])}\n"
            f"- Recommended approach: {deduction.get('best_approach', 'unknown')}\n"
            f"- Approaches to avoid: {deduction.get('approaches_to_avoid', [])}\n"
            f"\n## Baseline Results\n{baseline_summary}\n"
            f"\n## Capability Brief\n{json.dumps(capability_brief.to_dict(), default=str)}\n"
        )

        if memory_hints:
            prompt += (
                f"\n## Memory (what worked on similar data before)\n"
                f"{json.dumps(memory_hints[:3], default=str, indent=2)}\n"
            )

        prompt += (
            "\nReturn a single compact JSON object only.\n"
            "Do not wrap the result in markdown or commentary.\n"
            "Keep strings short and direct.\n"
            "\nPropose exactly 4 experiments. For each, specify:\n"
            '- "name": short identifier\n'
            f'- "model": MUST be one of: {", ".join(available[:10])}\n'
            '- "feature_strategy": one of pass_through, boruta, interaction_terms, physics, target_encode_categoricals, pca, knn_impute\n'
            '- "preprocessing": one of auto, robust, quantile, none, count_safe_tree, linear_safe, knn_impute_tree, iterative_impute_linear, polynomial_interaction_tree\n'
            '- "balancing": one of none, smote, class_weight, adasyn\n'
            '- "hpo_trials": number of HPO trials (10-40)\n'
            '- "reason": why this experiment addresses a specific baseline weakness\n'
            '- "expected_lift": estimated accuracy improvement (e.g. "+0.03 to +0.06")\n'
        )

        llm_result = self.brain.reason(
            system=system_prompt,
            prompt=prompt,
            response_schema=STRATEGIST_SCHEMA,
            temperature=0.3,
            max_tokens=STRUCTURED_REASONING_MAX_TOKENS,
            request_timeout=STRUCTURED_REASONING_TIMEOUT,
        )

        experiments = self._parse_experiments(llm_result, best_baseline, task_type)

        # Always ensure we have experiments — add deterministic fallbacks
        if len(experiments) < 2:
            experiments.extend(self._deterministic_experiments(profile, baseline_results))

        experiments = self._inject_v1_style_logistic_experiment(profile, baseline_results, experiments)

        # If baseline is stalling (<2% improvement possible), inject creative exploration
        best_score = max((r.score for r in baseline_results if r.score > 0), default=0.0)
        target_score = float(profile.get("target_score", 0.85))
        if best_score < target_score - 0.02:
            creative = self._creative_exploration_experiments(profile, baseline_results, experiments)
            # Insert creative experiments after the first 2 strategist ones
            if creative:
                experiments = experiments[:2] + creative[:2] + experiments[2:]

        return experiments[:8]  # Cap at 8 to allow more diversity

    def _plan_from_templates(
        self,
        *,
        profile: dict[str, Any],
        clues: dict[str, Any],
        deduction: dict[str, Any],
        baseline_results: list[ExperimentResult],
        template_selection: TemplateSelectionResult,
        available_models: list[str],
        capability_brief: dict[str, Any] | None = None,
    ) -> list[Experiment]:
        baseline_summary = self._summarize_baselines(baseline_results)
        
        # Build active beliefs from skill hints
        active_beliefs = {}
        if template_selection.skill_hints:
            for hint in template_selection.skill_hints:
                if isinstance(hint, dict) and hint.get("name"):
                    active_beliefs[hint["name"]] = True

        # Compile candidates using ExecutionCompiler
        compiler = ExecutionCompiler()
        compiled_experiments = compiler.compile_candidates(
            clues=clues,
            active_beliefs=active_beliefs,
            task_type=profile.get("task_type", "classification")
        )

        eligible = []
        allowed_templates = []
        for exp in compiled_experiments:
            template_id = exp.template_id
            template = get_template(template_id)
            if template is None:
                continue
            eligible.append(
                {
                    "template_id": template_id,
                    "model_name": template.model_name,
                    "preprocessing_branch": template.preprocessing_branch,
                    "priority": exp.priority,
                    "reason": exp.reason,
                }
            )
            allowed_templates.append(template_id)

        # Update template selection eligible templates
        template_selection.eligible_templates = allowed_templates

        if not eligible:
            return self._experiments_from_template_order(template_selection.priority_order)

        # Inject top-priority evidence for the LLM so it doesn't ignore the first template
        top_eligible = eligible[:2] if eligible else []
        evidence_note = ""
        if top_eligible:
            top = top_eligible[0]
            evidence_note = (
                f"\n## IMPORTANT: Pre-Validated Evidence\n"
                f"The execution compiler (using Optuna cross-validation evidence) strongly recommends:\n"
                f"  1st priority: template_id='{top['template_id']}' (model: {top['model_name']}, "
                f"preprocessing: {top['preprocessing_branch']}, priority score: {top['priority']:.2f})\n"
                f"This template was pre-validated and should appear FIRST in your ranked_templates unless "
                f"there is a strong dataset-specific reason to override. Only override if the dataset "
                f"profile strongly contradicts it.\n"
            )

        prompt = (
            f"## Dataset Profile\n"
            f"- Rows: {profile.get('n_rows', '?')}, Columns: {profile.get('n_cols', '?')}\n"
            f"- Task subtype: {profile.get('task_subtype', 'classification')}\n"
            f"- Imbalance ratio: {profile.get('imbalance_ratio', 1.0):.1f}:1\n"
            f"- High-cardinality columns: {profile.get('high_cardinality_cols', [])}\n"
            f"\n## Sherlock Guidance\n"
            f"- Key pathologies: {deduction.get('data_pathologies', [])}\n"
            f"- Recommended approach: {deduction.get('best_approach', 'unknown')}\n"
            f"\n## Baseline Results\n{baseline_summary}\n"
            f"\n## Eligible Templates\n{json.dumps(eligible, default=str)}\n"
            f"\n## Blocked Templates\n{json.dumps(template_selection.blocked_templates, default=str)}\n"
            f"\n## Skill Hints\n{json.dumps(template_selection.skill_hints[:4], default=str)}\n"
            f"\n## Knowledge Hints\n{json.dumps(template_selection.kb_hints[:4], default=str)}\n"
            f"\n## Capability Brief\n{json.dumps(capability_brief or {}, default=str)}\n"
            f"{evidence_note}"
            "\nReturn a compact JSON object with:\n"
            '- "ranked_templates": ordered list of up to 4 items\n'
            '- each item must contain "template_id"\n'
            '- optional "reason"\n'
            '- optional "hpo_trials" between 10 and 40\n'
            '- optional "balancing" from none, class_weight, smote\n'
        )


        try:
            llm_result = self.brain.reason(
                system=TEMPLATE_RANKER_SYSTEM,
                prompt=prompt,
                response_schema=TEMPLATE_RANKER_SCHEMA,
                temperature=0.2,
                max_tokens=STRUCTURED_REASONING_MAX_TOKENS,
                request_timeout=STRUCTURED_REASONING_TIMEOUT,
            )
            experiments = self._parse_ranked_templates(llm_result, template_selection, available_models)
            if experiments:
                return experiments
        except Exception as exc:
            logger.warning("LLM template ranking failed: %s. Falling back to deterministic execution compiler order.", exc)

        return self._experiments_from_template_order(template_selection.priority_order)

    def _summarize_baselines(self, results: list[ExperimentResult]) -> str:
        """Create a concise summary of baseline results for the LLM."""
        lines = []
        for r in results:
            if r.score <= 0:
                lines.append(f"- {r.model_name}: FAILED ({r.error_message})")
                continue

            line = f"- {r.model_name}: {r.score:.4f}"
            if r.overfitting_gap > 0.02:
                line += f" (OVERFITTING: train-val gap = {r.overfitting_gap:.3f})"
            if r.cv_std > 0.03:
                line += f" (HIGH VARIANCE: CV std = {r.cv_std:.3f})"

            # Class-level diagnostics
            if r.class_scores:
                weak_classes = [
                    f"class {k} recall={v['recall']:.2f}"
                    for k, v in r.class_scores.items()
                    if isinstance(v, dict) and v.get("recall", 1.0) < 0.5
                ]
                if weak_classes:
                    line += f" — WEAK: {', '.join(weak_classes)}"

            lines.append(line)

            # Top features
            if r.feature_importances:
                top5 = list(r.feature_importances.items())[:5]
                lines.append(
                    f"  Top features: {', '.join(f'{k}={v:.4f}' for k, v in top5)}"
                )

            # Error features
            if r.top_error_features:
                lines.append(
                    f"  Error-correlated features: {', '.join(r.top_error_features[:5])}"
                )

        return "\n".join(lines)

    def _parse_experiments(
        self,
        llm_result: dict[str, Any],
        best_baseline: ExperimentResult | None,
        task_type: str = "classification",
    ) -> list[Experiment]:
        """Parse LLM response into Experiment objects."""
        experiments: list[Experiment] = []
        raw_experiments = llm_result.get("experiments", [])
        available = set(_get_available_models(task_type))

        if not isinstance(raw_experiments, list):
            return experiments

        for i, raw in enumerate(raw_experiments):
            if not isinstance(raw, dict):
                continue

            try:
                model_name = self._normalize_model(
                    str(raw.get("model", "HistGradientBoosting")), task_type
                )
                # Skip if model is not available
                if model_name not in available:
                    logger.warning(
                        "Strategist proposed unavailable model '%s', skipping", model_name
                    )
                    continue

                exp = Experiment(
                    name=str(raw.get("name", f"strategist_exp_{i+1}")),
                    model_name=model_name,
                    reason=str(raw.get("reason", "LLM-proposed experiment")),
                    source=ExperimentSource.STRATEGIST,
                    priority=0.9 - (i * 0.1),  # First experiment gets highest priority
                    feature_strategy=str(raw.get("feature_strategy", "pass_through")),
                    preprocessing=str(raw.get("preprocessing", "auto")),
                    balancing=str(raw.get("balancing", "none")),
                    hpo_trials=min(40, max(5, int(raw.get("hpo_trials", 20)))),
                    hpo_timeout_seconds=120,
                )
                experiments.append(exp)
            except Exception as exc:
                logger.warning("Failed to parse experiment %d: %s", i, exc)

        return experiments

    def _parse_ranked_templates(
        self,
        llm_result: dict[str, Any],
        template_selection: TemplateSelectionResult,
        available_models: list[str],
    ) -> list[Experiment]:
        experiments: list[Experiment] = []
        allowed = set(template_selection.eligible_templates)
        available = set(available_models)
        raw_ranked = llm_result.get("ranked_templates", [])
        if not isinstance(raw_ranked, list):
            return experiments

        for index, raw in enumerate(raw_ranked):
            if not isinstance(raw, dict):
                continue
            template_id = str(raw.get("template_id", "")).strip()
            if not template_id or template_id not in allowed:
                continue
            template = get_template(template_id)
            if template is None or template.model_name not in available:
                continue
            hpo_trials = min(40, max(10, int(raw.get("hpo_trials", template.default_hpo_trials))))
            balancing = str(raw.get("balancing", template.default_balancing or "none"))
            if balancing not in {"none", "class_weight", "smote", "adasyn"}:
                balancing = template.default_balancing or "none"
            experiments.append(
                Experiment(
                    name=f"{template_id}_ranked",
                    model_name=template.model_name,
                    reason=str(raw.get("reason", template_selection.reasons.get(template_id, template_id))),
                    source=ExperimentSource.STRATEGIST,
                    priority=0.95 - (index * 0.1),
                    feature_strategy=template.feature_strategy,
                    preprocessing=template.preprocessing_branch,
                    preprocessing_branch=template.preprocessing_branch,
                    balancing=balancing,
                    hpo_trials=hpo_trials,
                    hpo_timeout_seconds=150,
                    template_id=template_id,
                )
            )
        return experiments

    def _experiments_from_template_order(self, template_order: list[str]) -> list[Experiment]:
        experiments: list[Experiment] = []
        for index, template_id in enumerate(template_order[:4]):
            template = get_template(template_id)
            if template is None:
                continue
            experiments.append(
                Experiment(
                    name=f"{template_id}_deterministic",
                    model_name=template.model_name,
                    reason=f"Deterministic selector priority for {template_id}",
                    source=ExperimentSource.STRATEGIST,
                    priority=0.95 - (index * 0.1),
                    feature_strategy=template.feature_strategy,
                    preprocessing=template.preprocessing_branch,
                    preprocessing_branch=template.preprocessing_branch,
                    balancing=template.default_balancing,
                    hpo_trials=template.default_hpo_trials,
                    hpo_timeout_seconds=150,
                    template_id=template_id,
                )
            )
        return experiments

    def _normalize_model(self, model: str, task_type: str = "classification") -> str:
        """Normalize model name to match Vixana's registry."""
        # Common aliases for classification
        clf_aliases = {
            "xgboost": "XGBoost",
            "lightgbm": "LightGBM",
            "catboost": "CatBoost",
            "randomforest": "RandomForest",
            "random_forest": "RandomForest",
            "histgbm": "HistGradientBoosting",
            "histgradientboosting": "HistGradientBoosting",
            "hist_gradient_boosting": "HistGradientBoosting",
            "logistic": "LogisticRegression",
            "logisticregression": "LogisticRegression",
            "extratrees": "ExtraTrees",
            "svc": "SVC",
            "kneighbors": "KNeighbors",
            "kneighborsclassifier": "KNeighborsClassifier",
            "adaboost": "AdaBoost",
            "gradientboosting": "GradientBoosting",
            "mlp": "MLPClassifier",
            "mlpclassifier": "MLPClassifier",
            "ridge": "RidgeClassifier",
            "ridgeclassifier": "RidgeClassifier",
            "gaussiannb": "GaussianNB",
        }
        # Regression aliases
        reg_aliases = {
            "xgboost": "XGBoostRegressor",
            "lightgbm": "LightGBMRegressor",
            "catboost": "CatBoostRegressor",
            "randomforest": "RandomForestRegressor",
            "random_forest": "RandomForestRegressor",
            "histgbm": "HistGradientBoostingRegressor",
            "histgradientboosting": "HistGradientBoostingRegressor",
            "hist_gradient_boosting": "HistGradientBoostingRegressor",
            "extratrees": "ExtraTreesRegressor",
            "ridge": "Ridge",
            "elasticnet": "ElasticNet",
            "adaboost": "AdaBoostRegressor",
            "gradientboosting": "GradientBoostingRegressor",
            "mlp": "MLPRegressor",
            "mlpregressor": "MLPRegressor",
            "svr": "SVR",
        }

        aliases = reg_aliases if task_type == "regression" else clf_aliases
        normalized = model.lower().replace(" ", "").replace("-", "")
        return aliases.get(normalized, model)

    def _deterministic_experiments(
        self,
        profile: dict[str, Any],
        baseline_results: list[ExperimentResult],
    ) -> list[Experiment]:
        """Fallback experiments when LLM fails or returns too few.

        Only proposes models that are actually available.
        """
        experiments: list[Experiment] = []
        task_type = profile.get("task_type", "classification")
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        available = set(_get_available_models(task_type))

        # Prioritized list of models to try (ordered by typical performance)
        if task_type == "classification":
            candidates = [
                ("CatBoost", "CatBoost handles categories natively and regularizes exceptionally well"),
                ("XGBoost", "XGBoost with histogram tree method for fast, regularized ensemble learning"),
                ("LightGBM", "LightGBM leaf-wise tree growth with high accuracy and speed"),
                ("LogisticRegression", "V1-style regularized logistic regression with class balancing"),
                ("HistGradientBoosting", "Tuned HistGBM with proper HPO typically beats untuned baselines"),
                ("GradientBoosting", "GradientBoosting with tuned depth and learning rate"),
                ("ExtraTrees", "ExtraTrees with more estimators for diverse splits"),
                ("RandomForest", "Tuned RandomForest with optimized max_depth"),
                ("AdaBoost", "AdaBoost with tuned learning rate and n_estimators"),
                ("MLPClassifier", "Neural network for non-linear decision boundaries"),
            ]
        else:
            candidates = [
                ("CatBoostRegressor", "CatBoost handles categories natively and regularizes exceptionally well for regression"),
                ("XGBoostRegressor", "XGBoost with histogram tree method for fast, regularized regression"),
                ("LightGBMRegressor", "LightGBM leaf-wise tree growth for high accuracy regression"),
                ("HistGradientBoostingRegressor", "Tuned HistGBM for regression"),
                ("GradientBoostingRegressor", "GradientBoosting with tuned hyperparams"),
                ("ExtraTreesRegressor", "ExtraTrees for diverse regression splits"),
                ("RandomForestRegressor", "Tuned RandomForest regressor"),
                ("Ridge", "Ridge regression with optimized alpha"),
            ]

        tried_models = {r.model_name for r in baseline_results if r.score > 0}

        for model_name, reason in candidates:
            if model_name not in available:
                continue
            if model_name in tried_models and model_name != "LogisticRegression":
                continue

            balancing = "class_weight" if imbalance > 3 and task_type == "classification" else "none"
            if model_name == "LogisticRegression":
                balancing = "class_weight" if task_type == "classification" else "none"
            experiments.append(Experiment(
                name=f"tuned_{model_name.lower()}",
                model_name=model_name,
                reason=reason,
                source=ExperimentSource.STRATEGIST,
                priority=0.85 - (len(experiments) * 0.05),
                hpo_trials=25,
                balancing=balancing,
            ))

            if len(experiments) >= 4:
                break

        return experiments

    def _inject_v1_style_logistic_experiment(
        self,
        profile: dict[str, Any],
        baseline_results: list[ExperimentResult],
        experiments: list[Experiment],
    ) -> list[Experiment]:
        task_type = profile.get("task_type", "classification")
        if task_type != "classification":
            return experiments

        available = set(_get_available_models(task_type))
        if "LogisticRegression" not in available:
            return experiments

        if any(exp.model_name == "LogisticRegression" for exp in experiments):
            return experiments

        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        missing_pct = profile.get("missing_pct_summary", "")
        reason = "V1-style regularized linear baseline for this tabular classification problem"
        if imbalance > 1.2:
            reason += " with class balancing for the minority class"
        if missing_pct and missing_pct != "no missing data":
            reason += " and robust handling of missingness"

        logistic = Experiment(
            name="v1_style_logistic_regression",
            model_name="LogisticRegression",
            reason=reason,
            source=ExperimentSource.STRATEGIST,
            priority=0.99,
            preprocessing="auto",
            balancing="class_weight",
            hpo_trials=35,
            hpo_timeout_seconds=150,
        )
        return [logistic, *experiments]

    def _creative_exploration_experiments(
        self,
        profile: dict[str, Any],
        baseline_results: list[ExperimentResult],
        existing_experiments: list[Experiment],
    ) -> list[Experiment]:
        """Generate novel model × preprocessing × balancing combinations.

        This is the 'look for new ways not in its knowledge' mode.
        It systematically explores combinations that the predefined
        templates don't cover.
        """
        task_type = profile.get("task_type", "classification")
        available = set(_get_available_models(task_type))
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        missing_pct = profile.get("missing_pct_summary", "")
        has_missing = missing_pct and missing_pct != "no missing data"

        tried_models = {r.model_name for r in baseline_results if r.score > 0}
        existing_combos = {
            (exp.model_name, getattr(exp, "preprocessing_branch", "auto"))
            for exp in existing_experiments
        }

        # Novel preprocessing branches to explore
        novel_branches = {
            "tree": ["knn_impute_tree", "polynomial_interaction_tree", "count_safe_tree", "missingness_frequency_tree"],
            "linear": ["iterative_impute_linear", "linear_safe", "robust_linear_safe"],
        }

        # Novel model × preprocessing combos (ordered by expected value)
        candidate_combos: list[tuple[str, str, str, str]] = []

        # High-performance trees with novel preprocessing
        for model in ["XGBoost", "LightGBM", "CatBoost", "HistGradientBoosting", "GradientBoosting"]:
            if model not in available:
                continue
            for branch in novel_branches["tree"]:
                if (model, branch) not in existing_combos:
                    reason = f"Creative: {model} with {branch} (novel preprocessing combination)"
                    balancing = "class_weight" if imbalance > 2.0 else "none"
                    candidate_combos.append((model, branch, balancing, reason))

        # Distance/kernel-based models with advanced imputation
        for model in ["KNeighborsClassifier", "SVC", "MLPClassifier"]:
            if model not in available:
                continue
            for branch in novel_branches["linear"]:
                if (model, branch) not in existing_combos:
                    reason = f"Creative: {model} with {branch} (novel linear combination)"
                    candidate_combos.append((model, branch, "none", reason))

        # SMOTE variants for imbalanced data
        if imbalance > 1.5:
            for model in ["RandomForest", "XGBoost", "GradientBoosting"]:
                if model not in available:
                    continue
                combo = (model, "count_safe_tree")
                smote_reason = f"Creative: {model} + SMOTE balancing for {imbalance:.1f}:1 imbalance"
                candidate_combos.append((model, "count_safe_tree", "smote", smote_reason))

        experiments: list[Experiment] = []
        for model_name, branch, balancing, reason in candidate_combos:
            if len(experiments) >= 3:  # Cap creative experiments
                break
            experiments.append(Experiment(
                name=f"creative_{model_name.lower()}_{branch[:12]}",
                model_name=model_name,
                reason=reason,
                source=ExperimentSource.STRATEGIST,
                priority=0.80 - (len(experiments) * 0.05),
                feature_strategy="pass_through",
                preprocessing=branch,
                preprocessing_branch=branch,
                balancing=balancing,
                hpo_trials=30,
                hpo_timeout_seconds=180,
            ))

        if experiments:
            logger.info(
                "Creative exploration: generated %d novel experiments",
                len(experiments),
            )
        return experiments
