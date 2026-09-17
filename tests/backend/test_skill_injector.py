from __future__ import annotations

from pathlib import Path

from backend.agents.skill_injector import SkillInjector


BASE_DIR = Path(__file__).resolve().parents[2] / "backend"


def test_skill_injector_keeps_condition_skills_and_ignores_orchestration() -> None:
    injector = SkillInjector(BASE_DIR / "skills")
    profile = {
        "n_rows": 250,
        "n_cols": 8,
        "task_type": "classification",
        "imbalance_ratio": 1.0,
        "high_cardinality_cols": [],
        "datetime_cols": [],
        "missing_pct": {},
    }

    matches = injector.match_skills(profile)
    names = {item["name"] for item in matches}

    assert "small_dataset" in names
    assert "sherlock_holmes" not in names


def test_trigger_only_skills_do_not_match_without_trigger_hits() -> None:
    injector = SkillInjector(BASE_DIR / "skills")
    profile = {
        "n_rows": 2500,
        "n_cols": 18,
        "task_type": "classification",
        "imbalance_ratio": 1.0,
        "high_cardinality_cols": [],
        "datetime_cols": [],
        "missing_pct": {},
        "kb_enabled": True,
        "stage_1_data_reasoning": True,
        "domain_unknown": False,
        "generic_tabular": False,
        "feature_strategy_needed": False,
    }

    matches = injector.match_skills(profile)
    names = {item["name"] for item in matches}

    assert "dataset_domain_detective" not in names
    assert "kb_retrieval_strategist" not in names


def test_trigger_only_skills_match_with_runtime_flags_and_export_structured_hints() -> None:
    injector = SkillInjector(BASE_DIR / "skills")
    profile = {
        "n_rows": 2781,
        "n_cols": 16,
        "task_type": "classification",
        "task_subtype": "binary_classification",
        "high_cardinality_cols": ["School", "Position", "Agent", "Team"],
        "datetime_cols": [],
        "missing_pct": {"Age": 12.0},
        "kb_enabled": True,
        "stage_1_data_reasoning": True,
        "domain_unknown": True,
        "generic_tabular": True,
        "feature_strategy_needed": True,
        "high_cardinality_detected": True,
        "missingness_detected": True,
        "imbalance_ratio": 1.8,
    }

    matches = injector.match_skills(profile)
    names = {item["name"] for item in matches}

    assert "dataset_domain_detective" in names
    assert "kb_retrieval_strategist" in names
    assert "high_cardinality_categoricals" in names

    high_card = next(item for item in matches if item["name"] == "high_cardinality_categoricals")
    kb_skill = next(item for item in matches if item["name"] == "kb_retrieval_strategist")

    assert high_card["recommended_preprocessing"] == ["TargetEncoder"]
    assert "target_encoder_linear_safe" in high_card["recommended_processing_families"]
    assert "stage2_logreg_target_encoder_safe" in high_card["starter_templates"]
    assert high_card["recommended_model"] == "LightGBM"
    assert kb_skill["mapped_tools"]
    assert kb_skill["mapped_kb_queries"]
    assert kb_skill["matched_triggers"]


def test_weak_accuracy_skills_export_processing_and_coding_hints() -> None:
    injector = SkillInjector(BASE_DIR / "skills")
    profile = {
        "n_rows": 2781,
        "n_cols": 22,
        "task_type": "classification",
        "task_subtype": "binary_classification",
        "high_cardinality_cols": ["School", "Position"],
        "datetime_cols": [],
        "missing_pct": {"Age": 12.0},
        "stage_2_modeling": True,
        "weak_accuracy_detected": True,
        "goal_loop_enabled": True,
        "kb_enabled": True,
        "high_cardinality_detected": True,
        "missingness_detected": True,
    }

    matches = injector.match_skills(profile)
    names = {item["name"] for item in matches}

    assert "weak_accuracy_preprocessing_recovery" in names
    assert "experiment_coding_partner" in names

    recovery = next(item for item in matches if item["name"] == "weak_accuracy_preprocessing_recovery")
    coding = next(item for item in matches if item["name"] == "experiment_coding_partner")

    assert "robust_linear_safe" in recovery["recommended_processing_families"]
    assert "missingness_augmented_linear_safe" in recovery["recommended_processing_families"]
    assert "stage2_logreg_quantile_target_encoder_safe" in recovery["starter_templates"]
    assert "stage2_rf_missingness_frequency_hpo" in recovery["starter_templates"]
    assert "preprocessing_family_pivoting" in recovery["coding_skills"]
    assert "missingness_signal_recovery" in recovery["coding_skills"]
    assert "dependency_aware_debugging" in coding["coding_skills"]
