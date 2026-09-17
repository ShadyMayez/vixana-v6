from __future__ import annotations

from backend.brain.v4.adapt_agent import AdaptAgent
from backend.brain.v4.analyst_agent import AnalystAgent
from backend.brain.v4.capability_brief import build_agent_capability_brief
from backend.brain.v4.experiment import ExperimentResult
from backend.brain.v4.experiment import ExperimentAnalysis
from backend.brain.v4.escalation_agent import EscalationAgent
from backend.brain.v4.strategist_agent import StrategistAgent
from backend.brain.v4.template_selector import TemplateSelectionResult, select_experiment_templates


def _dependency_report(*, catboost_installed: bool = False) -> dict[str, object]:
    return {
        "dependency_needs": [
            {"package_name": "catboost", "installed": catboost_installed},
            {"package_name": "category_encoders", "installed": False},
        ]
    }


def test_template_selector_unlocks_high_cardinality_stage2_templates() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School", "Position"],
            "imbalance_ratio": 1.8,
        },
        clues={"high_cardinality_cols": ["School", "Position"]},
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness={
            "context": {"current_anchor": {"model_name": "LogisticRegression"}},
            "failure_mode_summary": [{"failure_mode": "high-cardinality mishandled"}],
            "skill_recommendations": [{"skill_id": "threshold_tuning_required_for_f1"}],
        },
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[{"name": "high_cardinality_categoricals", "notes": "Prefer target encoding"}],
        kb_hints=[{"id": "target_encoding"}],
    )

    assert "stage2_logreg_target_encoder_safe" in selection.eligible_templates
    assert "stage2_histgbm_native_categorical_hpo" in selection.eligible_templates
    assert selection.blocked_templates["stage2_catboost_native_if_available"].startswith("model CatBoost")
    assert selection.priority_order[0] in {
        "stage2_logreg_target_encoder_safe",
        "stage2_histgbm_native_categorical_hpo",
    }


def test_template_selector_uses_structured_skill_and_kb_hints_to_prioritize_target_encoding() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School", "Position", "Agent", "Team"],
            "imbalance_ratio": 1.8,
        },
        clues={"high_cardinality_cols": ["School", "Position", "Agent", "Team"]},
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness={
            "context": {"current_anchor": {"model_name": "LogisticRegression"}},
            "failure_mode_summary": [{"failure_mode": "high-cardinality mishandled"}],
            "skill_recommendations": [],
        },
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[
            {
                "name": "high_cardinality_categoricals",
                "recommended_preprocessing": ["TargetEncoder"],
                "recommended_model": "LightGBM",
                "mapped_tools": ["CategoricalEncodingDecisionTool"],
                "notes": "Prefer target encoding.",
            }
        ],
        kb_hints=[
            {"id": "target_encoding", "kind": "processing_registry"},
            {"id": "physics_math", "kind": "knowledge_base", "sports_combine_signals": True},
        ],
    )

    assert selection.priority_order[0] == "stage2_logreg_target_encoder_safe"


def test_template_selector_prioritizes_domain_first_templates_for_sports_combine() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School", "Position"],
            "imbalance_ratio": 1.8,
            "sports_combine_signals": True,
            "weak_accuracy_detected": True,
        },
        clues={
            "high_cardinality_cols": ["School", "Position"],
            "sports_combine_signals": True,
        },
        deduction={"data_pathologies": ["high-cardinality categorical features", "material_missingness"]},
        awareness={
            "context": {"current_anchor": {"model_name": "LogisticRegression"}},
            "failure_mode_summary": [{"failure_mode": "plateau below target"}],
            "skill_recommendations": [],
        },
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[],
        kb_hints=[{"id": "physics_math", "kind": "knowledge_base", "sports_combine_signals": True}],
    )

    assert selection.priority_order[0] in {
        "stage2_logreg_position_relative_domain_hpo",
        "stage2_rf_position_missingness_strategy_hpo",
    }


def test_template_selector_blocks_missing_dependency_without_blocking_run() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School"],
        },
        clues={"high_cardinality_cols": ["School"]},
        deduction={},
        awareness={},
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest", "CatBoost"],
    )

    assert "stage2_logreg_target_encoder_safe" in selection.eligible_templates
    assert selection.blocked_templates["stage2_catboost_native_if_available"] == "missing optional dependency: catboost"
    assert selection.dependency_gaps["stage2_catboost_native_if_available"] == ["catboost"]


def test_template_selector_prefers_untried_processing_pivots_when_accuracy_is_weak() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School", "Position"],
            "imbalance_ratio": 1.6,
            "current_best_score": 0.71,
            "baseline_score": 0.70,
            "weak_accuracy_detected": True,
            "preprocessing_pivot_needed": True,
            "tried_templates": ["stage2_logreg_target_encoder_safe", "stage2_histgbm_native_categorical_hpo"],
            "tried_preprocessing_branches": ["target_encoder_linear_safe", "native_categorical_hgb"],
        },
        clues={"high_cardinality_cols": ["School", "Position"]},
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness={
            "context": {"current_anchor": {"model_name": "LogisticRegression"}},
            "failure_mode_summary": [{"failure_mode": "plateau below target"}],
            "skill_recommendations": [],
        },
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[
            {
                "name": "weak_accuracy_preprocessing_recovery",
                "recommended_processing_families": [
                    "robust_linear_safe",
                    "quantile_target_encoder_linear_safe",
                    "ordinal_frequency_tree",
                ],
                "starter_templates": [
                    "stage2_logreg_quantile_target_encoder_safe",
                    "stage2_rf_ordinal_frequency_hpo",
                ],
                "coding_skills": ["preprocessing_family_pivoting"],
            }
        ],
        kb_hints=[
            {"id": "quantile_transformer", "kind": "processing_registry"},
            {"id": "frequency_encoding", "kind": "processing_registry"},
        ],
    )

    assert selection.priority_order[0] in {
        "stage2_logreg_quantile_target_encoder_safe",
        "stage2_rf_ordinal_frequency_hpo",
    }
    assert "stage2_logreg_robust_linear_safe" in selection.eligible_templates


def test_template_selector_penalizes_repeatedly_weak_preprocessing_branch() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School", "Position"],
            "imbalance_ratio": 1.6,
            "weak_accuracy_detected": True,
            "preprocessing_pivot_needed": True,
            "tried_templates": ["stage2_logreg_target_encoder_safe"],
            "tried_preprocessing_branches": ["target_encoder_linear_safe", "count_safe_tree"],
            "weak_preprocessing_branches": ["count_safe_tree"],
            "promising_preprocessing_branches": ["target_encoder_linear_safe"],
            "preprocessing_branch_summary": {
                "count_safe_tree": {
                    "run_count": 3,
                    "improvement_count": 0,
                    "best_score": 0.68,
                },
                "target_encoder_linear_safe": {
                    "run_count": 2,
                    "improvement_count": 1,
                    "best_score": 0.76,
                },
            },
        },
        clues={"high_cardinality_cols": ["School", "Position"]},
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness={"failure_mode_summary": [{"failure_mode": "plateau below target"}]},
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[],
        kb_hints=[],
    )

    assert selection.priority_order.index("stage2_logreg_target_encoder_safe") < selection.priority_order.index("stage2_rf_count_safe_hpo")


def test_template_selector_can_promote_missingness_recovery_templates() -> None:
    selection = select_experiment_templates(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "high_cardinality_cols": ["School"],
            "imbalance_ratio": 1.6,
            "weak_accuracy_detected": True,
            "preprocessing_pivot_needed": True,
        },
        clues={"high_cardinality_cols": ["School"]},
        deduction={"data_pathologies": ["missingness and high-cardinality categorical features"]},
        awareness={
            "failure_mode_summary": [{"failure_mode": "missingness untreated"}],
            "skill_recommendations": [{"skill_id": "missingness_indicator_before_complexity"}],
        },
        dependency_report=_dependency_report(catboost_installed=False),
        available_models=["LogisticRegression", "HistGradientBoosting", "RandomForest"],
        skill_hints=[
            {
                "recommended_processing_families": ["missingness_augmented_linear_safe", "missingness_frequency_tree"],
                "starter_templates": ["stage2_logreg_missingness_augmented_safe", "stage2_rf_missingness_frequency_hpo"],
                "coding_skills": ["missingness_signal_recovery"],
            }
        ],
        kb_hints=[{"id": "missingness_mechanism_strategy"}],
    )

    assert "stage2_logreg_missingness_augmented_safe" in selection.eligible_templates
    assert "stage2_rf_missingness_frequency_hpo" in selection.eligible_templates


def test_strategist_ranks_only_allowed_template_ids() -> None:
    class FakeBrain:
        def reason(self, **kwargs):
            return {
                "reasoning": "Prefer the target-encoder bake-off first.",
                "ranked_templates": [
                    {"template_id": "stage2_logreg_target_encoder_safe", "reason": "Best linear bake-off", "hpo_trials": 34},
                    {"template_id": "hallucinated_template", "reason": "Should be dropped"},
                    {"template_id": "stage2_histgbm_native_categorical_hpo", "reason": "Best tree fallback", "hpo_trials": 30},
                ],
                "do_not_try": [],
            }

    strategist = StrategistAgent(brain=FakeBrain())
    selection = TemplateSelectionResult(
        eligible_templates=[
            "stage2_logreg_target_encoder_safe",
            "stage2_histgbm_native_categorical_hpo",
        ],
        priority_order=[
            "stage2_logreg_target_encoder_safe",
            "stage2_histgbm_native_categorical_hpo",
        ],
        reasons={
            "stage2_logreg_target_encoder_safe": "Eligible high-cardinality target encoder path",
            "stage2_histgbm_native_categorical_hpo": "Eligible native categorical boosting path",
        },
    )
    experiments = strategist.plan(
        profile={
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "n_rows": 2000,
            "n_cols": 20,
            "imbalance_ratio": 1.4,
            "high_cardinality_cols": ["School"],
        },
        clues={"high_cardinality_cols": ["School"]},
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        baseline_results=[
            ExperimentResult(
                experiment_id="b1",
                experiment_name="baseline",
                model_name="LogisticRegression",
                score=0.74,
            )
        ],
        template_selection=selection,
    )

    assert [exp.template_id for exp in experiments] == [
        "stage2_logreg_target_encoder_safe",
        "stage2_histgbm_native_categorical_hpo",
    ]
    assert experiments[0].preprocessing_branch == "target_encoder_linear_safe"
    assert experiments[0].hpo_trials == 34


def test_strategist_uses_deterministic_template_order_when_ranker_fails() -> None:
    class FakeBrain:
        def reason(self, **kwargs):
            return {"reasoning": "", "ranked_templates": "bad payload", "do_not_try": []}

    strategist = StrategistAgent(brain=FakeBrain())
    selection = TemplateSelectionResult(
        eligible_templates=[
            "stage2_histgbm_native_categorical_hpo",
            "stage2_rf_count_safe_hpo",
        ],
        priority_order=[
            "stage2_histgbm_native_categorical_hpo",
            "stage2_rf_count_safe_hpo",
        ],
        reasons={},
    )

    experiments = strategist.plan(
        profile={"task_type": "classification", "task_subtype": "binary_classification"},
        clues={},
        deduction={},
        baseline_results=[],
        template_selection=selection,
    )

    assert [exp.template_id for exp in experiments] == [
        "stage2_histgbm_native_categorical_hpo",
        "stage2_rf_count_safe_hpo",
    ]


def test_strategist_uses_bounded_reasoning_budget_for_template_ranking() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {
                "reasoning": "Prefer target encoding first.",
                "ranked_templates": [
                    {"template_id": "stage2_logreg_target_encoder_safe", "reason": "Best linear bake-off"},
                ],
                "do_not_try": [],
            }

    strategist = StrategistAgent(brain=FakeBrain())
    selection = TemplateSelectionResult(
        eligible_templates=["stage2_logreg_target_encoder_safe"],
        priority_order=["stage2_logreg_target_encoder_safe"],
        reasons={"stage2_logreg_target_encoder_safe": "Eligible target encoding path"},
    )

    strategist.plan(
        profile={"task_type": "classification", "task_subtype": "binary_classification"},
        clues={},
        deduction={},
        baseline_results=[],
        template_selection=selection,
    )

    assert calls
    assert calls[0]["max_tokens"] == 768
    assert calls[0]["request_timeout"] == (10.0, 45.0)


def test_adapt_agent_uses_bounded_reasoning_budget() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {"experiments": [], "reasoning": "fallback"}

    agent = AdaptAgent(brain=FakeBrain())
    agent.propose(
        analysis=ExperimentAnalysis(
            experiment_id="exp1",
            diagnosis="Model underperformed due to feature representation issues.",
            improvement_source="none",
            remaining_gap="Need safer categorical handling.",
        ),
        current_best=ExperimentResult(
            experiment_id="best",
            experiment_name="best",
            model_name="LogisticRegression",
            score=0.78,
        ),
        profile={"task_type": "classification", "n_rows": 2781, "n_cols": 16, "imbalance_ratio": 1.6},
        tried_models=["LogisticRegression"],
    )

    assert calls
    assert calls[0]["max_tokens"] == 640
    assert calls[0]["request_timeout"] == (10.0, 40.0)


def test_analyst_agent_uses_bounded_reasoning_budget() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {
                "diagnosis": "fallback",
                "improvement_source": "fallback",
                "remaining_gap": "fallback",
                "key_insights": [],
                "overfitting": False,
                "underfitting": False,
                "class_imbalance_issue": False,
                "feature_noise_issue": False,
                "missing_data_issue": False,
                "suggested_experiments": [],
            }

    agent = AnalystAgent(brain=FakeBrain())
    agent.analyze(
        result=ExperimentResult(
            experiment_id="exp1",
            experiment_name="exp1",
            model_name="LogisticRegression",
            score=0.78,
        ),
        previous_best=None,
        profile={"n_rows": 2781, "n_cols": 16, "imbalance_ratio": 1.6},
        round_number=1,
    )

    assert calls
    assert calls[0]["max_tokens"] == 768
    assert calls[0]["request_timeout"] == (10.0, 40.0)


def test_escalation_agent_uses_bounded_reasoning_budget() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {"strategy": "fallback", "experiments": [], "reasoning": "fallback"}

    agent = EscalationAgent(brain=FakeBrain())
    agent.escalate(
        best_result=ExperimentResult(
            experiment_id="best",
            experiment_name="best",
            model_name="HistGradientBoosting",
            score=0.79,
        ),
        all_results=[
            ExperimentResult(
                experiment_id="best",
                experiment_name="best",
                model_name="HistGradientBoosting",
                score=0.79,
            )
        ],
        profile={"task_type": "classification", "n_rows": 2781, "n_cols": 16, "target_score": 0.9},
        escalation_count=0,
    )

    assert calls
    assert calls[0]["max_tokens"] == 768
    assert calls[0]["request_timeout"] == (10.0, 45.0)


def test_capability_brief_aggregates_skill_and_kb_hints() -> None:
    brief = build_agent_capability_brief(
        skill_hints=[
            {
                "recommended_processing_families": ["robust_linear_safe", "ordinal_frequency_tree"],
                "starter_templates": ["stage2_rf_ordinal_frequency_hpo"],
                "coding_skills": ["preprocessing_family_pivoting", "branch_cache_reuse"],
                "mapped_tools": ["TemplateSelectorTool"],
                "recommended_model": "HistGradientBoosting",
            },
            {
                "recommended_processing_families": ["robust_linear_safe"],
                "starter_templates": ["stage2_logreg_robust_linear_safe"],
                "coding_skills": ["branch_cache_reuse"],
                "mapped_tools": ["ValidationContractTool"],
                "recommended_model": "LogisticRegression",
            },
        ],
        kb_hints=[
            {"id": "target_encoding"},
            {"id": "frequency_encoding"},
        ],
    )

    payload = brief.to_dict()
    assert payload["processing_families"] == ["ordinal_frequency_tree", "robust_linear_safe"]
    assert payload["starter_templates"] == ["stage2_logreg_robust_linear_safe", "stage2_rf_ordinal_frequency_hpo"]
    assert payload["coding_skills"] == ["branch_cache_reuse", "preprocessing_family_pivoting"]
    assert payload["mapped_tools"] == ["TemplateSelectorTool", "ValidationContractTool"]
    assert payload["kb_ids"] == ["frequency_encoding", "target_encoding"]
    assert payload["recommended_models"] == ["HistGradientBoosting", "LogisticRegression"]


def test_strategist_template_prompt_includes_capability_brief() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {
                "reasoning": "Prefer the target-encoder bake-off first.",
                "ranked_templates": [
                    {"template_id": "stage2_logreg_target_encoder_safe", "reason": "Best linear bake-off"},
                ],
                "do_not_try": [],
            }

    strategist = StrategistAgent(brain=FakeBrain())
    selection = TemplateSelectionResult(
        eligible_templates=["stage2_logreg_target_encoder_safe"],
        priority_order=["stage2_logreg_target_encoder_safe"],
        reasons={"stage2_logreg_target_encoder_safe": "Eligible target encoding path"},
        skill_hints=[
            {
                "recommended_processing_families": ["robust_linear_safe"],
                "starter_templates": ["stage2_logreg_robust_linear_safe"],
                "coding_skills": ["preprocessing_family_pivoting"],
            }
        ],
        kb_hints=[{"id": "frequency_encoding"}],
    )

    strategist.plan(
        profile={"task_type": "classification", "task_subtype": "binary_classification"},
        clues={},
        deduction={},
        baseline_results=[],
        template_selection=selection,
    )

    assert calls
    prompt = str(calls[0]["prompt"])
    assert "## Capability Brief" in prompt
    assert "preprocessing_family_pivoting" in prompt
    assert "frequency_encoding" in prompt


def test_adapt_prompt_includes_capability_brief() -> None:
    calls: list[dict[str, object]] = []

    class FakeBrain:
        def reason(self, **kwargs):
            calls.append(kwargs)
            return {"experiments": [], "reasoning": "fallback"}

    agent = AdaptAgent(brain=FakeBrain())
    agent.propose(
        analysis=ExperimentAnalysis(
            experiment_id="exp1",
            diagnosis="Model underperformed due to feature representation issues.",
            improvement_source="none",
            remaining_gap="Need safer categorical handling.",
        ),
        current_best=ExperimentResult(
            experiment_id="best",
            experiment_name="best",
            model_name="LogisticRegression",
            score=0.78,
        ),
        profile={"task_type": "classification", "n_rows": 2781, "n_cols": 16, "imbalance_ratio": 1.6},
        tried_models=["LogisticRegression"],
        skill_hints=[{"coding_skills": ["branch_cache_reuse"], "recommended_processing_families": ["robust_linear_safe"]}],
        kb_hints=[{"id": "quantile_transformer"}],
    )

    assert calls
    prompt = str(calls[0]["prompt"])
    assert "## Capability Brief" in prompt
    assert "branch_cache_reuse" in prompt
    assert "quantile_transformer" in prompt
