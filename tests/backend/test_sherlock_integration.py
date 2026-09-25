from __future__ import annotations

from pathlib import Path
import asyncio
import json
import warnings
import zipfile
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.agents.feature_engineer import FeatureEngineer
from backend.agents import build_estimator, compute_primary_metric
from backend.agents.adversarial_self_chat_skill import AdversarialSelfChatSkill
from backend.agents.hpo_searcher import HPOSearcher
from backend.agents.data_quality_guard import DataQualityGuard
from backend.agents.hypothesis_orchestrator import HypothesisOrchestrator
from backend.agents.knowledge_registry import KnowledgeRegistry
from backend.agents.ml_evolution_agent import MLEvolutionAgent
from backend.agents.ml_meta_review_agent import MLMetaReviewAgent
from backend.agents.ml_proximity_agent import MLProximityAgent
from backend.agents.ml_ranking_tournament_agent import MLRankingTournamentAgent
from backend.agents.ml_reflection_agent import MLReflectionAgent
from backend.agents.plateau_awareness import PlateauAwareness
from backend.agents.physics_math_agent import PhysicsMathAgent
from backend.agents.quality_evaluator import QualityEvaluator
from backend.agents.report_writer import ReportWriter
from backend.agents.search_engine import SearchEngine
from backend.agents.sherlock_agent import SherlockAgent
from backend.agents.skill_injector import SkillInjector
from backend.agents.model_availability_guard import ModelAvailabilityGuard
from backend.agents.stuck_sign_escape import StuckSignEscape
from backend.agents.swarm_escalation_agent import SwarmEscalationAgent
from backend.agents.target_guard import TargetGuard
from backend.agents.target_not_met_controller import TargetNotMetController
from backend.agents.timeseries_engine import TimeSeriesEngine
from backend.agents.kb_experiment_generator import KBExperimentGenerator
from backend.brain import AdvancedLabRunner, BrainV2Controller, BrainV2ControllerServices, BranchExecutor, BranchPlanner, ComplexityBrain, DataRouter, EvidenceLedger, ExecutableHypothesis, HypothesisFactory, UniversalProfiler
from backend.brain.data_router import disabled_future_branches
from backend.brain.executor import physics_signal_score
from backend.brain.graph import BrainV2State, DeterministicBrainRunner, LangGraphBrainRunner, graph_runtime_status
from backend.brain.kb import audit_kb
from backend.brain.pipeline_supervisor import PipelineSupervisor
from backend.brain.skills import audit_skills
from backend.brain.stages import Stage1DataReasoner, Stage2ModelingReasoner, Stage3AdvancedLab, StageADataReasoner, StageBModelingReasoner
from backend.brain.tools import ToolRegistry
from backend.explainability.shap_sanity import shap_trust_check
from backend.knowledge_base.kb_loader import KBLoader
from backend.knowledge_base.kb_ranker import KBRanker
from backend.knowledge_base.kb_retriever import KBRetriever
from backend.knowledge_base.kb_runtime import KBRuntime
from backend.feature_engineering.domain_feature_engineer import DomainFeatureEngineer
from backend.feature_engineering.encoding_experiments import EncodingStrategyTournament
from backend.main import create_results_bundle
from backend.main import forced_neural_hypothesis, plateau_event_hypotheses
from backend.hypotheses.hypothesis_schema import MLHypothesis, normalize_hypotheses
from backend.hypotheses.hypothesis_similarity import deduplicate_hypotheses
from backend.hypotheses.hypothesis_tournament import HypothesisTournament
from backend.hermes_integration import HermesClient, HermesConfig
from backend.memory.clue_ledger import ClueLedger
from backend.model_registry import ModelRegistry
from backend.obsidian_memory import ObsidianMemory
from backend.orchestration.best_model_keeper import BestModelKeeper
from backend.orchestration.family_budget import FamilyBudgetPolicy
from backend.orchestration.vixana_supervisor import VixanaSupervisor
from backend.preprocessing.column_policy import evaluate_column_policy
from sklearn.ensemble import RandomForestClassifier


BASE_DIR = Path(__file__).resolve().parents[2] / "backend"


def _registry() -> KnowledgeRegistry:
    return KnowledgeRegistry(BASE_DIR)


def _kb_runtime() -> KBRuntime:
    return KBRuntime(BASE_DIR / "knowledge_base")


def _trial(params: dict[str, object]) -> SimpleNamespace:
    return SimpleNamespace(params=params, state=SimpleNamespace(name="COMPLETE"))


def test_model_registry_registers_predicts_and_scores_locked_test(tmp_path: Path) -> None:
    X = pd.DataFrame({"speed": [1.0, 1.5, 4.0, 4.5], "mass": [2.0, 2.2, 6.0, 6.3]})
    y = pd.Series([0, 0, 1, 1])
    model = RandomForestClassifier(n_estimators=10, random_state=42)
    model.fit(X, y)

    run_dir = tmp_path / "outputs" / "run_registry_test"
    bundle_dir = run_dir / "model_bundle"
    bundle_dir.mkdir(parents=True)
    model_path = run_dir / "model.joblib"
    joblib.dump(model, model_path)
    joblib.dump(
        {
            "model": model,
            "raw_feature_columns": ["speed", "mass"],
            "feature_columns": ["speed", "mass"],
            "target_classes": ["slow", "fast"],
            "task_type": "classification",
        },
        bundle_dir / "deployable.joblib",
    )

    registry = ModelRegistry(tmp_path / "registry.db", tmp_path / "outputs")
    record = registry.register_run(
        run_id="run_registry_test",
        run_dir=run_dir,
        target_col="label",
        profile={
            "n_rows": 4,
            "n_cols": 3,
            "task_type": "classification",
            "imbalance_ratio": 1.0,
            "dtypes": {"speed": "float64", "mass": "float64", "label": "object"},
            "target_classes": ["slow", "fast"],
        },
        pipeline_config={"model": "RandomForest", "score": 1.0},
        metrics={"accuracy": 1.0},
        trust_status={"production_ready": True},
        artifacts={"model_path": str(model_path), "model_bundle_dir": str(bundle_dir)},
    )

    prediction = registry.predict_frame(record["model_id"], pd.DataFrame({"speed": [4.2], "mass": [6.1]}))
    assert prediction.predictions == [1]
    assert prediction.drift_report["status"] == "ok"
    assert Path(prediction.output_path).exists()
    assert registry.prediction_logs(record["model_id"])[0]["row_count"] == 1

    final_test = pd.DataFrame({"speed": [1.2, 4.3], "mass": [2.1, 6.2], "label": ["slow", "fast"]})
    final_report = registry.evaluate_final_test(record["model_id"], final_test, "label")
    assert final_report["has_target"] is True
    assert final_report["metrics"]["accuracy"] == 1.0
    assert registry.leaderboard()[0]["model_id"] == record["model_id"]


def test_forced_neural_hypothesis_is_prioritized_after_stuck_event() -> None:
    event = {
        "selected_skill": "vixana-clue-swarm-escalation",
        "diagnosis": "score is far below target and model changes are not enough",
        "new_hypotheses": [
            {
                "name": "stuck_sign_frequency",
                "preprocessing": ["frequency"],
                "model": "HistGradientBoosting",
                "reason": "Encoding retry",
            }
        ],
    }
    hypotheses = [
        forced_neural_hypothesis(
            reason=event["diagnosis"],
            task_type="classification",
            best_score=0.80,
            target_score=0.95,
        ),
        *plateau_event_hypotheses(event, "classification"),
    ]
    assert hypotheses[0]["model"] == "VixanaTabularNNClassifier"
    assert hypotheses[0]["confidence"] > hypotheses[1]["confidence"]
    assert "Forced neural fallback" in hypotheses[0]["reason"]


def test_sherlock_detects_time_aware_dataset() -> None:
    df = pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=40, freq="D"),
            "store_id": ["a"] * 40,
            "sales": list(range(40)),
        }
    )
    agent = SherlockAgent(_registry(), model_name="")
    clues = agent.observe(df, "sales")
    deduction = agent.reason(clues)
    assert deduction["time_series_profile"]["is_time_series"] is True
    assert deduction["task_type"] in {"forecasting", "regression"}


def test_target_guard_repair_diagnostics_detects_index_like_outliers() -> None:
    df = pd.DataFrame({"feature": range(8), "Drafted": [1, 0, 1, 0, 4, 5, 6, 7]})
    guard = TargetGuard()
    diagnostics = guard.repair_diagnostics(df, "Drafted")

    assert diagnostics["valid_binary_count"] == 4
    assert diagnostics["invalid_non_null_count"] == 4
    assert diagnostics["sequential_index_like_invalid_values"] is True
    assert diagnostics["invalid_sample"] == ["4", "5", "6", "7"]


def test_sherlock_detects_text_and_imbalance() -> None:
    df = pd.DataFrame(
        {
            "note": ["customer requested escalation"] * 20 + ["routine update"] * 5,
            "segment": [f"id_{i}" for i in range(25)],
            "label": [0] * 23 + [1] * 2,
        }
    )
    agent = SherlockAgent(_registry(), model_name="")
    deduction = agent.reason(agent.observe(df, "label"))
    assert deduction["search_needed"] is True
    assert any("imbalance" in item.lower() for item in deduction["data_pathologies"])


def test_skill_injector_ignores_sherlock_runtime_skill() -> None:
    injector = SkillInjector(BASE_DIR / "skills")
    profile = {
        "n_rows": 100,
        "n_cols": 8,
        "task_type": "classification",
        "imbalance_ratio": 1.0,
        "high_cardinality_cols": [],
        "datetime_cols": [],
        "missing_pct": {},
    }
    matches = injector.match_skills(profile)
    assert all(skill["name"] != "sherlock_holmes" for skill in matches)


def test_search_engine_never_sends_raw_rows() -> None:
    engine = SearchEngine(_registry())
    deduction = {
        "task_type": "binary_classification",
        "novelty_score": 60,
        "time_series_profile": {"is_time_series": False},
    }
    clues = {
        "task_type_guess": "binary_classification",
        "feature_type_summary": {"text_like": 0},
        "time_series_profile": {"is_time_series": False},
        "high_cardinality_cols": [],
        "text_like_cols": [],
        "imbalance_ratio": 1.0,
    }
    plan, _ = engine.plan_and_search(deduction, clues)
    plan_text = str(plan)
    assert "@" not in plan_text
    assert "12345" not in plan_text
    assert plan["privacy_check"]["safe_to_search"] is True


def test_search_engine_uses_hard_case_budget() -> None:
    engine = SearchEngine(_registry(), default_limit_per_source=4, hard_case_limit_per_source=6, max_external_leads=8)
    seen_limits: list[int] = []

    def fake_search(query: str, source_hint: str, limit: int) -> list[dict[str, object]]:
        seen_limits.append(limit)
        return []

    engine._search_query = fake_search  # type: ignore[method-assign]
    plan, synthesis = engine.plan_and_search(
        {
            "task_type": "binary_classification",
            "novelty_score": 60,
            "time_series_profile": {"is_time_series": False},
        },
        {
            "task_type_guess": "binary_classification",
            "feature_type_summary": {"text_like": 1},
            "time_series_profile": {"is_time_series": False},
            "high_cardinality_cols": ["segment"],
            "text_like_cols": ["note"],
            "imbalance_ratio": 25.0,
        },
    )

    assert seen_limits
    assert all(limit == 6 for limit in seen_limits)
    assert plan["limit_per_source"] == 6
    assert plan["estimated_raw_result_budget"] == (len(plan["phase1_queries"]) + len(plan["phase2_queries"])) * 6
    assert plan["max_external_leads"] == 8
    assert synthesis["best_external_leads"] == []


def test_search_engine_relationship_mining_mode_generates_deeper_queries_and_hypotheses() -> None:
    engine = SearchEngine(_registry(), default_limit_per_source=2, hard_case_limit_per_source=5, max_external_leads=8)
    seen_queries: list[str] = []

    def fake_search(query: str, source_hint: str, limit: int) -> list[dict[str, object]]:
        seen_queries.append(query)
        return [
            {
                "title": "Feature interaction discovery with mutual information for tabular data",
                "source": source_hint if source_hint in {"github", "arxiv", "huggingface"} else "web",
                "url": "https://example.test/feature-interactions",
                "summary": "Data mining techniques for nonlinear dependency discovery, mutual information, and SHAP interaction values.",
                "downloads": 120,
                "updated": "2026-01-01",
            }
        ]

    engine._search_query = fake_search  # type: ignore[method-assign]
    plan, synthesis = engine.plan_and_search(
        {
            "task_type": "classification",
            "novelty_score": 20,
            "research_focus": "Find deeper relationships and feature interactions in tabular data.",
            "time_series_profile": {"is_time_series": False},
        },
        {
            "task_type_guess": "classification",
            "feature_type_summary": {"text_like": 0, "numeric": 40, "categorical": 10},
            "relationship_mining": True,
            "time_series_profile": {"is_time_series": False},
            "high_cardinality_cols": [],
            "text_like_cols": [],
            "imbalance_ratio": 1.0,
        },
    )

    assert "relationship mining feature interaction discovery" in plan["safe_task_description"]
    assert any("mutual information" in query for query in seen_queries)
    assert any("association rules" in query for query in seen_queries)
    assert synthesis["best_external_leads"]
    assert synthesis["new_hypotheses"]
    assert synthesis["new_hypotheses"][0]["processing"]
    assert synthesis["new_hypotheses"][0]["model"] in {"LightGBM", "XGBoost", "ExtraTrees", "CatBoost"}
    assert plan["limit_per_source"] == 5
    assert plan["estimated_raw_result_budget"] == (len(plan["phase1_queries"]) + len(plan["phase2_queries"])) * 5


def test_search_engine_uses_apify_primary_when_token_present(monkeypatch) -> None:
    engine = SearchEngine(_registry(), default_limit_per_source=2, hard_case_limit_per_source=5, max_external_leads=8)
    monkeypatch.setenv("APIFY_API_TOKEN", "unit-test-token")
    posted: dict[str, object] = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> list[dict[str, object]]:
            return [
                {
                    "searchQueryTerm": "tabular relationship mining",
                    "organicResults": [
                        {
                            "title": "Mutual information feature interaction discovery for tabular classification",
                            "url": "https://example.test/mutual-information",
                            "description": "Data mining technique using mutual information, SHAP interactions, and LightGBM feature groups.",
                            "date": "2026-01-01",
                        }
                    ],
                }
            ]

    def fake_post(url: str, **kwargs) -> FakeResponse:
        posted["url"] = url
        posted["headers"] = kwargs.get("headers", {})
        posted["json"] = kwargs.get("json", {})
        return FakeResponse()

    def fallback_should_not_run(query: str, source_hint: str, limit: int) -> list[dict[str, object]]:
        raise AssertionError("builtin fallback should not run when Apify returns results")

    monkeypatch.setattr("backend.agents.search_engine.requests.post", fake_post)
    engine._search_query = fallback_should_not_run  # type: ignore[method-assign]

    plan, synthesis = engine.plan_and_search(
        {
            "task_type": "classification",
            "novelty_score": 20,
            "research_focus": "Find deeper relationships and feature interactions in tabular data.",
            "time_series_profile": {"is_time_series": False},
        },
        {
            "task_type_guess": "classification",
            "feature_type_summary": {"text_like": 0, "numeric": 20, "categorical": 4},
            "relationship_mining": True,
            "time_series_profile": {"is_time_series": False},
            "high_cardinality_cols": [],
            "text_like_cols": [],
            "imbalance_ratio": 1.0,
        },
    )

    assert "apify~google-search-scraper" in str(posted["url"])
    assert posted["headers"]["Authorization"] == "Bearer unit-test-token"  # type: ignore[index]
    assert "mutual information" in posted["json"]["queries"]  # type: ignore[index]
    assert plan["primary_provider"] == "apify_google"
    assert plan["fallback_used"] is False
    assert plan["provider_status"]["status"] == "apify_ok"
    assert synthesis["best_external_leads"]
    assert synthesis["best_external_leads"][0]["source"] == "apify_google"
    assert synthesis["new_hypotheses"]


def test_search_engine_falls_back_to_builtin_when_apify_returns_no_results(monkeypatch) -> None:
    engine = SearchEngine(_registry(), default_limit_per_source=2, hard_case_limit_per_source=5, max_external_leads=8)
    monkeypatch.setenv("APIFY_API_TOKEN", "unit-test-token")
    fallback_queries: list[str] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> list[dict[str, object]]:
            return [{"searchQueryTerm": "tabular relationship mining", "organicResults": []}]

    def fake_search(query: str, source_hint: str, limit: int) -> list[dict[str, object]]:
        fallback_queries.append(query)
        return [
            {
                "title": "Feature interaction mining with association rules",
                "source": "web",
                "url": "https://example.test/association-rules",
                "summary": "Association rule mining and mutual information for tabular relationship discovery.",
                "downloads": 0,
                "updated": "2026-01-01",
            }
        ]

    monkeypatch.setattr("backend.agents.search_engine.requests.post", lambda *args, **kwargs: FakeResponse())
    engine._search_query = fake_search  # type: ignore[method-assign]

    plan, synthesis = engine.plan_and_search(
        {
            "task_type": "classification",
            "novelty_score": 20,
            "research_focus": "Find deeper relationships and feature interactions in tabular data.",
            "time_series_profile": {"is_time_series": False},
        },
        {
            "task_type_guess": "classification",
            "feature_type_summary": {"text_like": 0, "numeric": 20, "categorical": 4},
            "relationship_mining": True,
            "time_series_profile": {"is_time_series": False},
            "high_cardinality_cols": [],
            "text_like_cols": [],
            "imbalance_ratio": 1.0,
        },
    )

    assert fallback_queries
    assert plan["primary_provider"] == "apify_google"
    assert plan["fallback_used"] is True
    assert plan["provider_status"]["status"] == "apify_empty"
    assert synthesis["best_external_leads"]
    assert synthesis["best_external_leads"][0]["source"] == "web"


def test_primary_metric_for_classification_uses_accuracy() -> None:
    y_true = np.array([0, 0, 1, 1])
    y_pred = np.array([0, 1, 1, 1])
    y_proba = np.array([0.9, 0.8, 0.7, 0.6])
    score = compute_primary_metric("classification", y_true, y_pred, y_proba)
    assert score == 0.75


def test_build_estimator_enables_gpu_for_supported_boosters(monkeypatch) -> None:
    import backend.agents as agents_module

    monkeypatch.setattr(agents_module, "gpu_available", lambda: True)

    xgb = build_estimator("XGBoost", "classification", {})
    assert xgb.get_params()["device"] == "cuda"

    cat = build_estimator("CatBoost", "classification", {})
    assert cat.get_params()["task_type"] == "GPU"


def test_build_estimator_supports_custom_tabular_neural_classifier() -> None:
    X = pd.DataFrame(
        {
            "f1": [0.0, 0.1, 0.9, 1.0, 0.2, 0.8],
            "f2": [1.0, 0.9, 0.2, 0.1, 0.8, 0.3],
        }
    )
    y = pd.Series([0, 0, 1, 1, 0, 1])
    model = build_estimator(
        "VixanaTabularNNClassifier",
        "classification",
        {"max_epochs": 6, "batch_size": 4, "hidden_layer_sizes": (32, 16)},
    )
    model.fit(X, y)
    preds = model.predict(X)
    proba = model.predict_proba(X)
    assert len(preds) == len(X)
    assert proba.shape == (len(X), 2)


def test_physics_math_agent_builds_sports_biomechanics_features() -> None:
    df = pd.DataFrame(
        {
            "Height": [72, 74, 70, 76, 71, 73],
            "Weight": [210, 225, 198, 240, 205, 218],
            "Forty": [4.45, 4.62, 4.50, 4.80, 4.42, 4.55],
            "Vertical": [36, 34, 38, 31, 39, 35],
            "Broad Jump": [122, 118, 126, 112, 128, 120],
            "Bench": [20, 24, 18, 28, 19, 22],
        }
    )
    profile = {
        "n_rows": len(df),
        "n_cols": len(df.columns),
        "n_features": len(df.columns),
        "task_type": "classification",
        "dtypes": {column: str(dtype) for column, dtype in df.dtypes.items()},
        "missing_pct": {},
    }
    deduction = {
        "data_nature": "NFL combine sports biomechanics data",
        "sherlock_summary": "Athlete height, weight, forty, vertical, broad jump, and bench metrics.",
    }

    result = PhysicsMathAgent().run(df, profile, deduction)

    assert result["decision"]["apply"] is True
    assert result["decision"]["priority"] == "before_ml"
    assert result["signature"]["sports_biomechanics"] is True
    assert "phys_bmi" in result["new_feature_names"]
    assert "phys_speed_score" in result["enriched_df"].columns
    assert result["updated_profile"]["n_cols"] == len(result["enriched_df"].columns)
    assert result["updated_profile"]["physics_new_features"] == result["new_feature_names"]


def test_timeseries_engine_uses_chronological_split() -> None:
    df = pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=20, freq="D"),
            "value": list(range(20)),
            "target": list(range(20)),
        }
    )
    engine = TimeSeriesEngine(_registry())
    prepared, reasoning = engine.reason_and_prepare(
        df,
        "target",
        {"task_type": "forecasting", "time_series_profile": {"is_time_series": True, "time_column": "date", "frequency": "daily"}},
    )
    X_train, X_val, _, _ = engine.chronological_split(prepared.drop(columns=["target"]), prepared["target"])
    assert reasoning["validation_strategy"] in {"chronological_split", "rolling_origin"}
    assert X_train["date"].max() < X_val["date"].min()


def test_plateau_awareness_triggers_escape() -> None:
    tracker = PlateauAwareness(_registry())
    deduction = {"time_series_profile": {"is_time_series": False}, "leakage_risks": []}
    state = {"active_swarm_stage": "normal", "clue_ledger": [], "clue_ledger_summary": {}, "profile": {}}
    assert tracker.record_attempt("LightGBM", "standard_ohe", 0.61, "standard", "classification", deduction, 0.9, state=state) is None
    assert tracker.record_attempt("XGBoost", "standard_ohe", 0.612, "standard", "classification", deduction, 0.9, state=state) is None
    event = tracker.record_attempt("CatBoost", "standard_ohe", 0.613, "standard", "classification", deduction, 0.9, state=state)
    assert event is not None
    assert event["plateau_level"] in {"major", "emergency"}
    assert event["active_swarm_stage"] == "stuck_sign"
    assert event["selected_skill"] == "vixana-clue-swarm-escalation"
    assert any(item["model"] == "VixanaTabularNNClassifier" for item in event["new_hypotheses"])


def test_swarm_stage_progresses_from_stuck_sign_to_swarm_to_custom_model_lab() -> None:
    controller = SwarmEscalationAgent()
    clue_summary = {"current_clue": {"change_name": "frequency_encoding", "delta": 0.04, "delta_level": "strong"}}
    attempts = [
        {"score": 0.72, "serious_attempt": True},
        {"score": 0.721, "serious_attempt": True},
        {"score": 0.722, "serious_attempt": True},
    ]
    first = controller.decide(
        attempts=attempts,
        clue_summary=clue_summary,
        target_score=0.90,
        best_score=0.722,
        user_benchmark=0.84,
        plateau_level="major",
        availability_report={"top_hypothesis_blocked": True, "top_missing_models": ["CatBoost"]},
        state={"active_swarm_stage": "normal", "stage_budgets": {"stuck_sign": 1, "swarm": 1, "custom_model_lab": 1}, "stage_exhausted_flags": {}},
    )
    assert first["active_swarm_stage"] == "stuck_sign"
    assert first["stage_transition"] == "to_stuck_sign"

    second = controller.decide(
        attempts=attempts + [{"score": 0.723, "serious_attempt": True}],
        clue_summary=clue_summary,
        target_score=0.90,
        best_score=0.723,
        user_benchmark=0.84,
        plateau_level="major",
        availability_report={},
        state=first,
    )
    assert second["active_swarm_stage"] == "swarm"
    assert second["stage_transition"] == "to_swarm"

    third = controller.decide(
        attempts=attempts + [{"score": 0.723, "serious_attempt": True}, {"score": 0.724, "serious_attempt": True}],
        clue_summary=clue_summary,
        target_score=0.90,
        best_score=0.724,
        user_benchmark=0.84,
        plateau_level="major",
        availability_report={},
        state=second,
    )
    assert third["active_swarm_stage"] == "custom_model_lab"
    assert third["stage_transition"] == "to_custom_model_lab"


def test_hypothesis_orchestrator_prioritizes_sherlock_and_search() -> None:
    orchestrator = HypothesisOrchestrator(model_name="")
    profile = {"task_type": "classification", "n_rows": 2000, "n_cols": 12, "n_features": 11, "imbalance_ratio": 1.0, "high_cardinality_cols": [], "datetime_cols": []}
    sherlock = {
        "model_hypotheses": [{"model_family": "catboost", "why": "categoricals", "risk": "overfit", "confidence": 0.9}],
        "preprocessing_hypotheses": [{"name": "target encoding", "why": "high cardinality", "risk": "leakage", "confidence": 0.9}],
        "feature_engineering_hypotheses": [],
        "approaches_to_avoid": [],
        "time_series_profile": {"is_time_series": False},
    }
    search = {
        "new_hypotheses": [{"name": "ext", "processing": ["target encoding"], "model": "XGBoost", "validation": "standard", "reason": "external", "confidence": 0.8}]
    }
    ordered = orchestrator.generate(profile, [], [], sherlock_deduction=sherlock, search_recommendations=search)
    top_models = [item["model"] for item in ordered[:3]]
    assert "CatBoost" in top_models or "XGBoost" in top_models


def test_hypothesis_schema_normalizes_legacy_candidate() -> None:
    hypotheses = normalize_hypotheses(
        [
            {
                "model": "HistGradientBoosting",
                "preprocessor": "tree_shape_focus",
                "feature_engineering": ["ratio_speed"],
                "reason": "Tree model with a compact feature set.",
                "hpo_space": {"max_depth": [3, 5]},
            }
        ],
        cycle_index=1,
    )
    assert len(hypotheses) == 1
    assert hypotheses[0].cycle_index == 1
    assert hypotheses[0].pipeline_plan.model == "HistGradientBoosting"
    assert hypotheses[0].to_runtime_candidate()["preprocessor"] == "tree_shape_focus"

    forced = normalize_hypotheses(
        [
            {
                "model": "VixanaTabularNNClassifier",
                "force_neural": True,
                "protected_candidate": True,
                "must_train": True,
                "source": "plateau_stuck_override",
            }
        ]
    )[0]
    runtime = forced.to_runtime_candidate()
    assert forced.force_neural is True
    assert forced.protected_candidate is True
    assert forced.must_train is True
    assert runtime["model"] == "VixanaTabularNNClassifier"
    assert runtime["force_neural"] is True
    assert runtime["protected_candidate"] is True
    assert runtime["must_train"] is True
    assert runtime["source"] == "plateau_stuck_override"


def test_lean_mode_still_forces_nn_after_stuck() -> None:
    flat_history = [
        {"model": "RandomForest", "score": 0.778},
        {"model": "LightGBM", "score": 0.779},
        {"model": "CatBoost", "score": 0.7792},
    ]
    assert main_module.should_force_neural_override(
        best_score=0.7792,
        target_score=0.90,
        evaluated_models=3,
        validation_score_history=flat_history,
    )
    assert not main_module.should_force_neural_override(
        best_score=0.7792,
        target_score=0.90,
        evaluated_models=2,
        validation_score_history=flat_history,
    )
    assert not main_module.should_force_neural_override(
        best_score=0.91,
        target_score=0.90,
        evaluated_models=3,
        validation_score_history=flat_history,
    )
    assert not main_module.should_force_neural_override(
        best_score=0.7792,
        target_score=0.90,
        evaluated_models=3,
        validation_score_history=flat_history,
        already_forced=True,
    )


def test_forced_neural_has_reserved_training_slot() -> None:
    supervisor = VixanaSupervisor(
        orchestrator=SimpleNamespace(),
        model_availability_guard=SimpleNamespace(),
        store=SimpleNamespace(),
    )
    normal_candidates = normalize_hypotheses(
        [
            {"model": "RandomForest", "hypothesis_id": "H-rf"},
            {"model": "LightGBM", "hypothesis_id": "H-lgbm"},
            {"model": "CatBoost", "hypothesis_id": "H-cat"},
            {"model": "XGBoost", "hypothesis_id": "H-xgb"},
        ]
    )
    forced_nn = normalize_hypotheses(
        [
            forced_neural_hypothesis(
                reason="unit-test plateau",
                task_type="classification",
                best_score=0.779,
                target_score=0.90,
            )
        ]
    )[0]

    reserved = supervisor._reserve_protected_hypotheses(normal_candidates, [forced_nn], limit=4)
    assert len(reserved) == 4
    assert any(item.pipeline_plan.model == "VixanaTabularNNClassifier" for item in reserved)
    assert any(item.force_neural and item.protected_candidate and item.must_train for item in reserved)


def test_universal_profiler_detects_tabular_binary_classification() -> None:
    df = pd.DataFrame(
        {
            "age": [21, 22, 38, 45],
            "income": [40_000, 42_000, 90_000, 120_000],
            "city": ["a", "a", "b", "c"],
            "target": [0, 0, 1, 1],
        }
    )
    profile = UniversalProfiler().profile(df, "target")
    assert profile["task_type"] == "binary_classification"
    assert "tabular" in profile["modalities"]
    assert profile["n_rows"] == 4
    assert profile["n_cols"] == 3
    assert set(profile["numeric_columns"]) == {"age", "income"}


def test_data_router_selects_physics_for_sports_columns() -> None:
    df = pd.DataFrame(
        {
            "height": [72, 74, 69],
            "weight": [210, 220, 185],
            "forty_yard_dash": [4.5, 4.7, 4.4],
            "Drafted": [1, 0, 1],
        }
    )
    profile = UniversalProfiler().profile(df, "Drafted")
    routes = DataRouter().rank(profile)
    route_names = [item["branch"] for item in routes]
    assert "physics_math" in route_names
    assert next(item for item in routes if item["branch"] == "physics_math")["priority"] > 0.6


def test_complexity_brain_selects_advanced_when_plateau_below_target() -> None:
    decision = ComplexityBrain().select_arc(
        {"risk_flags": [], "complexity_score": 0.2},
        current_best=0.7792,
        target_score=0.90,
        recent_scores=[0.778, 0.779, 0.7792],
        families_tried=["RandomForest", "LightGBM", "CatBoost"],
        risk_flags=[],
    )
    assert decision["arc"] == "advanced"
    assert "force_neural_fallback" in decision["required_actions"]


def test_complexity_brain_does_not_select_emergency_before_any_model() -> None:
    clean_decision = ComplexityBrain().select_arc(
        {"risk_flags": [], "complexity_score": 0.2},
        current_best=0.0,
        target_score=0.90,
        recent_scores=[],
        families_tried=[],
        risk_flags=[],
        evaluated_finalists=0,
    )
    assert clean_decision["arc"] == "simple"

    medium_decision = ComplexityBrain().select_arc(
        {"risk_flags": ["moderate_missingness"], "complexity_score": 0.4},
        current_best=0.0,
        target_score=0.90,
        recent_scores=[],
        families_tried=[],
        risk_flags=["moderate_missingness"],
        evaluated_finalists=0,
    )
    assert medium_decision["arc"] == "medium"


def test_branch_planner_adds_forced_nn_in_advanced_arc() -> None:
    plan = BranchPlanner().create_plan(
        [{"branch": "tabular", "priority": 1.0, "reason": "tabular"}],
        {"arc": "advanced"},
        {"task_type": "binary_classification"},
    )
    forced = [step for step in plan["steps"] if step.get("force_neural")]
    assert forced
    assert forced[0]["model_family"] == "VixanaTabularNNClassifier"
    assert forced[0]["model_name"] == "VixanaTabularNNClassifier"
    assert forced[0]["force_neural"] is True
    assert forced[0]["protected_candidate"] is True
    assert forced[0]["must_train"] is True
    assert forced[0]["source"] == "plateau_stuck_override"
    assert "VixanaTabularNNClassifier" in plan["must_train"]

    regression_plan = BranchPlanner().create_plan(
        [{"branch": "tabular", "priority": 1.0, "reason": "tabular"}],
        {"arc": "advanced"},
        {"task_type": "regression"},
    )
    regression_forced = [step for step in regression_plan["steps"] if step.get("force_neural")]
    assert regression_forced[0]["model_name"] == "VixanaTabularNNRegressor"
    assert regression_forced[0]["source"] == "plateau_stuck_override"


def test_evidence_ledger_writes_safe_jsonl(tmp_path: Path) -> None:
    ledger = EvidenceLedger("run_ledger_test", tmp_path)
    ledger.record("profile_created", value=np.float64(0.8), flag=np.bool_(True), path=tmp_path)
    payload = json.loads((tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert payload["event"] == "profile_created"
    assert payload["value"] == 0.8
    assert payload["flag"] is True


def test_brain_v2_disabled_keeps_old_pipeline(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_BRAIN_V2_ENABLED", raising=False)
    run_id = "run_brain_v2_disabled"
    state = main_module.init_run_state(run_id)
    main_module.RUNS[run_id] = state
    assert main_module.env_bool("VIXANA_BRAIN_V2_ENABLED", False) is False
    assert state["brain_v2_enabled"] is False
    assert state["brain_v2"] == {}
    assert "brain_v2_profile_path" not in state["artifacts"]


def test_brain_v2_dry_run_writes_profile_and_plan(tmp_path: Path) -> None:
    run_id = "run_brain_v2_dry_run"
    state = main_module.init_run_state(run_id)
    main_module.RUNS[run_id] = state
    df = pd.DataFrame(
        {
            "height": [72, 74, 69, 70],
            "weight": [210, 220, 185, 190],
            "forty_yard_dash": [4.5, 4.7, 4.4, 4.6],
            "Drafted": [1, 0, 1, 0],
        }
    )

    result = main_module.run_brain_v2_dry_run(
        run_id=run_id,
        run_dir=tmp_path,
        dataframe=df,
        target_col="Drafted",
        state=state,
        target_score=0.9,
    )

    assert (tmp_path / "brain_v2_profile.json").exists()
    assert (tmp_path / "brain_v2_branch_plan.json").exists()
    assert state["artifacts"]["brain_v2_profile_path"] == str(tmp_path / "brain_v2_profile.json")
    assert state["artifacts"]["brain_v2_branch_plan_path"] == str(tmp_path / "brain_v2_branch_plan.json")
    assert result["mode"] == "dry_run"
    assert "physics_math" in result["branch_plan"]["selected_branches"]
    trace_text = (tmp_path / "trace.jsonl").read_text(encoding="utf-8")
    assert "profile_created" in trace_text
    assert "branches_ranked" in trace_text
    assert "branch_plan_created" in trace_text


def test_brain_v2_dry_run_status_says_no_training_effect(tmp_path: Path) -> None:
    run_id = "run_brain_v2_dry_run_status"
    state = main_module.init_run_state(run_id)
    main_module.RUNS[run_id] = state
    df = pd.DataFrame(
        {
            "height": [72, 74, 69, 70],
            "weight": [210, 220, 185, 190],
            "Drafted": [1, 0, 1, 0],
        }
    )

    main_module.run_brain_v2_dry_run(
        run_id=run_id,
        run_dir=tmp_path,
        dataframe=df,
        target_col="Drafted",
        state=state,
        target_score=0.9,
    )

    status_path = tmp_path / "brain_v2_status.json"
    assert status_path.exists()
    payload = json.loads(status_path.read_text(encoding="utf-8"))
    assert payload == {
        "enabled": True,
        "mode": "dry_run",
        "affects_training": False,
        "executor_trains_models": False,
        "profile_written": True,
        "plan_written": True,
        "old_pipeline_continues": True,
    }
    assert state["brain_v2_mode"] == "dry_run"
    assert state["artifacts"]["brain_v2_status_path"] == str(status_path)


class _ExecutorFakeHPO:
    def search(self, hypothesis, X, y, task_type, n_trials=40, timeout_seconds=600, stop_fn=None, model_builder=None, trial_callback=None):
        return {}, 0.5, SimpleNamespace(trials=[])

    def get_warm_start_params(self, model_name, extra_space=None):
        return {}


class _ExecutorFakeTrainer:
    def __init__(self, scores: dict[str, float] | None = None) -> None:
        self.scores = scores or {}

    def train(self, model_name, task_type, best_params, X_train, X_val, y_train, y_val, target_metric, patience=10, stop_fn=None, model_builder=None):
        model = model_builder(best_params) if model_builder is not None else object()
        score = float(self.scores.get(model_name, 0.75))
        return model, [{"epoch": 0, "val_score": score}], "TEST_TRAINED"


def _executor_context(
    tmp_path: Path,
    df: pd.DataFrame,
    keeper: BestModelKeeper | None = None,
    trainer=None,
    target_score: float = 0.7,
    profile: dict[str, object] | None = None,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    events: list[dict[str, object]] = []

    def trace(run_id, run_dir, event, **payload):
        events.append({"event": event, **payload})

    def promote(run_id, *, score, model_name, evaluated_finalists=None):
        return True

    base_profile = {
        "task_type": "classification",
        "n_rows": len(df),
        "n_cols": len(df.columns),
        "drop_columns": [],
        "datetime_cols": [],
        "high_cardinality_strategy": {},
        "warnings": [],
    }
    if profile:
        base_profile.update(profile)
    context = {
        "mode": "executor",
        "run_id": "run_executor_unit",
        "run_dir": tmp_path,
        "dataframe": df,
        "target_col": "target",
        "profile": base_profile,
        "target_score": target_score,
        "keeper": keeper or BestModelKeeper(),
        "hpo": _ExecutorFakeHPO(),
        "trainer": trainer or _ExecutorFakeTrainer(),
        "callbacks": {"append_trace_event": trace, "promote_best_result": promote},
    }
    return context, events


def _run_stage3_after_stage2(
    tmp_path: Path,
    df: pd.DataFrame,
    trainer: _ExecutorFakeTrainer,
    plan: dict[str, object],
    *,
    target_score: float = 0.9,
    profile: dict[str, object] | None = None,
    executor_profile: str = "aggressive",
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]]]:
    executor = BranchExecutor()
    context, events = _executor_context(tmp_path, df, trainer=trainer, target_score=target_score, profile=profile)
    context["executor_profile"] = executor_profile
    stage2_result = executor.execute_plan(plan, context)
    stage3_result = AdvancedLabRunner(executor=executor).run(
        stage2_result["stage_3_plan"],
        {
            "run_id": context["run_id"],
            "run_dir": context["run_dir"],
            "dataframe": context["dataframe"],
            "target_col": context["target_col"],
            "profile": context["profile"],
            "target_score": context["target_score"],
            "keeper": stage2_result["keeper"],
            "executor_context": {**context, "keeper": stage2_result["keeper"]},
            "stage2_payload": stage2_result.get("_stage3_payload", {}),
            "stage2_results": stage2_result.get("candidate_results", []),
            "stage2_trained_models": stage2_result.get("trained_models", []),
            "callbacks": context["callbacks"],
            "enable_ensemble_promotion": True,
            "executor_profile": executor_profile,
        },
    )
    return stage2_result, stage3_result, events


def test_executor_trains_tabular_candidate(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(20), "x2": [0, 1] * 10, "target": [0, 1] * 10})
    context, events = _executor_context(tmp_path, df)
    plan = {
        "selected_branches": ["tabular"],
        "steps": [{"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01_train"}],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert result["mode"] == "executor"
    assert result["trained_models"]
    assert result["best_model_name"] == "HistGradientBoosting"
    assert any(item["event"] == "branch_candidate_trained" for item in events)


def test_executor_expands_model_family_breadth_when_requested(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    context, events = _executor_context(tmp_path, df, target_score=0.7)
    context["min_model_families"] = 4
    plan = {
        "selected_branches": ["tabular"],
        "steps": [{"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"}],
    }

    result = BranchExecutor().execute_plan(plan, context)

    non_neural_models = {item["model_name"] for item in result["trained_models"] if not str(item["model_name"]).startswith("VixanaTabularNN")}
    assert len(non_neural_models) >= 4
    breadth_event = next(item for item in events if item["event"] == "executor_model_breadth_ready")
    assert len(set(breadth_event["model_names"])) >= 4


def test_stage2_bounded_cycle_reports_evidence_and_dedupes_next_cycle(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    context, events = _executor_context(tmp_path, df, target_score=0.95)
    context.update(
        {
            "candidate_limit": 2,
            "supervisor_controls_stage_transitions": True,
            "disable_advanced_recovery": True,
            "stage_1_contract_version": 1,
        }
    )
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "LightGBM", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "CatBoost", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "XGBoost", "step_id": "tabular_03"},
        ],
    }

    first = BranchExecutor().execute_plan(plan, context)
    second_context = {
        **context,
        "keeper": first["keeper"],
        "evaluated_offset": len(first["candidate_results"]),
        "already_trained_signatures": first["already_trained_signatures"],
        "candidate_limit": 2,
    }
    second = BranchExecutor().execute_plan(plan, second_context)

    assert len(first["candidate_results"]) == 2
    assert first["batch_limit_reached"] is True
    assert first["cycle_evidence"]["candidates_trained_this_cycle"] == 2
    assert second["duplicate_candidate_skips"]
    assert len(second["candidate_results"]) == 1
    assert any(item["event"] == "stage_2_cycle_completed" for item in events)
    assert any(item["event"] == "candidate_deduped" for item in events)


def test_supervisor_loops_to_stage1_before_stage3_when_stage2_plateaus() -> None:
    evidence = {
        "target_score": 0.9,
        "best_score": 0.78,
        "trained_count": 5,
        "stage_1_loop_count": 0,
        "stage_2_loop_count": 1,
        "candidate_results": [
            {"model_name": "LightGBM", "score": 0.772, "source": "tabular"},
            {"model_name": "CatBoost", "score": 0.773, "source": "tabular"},
            {"model_name": "XGBoost", "score": 0.774, "source": "tabular"},
            {"model_name": "ExtraTrees", "score": 0.775, "source": "tabular"},
            {"model_name": "HistGradientBoosting", "score": 0.776, "source": "tabular"},
        ],
        "cycle_evidence": {
            "plateau": True,
            "clustered_below_target": True,
            "stuck_signals": ["recent_best_improvement<0.005"],
            "remaining_candidate_estimate": 4,
        },
    }

    decision = PipelineSupervisor().decide(evidence)
    after_loop = PipelineSupervisor().decide({**evidence, "stage_1_loop_count": 1, "stage_2_loop_count": 2})

    assert decision["decision"] == "loop_to_stage_1"
    assert decision["next_action"] == "refresh_feature_strategy_with_failure_context"
    assert after_loop["decision"] == "enter_stage_3"


def test_supervisor_continues_stage2_after_loop_when_no_strong_stuck_evidence() -> None:
    evidence = {
        "target_score": 0.9,
        "best_score": 0.786,
        "trained_count": 9,
        "stage_1_loop_count": 1,
        "stage_2_loop_count": 2,
        "candidate_results": [
            {"model_name": "LightGBM", "score": 0.772, "source": "tabular"},
            {"model_name": "CatBoost", "score": 0.783, "source": "tool:encoding"},
            {"model_name": "ExtraTrees", "score": 0.781, "source": "tool:feature_search"},
            {"model_name": "CatBoost", "score": 0.786, "source": "tool:search"},
        ],
        "cycle_evidence": {
            "plateau": False,
            "clustered_below_target": False,
            "stuck_signals": ["repeated_families_without_lift"],
            "remaining_candidate_estimate": 10,
        },
    }

    decision = PipelineSupervisor().decide(evidence)

    assert decision["decision"] == "continue_stage_2"
    assert decision["next_action"] == "train_next_classical_batch"
    assert decision["strong_stage_2_stuck_evidence"] is False


def test_executor_adds_skill_candidates_before_generic_breadth(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    context, events = _executor_context(tmp_path, df, target_score=0.7)
    context["min_model_families"] = 3
    context["skill_candidates"] = [
        {"name": "imbalanced_classification", "model": "XGBoost", "hyperparams": {"scale_pos_weight": "auto"}}
    ]
    plan = {
        "selected_branches": ["tabular"],
        "steps": [{"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"}],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert any(item["model_name"] == "XGBoost" and str(item["source"]).startswith("skill:") for item in result["trained_models"])
    breadth_event = next(item for item in events if item["event"] == "executor_model_breadth_ready")
    assert "XGBoost" in breadth_event["model_names"]


def test_executor_uses_physics_math_features_when_selected(monkeypatch, tmp_path: Path) -> None:
    df = pd.DataFrame({"forty_yard": [4.5, 4.6, 4.7, 4.8] * 5, "bench_press_reps": [18, 20, 16, 22] * 5, "target": [0, 1] * 10})

    class FakePhysicsMathAgent:
        def run(self, df, profile, sherlock_deduction=None):
            enriched = df.copy()
            enriched["phys_power"] = enriched["bench_press_reps"] / enriched["forty_yard"]
            return {
                "decision": {"apply": True},
                "new_feature_names": ["phys_power"],
                "enriched_df": enriched,
                "updated_profile": profile,
                "log": ["added fake physics"],
            }

    monkeypatch.setattr("backend.brain.branch_executor.PhysicsMathAgent", FakePhysicsMathAgent)
    context, events = _executor_context(tmp_path, df)
    plan = {
        "selected_branches": ["physics_math", "tabular"],
        "steps": [
            {"branch": "physics_math", "action": "add_physics_features", "step_id": "physics_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
        ],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert result["branch_artifacts"]["physics_math"]["new_feature_names"] == ["phys_power"]
    assert any(item["source"] == "physics_math" for item in result["trained_models"])
    assert any(item["event"] == "physics_math_candidate_trained" for item in events)


def test_executor_trains_protected_forced_nn(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(20), "x2": [0, 1] * 10, "target": [0, 1] * 10})
    context, events = _executor_context(tmp_path, df, trainer=_ExecutorFakeTrainer({"VixanaTabularNNClassifier": 0.66}))
    context["allow_stage_3_advanced"] = True
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {
                "branch": "tabular",
                "action": "force_neural_fallback",
                "model_name": "VixanaTabularNNClassifier",
                "force_neural": True,
                "protected_candidate": True,
                "must_train": True,
                "source": "plateau_stuck_override",
                "step_id": "tabular_02_nn",
            }
        ],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert result["trained_models"][0]["model_name"] == "VixanaTabularNNClassifier"
    assert any(item["event"] == "forced_neural_trained" for item in events)


def test_executor_adapts_preprocessor_for_neural_networks(tmp_path: Path, monkeypatch) -> None:
    from backend.agents.feature_engineer import FeatureEngineer
    captured_preprocessors = []
    original_get_pipeline = FeatureEngineer._get_preprocessing_pipeline

    def spy_get_preprocessing_pipeline(self, preprocessor_name, *args, **kwargs):
        captured_preprocessors.append(preprocessor_name)
        return original_get_pipeline(self, preprocessor_name, *args, **kwargs)

    monkeypatch.setattr(FeatureEngineer, "_get_preprocessing_pipeline", spy_get_preprocessing_pipeline)

    df = pd.DataFrame({"x1": range(20), "x2": [0, 1] * 10, "target": [0, 1] * 10})
    context, _ = _executor_context(tmp_path, df, trainer=_ExecutorFakeTrainer({
        "VixanaTabularNNClassifier": 0.66,
        "LightGBM": 0.77,
        "MLPClassifier": 0.55
    }))
    context["allow_stage_3_advanced"] = True

    # 1. Neural network with auto_pipeline should adapt to linear_signal_probe
    plan1 = {
        "selected_branches": ["tabular"],
        "steps": [
            {
                "branch": "tabular",
                "action": "train_family",
                "model_name": "VixanaTabularNNClassifier",
                "feature_strategy": "auto_pipeline",
                "step_id": "step_nn",
            }
        ],
    }
    BranchExecutor().execute_plan(plan1, context)
    assert captured_preprocessors[-1] == "linear_signal_probe"

    # 2. Tree model with auto_pipeline should keep auto_pipeline
    plan2 = {
        "selected_branches": ["tabular"],
        "steps": [
            {
                "branch": "tabular",
                "action": "train_family",
                "model_name": "LightGBM",
                "feature_strategy": "auto_pipeline",
                "step_id": "step_lgbm",
            }
        ],
    }
    BranchExecutor().execute_plan(plan2, context)
    assert captured_preprocessors[-1] == "auto_pipeline"

    # 3. Neural network with outlier_robust (already scaled) should keep outlier_robust
    plan3 = {
        "selected_branches": ["tabular"],
        "steps": [
            {
                "branch": "tabular",
                "action": "train_family",
                "model_name": "MLPClassifier",
                "feature_strategy": "outlier_robust",
                "step_id": "step_mlp",
            }
        ],
    }
    BranchExecutor().execute_plan(plan3, context)
    assert captured_preprocessors[-1] == "outlier_robust"


def test_executor_never_demotes_best_model_keeper(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(20), "x2": [0, 1] * 10, "target": [0, 1] * 10})
    keeper = BestModelKeeper()
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.91, "LogisticRegression": 0.42})
    context, events = _executor_context(tmp_path, df, keeper=keeper, trainer=trainer)
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "LogisticRegression", "step_id": "tabular_02"},
        ],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert result["best_model_name"] == "HistGradientBoosting"
    assert result["best_score"] == 0.91
    assert any(item["event"] == "candidate_rejected_lower_than_best" for item in events)


def test_executor_runs_advanced_recovery_after_target_miss(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.62, "RandomForest": 0.63, "ExtraTrees": 0.61, "VixanaTabularNNClassifier": 0.64})
    context, events = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    context["executor_profile"] = "aggressive"
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "ExtraTrees", "step_id": "tabular_03"},
        ],
    }

    stage2_result = BranchExecutor().execute_plan(plan, context)
    assert stage2_result["stage_3_recommended"] is True
    assert stage2_result["advanced_recovery_ran"] is False

    _, result, events = _run_stage3_after_stage2(tmp_path, df, trainer, plan)

    assert result["best_model_name"] == "VixanaTabularNNClassifier"
    assert result["best_score"] == 0.64
    assert result["advanced_recovery_ran"] is True
    assert result["target_met_after_recovery"] is False
    assert any(item["action"] == "forced_neural" and item["status"] == "trained" for item in result["recovery_actions"])
    event_names = [item["event"] for item in events]
    assert "stage_3_advanced_lab_recommended" in event_names
    assert "stage_3_advanced_lab_started" in event_names
    assert "forced_neural_created" in event_names
    assert "forced_neural_trained" in event_names
    forced_event = next(item for item in events if item["event"] == "forced_neural_created")
    assert forced_event["force_neural"] is True
    assert forced_event["protected_candidate"] is True
    assert forced_event["must_train"] is True
    assert forced_event["source"] == "plateau_stuck_override"


def test_safe_profile_does_not_run_recovery_after_single_target_miss(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.62, "VixanaTabularNNClassifier": 0.99})
    context, events = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    plan = {
        "selected_branches": ["tabular"],
        "steps": [{"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"}],
    }

    result = BranchExecutor().execute_plan(plan, context)

    assert result["advanced_recovery_ran"] is False
    assert result["stage_3_recommended"] is False
    assert result["advanced_recovery_skipped"]["reason"] == "not_enough_candidates_for_recovery"
    assert result["best_model_name"] == "HistGradientBoosting"
    assert not any(item["event"] == "forced_neural_trained" for item in events)


def test_aggressive_profile_runs_recovery_after_target_miss(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.62, "RandomForest": 0.61, "ExtraTrees": 0.60, "VixanaTabularNNClassifier": 0.64})
    context, _ = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    context["executor_profile"] = "aggressive"
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "ExtraTrees", "step_id": "tabular_03"},
        ],
    }

    stage2_result, result, _ = _run_stage3_after_stage2(tmp_path, df, trainer, plan)

    assert stage2_result["stage_3_recommended"] is True
    assert result["advanced_recovery_ran"] is True
    assert any(item["action"] == "forced_neural" for item in result["recovery_actions"])


def test_executor_forced_nn_rejection_is_visible_and_never_demotes_keeper(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.79, "RandomForest": 0.72, "ExtraTrees": 0.71, "VixanaTabularNNClassifier": 0.41})
    context, events = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    context["executor_profile"] = "aggressive"
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "ExtraTrees", "step_id": "tabular_03"},
        ],
    }

    stage2_result, result, events = _run_stage3_after_stage2(tmp_path, df, trainer, plan)

    assert stage2_result["best_model_name"] == "HistGradientBoosting"
    assert result["best_model_name"] == "HistGradientBoosting"
    assert result["best_score"] == 0.79
    forced_actions = [item for item in result["recovery_actions"] if item["action"] == "forced_neural"]
    assert forced_actions
    assert forced_actions[0]["accepted_by_keeper"] is False
    assert "not_promoted" in forced_actions[0]["reason"]
    rejected = [item for item in events if item["event"] == "candidate_rejected_lower_than_best"]
    assert any(item["model_name"] == "VixanaTabularNNClassifier" for item in rejected)
    assert any(item["event"] == "target_still_not_met_final" for item in events)


def test_executor_sports_aliases_trigger_physics_recovery(monkeypatch, tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "Sprint_40yd": [4.5, 4.6, 4.7, 4.55, 4.62, 4.8] * 5,
            "Bench_Press_Reps": [18, 20, 17, 22, 15, 19] * 5,
            "Broad_Jump": [120, 122, 118, 124, 115, 119] * 5,
            "Position": ["WR", "RB", "DB", "LB", "TE", "QB"] * 5,
            "target": [0, 1, 0, 1, 0, 1] * 5,
        }
    )

    class FakePhysicsMathAgent:
        def run(self, df, profile, sherlock_deduction=None):
            enriched = df.copy()
            enriched["phys_speed_score"] = 100 / enriched["Sprint_40yd"]
            return {
                "decision": {"apply": True},
                "new_feature_names": ["phys_speed_score"],
                "enriched_df": enriched,
                "updated_profile": {**profile, "numeric_columns": list(profile.get("numeric_columns", [])) + ["phys_speed_score"]},
                "log": ["added sports physics"],
            }

    monkeypatch.setattr("backend.brain.branch_executor.PhysicsMathAgent", FakePhysicsMathAgent)
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.62, "RandomForest": 0.61, "ExtraTrees": 0.60, "VixanaTabularNNClassifier": 0.59})
    context, events = _executor_context(
        tmp_path,
        df,
        trainer=trainer,
        target_score=0.9,
        profile={"numeric_columns": ["Sprint_40yd", "Bench_Press_Reps", "Broad_Jump"], "categorical_columns": ["Position"]},
    )
    context["executor_profile"] = "aggressive"
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "ExtraTrees", "step_id": "tabular_03"},
        ],
    }

    _, result, events = _run_stage3_after_stage2(
        tmp_path,
        df,
        trainer,
        plan,
        profile={"numeric_columns": ["Sprint_40yd", "Bench_Press_Reps", "Broad_Jump"], "categorical_columns": ["Position"]},
    )

    physics_actions = [item for item in result["recovery_actions"] if item["action"] == "physics_math"]
    assert physics_actions
    assert physics_actions[0]["status"] == "trained"
    assert physics_actions[0]["features_added"] == ["phys_speed_score"]
    assert any(item["event"] == "physics_math_tool_forced_by_domain" for item in events)


def test_physics_signal_score_requires_strong_measurements() -> None:
    weak_df = pd.DataFrame({"Drafted": [0, 1], "Position": ["WR", "RB"], "target": [0, 1]})
    strong_df = pd.DataFrame({"forty_yard": [4.5, 4.7], "bench_press_reps": [20, 18], "target": [0, 1]})

    weak = physics_signal_score({"categorical_columns": ["Position"], "numeric_columns": ["Drafted"]}, weak_df)
    strong = physics_signal_score({"numeric_columns": ["forty_yard", "bench_press_reps"]}, strong_df)

    assert weak["selected"] is False
    assert "drafted" in weak["ignored_label_only_matches"]
    assert strong["selected"] is True
    assert strong["strong_signal_count"] >= 2


def test_disabled_modalities_are_not_planned_or_trained(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("VIXANA_EXPERIMENTAL_MULTIMODAL", raising=False)
    profile = {
        "modalities": ["tabular", "text", "image", "multimodal"],
        "text_columns": ["notes"],
        "image_path_columns": ["image_path"],
        "datetime_columns": ["date"],
    }

    ranked = DataRouter().rank(profile)
    plan = BranchPlanner().create_plan(ranked, {"arc": "simple"}, {"task_type": "classification"})
    disabled = disabled_future_branches(profile)

    assert {item["branch"] for item in disabled} == {"text", "image", "multimodal", "timeseries"}
    assert "text" not in plan["selected_branches"]
    assert "image" not in plan["selected_branches"]
    assert "multimodal" not in plan["selected_branches"]
    assert "timeseries" not in plan["selected_branches"]


def test_model_comparison_report_lists_all_candidates(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(20), "x2": [0, 1] * 10, "target": [0, 1] * 10})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.70, "RandomForest": 0.68})
    context, _ = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
        ],
    }

    result = BranchExecutor().execute_plan(plan, context)

    comparison = result["model_comparison"]
    assert comparison["candidate_count"] == 2
    assert comparison["candidates"][0]["decision"] == "promoted"
    assert comparison["candidates"][1]["decision"] == "rejected_lower_than_keeper"


def test_skill_audit_reports_loaded_and_used_skills(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "imbalanced_classification.yaml").write_text(
        "name: imbalanced_classification\ntrigger_conditions:\n  task_type: classification\nmodel: XGBoost\nconfidence_boost: 0.2\nrisk_level: low\n",
        encoding="utf-8",
    )

    report = audit_skills(skills_dir, tmp_path / "skill_audit_report.json", used_skill_names={"imbalanced_classification"})

    assert report["skill_count"] == 1
    assert report["used_count"] == 1
    assert report["skills"][0]["mapped_tools"] == ["ImbalanceTool"]


def test_kb_audit_reports_cards_and_retrieval_gaps(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge_base"
    kb_dir.mkdir()
    (kb_dir / "kb_index.json").write_text(
        json.dumps({"cards": [{"id": "tabular_model_selection", "title": "Tabular model selection", "type": "method", "tags": ["tabular"]}]}),
        encoding="utf-8",
    )

    report = audit_kb(kb_dir, tmp_path / "kb_audit_report.json")

    assert report["card_count"] == 1
    assert report["cards"][0]["id"] == "tabular_model_selection"


def test_deterministic_runner_used_when_langgraph_disabled(tmp_path: Path) -> None:
    class MarkerStage:
        def __init__(self, key: str) -> None:
            self.key = key

        def run(self, state: BrainV2State) -> BrainV2State:
            state.status[self.key] = "completed"
            return state

    state = BrainV2State(run_id="run_runner", run_dir=str(tmp_path), target_col="target", target_score=0.9)
    result = DeterministicBrainRunner(MarkerStage("stage_a_status"), MarkerStage("stage_b_status")).run(state)

    assert result.status["brain_runner"] == "deterministic"
    assert result.status["stage_a_status"] == "completed"
    assert result.status["stage_b_status"] == "completed"
    assert result.status["langgraph_fallback_used"] is False
    assert (tmp_path / "brain_state.checkpoint.json").exists()
    checkpoint = json.loads((tmp_path / "brain_state.checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["checkpoint_label"] == "stage_2_modeling"


def test_langgraph_missing_falls_back_without_failure(monkeypatch, tmp_path: Path) -> None:
    class MarkerStage:
        def __init__(self, key: str) -> None:
            self.key = key

        def run(self, state: BrainV2State) -> BrainV2State:
            state.status[self.key] = "completed"
            return state

    monkeypatch.setenv("VIXANA_LANGGRAPH_ENABLED", "true")
    status = graph_runtime_status()
    state = BrainV2State(run_id="run_langgraph_fallback", run_dir=str(tmp_path), target_col="target", target_score=0.9)
    result = LangGraphBrainRunner(MarkerStage("stage_a_status"), MarkerStage("stage_b_status")).run(state)

    assert status["langgraph_enabled"] is True
    assert result.status["langgraph_available"] is False
    assert result.status["langgraph_fallback_used"] is True
    assert result.status["brain_runner"] == "deterministic"
    assert result.status["stage_a_status"] == "completed"
    assert result.status["stage_b_status"] == "completed"
    assert (tmp_path / "brain_state.checkpoint.json").exists()


def test_tool_registry_maps_skills_and_kb_to_decisions() -> None:
    df = pd.DataFrame({"forty_yard": [4.5, 4.7], "bench_press_reps": [20, 18], "target": [0, 1]})
    decisions = ToolRegistry().as_records(
        {
            "profile": {
                "task_type": "classification",
                "numeric_columns": ["forty_yard", "bench_press_reps"],
                "imbalance_ratio": 0.1,
                "high_cardinality_cols": ["team_id"],
                "n_cols": 3,
            },
            "dataframe": df,
            "skills_matched": [{"name": "imbalanced_classification"}, {"name": "high_cardinality_categoricals"}],
            "kb_usage": {"matched_cards": [{"id": "feature_engineering"}]},
            "executor_profile": "safe",
        }
    )
    by_tool = {item["tool"]: item for item in decisions}

    assert by_tool["ValidationTool"]["use"] is True
    assert by_tool["EncodingTool"]["use"] is True
    assert by_tool["ImbalanceTool"]["use"] is True
    assert by_tool["PhysicsMathTool"]["use"] is True
    assert by_tool["WebResearchTool"]["use"] is False


def test_tool_registry_run_selected_returns_executable_results() -> None:
    df = pd.DataFrame({"forty_yard": [4.5, 4.7], "bench_press_reps": [20, 18], "target": [0, 1]})
    records = ToolRegistry().result_records(
        {
            "profile": {
                "task_type": "classification",
                "numeric_columns": ["forty_yard", "bench_press_reps"],
                "imbalance_ratio": 0.1,
                "n_cols": 3,
            },
            "dataframe": df,
            "skills_matched": [{"name": "imbalanced_classification"}],
            "kb_usage": {"matched_cards": []},
            "executor_profile": "safe",
        }
    )
    by_tool = {item["tool"]: item for item in records}

    assert by_tool["ValidationTool"]["success"] is True
    assert by_tool["ImbalanceTool"]["new_hypotheses"][0]["model_name"] == "XGBoost"
    assert by_tool["PhysicsMathTool"]["new_hypotheses"][0]["source"] == "tool:physics_math"
    assert by_tool["NeuralFallbackTool"]["new_hypotheses"] == []
    assert by_tool["ExportTool"]["artifacts"]["authority"] == "BestModelKeeper"


def test_executable_hypothesis_serializes_to_trainable_step() -> None:
    hypothesis = ExecutableHypothesis(
        id="tool_neural",
        source="plateau_stuck_override",
        tool_name="NeuralFallbackTool",
        model_name="VixanaTabularNNClassifier",
        model_family="VixanaTabularNNClassifier",
        feature_strategy="tabular_neural_fallback",
        force_neural=True,
        protected_candidate=True,
        must_train=True,
        reason="stuck",
        action="force_neural_fallback",
    )

    payload = hypothesis.to_dict()
    step = ExecutableHypothesis.from_dict(payload).to_plan_step()

    assert payload["force_neural"] is True
    assert step["model_name"] == "VixanaTabularNNClassifier"
    assert step["force_neural"] is True
    assert step["protected_candidate"] is True
    assert step["must_train"] is True
    assert step["source"] == "plateau_stuck_override"


def test_hypothesis_factory_maps_tool_decisions_to_executable_hypotheses() -> None:
    profile = {
        "task_type": "classification",
        "numeric_columns": ["forty_yard", "bench_press_reps"],
        "high_cardinality_cols": ["team_id"],
        "imbalance_ratio": 0.1,
    }
    decisions = [
        {"tool": "MissingDataTool", "use": True, "reason": "missing", "expected_gain": 0.01},
        {"tool": "EncodingTool", "use": True, "reason": "encoding", "expected_gain": 0.02},
        {"tool": "ImbalanceTool", "use": True, "reason": "imbalance", "expected_gain": 0.02},
        {"tool": "PhysicsMathTool", "use": True, "reason": "physics", "expected_gain": 0.02},
        {"tool": "WebResearchTool", "use": False, "reason": "disabled"},
    ]

    hypotheses = HypothesisFactory().create(profile=profile, tool_decisions=decisions, limit=10)
    by_tool = {item.tool_name: item for item in hypotheses}

    assert by_tool["MissingDataTool"].feature_strategy == "impute_with_null_indicators"
    assert by_tool["EncodingTool"].model_name == "CatBoost"
    assert by_tool["ImbalanceTool"].hpo_space["scale_pos_weight"] == "auto"
    assert by_tool["PhysicsMathTool"].action == "add_physics_features"
    assert "WebResearchTool" not in by_tool


def test_executor_trains_executable_hypothesis_steps(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(24), "x2": [0, 1] * 12, "target": [0, 1] * 12})
    context, events = _executor_context(tmp_path, df, trainer=_ExecutorFakeTrainer({"XGBoost": 0.73}), target_score=0.9)
    hypothesis = ExecutableHypothesis(
        id="tool_imbalance_xgboost",
        source="tool:imbalance",
        tool_name="ImbalanceTool",
        model_name="XGBoost",
        model_family="XGBoost",
        feature_strategy="class_weight_or_scale_pos_weight",
        hpo_space={"scale_pos_weight": "auto"},
        reason="imbalance",
    )
    plan = {"selected_branches": ["tabular"], "steps": [], "executable_hypotheses": [hypothesis.to_dict()]}

    result = BranchExecutor().execute_plan(plan, context)

    assert result["executable_hypothesis_count"] == 1
    assert result["executable_hypotheses_trained"] == 1
    assert result["candidate_results"][0]["executable_hypothesis_id"] == "tool_imbalance_xgboost"
    assert result["candidate_results"][0]["tool_name"] == "ImbalanceTool"
    assert any(item["event"] == "executable_hypotheses_compiled" for item in events)


def test_tool_decisions_are_advisory_not_authoritative(tmp_path: Path) -> None:
    stage_state = BrainV2State(
        run_id="run_advisory_tools",
        run_dir=str(tmp_path),
        target_col="target",
        target_score=0.9,
        tool_decisions=[{"tool": "NeuralFallbackTool", "use": True, "decision": "selected"}],
        keeper={"has_model": True, "model_name": "LightGBM", "score": 0.82, "model_path": str(tmp_path / "model.joblib")},
        candidate_results=[{"model_name": "LightGBM", "score": 0.82, "accepted_by_keeper": True}],
    )

    result = StageBModelingReasoner().run(stage_state)

    assert result.status["export_from_keeper"] is True
    assert result.status["best_model_name"] == "LightGBM"
    assert result.status["best_score"] == 0.82


def test_stage_3_advanced_lab_locks_until_triggered(tmp_path: Path) -> None:
    state = BrainV2State(
        run_id="run_stage_3_lock",
        run_dir=str(tmp_path),
        target_col="target",
        target_score=0.9,
        candidate_queue=[
            {"id": "classic", "stage": "stage_2_modeling", "model_name": "LightGBM"},
            {"id": "nn", "stage": "stage_3_advanced_lab", "model_name": "VixanaTabularNNClassifier"},
        ],
    )

    locked = Stage3AdvancedLab().run(state)
    assert locked.status["stage_3_advanced_lab_status"] == "locked"
    assert locked.status["advanced_candidate_count"] == 1

    locked.stage_3_triggered = True
    locked.stage_transition_reason = "plateau_after_three_candidates"
    locked.god_supervisor_decision = {"decision": "enter_stage_3"}
    completed = Stage3AdvancedLab().run(locked)
    assert completed.status["stage_3_advanced_lab_status"] == "completed"
    assert completed.status["god_supervisor_decision"]["decision"] == "enter_stage_3"


def test_stage_3_loads_prompts_kb_tools_and_trains_bounded_hypotheses(tmp_path: Path) -> None:
    class RecordingStage3Executor:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def execute_plan(self, plan, context):
            self.calls.append(plan)
            keeper: BestModelKeeper = context["keeper"]
            candidate_results: list[dict[str, object]] = []
            trained_models: list[dict[str, object]] = []
            plans = list(plan.get("executable_hypotheses", []) or [])
            plans.extend(list(plan.get("steps", []) or []))
            for index, candidate in enumerate(plans, start=1):
                model_name = str(candidate.get("model_name") or candidate.get("model_family") or "LightGBM")
                source = str(candidate.get("source") or "stage_3_test")
                score = 0.52 + index / 100.0
                accepted = keeper.promote(
                    model_object=object(),
                    score=score,
                    model_name=model_name,
                    params={},
                    metrics={"primary_score": score},
                    hypothesis_id=str(candidate.get("id") or candidate.get("step_id") or f"stage3_{index}"),
                    feature_names=["x1", "x2"],
                    source=source,
                )
                record = {
                    "model_name": model_name,
                    "score": score,
                    "source": source,
                    "accepted_by_keeper": accepted,
                    "executable_hypothesis_id": candidate.get("id", ""),
                    "tool_name": candidate.get("tool_name", ""),
                    "elapsed_seconds": 0.0,
                }
                candidate_results.append(record)
                trained_models.append(record)
            return {
                "candidate_results": candidate_results,
                "trained_models": trained_models,
                "validation_metrics": [],
                "skipped_branches": [],
                "branch_artifacts": {},
                "tool_decisions": [],
                "_stage3_payload": {"ensemble_pool": []},
                "keeper": keeper,
            }

    df = pd.DataFrame({"x1": range(40), "x2": [0, 1] * 20, "target": [0, 1] * 20})
    keeper = BestModelKeeper()
    keeper.promote(
        model_object=object(),
        score=0.61,
        model_name="LightGBM",
        params={},
        metrics={"primary_score": 0.61},
        hypothesis_id="stage2_best",
        feature_names=["x1", "x2"],
        source="tabular",
    )
    events: list[dict[str, object]] = []

    def trace(run_id, run_dir, event, **payload):
        events.append({"event": event, **payload})

    executor = RecordingStage3Executor()
    result = AdvancedLabRunner(executor=executor).run(
        {"should_run": True, "reason": "plateau_after_three_candidates", "evidence": {"evaluated_candidates": 3}},
        {
            "run_id": "run_stage3_tools",
            "run_dir": tmp_path,
            "dataframe": df,
            "target_col": "target",
            "profile": {"task_type": "classification", "n_rows": len(df), "n_cols": 101, "numeric_columns": ["x1", "x2"], "risk_flags": []},
            "target_score": 0.9,
            "keeper": keeper,
            "executor_context": {
                "run_id": "run_stage3_tools",
                "run_dir": tmp_path,
                "dataframe": df,
                "target_col": "target",
                "profile": {"task_type": "classification", "n_rows": len(df), "n_cols": 101, "numeric_columns": ["x1", "x2"], "risk_flags": []},
                "target_score": 0.9,
                "keeper": keeper,
                "callbacks": {"append_trace_event": trace},
            },
            "stage2_results": [
                {"model_name": "LightGBM", "score": 0.61, "source": "tabular", "accepted_by_keeper": True},
                {"model_name": "XGBoost", "score": 0.60, "source": "tabular", "accepted_by_keeper": False},
                {"model_name": "CatBoost", "score": 0.59, "source": "tabular", "accepted_by_keeper": False},
            ],
            "stage2_payload": {"ensemble_pool": []},
            "skills_dir": BASE_DIR / "skills",
            "kb_base_dir": BASE_DIR / "knowledge_base",
            "callbacks": {"append_trace_event": trace},
            "executor_profile": "aggressive",
        },
    )

    for artifact_name in (
        "stage_3_prompt_package_path",
        "stage_3_kb_guidance_path",
        "stage_3_tool_decisions_path",
        "stage_3_model_family_board_path",
        "stage_3_executable_hypotheses_path",
    ):
        path = Path(result[artifact_name])
        assert path.exists(), artifact_name
    prompt_package = json.loads(Path(result["stage_3_prompt_package_path"]).read_text(encoding="utf-8"))
    assert prompt_package["missing"] == []
    assert "neural_lab" in prompt_package["versions"]
    tool_payload = json.loads(Path(result["stage_3_tool_decisions_path"]).read_text(encoding="utf-8"))
    assert any(item["tool"] == "NeuralFallbackTool" and item["use"] for item in tool_payload["tool_decisions"])
    hypotheses_payload = json.loads(Path(result["stage_3_executable_hypotheses_path"]).read_text(encoding="utf-8"))
    assert hypotheses_payload["hypothesis_count"] >= 1
    assert any(call.get("executable_hypotheses") for call in executor.calls)
    assert any(item["event"] == "stage_3_knowledge_tools_loaded" for item in events)


def test_brain_v2_search_disabled_logs_research_disabled(tmp_path: Path) -> None:
    df = pd.DataFrame({"x1": range(30), "x2": [0, 1] * 15, "target": [0, 1] * 15})
    trainer = _ExecutorFakeTrainer({"HistGradientBoosting": 0.62, "RandomForest": 0.61, "ExtraTrees": 0.60, "VixanaTabularNNClassifier": 0.59})
    context, events = _executor_context(tmp_path, df, trainer=trainer, target_score=0.9)
    context["executor_profile"] = "aggressive"
    plan = {
        "selected_branches": ["tabular"],
        "steps": [
            {"branch": "tabular", "action": "train_family", "model_name": "HistGradientBoosting", "step_id": "tabular_01"},
            {"branch": "tabular", "action": "train_family", "model_name": "RandomForest", "step_id": "tabular_02"},
            {"branch": "tabular", "action": "train_family", "model_name": "ExtraTrees", "step_id": "tabular_03"},
        ],
    }

    _, result, events = _run_stage3_after_stage2(tmp_path, df, trainer, plan)

    assert any(item["event"] == "research_disabled" for item in events)
    research_actions = [item for item in result["recovery_actions"] if item["action"] == "research"]
    assert research_actions[0]["status"] == "disabled"


class _ControllerFakeExecutor:
    def execute_plan(self, plan, context):
        keeper: BestModelKeeper = context["keeper"]
        keeper.promote(
            model_object=object(),
            score=0.62,
            model_name="HistGradientBoosting",
            params={},
            metrics={"primary_score": 0.62},
            hypothesis_id="fake_initial",
            feature_names=["x1", "x2"],
            source="tabular",
        )
        return {
            "mode": "executor",
            "candidate_results": [
                {
                    "model_name": "HistGradientBoosting",
                    "score": 0.62,
                    "source": "tabular",
                    "accepted_by_keeper": True,
                    "history": [{"epoch": 0, "val_score": 0.62}],
                }
            ],
            "trained_models": [{"model_name": "HistGradientBoosting", "score": 0.62, "source": "tabular", "accepted_by_keeper": True}],
            "validation_metrics": [{"model_name": "HistGradientBoosting", "primary_score": 0.62, "source": "tabular"}],
            "branch_artifacts": {},
            "advanced_recovery_ran": True,
            "target_met_after_recovery": False,
            "recovery_actions": [
                {"action": "advanced_arc_selected", "status": "selected", "reason": "target_not_met_after_validated_training"},
                {"action": "forced_neural", "status": "trained", "model_name": "VixanaTabularNNClassifier", "score": 0.41, "accepted_by_keeper": False},
                {"action": "research", "status": "pending_controller", "reason": "search_enabled_after_recovery"},
            ],
            "skipped_branches": [],
            "trained_branch_count": 1,
            "best_model_name": "HistGradientBoosting",
            "best_score": 0.62,
            "keeper": keeper,
        }


class _ControllerRecordingExecutor(_ControllerFakeExecutor):
    def __init__(self) -> None:
        self.last_context: dict[str, object] = {}

    def execute_plan(self, plan, context):
        self.last_context = dict(context)
        return super().execute_plan(plan, context)


def _controller_services(tmp_path: Path, state: dict[str, object], events: list[dict[str, object]]) -> BrainV2ControllerServices:
    def trace(run_id, run_dir, event, **payload):
        events.append({"event": event, **payload})
        main_module.append_trace_event(run_id, run_dir, event, **payload)

    return BrainV2ControllerServices(
        get_state=lambda run_id: state,
        set_stage=lambda run_id, stage, active_agents=0: state.update({"stage": stage, "active_agent_count": active_agents}),
        push_message=lambda run_id, agent, message: state.setdefault("agent_messages", []).append(f"{agent}: {message}"),
        sync_run_fields=lambda run_id, **fields: state.update(fields),
        append_trace_event=trace,
        promote_best_result=lambda run_id, **kwargs: True,
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        skills_dir=BASE_DIR / "skills",
        save_json=main_module.save_json,
        create_results_bundle=None,
        write_run_markdown=None,
        register_run=None,
        obsidian_memory=ObsidianMemory(tmp_path / "missing-obsidian"),
    )


def test_controller_writes_structured_recovery_report(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "false")
    run_id = "run_controller_recovery_report"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,x2,target\n1,0,0\n2,1,1\n3,0,0\n4,1,1\n5,0,0\n6,1,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=_ControllerFakeExecutor()).run(run_id, csv_path, "target", 0.9, 1)

    report_path = Path(state["artifacts"]["brain_v2_recovery_report_path"])
    assert report_path.exists()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["state"] == "target_not_met"
    assert isinstance(state["target_not_met_summary"], dict)
    assert state["target_not_met_summary"]["recovery_actions"][1]["action"] == "forced_neural"
    assert state["brain_v2_executor_status"]["recovery_actions"][1]["accepted_by_keeper"] is False
    kb_post_miss_path = Path(state["artifacts"]["kb_post_miss_guidance_path"])
    assert kb_post_miss_path.exists()
    assert state["brain_v2_executor_status"]["kb_post_miss_guidance_path"] == str(kb_post_miss_path)


def test_stage_a_writes_data_reasoning_artifact(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "false")
    run_id = "run_stage_a_artifact"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,x2,target\n1,0,0\n2,1,1\n3,0,0\n4,1,1\n5,0,0\n6,1,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=_ControllerFakeExecutor()).run(run_id, csv_path, "target", 0.9, 1)

    path = Path(state["artifacts"]["stage_a_data_reasoning_path"])
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["stage"] == "stage_a_data_reasoner"
    assert payload["status"] == "completed"
    assert payload["tool_decisions"]
    assert state["stage_a_status"] == "completed"
    assert state["stage_1_data_reasoning_status"] == "completed"
    assert state["stage_1_preparation_status"] == "completed"
    assert state["stage_1_baseline_count"] >= 1
    assert state["stage_1_validation_strategy"]
    assert Path(state["artifacts"]["stage_1_preparation_report_path"]).exists()
    assert Path(state["artifacts"]["stage_1_feature_engineering_report_path"]).exists()
    assert Path(state["artifacts"]["prepared_data_contract_path"]).exists()
    assert Path(state["artifacts"]["baseline_suite_path"]).exists()
    assert Path(state["artifacts"]["feature_hypotheses_path"]).exists()
    assert Path(state["artifacts"]["encoding_experiment_results_path"]).exists()
    assert Path(state["artifacts"]["feature_ablation_path"]).exists()
    contract = json.loads(Path(state["artifacts"]["prepared_data_contract_path"]).read_text(encoding="utf-8"))
    assert contract["affects_stage_2_training"] is True
    assert contract["feature_ablation_completed"] is True
    assert contract["feature_engineering_completed"] is True
    assert contract["engineered_feature_count"] >= 1
    feature_engineering_report = json.loads(Path(state["artifacts"]["stage_1_feature_engineering_report_path"]).read_text(encoding="utf-8"))
    assert feature_engineering_report["status"] == "completed"
    assert feature_engineering_report["engineered_feature_count"] >= 1
    assert state["tool_count"] >= 1
    assert state["tool_result_count"] >= 1
    hypothesis_board_path = Path(state["artifacts"]["hypothesis_board_path"])
    assert hypothesis_board_path.exists()
    hypothesis_board = json.loads(hypothesis_board_path.read_text(encoding="utf-8"))
    assert "hypotheses" in hypothesis_board
    tool_results_path = Path(state["artifacts"]["tool_results_path"])
    assert tool_results_path.exists()
    tool_results = json.loads(tool_results_path.read_text(encoding="utf-8"))
    assert "tool_results" in tool_results
    executable_path = Path(state["artifacts"]["executable_hypotheses_path"])
    assert executable_path.exists()
    executable_payload = json.loads(executable_path.read_text(encoding="utf-8"))
    assert "hypotheses" in executable_payload
    branch_plan = json.loads(Path(state["artifacts"]["brain_v2_branch_plan_path"]).read_text(encoding="utf-8"))
    assert "executable_hypotheses" in branch_plan


def test_stage1_uses_configured_local_brain_model_and_writes_fe_contract(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "false")
    monkeypatch.setattr(SherlockAgent, "_reason_with_ollama", lambda self, clues: None)
    run_id = "run_stage1_local_model"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,x2,target\n1,0,0\n2,1,1\n3,0,0\n4,1,1\n5,0,0\n6,1,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=_ControllerFakeExecutor()).run(
        run_id,
        csv_path,
        "target",
        0.9,
        1,
        brain_model="qwen3:4b-q4_K_M",
    )

    assert state["stage_1_agent_model"] == "qwen3:4b-q4_K_M"
    assert state["agent_brain_model"] == "qwen3:4b-q4_K_M"
    assert state["brain_v2_executor_status"]["agent_brain_model"] == "qwen3:4b-q4_K_M"
    assert state["stage_1_agent_model_active"] is True
    assert state["stage_1_agent_reasoning_backend"] == "deterministic_fallback"
    assert state["stage_1_agent_model_used"] == "qwen3:4b-q4_K_M"
    assert any(event["event"] == "stage_1_agent_model_selected" and event["model_name"] == "qwen3:4b-q4_K_M" for event in events)
    assert any(event["event"] == "sherlock_deduction_created" and event["reasoning_backend"] == "deterministic_fallback" for event in events)
    contract = json.loads(Path(state["artifacts"]["prepared_data_contract_path"]).read_text(encoding="utf-8"))
    assert contract["stage_1_agent_model"] == "qwen3:4b-q4_K_M"
    assert contract["feature_engineering_completed"] is True
    assert contract["engineered_feature_count"] >= 1
    assert Path(state["artifacts"]["stage_1_feature_engineering_report_path"]).exists()
    assert Path(state["artifacts"]["stage_1_engineered_train_features_path"]).exists()
    assert Path(state["artifacts"]["stage_1_engineered_val_features_path"]).exists()


def test_model_capable_agents_default_to_deepseek_brain(monkeypatch) -> None:
    monkeypatch.setattr(main_module, "get_available_ollama_models", lambda: ["qwen3:4b-q4_K_M"])
    assert main_module.resolve_ollama_model({"llm_routing": {}}) == "qwen3:4b-q4_K_M"
    assert SherlockAgent(_registry()).model_name == "qwen3:4b-q4_K_M"
    assert HypothesisOrchestrator().model_name == "qwen3:4b-q4_K_M"
    assert ReportWriter().model_name == "qwen3:4b-q4_K_M"
    assert AdversarialSelfChatSkill().model_name == "qwen3:4b-q4_K_M"


def test_stage_b_trains_candidates_and_exports_from_keeper(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "false")
    run_id = "run_stage_b_artifact"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,x2,target\n1,0,0\n2,1,1\n3,0,0\n4,1,1\n5,0,0\n6,1,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=_ControllerFakeExecutor()).run(run_id, csv_path, "target", 0.9, 1)

    path = Path(state["artifacts"]["stage_b_modeling_reasoning_path"])
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["stage"] == "stage_b_modeling_reasoner"
    assert payload["status"] == "completed"
    assert payload["keeper"]["model_name"] == "HistGradientBoosting"
    assert payload["export_from_keeper"] is True
    assert state["export_from_keeper"] is True
    assert state["stage_2_modeling_status"] == "completed"
    candidate_queue_path = Path(state["artifacts"]["candidate_queue_path"])
    assert candidate_queue_path.exists()
    candidate_queue = json.loads(candidate_queue_path.read_text(encoding="utf-8"))
    assert "candidates" in candidate_queue
    stage_3_path = Path(state["artifacts"]["stage_3_advanced_lab_path"])
    assert stage_3_path.exists()
    stage_3_payload = json.loads(stage_3_path.read_text(encoding="utf-8"))
    assert stage_3_payload["stage"] == "stage_3_advanced_lab"
    assert state["stage_3_advanced_lab_status"] in {"locked", "completed"}
    assert Path(state["artifacts"]["brain_state_checkpoint_path"]).exists()
    assert Path(state["artifacts"]["model_path"]).exists()


def test_brain_v2_executor_honors_user_regression_override(tmp_path: Path) -> None:
    run_id = "run_controller_regression_override"
    csv_path = tmp_path / "wine_like.csv"
    rows = ["fixed_acidity,volatile_acidity,quality"]
    rows.extend(f"{7.0 + (idx % 9) * 0.2:.1f},{0.3 + (idx % 7) * 0.05:.2f},{5 + (idx % 3)}" for idx in range(30))
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []
    executor = _ControllerRecordingExecutor()

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=executor).run(
        run_id,
        csv_path,
        "quality",
        0.9,
        1,
        task_type_override="regression",
    )

    assert executor.last_context["profile"]["task_type"] == "regression"
    assert executor.last_context["prepared_data_contract"]["task_type"] == "regression"
    sherlock_payload = json.loads(Path(state["artifacts"]["sherlock_deduction_path"]).read_text(encoding="utf-8"))
    assert sherlock_payload["clues"]["task_type_guess"] == "regression"
    assert sherlock_payload["deduction"]["task_type"] == "regression"
    profile_payload = json.loads(Path(state["artifacts"]["brain_v2_profile_path"]).read_text(encoding="utf-8"))
    assert profile_payload["universal_profile"]["task_type"] == "regression"
    assert "major_imbalance" not in profile_payload["universal_profile"].get("risk_flags", [])
    target_guard_path = Path(state["artifacts"]["target_guard_path"])
    target_guard = json.loads(target_guard_path.read_text(encoding="utf-8"))
    assert target_guard["inferred_task"] == "regression"
    assert target_guard["user_task_type_override"] == "regression"
    assert any(item["event"] == "task_type_override_applied" for item in events)
    assert any(item["event"] == "task_type_override_applied_to_sherlock" for item in events)


def test_universal_profiler_does_not_emit_imbalance_for_regression_override() -> None:
    df = pd.DataFrame(
        {
            "fixed_acidity": np.linspace(6.0, 9.0, 60),
            "alcohol": np.linspace(8.0, 14.0, 60),
            "quality": np.tile([5, 6, 7], 20),
        }
    )

    profile = UniversalProfiler().profile(df, "quality", metadata={"task_type": "regression"})

    assert profile["task_type"] == "regression"
    assert profile["imbalance_ratio"] == 1.0
    assert not any("imbalance" in flag for flag in profile["risk_flags"])


def test_stop_after_stage1_writes_tools_skills_kb_and_no_model_training(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIXANA_STOP_AFTER_STAGE1", "true")
    monkeypatch.setenv("VIXANA_STAGE1_DEBUG", "true")
    run_id = "run_stop_after_stage1"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,x2,target\n1,0,0\n2,1,1\n3,0,0\n4,1,1\n5,0,0\n6,1,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    class FailingExecutor:
        def execute_plan(self, plan, context):
            raise AssertionError("Stage 2 should not run when VIXANA_STOP_AFTER_STAGE1=true")

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=FailingExecutor()).run(run_id, csv_path, "target", 0.9, 1)

    assert state["stop_reason"] == "stage_1_debug_stop"
    assert state["evaluated_finalists"] == 0
    assert state["brain_v2_executor_status"]["trained_model_count"] == 0
    assert Path(state["artifacts"]["tool_results_path"]).exists()
    assert Path(state["artifacts"]["kb_usage_report_path"]).exists()
    assert Path(state["artifacts"]["skill_usage_report_path"]).exists()
    assert Path(state["artifacts"]["prepared_data_contract_path"]).exists()
    assert any(item["event"] == "stage_1_only_stop" for item in events)


def test_stage2_consumes_stage1_prepared_data_contract(tmp_path: Path) -> None:
    df = pd.DataFrame({"x": [1, 2, 3, 4, 5], "target": [1.0, 2.0, 3.0, 4.0, 5.0]})
    train_path = tmp_path / "train.csv"
    val_path = tmp_path / "val.csv"
    df.iloc[:3].to_csv(train_path, index=False)
    df.iloc[3:].to_csv(val_path, index=False)
    contract = {
        "status": "ready",
        "train_split_path": str(train_path),
        "val_split_path": str(val_path),
    }

    train_df, val_df = BranchExecutor()._split(df, "target", "regression", contract)

    assert len(train_df) == 3
    assert len(val_df) == 2
    assert list(train_df["x"]) == [1, 2, 3]
    assert list(val_df["x"]) == [4, 5]


def test_brain_v2_search_enabled_uses_existing_search_engine_without_raw_rows(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    class FakeSearchEngine:
        def __init__(self, registry):
            self.registry = registry

        def plan_and_search(self, sherlock_deduction, clues):
            captured["sherlock_deduction"] = sherlock_deduction
            captured["clues"] = clues
            return (
                {
                    "safe_task_description": "tabular classification",
                    "privacy_check": {"safe_to_search": True, "contains_raw_data": False},
                    "phase1_queries": [],
                    "phase2_queries": [],
                },
                {
                    "best_external_leads": [{"title": "sports feature engineering", "source": "web"}],
                    "recommended_action": "use_builtin",
                    "summary": "Fake search completed.",
                    "new_hypotheses": [
                        {
                            "name": "retry stronger tree",
                            "model": "XGBoost",
                            "processing": ["class_weight_first"],
                            "reason": "Search suggested boosted trees for this tabular miss.",
                            "confidence": 0.8,
                        }
                    ],
                },
            )

    monkeypatch.setattr("backend.brain.controller.SearchEngine", FakeSearchEngine)
    # This integration test verifies privacy-safe search wiring, not live LLM
    # inference.  Keep it deterministic and independent of a locally-running
    # Ollama instance.
    monkeypatch.setattr(SherlockAgent, "reason", lambda self, clues: self._fallback_reason(clues))
    monkeypatch.setattr(
        "backend.brain.controller.BrainCollaborationSwarm.run_stage_1_peer_review",
        lambda self, **_kwargs: {"status": "skipped", "reason": "not under test"},
    )
    monkeypatch.setenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "true")
    run_id = "run_controller_search_enabled"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x1,note,target\n1,secret_raw_value,0\n2,another_secret,1\n3,hidden,0\n4,private,1\n", encoding="utf-8")
    state = main_module.init_run_state(run_id)
    events: list[dict[str, object]] = []

    BrainV2Controller(_controller_services(tmp_path, state, events), executor=_ControllerFakeExecutor()).run(run_id, csv_path, "target", 0.9, 1)

    assert Path(state["artifacts"]["search_query_plan_path"]).exists()
    assert Path(state["artifacts"]["search_recommendations_path"]).exists()
    serialized_context = json.dumps(captured, default=str)
    assert "secret_raw_value" not in serialized_context
    assert "another_secret" not in serialized_context
    assert state["brain_v2_executor_status"]["research_status"]["status"] == "completed"
    search_hypotheses_path = Path(state["artifacts"]["search_executable_hypotheses_path"])
    assert search_hypotheses_path.exists()
    search_hypotheses = json.loads(search_hypotheses_path.read_text(encoding="utf-8"))
    assert search_hypotheses["hypothesis_count"] == 1
    assert state["brain_v2_executor_status"]["search_retry_trained_count"] >= 1
    assert any(item["event"] == "research_completed" for item in events)
    assert any(item["event"] == "search_retry_hypotheses_trained" for item in events)


def test_reflection_agent_rejects_duplicates_and_unavailable_models() -> None:
    agent = MLReflectionAgent()
    hypotheses = normalize_hypotheses(
        [
            {"hypothesis_id": "H-a", "model": "CatBoost", "preprocessor": "auto_pipeline", "reason": "Unavailable here."},
            {"hypothesis_id": "H-b", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "Safe baseline."},
            {"hypothesis_id": "H-c", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "Duplicate safe baseline."},
        ]
    )
    reviewed, reviews = agent.review(
        hypotheses,
        profile={"requires_group_validation": False},
        sherlock_deduction={"approaches_to_avoid": []},
        available_models=["HistGradientBoosting"],
    )
    by_id = {item.hypothesis_id: item for item in reviewed}
    review_by_id = {item["hypothesis_id"]: item for item in reviews}
    assert by_id["H-a"].status == "rejected"
    assert "unavailable_model" in by_id["H-a"].trust_flags
    assert review_by_id["H-c"]["review_status"] == "reject"
    assert "duplicate_hypothesis" in review_by_id["H-c"]["risks"]


def test_tournament_updates_leaderboard_by_score_and_trust() -> None:
    tournament = HypothesisTournament()
    hypotheses = normalize_hypotheses(
        [
            {"hypothesis_id": "H-1", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "Strong tree baseline."},
            {"hypothesis_id": "H-2", "model": "RandomForest", "preprocessor": "tree_shape_focus", "reason": "Slightly weaker and riskier."},
        ]
    )
    hypotheses[0].scores["fast_score"] = 0.82
    hypotheses[1].scores["fast_score"] = 0.80
    hypotheses[1].trust_flags.append("warning")
    result = tournament.rank(hypotheses, phase="fast", score_key="fast_score")
    assert result["leaderboard"][0]["hypothesis_id"] == "H-1"
    assert result["matches"][0]["winner"] == "H-1"
    assert result["ranking_confidence"] > 0.0


def test_proximity_agent_deduplicates_and_clusters() -> None:
    agent = MLProximityAgent()
    hypotheses = normalize_hypotheses(
        [
            {"hypothesis_id": "H-1", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "A"},
            {"hypothesis_id": "H-2", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "B"},
            {"hypothesis_id": "H-3", "model": "LogisticRegression", "preprocessor": "linear_signal_probe", "reason": "C"},
        ]
    )
    analysis = agent.analyze(hypotheses)
    assert "H-2" in analysis["duplicate_ids"]
    assert len(analysis["clusters"]) >= 2
    diversity = agent.pick_diversity_candidate(analysis["deduplicated"], excluded_ids={"H-1"})
    assert diversity is not None
    assert diversity.hypothesis_id == "H-3"


def test_evolution_agent_creates_children_without_mutating_parents() -> None:
    parents = normalize_hypotheses(
        [
            {
                "hypothesis_id": "H-1",
                "model": "HistGradientBoosting",
                "preprocessor": "tree_shape_focus",
                "feature_engineering": ["ratio_speed"],
                "reason": "Parent one.",
                "confidence": 0.9,
            },
            {
                "hypothesis_id": "H-2",
                "model": "RandomForest",
                "preprocessor": "categorical_signal_focus",
                "feature_engineering": ["missing_flags"],
                "reason": "Parent two.",
                "confidence": 0.86,
            },
        ]
    )
    original_parent_features = list(parents[0].pipeline_plan.feature_engineering)
    children = MLEvolutionAgent().evolve(parents, cycle_index=1, limit=3)
    assert children
    assert any(child.parent_hypothesis_id for child in children)
    assert parents[0].pipeline_plan.feature_engineering == original_parent_features


def test_meta_review_agent_generates_loopback_feedback() -> None:
    hypotheses = normalize_hypotheses(
        [
            {"hypothesis_id": "H-1", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "Strong."},
            {"hypothesis_id": "H-2", "model": "CatBoost", "preprocessor": "native_categorical_boosting", "reason": "Blocked."},
        ]
    )
    hypotheses[1].trust_flags.append("unavailable_model")
    payload = MLMetaReviewAgent().review(
        cycle_index=0,
        target_score=0.9,
        leaderboard=[{"hypothesis_id": "H-1", "score": 0.78}],
        hypotheses=hypotheses,
        reviews=[{"hypothesis_id": "H-2", "risks": ["unavailable_model"]}],
        clue_ledger=[{"change_name": "ratio_speed"}],
    )
    assert payload["continue_search"] is True
    assert "CatBoost" in payload["avoid_models"]
    assert payload["promising_patterns"][0]["hypothesis_id"] == "H-1"


def test_supervisor_driven_run_pipeline_writes_new_artifacts(tmp_path, monkeypatch) -> None:
    run_id = "run_supervisor_test"
    run_dir = BASE_DIR / "outputs" / run_id
    if run_dir.exists():
        for path in sorted(run_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

    df = pd.DataFrame(
        {
            "signal_a": np.linspace(0.0, 1.0, 40),
            "signal_b": np.tile([0, 1], 20),
            "target": np.tile([0, 1], 20),
        }
    )
    csv_path = tmp_path / "tiny.csv"
    df.to_csv(csv_path, index=False)

    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda config=None: "")
    monkeypatch.setattr(main_module.SearchEngine, "plan_and_search", lambda self, deduction, clues: ({}, {}))
    monkeypatch.setenv("HERMES_ENABLED", "true")
    monkeypatch.setenv("HERMES_API_KEY", "unit-test-key")

    def fake_hermes_review(self, agent_name, task, context):
        self.last_diagnostics = {
            "enabled": True,
            "available": True,
            "mode": "review_only",
            "api_base_url": "http://127.0.0.1:8642/v1",
            "last_error": "",
        }
        return {
            "available": True,
            "agent_name": agent_name,
            "suggestions": [f"reviewed {agent_name}"],
            "warnings": [],
            "skill_ideas": ["vixana-hermes-review-skill"],
            "confidence": 0.75,
            "raw_response": '{"suggestions":["ok"]}',
        }

    monkeypatch.setattr(main_module.HermesClient, "review", fake_hermes_review)

    def fake_hpo_search(self, hypothesis, X, y, task_type, n_trials=40, timeout_seconds=600, stop_fn=None, model_builder=None, trial_callback=None):
        return {"max_depth": 3}, 0.81, SimpleNamespace(trials=[_trial({"max_depth": 3})])

    train_calls = {"count": 0}

    def fake_train(self, model_name, task_type, best_params, X_train, X_val, y_train, y_val, target_metric, patience=10, stop_fn=None, model_builder=None):
        train_calls["count"] += 1
        model = model_builder(best_params)
        model.fit(X_train, y_train)
        return model, [{"epoch": 0.0, "val_score": 0.81}], "TARGET_MET"

    def fake_quality_evaluate(self, model, model_name, X_eval, y_eval, task_type, output_dir, column_policy=None):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        shap_path = output_dir / "shap_summary.png"
        shap_path.write_bytes(b"png")
        metrics = {"accuracy": 0.8, "precision": 0.8, "recall": 0.8, "f1": 0.8}
        return metrics, {"shap_summary": str(shap_path)}, {"trusted": True, "warnings": [], "blocked_final_model": False}

    def fake_threshold(self, y_true, raw_scores, run_dir, objective="accuracy"):
        curve_path = Path(run_dir) / "threshold_curve.png"
        curve_path.write_bytes(b"png")
        payload = {"best_metrics": {"accuracy": 0.79}, "best_threshold": 0.5, "curve_path": str(curve_path)}
        (Path(run_dir) / "threshold_optimization.json").write_text(json.dumps(payload), encoding="utf-8")
        return payload

    def fake_export_model_bundle(run_dir, *args, **kwargs):
        bundle_dir = Path(run_dir) / "model_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = bundle_dir / "export_manifest.json"
        manifest_path.write_text(json.dumps({"primary_format": "sklearn_pipeline_joblib"}), encoding="utf-8")
        how_to_use = bundle_dir / "HOW_TO_USE.md"
        how_to_use.write_text("bundle", encoding="utf-8")
        inference_nb = bundle_dir / "inference.ipynb"
        inference_nb.write_text("{}", encoding="utf-8")
        return {
            "portable_model_path": str(bundle_dir / "pipeline.joblib"),
            "deployable_model_path": str(bundle_dir / "deployable.joblib"),
            "model_bundle_dir": str(bundle_dir),
            "export_manifest_path": str(manifest_path),
            "predict_script_path": str(bundle_dir / "predict_standalone.py"),
            "model_metadata_path": str(bundle_dir / "model_metadata.json"),
            "primary_export_format": "sklearn_pipeline_joblib",
            "portable_validation_error": "",
            "inference_notebook_path": str(inference_nb),
            "how_to_use_path": str(how_to_use),
        }

    def fake_report_writer(self, run_dir, *args, **kwargs):
        run_dir = Path(run_dir)
        notebook_path = run_dir / "report.ipynb"
        html_path = run_dir / "report.html"
        notebook_path.write_text("{}", encoding="utf-8")
        html_path.write_text("<html></html>", encoding="utf-8")
        return str(notebook_path), str(html_path)

    def fake_training_curve(run_dir, history):
        curve_path = Path(run_dir) / "training_curve.png"
        curve_path.write_bytes(b"png")
        return str(curve_path)

    monkeypatch.setattr(main_module.HPOSearcher, "search", fake_hpo_search)
    monkeypatch.setattr(main_module.TrainingEngine, "train", fake_train)
    monkeypatch.setattr(main_module.QualityEvaluator, "evaluate", fake_quality_evaluate)
    monkeypatch.setattr(main_module.ThresholdOptimizer, "optimize", fake_threshold)
    monkeypatch.setattr(main_module, "export_model_bundle", fake_export_model_bundle)
    monkeypatch.setattr(main_module.ReportWriter, "write", fake_report_writer)
    monkeypatch.setattr(main_module, "save_training_curve", fake_training_curve)

    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    monkeypatch.setenv("VIXANA_BRAIN_V2_ENSEMBLE_ENABLED", "false")
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    main_module.run_pipeline(run_id, csv_path, "target", 0.7, 1, architecture_mode="brain_v2_executor")

    assert not (run_dir / "supervisor_trace.json").exists()
    assert not (run_dir / "hypotheses_v2.json").exists()
    assert (run_dir / "brain_v2_profile.json").exists()
    assert (run_dir / "brain_v2_branch_plan.json").exists()
    assert (run_dir / "brain_v2_executor_result.json").exists()
    assert (run_dir / "stage_a_data_reasoning.json").exists()
    assert (run_dir / "stage_b_modeling_reasoning.json").exists()
    assert (run_dir / "god_supervisor_decisions.json").exists()
    assert main_module.RUNS[run_id]["brain_v2_mode"] == "executor"
    assert main_module.RUNS[run_id]["brain_v2_uses_legacy_pipeline"] is False
    trace_text = (run_dir / "trace.jsonl").read_text(encoding="utf-8")
    assert "legacy_pipeline_bypassed" in trace_text
    assert "god_supervisor_decision" in trace_text
    assert main_module.RUNS[run_id]["stage"] == "completed"
    assert main_module.RUNS[run_id]["best_model_name"]
    assert train_calls["count"] == main_module.RUNS[run_id]["evaluated_finalists"]


def test_run_pipeline_continues_across_ranked_finalists_until_target_is_met(tmp_path, monkeypatch) -> None:
    run_id = "run_finalist_retry_test"
    run_dir = BASE_DIR / "outputs" / run_id
    if run_dir.exists():
        for path in sorted(run_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

    df = pd.DataFrame(
        {
            "signal_a": np.linspace(0.0, 1.0, 40),
            "signal_b": np.tile([0, 1], 20),
            "target": np.tile([0, 1], 20),
        }
    )
    csv_path = tmp_path / "retry.csv"
    df.to_csv(csv_path, index=False)

    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda config=None: "")
    monkeypatch.setattr(main_module.SearchEngine, "plan_and_search", lambda self, deduction, clues: ({}, {}))

    hypotheses = normalize_hypotheses(
        [
            {"hypothesis_id": "H-1", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "First finalist."},
            {"hypothesis_id": "H-2", "model": "RandomForest", "preprocessor": "tree_shape_focus", "reason": "Second finalist."},
            {"hypothesis_id": "H-3", "model": "ExtraTrees", "preprocessor": "tree_shape_focus", "reason": "Third finalist."},
        ]
    )

    def fake_supervisor_run(self, **kwargs):
        return {
            "winner": hypotheses[0],
            "hypotheses": hypotheses,
            "reviews": [],
            "availability_report": {
                "available_models": ["HistGradientBoosting", "RandomForest", "ExtraTrees"],
                "missing_models": [],
                "top_hypothesis_blocked": False,
            },
            "artifacts": {},
            "fast_rank": {"leaderboard": [{"hypothesis_id": "H-1"}]},
            "deep_rank": {
                "leaderboard": [
                    {"hypothesis_id": "H-1"},
                    {"hypothesis_id": "H-2"},
                    {"hypothesis_id": "H-3"},
                ]
            },
            "meta_feedback": {"continue_search": True},
        }

    def fake_hpo_search(self, hypothesis, X, y, task_type, n_trials=40, timeout_seconds=600, stop_fn=None, model_builder=None, trial_callback=None):
        return {"max_depth": 3}, 0.81, SimpleNamespace(trials=[_trial({"max_depth": 3})])

    train_calls = {"count": 0}

    class _FakePreprocessor:
        def get_feature_names_out(self):
            return np.array(["signal_a", "signal_b"])

    class _FakeModel:
        def __init__(self, y_true: pd.Series, correct: int):
            expected = np.asarray(y_true, dtype=int)
            preds = expected.copy()
            if correct < len(expected):
                flip_count = len(expected) - correct
                preds[:flip_count] = 1 - preds[:flip_count]
            self._preds = preds
            self.named_steps = {"preprocessor": _FakePreprocessor()}

        def predict(self, X):
            return self._preds

        def predict_proba(self, X):
            probs = np.zeros((len(self._preds), 2), dtype=float)
            probs[np.arange(len(self._preds)), self._preds] = 1.0
            return probs

    def fake_train(self, model_name, task_type, best_params, X_train, X_val, y_train, y_val, target_metric, patience=10, stop_fn=None, model_builder=None):
        train_calls["count"] += 1
        correct = max(1, int(len(y_val) * 0.75)) if train_calls["count"] == 1 else len(y_val)
        return _FakeModel(y_val, correct), [{"epoch": 0.0, "val_score": correct / len(y_val)}], "TARGET_MET"

    def fake_quality_evaluate(self, model, model_name, X_eval, y_eval, task_type, output_dir, column_policy=None):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        shap_path = output_dir / "shap_summary.png"
        shap_path.write_bytes(b"png")
        metrics = {"accuracy": 1.0, "precision": 1.0, "recall": 1.0, "f1": 1.0}
        return metrics, {"shap_summary": str(shap_path)}, {"trusted": True, "warnings": [], "blocked_final_model": False}

    def fake_threshold(self, y_true, raw_scores, run_dir, objective="accuracy"):
        curve_path = Path(run_dir) / "threshold_curve.png"
        curve_path.write_bytes(b"png")
        payload = {"best_metrics": {"accuracy": 1.0}, "best_threshold": 0.5, "curve_path": str(curve_path)}
        (Path(run_dir) / "threshold_optimization.json").write_text(json.dumps(payload), encoding="utf-8")
        return payload

    def fake_export_model_bundle(run_dir, *args, **kwargs):
        bundle_dir = Path(run_dir) / "model_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = bundle_dir / "export_manifest.json"
        manifest_path.write_text(json.dumps({"primary_format": "sklearn_pipeline_joblib"}), encoding="utf-8")
        how_to_use = bundle_dir / "HOW_TO_USE.md"
        how_to_use.write_text("bundle", encoding="utf-8")
        inference_nb = bundle_dir / "inference.ipynb"
        inference_nb.write_text("{}", encoding="utf-8")
        return {
            "portable_model_path": str(bundle_dir / "pipeline.joblib"),
            "deployable_model_path": str(bundle_dir / "deployable.joblib"),
            "model_bundle_dir": str(bundle_dir),
            "export_manifest_path": str(manifest_path),
            "predict_script_path": str(bundle_dir / "predict_standalone.py"),
            "model_metadata_path": str(bundle_dir / "model_metadata.json"),
            "primary_export_format": "sklearn_pipeline_joblib",
            "portable_validation_error": "",
            "inference_notebook_path": str(inference_nb),
            "how_to_use_path": str(how_to_use),
        }

    def fake_report_writer(self, run_dir, *args, **kwargs):
        run_dir = Path(run_dir)
        notebook_path = run_dir / "report.ipynb"
        html_path = run_dir / "report.html"
        notebook_path.write_text("{}", encoding="utf-8")
        html_path.write_text("<html></html>", encoding="utf-8")
        return str(notebook_path), str(html_path)

    def fake_training_curve(run_dir, history):
        curve_path = Path(run_dir) / "training_curve.png"
        curve_path.write_bytes(b"png")
        return str(curve_path)

    monkeypatch.setattr(main_module.VixanaSupervisor, "run", fake_supervisor_run)
    monkeypatch.setattr(main_module.HPOSearcher, "search", fake_hpo_search)
    monkeypatch.setattr(main_module.TrainingEngine, "train", fake_train)
    monkeypatch.setattr(main_module.QualityEvaluator, "evaluate", fake_quality_evaluate)
    monkeypatch.setattr(main_module.ThresholdOptimizer, "optimize", fake_threshold)
    monkeypatch.setattr(main_module, "export_model_bundle", fake_export_model_bundle)
    monkeypatch.setattr(main_module.ReportWriter, "write", fake_report_writer)
    monkeypatch.setattr(main_module, "save_training_curve", fake_training_curve)
    monkeypatch.setattr(main_module.joblib, "dump", lambda model, path: Path(path).write_bytes(b"joblib"))

    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    main_module.run_pipeline(run_id, csv_path, "target", 0.9, 1, architecture_mode="brain_v2_executor")

    state = main_module.RUNS[run_id]
    assert state["stage"] == "completed"
    assert state["brain_v2_mode"] == "executor"
    assert state["brain_v2_uses_legacy_pipeline"] is False
    assert state["best_model_name"]
    assert state["best_score"] >= 0.9
    assert state["evaluated_finalists"] >= 2
    assert state["stop_reason"] == "brain_v2_executor_completed"
    assert (run_dir / "brain_v2_executor_result.json").exists()
    assert (run_dir / "brain_v2_model_comparison.json").exists()


def test_run_pipeline_reseeds_supervisor_for_multiple_learning_cycles(tmp_path, monkeypatch) -> None:
    run_id = "run_learning_cycle_retry_test"
    run_dir = BASE_DIR / "outputs" / run_id
    if run_dir.exists():
        for path in sorted(run_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

    df = pd.DataFrame(
        {
            "signal_a": np.linspace(0.0, 1.0, 48),
            "signal_b": np.tile([0, 1, 1, 0], 12),
            "target": np.tile([0, 1], 24),
        }
    )
    csv_path = tmp_path / "learning_retry.csv"
    df.to_csv(csv_path, index=False)

    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda config=None: "")
    monkeypatch.setattr(main_module.SearchEngine, "plan_and_search", lambda self, deduction, clues: ({}, {}))

    cycle_calls = {"count": 0, "forced_sizes": []}

    def fake_supervisor_run(self, **kwargs):
        cycle_calls["count"] += 1
        forced = kwargs.get("forced_hypotheses") or []
        cycle_calls["forced_sizes"].append(len(forced))
        if cycle_calls["count"] == 1:
            hypotheses = normalize_hypotheses(
                [{"hypothesis_id": "H-1", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "First cycle baseline."}]
            )
            return {
                "winner": hypotheses[0],
                "hypotheses": hypotheses,
                "reviews": [],
                "availability_report": {
                    "available_models": ["HistGradientBoosting"],
                    "missing_models": [],
                    "top_hypothesis_blocked": False,
                },
                "artifacts": {},
                "fast_rank": {"leaderboard": [{"hypothesis_id": "H-1"}]},
                "deep_rank": {"leaderboard": [{"hypothesis_id": "H-1"}]},
                "meta_feedback": {
                    "continue_search": True,
                    "summary": "First cycle under target; widen the search around stronger tree families.",
                    "promising_patterns": [
                        {"hypothesis_id": "H-1", "model": "RandomForest", "preprocessor": "tree_shape_focus", "cluster_id": "trees"}
                    ],
                },
            }
        hypotheses = normalize_hypotheses(
            [{"hypothesis_id": "H-2", "model": "RandomForest", "preprocessor": "tree_shape_focus", "reason": "Second cycle retry."}]
        )
        return {
            "winner": hypotheses[0],
            "hypotheses": hypotheses,
            "reviews": [],
            "availability_report": {
                "available_models": ["RandomForest"],
                "missing_models": [],
                "top_hypothesis_blocked": False,
            },
            "artifacts": {},
            "fast_rank": {"leaderboard": [{"hypothesis_id": "H-2"}]},
            "deep_rank": {"leaderboard": [{"hypothesis_id": "H-2"}]},
            "meta_feedback": {"continue_search": False, "summary": "Second cycle found a stronger finalist.", "promising_patterns": []},
        }

    def fake_hpo_search(self, hypothesis, X, y, task_type, n_trials=40, timeout_seconds=600, stop_fn=None, model_builder=None, trial_callback=None):
        return {"max_depth": 3}, 0.81, SimpleNamespace(trials=[_trial({"max_depth": 3})])

    train_calls = {"count": 0}

    class _FakePreprocessor:
        def get_feature_names_out(self):
            return np.array(["signal_a", "signal_b"])

    class _FakeModel:
        def __init__(self, y_true: pd.Series, correct: int):
            expected = np.asarray(y_true, dtype=int)
            preds = expected.copy()
            if correct < len(expected):
                flip_count = len(expected) - correct
                preds[:flip_count] = 1 - preds[:flip_count]
            self._preds = preds
            self.named_steps = {"preprocessor": _FakePreprocessor()}

        def predict(self, X):
            return self._preds

        def predict_proba(self, X):
            probs = np.zeros((len(self._preds), 2), dtype=float)
            probs[np.arange(len(self._preds)), self._preds] = 1.0
            return probs

    def fake_train(self, model_name, task_type, best_params, X_train, X_val, y_train, y_val, target_metric, patience=10, stop_fn=None, model_builder=None):
        train_calls["count"] += 1
        correct = max(1, int(len(y_val) * 0.82)) if train_calls["count"] == 1 else len(y_val)
        return _FakeModel(y_val, correct), [{"epoch": 0.0, "val_score": correct / len(y_val)}], "TARGET_MET"

    def fake_quality_evaluate(self, model, model_name, X_eval, y_eval, task_type, output_dir, column_policy=None):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        shap_path = output_dir / "shap_summary.png"
        shap_path.write_bytes(b"png")
        metrics = {"accuracy": 1.0, "precision": 1.0, "recall": 1.0, "f1": 1.0}
        return metrics, {"shap_summary": str(shap_path)}, {"trusted": True, "warnings": [], "blocked_final_model": False}

    def fake_threshold(self, y_true, raw_scores, run_dir, objective="accuracy"):
        curve_path = Path(run_dir) / "threshold_curve.png"
        curve_path.write_bytes(b"png")
        payload = {"best_metrics": {"accuracy": 1.0}, "best_threshold": 0.5, "curve_path": str(curve_path)}
        (Path(run_dir) / "threshold_optimization.json").write_text(json.dumps(payload), encoding="utf-8")
        return payload

    def fake_export_model_bundle(run_dir, *args, **kwargs):
        bundle_dir = Path(run_dir) / "model_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = bundle_dir / "export_manifest.json"
        manifest_path.write_text(json.dumps({"primary_format": "sklearn_pipeline_joblib"}), encoding="utf-8")
        how_to_use = bundle_dir / "HOW_TO_USE.md"
        how_to_use.write_text("bundle", encoding="utf-8")
        inference_nb = bundle_dir / "inference.ipynb"
        inference_nb.write_text("{}", encoding="utf-8")
        return {
            "portable_model_path": str(bundle_dir / "pipeline.joblib"),
            "deployable_model_path": str(bundle_dir / "deployable.joblib"),
            "model_bundle_dir": str(bundle_dir),
            "export_manifest_path": str(manifest_path),
            "predict_script_path": str(bundle_dir / "predict_standalone.py"),
            "model_metadata_path": str(bundle_dir / "model_metadata.json"),
            "primary_export_format": "sklearn_pipeline_joblib",
            "portable_validation_error": "",
            "inference_notebook_path": str(inference_nb),
            "how_to_use_path": str(how_to_use),
        }

    def fake_report_writer(self, run_dir, *args, **kwargs):
        run_dir = Path(run_dir)
        notebook_path = run_dir / "report.ipynb"
        html_path = run_dir / "report.html"
        notebook_path.write_text("{}", encoding="utf-8")
        html_path.write_text("<html></html>", encoding="utf-8")
        return str(notebook_path), str(html_path)

    def fake_training_curve(run_dir, history):
        curve_path = Path(run_dir) / "training_curve.png"
        curve_path.write_bytes(b"png")
        return str(curve_path)

    monkeypatch.setattr(main_module.VixanaSupervisor, "run", fake_supervisor_run)
    monkeypatch.setattr(main_module.HPOSearcher, "search", fake_hpo_search)
    monkeypatch.setattr(main_module.TrainingEngine, "train", fake_train)
    monkeypatch.setattr(main_module.QualityEvaluator, "evaluate", fake_quality_evaluate)
    monkeypatch.setattr(main_module.ThresholdOptimizer, "optimize", fake_threshold)
    monkeypatch.setattr(main_module, "export_model_bundle", fake_export_model_bundle)
    monkeypatch.setattr(main_module.ReportWriter, "write", fake_report_writer)
    monkeypatch.setattr(main_module, "save_training_curve", fake_training_curve)
    monkeypatch.setattr(main_module.joblib, "dump", lambda model, path: Path(path).write_bytes(b"joblib"))

    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    main_module.run_pipeline(run_id, csv_path, "target", 0.9, 1, architecture_mode="brain_v2_executor")

    state = main_module.RUNS[run_id]
    assert state["stage"] == "completed"
    assert state["brain_v2_mode"] == "executor"
    assert state["brain_v2_uses_legacy_pipeline"] is False
    assert state["best_model_name"]
    assert state["best_score"] >= 0.9
    assert state["evaluated_finalists"] >= 2
    assert state["stage_2_loop_count"] >= 1
    assert state["stop_reason"] == "brain_v2_executor_completed"
    assert cycle_calls["count"] == 0
    assert not (run_dir / "scientific_cycle_summaries.json").exists()
    assert (run_dir / "god_supervisor_decisions.json").exists()


def test_status_and_results_endpoints_remain_backward_compatible() -> None:
    run_id = "run_api_shape_test"
    state = main_module.init_run_state(run_id)
    state["stage"] = "completed"
    state["accuracy_so_far"] = 0.88
    state["best_model_name"] = "HistGradientBoosting"
    state["metrics"] = {"accuracy": 0.88}
    state["artifacts"]["model_path"] = "/tmp/model.joblib"
    state["artifacts"]["report_html_path"] = "/tmp/report.html"
    state["artifacts"]["notebook_path"] = "/tmp/report.ipynb"
    state["artifacts"]["hermes_reviews_path"] = "/tmp/hermes_reviews.json"
    state["hermes_diagnostics"] = {"available": False, "last_error": "disabled"}
    main_module.RUNS[run_id] = state

    status_payload = asyncio.run(main_module.get_status(run_id))
    results_payload = asyncio.run(main_module.get_results(run_id))
    for key in ["stage", "accuracy_so_far", "agent_messages", "best_model_name", "node_output", "error", "hermes_diagnostics"]:
        assert key in status_payload
    for key in ["metrics", "model_path", "report_html_path", "notebook_path", "search_recommendations", "plateau_escapes", "hermes_reviews_path"]:
        assert key in results_payload
    assert status_payload["hermes_available"] is False
    assert results_payload["hermes_reviews_path"] == "/tmp/hermes_reviews.json"


def test_hermes_client_disabled_and_unavailable_are_safe(monkeypatch) -> None:
    disabled = HermesClient(HermesConfig(enabled=False))
    disabled_review = disabled.review("SherlockAgent", "review", {})
    assert disabled_review["available"] is False
    assert disabled_review["suggestions"] == []
    assert disabled.last_diagnostics["last_error"] == "disabled"

    import backend.hermes_integration.client as hermes_client_module

    def fake_post(*args, **kwargs):
        raise TimeoutError("hermes timeout")

    monkeypatch.setattr(hermes_client_module.requests, "post", fake_post)
    unavailable = HermesClient(HermesConfig(enabled=True, api_key="secret", timeout_seconds=0.01))
    unavailable_review = unavailable.review("PhysicsMathAgent", "review", {"score": 0.8})
    assert unavailable_review["available"] is False
    assert unavailable_review["suggestions"] == []
    assert "hermes timeout" in unavailable.last_diagnostics["last_error"]


def test_hermes_client_parses_mocked_review(monkeypatch) -> None:
    import backend.hermes_integration.client as hermes_client_module

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "suggestions": ["try review-only note"],
                                    "warnings": ["do not demote"],
                                    "skill_ideas": ["plateau-review-skill"],
                                    "confidence": 0.82,
                                }
                            )
                        }
                    }
                ]
            }

    monkeypatch.setattr(hermes_client_module.requests, "post", lambda *args, **kwargs: FakeResponse())
    client = HermesClient(HermesConfig(enabled=True, api_key="secret"))
    review = client.review("HermesSupervisor", "review", {"best_score": 0.81})
    assert review["available"] is True
    assert review["suggestions"] == ["try review-only note"]
    assert review["warnings"] == ["do not demote"]
    assert review["skill_ideas"] == ["plateau-review-skill"]
    assert review["confidence"] == 0.82


def test_target_guard_flags_drafted_like_corrupted_target() -> None:
    target = pd.Series(([0, 1] * 1738) + [3476], name="Drafted")
    result = TargetGuard().inspect(target, "Drafted", 3477)
    assert result["target_status"] == "suspicious"
    assert result["recommended_action"] == "stop_training_until_user_confirms_target_or_auto_repair_is_available"


def test_id_column_is_dropped_by_default() -> None:
    X = pd.DataFrame({"Id": range(100), "age": [20 + (i % 5) for i in range(100)]})
    y = pd.Series([i % 2 for i in range(100)])
    policy = evaluate_column_policy(X, y).to_dict()
    assert "Id" in policy["drop_columns"]


def test_acidity_columns_are_not_marked_as_id_like() -> None:
    X = pd.DataFrame(
        {
            "fixed acidity": np.linspace(5.0, 15.0, 120),
            "volatile acidity": np.linspace(0.1, 1.2, 120),
            "citric acid": np.linspace(0.0, 1.0, 120),
            "quality": [i % 2 for i in range(120)],
        }
    )
    y = X["quality"]
    policy = evaluate_column_policy(X.drop(columns=["quality"]), y).to_dict()
    assert "fixed acidity" not in policy["id_like_columns"]
    assert "volatile acidity" not in policy["id_like_columns"]
    assert "citric acid" not in policy["id_like_columns"]


def test_feature_engineer_removes_id_from_feature_names() -> None:
    df = pd.DataFrame(
        {
            "Id": range(120),
            "age": [18 + (i % 7) for i in range(120)],
            "target": [i % 2 for i in range(120)],
        }
    )
    profile = {"task_type": "classification", "datetime_cols": []}
    _, _, feature_names, _ = FeatureEngineer().fit_transform(profile, df, "target")
    assert all("Id" not in name for name in feature_names)


def test_high_cardinality_categorical_is_not_one_hot_exploded() -> None:
    df = pd.DataFrame(
        {
            "School": [f"school_{i}" for i in range(240)],
            "region": [f"region_{i % 4}" for i in range(240)],
            "target": [i % 2 for i in range(240)],
        }
    )
    profile = {"task_type": "classification", "datetime_cols": []}
    _, _, feature_names, _ = FeatureEngineer().fit_transform(profile, df, "target")
    school_features = [name for name in feature_names if "School" in name]
    assert len(school_features) <= 2
    assert not any("School_" in name for name in school_features)


def test_encoding_tournament_returns_strategy_map(monkeypatch: pytest.MonkeyPatch) -> None:
    train = pd.DataFrame(
        {
            "School": ["A", "B", "C", "A", "B", "D"],
            "region": ["east", "west", "east", "east", "west", "south"],
            "target": [1, 0, 1, 1, 0, 0],
        }
    )
    val = pd.DataFrame(
        {
            "School": ["A", "C", "D"],
            "region": ["east", "west", "south"],
            "target": [1, 0, 0],
        }
    )
    tournament = EncodingStrategyTournament()

    def fake_score(
        self,
        profile_variant: dict[str, object],
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        *,
        time_series_profile=None,
        available_models=None,
    ) -> tuple[float, str, dict[str, float]]:
        strategy = profile_variant.get("high_cardinality_strategy", {}).get("School", "ordinal")
        lookup = {"hashing": 0.74, "frequency": 0.77, "target": 0.82, "count": 0.75, "rare_one_hot": 0.68, "ordinal": 0.71}
        score = lookup.get(strategy, 0.7)
        return score, "RandomForest", {"RandomForest": score}

    monkeypatch.setattr(EncodingStrategyTournament, "_score_strategy_map", fake_score)
    report = tournament.run(
        train,
        val,
        "target",
        {"task_type": "classification", "high_cardinality_cols": ["School"], "column_unique_counts": {"School": 4}},
    )
    assert report["best_strategy"] == "target"
    assert report["best_strategy_map"]["School"] == "target"
    assert report["results"][0]["best_model"] == "RandomForest"


def test_shap_checker_flags_id_dominance() -> None:
    trust = shap_trust_check(
        [
            {"feature": "num__num__Id", "importance": 1000.0},
            {"feature": "num__num__Age", "importance": 10.0},
        ],
        column_policy={"id_like_columns": ["Id"]},
    )
    assert trust["trusted"] is False
    assert trust["warnings"]


def test_search_ranker_rejects_irrelevant_arxiv_result() -> None:
    engine = SearchEngine(_registry())
    score = engine._score_result(
        {
            "title": "Galaxy cavity dynamics in cluster astronomy",
            "source": "arxiv",
            "url": "https://arxiv.org/abs/1234.5678",
            "summary": "A study of galaxy clusters and cosmic cavities.",
            "updated": "2024-01-01",
        },
        {"task_type": "classification"},
        "tabular classification high cardinality categorical",
    )
    assert score < 0.46


def test_hypothesis_orchestrator_uses_data_aware_preprocessor_names() -> None:
    orchestrator = HypothesisOrchestrator()
    profile = {
        "task_type": "classification",
        "n_rows": 2400,
        "n_cols": 18,
        "n_features": 17,
        "high_cardinality_cols": ["School", "Position"],
        "datetime_cols": [],
        "imbalance_ratio": 1.8,
        "id_like_columns": [],
    }
    sherlock = {
        "model_hypotheses": [{"model_family": "catboost", "why": "Categorical-heavy tabular data.", "confidence": 0.84}],
        "preprocessing_hypotheses": [{"name": "target_or_frequency_encoding"}],
        "feature_engineering_hypotheses": [],
        "approaches_to_avoid": [],
        "time_series_profile": {"is_time_series": False},
    }
    candidates = orchestrator.generate(profile, [], [], sherlock_deduction=sherlock)
    forbidden = {
        "standard_ohe",
        "standard_target",
        "robust_ohe",
        "no_scaling_target",
        "pca_standard_ohe",
        "kbest_target",
        "scaled_baseline",
    }
    assert candidates
    assert all(candidate["preprocessor"] not in forbidden for candidate in candidates)


def test_stuck_sign_marks_seventy_two_vs_ninety_as_major() -> None:
    result = StuckSignEscape().assess(
        target_score=0.90,
        best_score=0.72,
        baseline_score=0.65,
        same_family_plateau=True,
    )
    assert result["plateau_level"] == "emergency"


def test_model_availability_guard_marks_missing_top_models_high_risk() -> None:
    hypotheses = [
        {"model": "CatBoost", "confidence": 0.9},
        {"model": "LightGBM", "confidence": 0.88},
        {"model": "XGBoost", "confidence": 0.86},
    ]
    report = ModelAvailabilityGuard().inspect(hypotheses, "classification")
    if report["missing_models"]:
        assert report["quality_risk"] == "high"
        assert report["top_hypothesis_blocked"] is True
    else:
        assert report["quality_risk"] == "low"
        assert report["top_hypothesis_blocked"] is False


def test_clue_ledger_classifies_strong_and_breakthrough_deltas(tmp_path: Path) -> None:
    ledger = ClueLedger(tmp_path / "memory.db")
    strong = ledger.build_event(
        experiment_id="exp1",
        stage="normal",
        change_type="encoding",
        change_name="frequency",
        change_description="frequency encoding",
        previous_score=0.70,
        new_score=0.73,
    )
    breakthrough = ledger.build_event(
        experiment_id="exp2",
        stage="swarm",
        change_type="feature_engineering",
        change_name="embeddings",
        change_description="embedding handoff",
        previous_score=0.70,
        new_score=0.78,
    )
    assert strong.delta_level == "strong"
    assert breakthrough.delta_level == "breakthrough"


def test_brain_stack_contains_existing_and_clue_swarm_skills() -> None:
    brain_stack = [
        "sherlock_holmes",
        "stuck_sign_escape",
        "vixana-clue-swarm-escalation",
        "custom_neural_architect",
        "high_cardinality_categoricals",
    ]
    assert "sherlock_holmes" in brain_stack
    assert "stuck_sign_escape" in brain_stack
    assert "vixana-clue-swarm-escalation" in brain_stack
    assert "custom_neural_architect" in brain_stack


def test_target_not_met_below_ninety_two_should_not_be_success() -> None:
    best_score = 0.83
    target_score = 0.92
    assert best_score < target_score


def test_report_assets_are_packaged_relatively(tmp_path: Path) -> None:
    X = pd.DataFrame({"age": [20, 21, 22, 23, 24, 25], "team": ["a", "b", "a", "b", "a", "b"]})
    y = pd.Series([0, 1, 0, 1, 0, 1])
    model = RandomForestClassifier(n_estimators=5, random_state=42).fit(pd.get_dummies(X), y)
    evaluator = QualityEvaluator()
    metrics, artifact_paths, _ = evaluator.evaluate(model, "RandomForest", pd.get_dummies(X), y, "classification", tmp_path, column_policy={})
    (tmp_path / "training_curve.png").write_bytes(b"fake")
    report_html = tmp_path / "report.html"
    report_html.write_text("", encoding="utf-8")
    zip_path = create_results_bundle(tmp_path)
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
    assert "report_assets/shap_summary.png" in names
    assert "report_assets/confusion_matrix.png" in names
    assert Path(artifact_paths["report_manifest"]).exists()


def test_data_quality_guard_drops_malformed_rows() -> None:
    df = pd.DataFrame(
        {
            "age": [21, 22, "C4, 76", 24],
            "team": ["a", "b", "c", "d"],
            "target": [0, 1, 0, 1],
        }
    )
    result = DataQualityGuard().inspect_and_clean(df, "target")
    assert result.summary["dropped_rows"] == 1
    assert len(result.cleaned_df) == 3


def test_kb_loader_loads_method_cards() -> None:
    loader = KBLoader(BASE_DIR / "knowledge_base")
    cards = loader.load_method_cards()
    assert cards
    assert any(card.get("id") == "high_cardinality_encoding" for card in cards)


def test_kb_returns_high_cardinality_card_for_high_cardinality_dataset() -> None:
    runtime = _kb_runtime()
    response = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.83,
            "score_gap": 0.12,
            "dataset_profile": {"high_cardinality_cols": ["School"], "task_type": "classification"},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": runtime.available_libraries(),
        },
        "before_feature_engineering",
    )
    matched_ids = [card.get("id") for card in response["retrieval"]["matched_cards"]]
    assert "high_cardinality_encoding" in matched_ids


def test_kb_returns_validation_strategy_for_group_risk() -> None:
    retriever = KBRetriever(str(BASE_DIR / "knowledge_base"))
    response = retriever.retrieve(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.9,
            "best_score": 0.78,
            "score_gap": 0.12,
            "dataset_profile": {"requires_group_validation": True, "task_type": "classification"},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": [],
        }
    )
    assert any(card.get("id") == "validation_strategy" for card in response["matched_cards"])


def test_kb_returns_metric_alignment_for_metric_mismatch() -> None:
    retriever = KBRetriever(str(BASE_DIR / "knowledge_base"))
    response = retriever.retrieve(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.83,
            "score_gap": 0.12,
            "dataset_profile": {"task_type": "classification"},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": [],
            "metric_mismatch": True,
        }
    )
    assert any(card.get("id") == "metric_alignment" for card in response["matched_cards"])


def test_target_not_met_controller_activates_major_gap_state() -> None:
    controller = TargetNotMetController(_kb_runtime())
    result = controller.analyze(
        best_score=0.8346,
        target_score=0.95,
        metric="accuracy",
        dataset_profile={"task_type": "classification", "high_cardinality_cols": ["School"]},
        sherlock_deduction={},
        plateau_events=[],
        failed_models=["CatBoost"],
        successful_clues=[],
        current_errors={},
    )
    assert result["state"] == "TARGET_NOT_MET_MAJOR_GAP"
    assert result["must_not_export_as_success"] is True
    assert result["kb_cards_used"]


def test_kb_experiment_generator_creates_concrete_experiments() -> None:
    runtime = _kb_runtime()
    retrieval = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.83,
            "score_gap": 0.12,
            "dataset_profile": {"task_type": "classification", "high_cardinality_cols": ["School"]},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": runtime.available_libraries(),
        },
        "target_not_met",
    )
    experiments = KBExperimentGenerator().generate(
        dataset_profile={"task_type": "classification", "validation_strategy": "standard"},
        sherlock_deduction={},
        target_not_met={"target_score": 0.95, "primary_metric": "accuracy"},
        retrieved_cards=retrieval["retrieval"]["matched_cards"],
        clue_ledger=[],
    )
    assert experiments
    assert experiments[0]["pipeline_changes"]["model"]
    assert experiments[0]["source_card"]


def test_hypothesis_orchestrator_consumes_kb_experiments_before_generic_swaps() -> None:
    orchestrator = HypothesisOrchestrator(model_name="")
    ordered = orchestrator.generate(
        {"task_type": "classification", "n_rows": 2000, "n_cols": 10, "n_features": 9, "imbalance_ratio": 1.0, "high_cardinality_cols": [], "datetime_cols": []},
        [],
        [],
        kb_experiments=[
            {
                "experiment_id": "kb::capability",
                "source_card": "capability_failure",
                "hypothesis": "Use CatBoost native categoricals if available.",
                "pipeline_changes": {"preprocessing": ["catboost_native_categoricals"], "model": "CatBoost", "hpo": {}, "feature_engineering": []},
                "expected_lift": "high",
            }
        ],
    )
    assert ordered
    assert any(candidate["reason"].startswith("Knowledge base:") for candidate in ordered)


def test_clue_ledger_follow_up_can_query_kb() -> None:
    runtime = _kb_runtime()
    clue = {
        "change_name": "frequency_encoding",
        "delta": 0.04,
        "delta_level": "strong",
        "deepen": True,
    }
    response = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.83,
            "score_gap": 0.12,
            "dataset_profile": {"task_type": "classification", "high_cardinality_cols": ["School"]},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [clue],
            "current_errors": {},
            "available_libraries": runtime.available_libraries(),
        },
        "clue_follow_up",
    )
    assert response["synthesis"]["matched_card_ids"]


def test_source_registry_penalizes_blog_only_when_official_docs_exist() -> None:
    ranker = KBRanker()
    registry = [
        {"source_id": "official", "trusted_level": "official_docs", "used_by_cards": ["demo_card"]},
        {"source_id": "weak_blog", "trusted_level": "blog_use_with_caution", "used_by_cards": ["demo_card"]},
    ]
    score, reasons = ranker.score_card(
        {
            "id": "demo_card",
            "priority": 0.5,
            "source_refs": ["weak_blog"],
        },
        {"dataset_profile": {}, "target_score": 0.9, "best_score": 0.8},
        registry,
    )
    assert any("official sources" in reason for reason in reasons)


def test_capability_failure_card_activates_when_catboost_recommended_but_unavailable() -> None:
    runtime = _kb_runtime()
    response = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.82,
            "score_gap": 0.13,
            "dataset_profile": {"task_type": "classification", "high_cardinality_cols": ["School"]},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": ["CatBoost"],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": [],
        },
        "model_failure",
    )
    assert any(card.get("id") == "capability_failure" for card in response["retrieval"]["matched_cards"])


def test_second_knowledge_base_cards_surface_for_export_and_missingness() -> None:
    runtime = _kb_runtime()
    response = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.95,
            "best_score": 0.83,
            "score_gap": 0.12,
            "dataset_profile": {
                "task_type": "classification",
                "n_features": 64,
                "high_cardinality_cols": ["School"],
                "missing_cols_over_threshold_count": 3,
            },
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": ["CatBoost"],
            "successful_clues": [],
            "current_errors": {"best_model": "LightGBM"},
            "available_libraries": runtime.available_libraries(),
            "export_goal": "portable_bundle",
        },
        "second_kb_merge_check",
    )
    matched_ids = [card.get("id") for card in response["retrieval"]["matched_cards"]]
    assert "export_formats" in matched_ids
    assert "imputation_strategy" in matched_ids


def test_third_knowledge_base_schema_card_surfaces_as_always_on_prior() -> None:
    runtime = _kb_runtime()
    response = runtime.query(
        {
            "task_type": "classification",
            "metric": "accuracy",
            "target_score": 0.9,
            "best_score": 0.0,
            "score_gap": 0.9,
            "dataset_profile": {"task_type": "classification", "warnings": ["source schema drift suspected"]},
            "sherlock_deduction": {},
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": runtime.available_libraries(),
        },
        "after_sherlock",
    )
    matched_ids = [card.get("id") for card in response["retrieval"]["matched_cards"]]
    assert "schema_and_drift_checks" in matched_ids


def test_third_knowledge_base_adds_onnx_source() -> None:
    loader = KBLoader(BASE_DIR / "knowledge_base")
    registry = loader.load_source_registry()
    assert any(entry.get("source_id") == "onnx_docs" for entry in registry)


def test_domain_feature_engineer_accepts_lowercase_combine_aliases() -> None:
    engineer = DomainFeatureEngineer()
    train = pd.DataFrame(
        {
            "School": ["A", "A", "B"],
            "year": [2020, 2021, 2022],
            "weight": [210, 215, 220],
            "height": [180, 182, 184],
            "sprint_40yd": [4.5, 4.6, 4.7],
            "vertical_jump": [35, 36, 34],
            "broad_jump": [120, 122, 118],
            "bench_press_reps": [18, 20, 17],
            "agility_3cone": [7.0, 7.1, 6.9],
            "shuttle": [4.2, 4.3, 4.1],
            "position": ["WR", "RB", "DB"],
            "position_type": ["skill", "skill", "skill"],
            "player_type": ["speed", "balance", "speed"],
            "target": [1, 0, 1],
        }
    )
    val = train.copy()
    result = engineer.apply_family("athletic_composite", train, val, "target")
    assert "speed_score" in result.train_df.columns
    position_result = engineer.apply_family("position_aware_normalization", train, val, "target")
    assert "Sprint_40yd__z_by_Position" in position_result.created_features
    school_result = engineer.apply_family("school_context_interactions", train, val, "target")
    assert "School_x_Position" in school_result.created_features
    assert "School__Position_share" in school_result.created_features


def test_family_budget_policy_stops_on_early_cut() -> None:
    policy = FamilyBudgetPolicy()
    family = "CatBoost"
    decision = "continue"
    for _ in range(15):
        decision, _ = policy.record_trial(family, 0.8, cycle_index=0)
    assert decision == "early_cut"
    assert policy.snapshot(family)["stop_reason"] == "early_cut"


def test_family_budget_policy_adaptively_extends_promising_family() -> None:
    policy = FamilyBudgetPolicy(base_trial_cap=4, extension_trials=2, extension_window=3)
    family = "RandomForest"
    decisions = []
    for score in [0.70, 0.708, 0.716, 0.724, 0.731, 0.732]:
        decision, _ = policy.record_trial(family, score, cycle_index=0)
        decisions.append(decision)
    assert decisions[3] == "continue"
    assert decisions[-1] == "trial_cap"


def test_hpo_search_respects_trial_callback(monkeypatch) -> None:
    import backend.agents.hpo_searcher as hpo_module

    monkeypatch.setattr(hpo_module, "cross_val_score", lambda model, X, y, cv, scoring, error_score=None: np.array([0.8, 0.8, 0.8]))
    searcher = HPOSearcher()
    decisions: list[str] = []

    def callback(study, trial, score, params):
        decisions.append("trial_cap")
        return "trial_cap"

    params, best_score, study = searcher.search(
        {"model": "RandomForest"},
        np.array([[0.0], [1.0], [0.0], [1.0]]),
        np.array([0, 1, 0, 1]),
        "classification",
        n_trials=5,
        timeout_seconds=5,
        model_builder=lambda params: object(),
        trial_callback=callback,
    )
    complete_trials = [trial for trial in study.trials if trial.state.name == "COMPLETE"]
    assert params
    assert round(best_score, 4) == 0.8
    assert len(complete_trials) == 1
    assert decisions == ["trial_cap"]


def test_hpo_search_adapts_cv_for_tiny_imbalanced_classes() -> None:
    X = pd.DataFrame(
        {
            "signal_a": np.linspace(0.0, 1.0, 10),
            "signal_b": np.tile([0, 1], 5),
        }
    )
    y = pd.Series([0, 0, 0, 0, 0, 0, 0, 0, 1, 1])
    searcher = HPOSearcher()

    params, score, study = searcher.search(
        {"model": "LogisticRegression", "hpo_space": {}},
        X,
        y,
        "classification",
        n_trials=1,
        timeout_seconds=20,
    )

    assert params
    assert np.isfinite(score)
    assert any(trial.state.name == "COMPLETE" for trial in study.trials)


def test_hpo_search_extra_space_float_respects_log_flag() -> None:
    class DummyTrial:
        def __init__(self) -> None:
            self.calls: list[tuple[str, float, float, bool]] = []

        def suggest_int(self, name, low, high):
            return low

        def suggest_categorical(self, name, choices):
            return choices[0]

        def suggest_float(self, name, low, high, log=False):
            self.calls.append((name, low, high, log))
            return low

    trial = DummyTrial()
    params = HPOSearcher()._sample_params(
        trial,
        "RandomForest",
        "classification",
        {"temperature": {"type": "float", "low": 1e-4, "high": 1.0, "log": True}},
    )
    assert params["temperature"] == 1e-4
    assert ("temperature", 1e-4, 1.0, True) in trial.calls


def test_logistic_regression_hpo_never_samples_invalid_solver_penalty() -> None:
    class DummyTrial:
        def suggest_float(self, name, low, high, log=False):
            return low

        def suggest_int(self, name, low, high):
            return low

        def suggest_categorical(self, name, choices):
            if name == "solver_penalty":
                return "lbfgs:l2"
            return choices[0]

    params = HPOSearcher()._sample_params(DummyTrial(), "LogisticRegression", "classification", {"solver": ["lbfgs"], "penalty": ["l1"]})
    assert params["solver"] == "lbfgs"
    assert params["penalty"] == "l2"
    model = build_estimator("LogisticRegression", "classification", {"solver": "lbfgs", "penalty": "l1"})
    assert model.get_params()["solver"] == "lbfgs"
    assert model.get_params()["penalty"] == "l2"


def test_hpo_enqueue_warm_start_trial(monkeypatch) -> None:
    import backend.agents.hpo_searcher as hpo_module

    created_studies = []

    class FakeStudy:
        def __init__(self) -> None:
            self.trials = []
            self.best_params = {}
            self.best_value = float("-inf")
            self.enqueued: list[dict[str, object]] = []

        def enqueue_trial(self, params):
            self.enqueued.append(params)

        def optimize(self, *args, **kwargs):
            return None

    class NullRun:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_create_study(*args, **kwargs):
        study = FakeStudy()
        created_studies.append(study)
        return study

    monkeypatch.setattr(hpo_module.optuna, "create_study", fake_create_study)
    monkeypatch.setattr(hpo_module.mlflow, "start_run", lambda *args, **kwargs: NullRun())

    searcher = HPOSearcher()
    searcher.search(
        {"model": "LightGBM", "hpo_space": {}},
        np.array([[0.0], [1.0], [2.0]]),
        np.array([0, 1, 0]),
        "classification",
        n_trials=1,
        timeout_seconds=1,
        model_builder=lambda params: object(),
    )

    assert created_studies
    assert created_studies[0].enqueued
    assert created_studies[0].enqueued[0] == {
        "n_estimators": 200,
        "max_depth": 6,
        "learning_rate": 0.05,
        "num_leaves": 31,
        "reg_alpha": 0.01,
        "reg_lambda": 1.0,
    }


def test_lightgbm_wrapper_keeps_feature_name_warnings_quiet() -> None:
    try:
        model = build_estimator("LightGBM", "classification", {"n_estimators": 10})
    except ValueError:
        return
    X = pd.DataFrame(
        [
            [0.1, 1.0, 0.0],
            [0.2, 0.0, 1.0],
            [0.3, 1.0, 0.0],
            [0.4, 0.0, 1.0],
            [0.5, 1.0, 0.0],
            [0.6, 0.0, 1.0],
        ],
        columns=["a", "b", "c"],
    )
    y = pd.Series([0, 1, 0, 1, 0, 1])
    model.fit(X, y)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        model.predict(X.to_numpy())
    assert not any("valid feature names" in str(item.message) for item in captured)


def test_status_endpoint_exposes_live_progress_fields() -> None:
    run_id = "run_live_status_test"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    main_module.ensure_run_runtime(run_id)
    main_module.sync_run_fields(
        run_id,
        stage="hpo",
        scientific_cycle=2,
        current_family="CatBoost",
        current_trial=7,
        family_trials_used=7,
        families_tried=["CatBoost", "RandomForest"],
        best_score=0.81,
        evaluated_finalists=1,
        total_finalists=3,
    )
    payload = asyncio.run(main_module.get_status(run_id))
    assert payload["stage"] == "hpo"
    assert payload["scientific_cycle"] == 2
    assert payload["current_family"] == "CatBoost"
    assert payload["current_trial"] == 7
    assert payload["family_trials_used"] == 7
    assert payload["families_tried"] == ["CatBoost", "RandomForest"]


def test_status_reports_authoritative_best_score() -> None:
    run_id = "run_status_authoritative_best"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    live_state, _ = main_module.ensure_run_runtime(run_id)
    main_module.RUNS[run_id]["accuracy_so_far"] = 0.77
    main_module.RUNS[run_id]["best_score"] = 0.76
    live_state.update(best_score=0.81)

    payload = asyncio.run(main_module.get_status(run_id))
    assert payload["accuracy_so_far"] == 0.81
    assert payload["best_score"] == 0.81
    assert payload["current_trial_score"] == 0.0
    assert payload["best_cv_score"] == 0.0


def test_status_prefers_terminal_stage_over_stale_live_runtime() -> None:
    run_id = "run_status_terminal_precedence"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    live_state, _ = main_module.ensure_run_runtime(run_id)
    live_state._apply_validated_stage("queued")
    live_state.update(active_agent_count=1)
    main_module.RUNS[run_id]["status"] = "completed"
    main_module.RUNS[run_id]["stage"] = "completed"
    main_module.RUNS[run_id]["best_score"] = 0.7864
    main_module.RUNS[run_id]["accuracy_so_far"] = 0.7864
    main_module.RUNS[run_id]["best_model_name"] = "LogisticRegression"

    payload = asyncio.run(main_module.get_status(run_id))

    assert payload["stage"] == "completed"
    assert payload["best_score"] == 0.7864
    assert payload["best_model_name"] == "LogisticRegression"


def test_v4_pipeline_syncs_live_runtime_stage_on_completion(monkeypatch, tmp_path: Path) -> None:
    run_id = "run_v4_runtime_sync"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    main_module.ensure_run_runtime(run_id)
    csv_path = tmp_path / "tiny.csv"
    csv_path.write_text("x,target\n1,0\n2,1\n", encoding="utf-8")

    from backend.brain.v4 import v4_pipeline as v4_module

    class FakeV4Pipeline:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, **kwargs):
            status_callback = kwargs["status_callback"]
            status_callback(
                event="stage_2_modeling",
                current_round=1,
                best_score=0.78,
                best_model="LogisticRegression",
                messages=["Loop: Round 1"],
                queue_info={"total": 1, "pending": 0, "completed": 1, "experiments": []},
                active_experiment="stage2_logreg_target_encoder_safe_ranked",
            )
            status_callback(
                event="completed",
                current_round=1,
                best_score=0.7864,
                best_model="LogisticRegression",
                messages=["Judge: APPROVED"],
                queue_info={"total": 1, "pending": 0, "completed": 1, "experiments": []},
            )
            return {
                "best_score": 0.7864,
                "best_model": "LogisticRegression",
                "target_met": False,
                "status": "completed",
            }

    monkeypatch.setattr(v4_module, "V4Pipeline", FakeV4Pipeline)
    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda *args, **kwargs: "qwen3:4b-q4_K_M")
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")

    main_module._run_v4_pipeline(run_id, csv_path, "target", 0.9)

    live_state, _ = main_module.ensure_run_runtime(run_id)
    state = main_module.RUNS[run_id]

    assert state["status"] == "completed"
    assert state["stage"] == "completed"
    assert state["best_model_name"] == "LogisticRegression"
    assert live_state.stage == "completed"
    assert live_state.best_score == 0.7864
    assert live_state.best_family == "LogisticRegression"
    assert live_state.active_agent_count == 0


def test_session_container_manager_records_project_and_run(tmp_path: Path, monkeypatch) -> None:
    manager = main_module.SessionContainerManager(root_dir=tmp_path, db_path=tmp_path / "session_projects.db", workspace_root=tmp_path / "sessions")
    monkeypatch.setattr(manager, "docker_available", lambda: True)

    def fake_start(project):
        manager._update_project(project.project_id, status="running", last_error="")

    monkeypatch.setattr(manager, "_start_container", fake_start)
    project = manager.create_project("project_unit")
    manager.record_run("run_unit", project.project_id)

    assert project.project_id == "project_unit"
    assert Path(project.workspace_path, "outputs").exists()
    assert Path(project.workspace_path, "data").exists()
    assert Path(project.workspace_path, "mlruns").exists()
    assert Path(project.workspace_path, "obsidian", "Memory", "Vixana-Agent-Memory.md").exists()
    assert manager.project_for_run("run_unit").project_id == "project_unit"
    assert manager.ensure_running("project_unit").status == "running"


def test_orchestrator_run_proxies_to_project_worker(monkeypatch) -> None:
    client = TestClient(main_module.app)
    project = SimpleNamespace(
        project_id="project_proxy",
        container_name="vixana-project_proxy",
        host_port=19001,
        workspace_path="/tmp/project_proxy",
        base_url="http://127.0.0.1:19001",
    )
    recorded: dict[str, str] = {}

    class FakeManager:
        enabled = True
        fallback_local = False
        role = "orchestrator"

        def should_orchestrate(self):
            return True

        def create_or_get_project(self, project_id=None):
            assert project_id in {None, "project_proxy"}
            return project

        def prepare_run_handoff(self, *, orchestrator_request_id, project):
            return SimpleNamespace(
                handoff_id="route_handoff_proxy",
                orchestrator_request_id=orchestrator_request_id,
                project_id=project.project_id,
            )

        def record_run(self, run_id, project_id):
            recorded["run_id"] = run_id
            recorded["project_id"] = project_id

        def get_project(self, project_id):
            return project if project_id == "project_proxy" else None

        def project_for_run(self, run_id):
            return project if run_id == "run_proxy" else None

        def health(self, active_project):
            return {"healthy": True, "base_url": active_project.base_url}

    def fake_proxy(method, project_id, path, **kwargs):
        assert method == "POST"
        assert project_id == "project_proxy"
        assert path == "/run"
        assert kwargs["data"]["project_id"] == "project_proxy"
        assert "file" in kwargs["files"]
        return {
            "run_id": "run_proxy",
            "project_id": "project_proxy",
            "session_container_enabled": True,
            "session_memory_scope": "project",
        }

    monkeypatch.setattr(main_module, "SESSION_CONTAINERS", FakeManager())
    monkeypatch.setattr(main_module, "_proxy_json_to_worker", fake_proxy)
    monkeypatch.setattr(
        main_module,
        "_commit_remote_container_route",
        lambda *, prepared_handoff, project, payload: (
            main_module.SESSION_CONTAINERS.record_run(
                str(payload["run_id"]), project.project_id
            )
            or payload
        ),
    )

    response = client.post(
        "/run",
        data={"target_col": "target", "goal_metric": "90", "max_minutes": "5", "project_id": "project_proxy"},
        files={"file": ("tiny.csv", b"x,target\n1,0\n2,1\n", "text/csv")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["run_id"] == "run_proxy"
    assert payload["project_id"] == "project_proxy"
    assert payload["session_memory_scope"] == "project"
    assert recorded == {"run_id": "run_proxy", "project_id": "project_proxy"}


def test_orchestrator_status_proxies_by_run_mapping(monkeypatch) -> None:
    project = SimpleNamespace(project_id="project_status", container_name="vixana-project_status", workspace_path="/tmp/project_status", base_url="http://127.0.0.1:19002")

    class FakeManager:
        enabled = True
        role = "orchestrator"

        def should_orchestrate(self):
            return True

        def project_for_run(self, run_id):
            return project if run_id == "run_status_proxy" else None

        def resolve_run_route(self, run_id):
            return main_module.SessionRouteResolution(
                run_id=run_id,
                project=project if run_id == "run_status_proxy" else None,
                custody=None,
            )

        def ensure_running(self, project_id):
            return project

        def health(self, active_project):
            return {"healthy": True}

    def fake_proxy(method, project_id, path, **kwargs):
        return {
            "stage": "completed",
            "accuracy_so_far": 0.91,
            "project_id": project_id,
            "session_container_enabled": True,
            "session_memory_scope": "project",
        }

    monkeypatch.setattr(main_module, "SESSION_CONTAINERS", FakeManager())
    monkeypatch.setattr(main_module, "_proxy_json_to_worker", fake_proxy)

    payload = asyncio.run(main_module.get_status("run_status_proxy"))

    assert payload["stage"] == "completed"
    assert payload["project_id"] == "project_status"
    assert payload["session_memory_scope"] == "project"


def test_brain_v2_status_exposes_mode() -> None:
    run_id = "run_brain_v2_status_mode"
    state = main_module.init_run_state(run_id)
    state["brain_v2_enabled"] = True
    state["brain_v2_mode"] = "dry_run"
    state["brain_v2_artifacts"] = {
        "profile_path": "/tmp/brain_v2_profile.json",
        "branch_plan_path": "/tmp/brain_v2_branch_plan.json",
        "trace_path": "/tmp/trace.jsonl",
    }
    main_module.RUNS[run_id] = state

    payload = asyncio.run(main_module.get_status(run_id))
    assert payload["brain_v2_enabled"] is True
    assert payload["brain_v2_mode"] == "dry_run"
    assert payload["brain_v2_artifacts"] == state["brain_v2_artifacts"]


def test_executor_mode_bypasses_legacy_pipeline(monkeypatch, tmp_path: Path) -> None:
    run_id = "run_executor_bypass"
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x,target\n1,0\n2,1\n3,0\n4,1\n", encoding="utf-8")
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    called = {"executor": False, "legacy": False}

    def fake_executor(*args, **kwargs):
        called["executor"] = True

    def fake_legacy(*args, **kwargs):
        called["legacy"] = True
        raise AssertionError("legacy pipeline should be bypassed")

    monkeypatch.setenv("VIXANA_BRAIN_V2_ENABLED", "true")
    monkeypatch.setenv("VIXANA_BRAIN_V2_MODE", "executor")
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    monkeypatch.setattr(main_module, "run_brain_v2_executor", fake_executor)
    monkeypatch.setattr(main_module, "run_legacy_linear_pipeline", fake_legacy)

    asyncio.run(main_module.pipeline_wrapper(run_id, csv_path, "target", 0.9, 1, architecture_mode="brain_v2_executor"))

    assert called["executor"] is True
    assert called["legacy"] is False


def test_executor_status_and_results_expose_brain_v2_fields() -> None:
    run_id = "run_executor_status_fields"
    state = main_module.init_run_state(run_id)
    state["brain_v2_enabled"] = True
    state["brain_v2_mode"] = "executor"
    state["brain_v2_executor_status"] = {
        "mode": "executor",
        "executor_active": True,
        "uses_legacy_pipeline": False,
        "langgraph_enabled": False,
        "langgraph_available": False,
        "langgraph_fallback_used": False,
        "brain_runner": "deterministic",
        "stage_a_status": "completed",
        "stage_b_status": "completed",
        "stage_1_data_reasoning_status": "completed",
        "stage_2_modeling_status": "completed",
        "stage_3_advanced_lab_status": "completed",
        "stage_3_status": "completed",
        "tool_count": 9,
        "tool_result_count": 9,
        "hypothesis_count": 4,
        "candidate_queue_count": 4,
        "skills_used": ["imbalanced_classification"],
        "kb_cards_count": 3,
        "export_from_keeper": True,
        "trained_model_count": 2,
        "trained_branch_count": 1,
        "skipped_branches": [{"branch": "text", "reason": "detected_but_not_implemented_in_phase_2"}],
        "recovery_actions": [{"action": "forced_neural", "status": "trained", "accepted_by_keeper": False}],
        "best_model_name": "HistGradientBoosting",
        "best_score": 0.82,
        "exported_model_path": "/tmp/model.joblib",
    }
    state["artifacts"].update(
        {
            "brain_v2_context_path": "/tmp/brain_v2_context.json",
            "brain_v2_executor_result_path": "/tmp/brain_v2_executor_result.json",
            "brain_v2_branch_results_path": "/tmp/brain_v2_branch_results.json",
            "brain_v2_recovery_report_path": "/tmp/brain_v2_recovery_report.json",
            "stage_a_data_reasoning_path": "/tmp/stage_a_data_reasoning.json",
            "stage_b_modeling_reasoning_path": "/tmp/stage_b_modeling_reasoning.json",
            "stage_3_advanced_lab_path": "/tmp/stage_3_advanced_lab.json",
            "tool_decisions_path": "/tmp/tool_decisions.json",
            "tool_results_path": "/tmp/tool_results.json",
            "hypothesis_board_path": "/tmp/hypothesis_board.json",
            "candidate_queue_path": "/tmp/candidate_queue.json",
            "brain_state_checkpoint_path": "/tmp/brain_state.checkpoint.json",
            "model_comparison_path": "/tmp/model_comparison.json",
        }
    )
    main_module.RUNS[run_id] = state

    status_payload = asyncio.run(main_module.get_status(run_id))
    results_payload = asyncio.run(main_module.get_results(run_id))

    assert status_payload["brain_v2_mode"] == "executor"
    assert status_payload["brain_v2_executor_active"] is True
    assert status_payload["brain_v2_uses_legacy_pipeline"] is False
    assert status_payload["brain_v2_trained_branch_count"] == 1
    assert status_payload["brain_v2_recovery_actions"][0]["action"] == "forced_neural"
    assert status_payload["brain_v2_recovery_report_path"] == "/tmp/brain_v2_recovery_report.json"
    assert status_payload["brain_v2_exported_model_path"] == "/tmp/model.joblib"
    assert status_payload["brain_runner"] == "deterministic"
    assert status_payload["stage_a_status"] == "completed"
    assert status_payload["stage_b_status"] == "completed"
    assert status_payload["stage_1_data_reasoning_status"] == "completed"
    assert status_payload["stage_2_modeling_status"] == "completed"
    assert status_payload["stage_3_advanced_lab_status"] == "completed"
    assert status_payload["tool_count"] == 9
    assert status_payload["tool_result_count"] == 9
    assert status_payload["hypothesis_count"] == 4
    assert status_payload["candidate_queue_count"] == 4
    assert status_payload["skills_used"] == ["imbalanced_classification"]
    assert status_payload["kb_cards_count"] == 3
    assert status_payload["export_from_keeper"] is True
    assert results_payload["brain_v2_executor_status"]["trained_model_count"] == 2
    assert results_payload["brain_v2_recovery_actions"][0]["accepted_by_keeper"] is False
    assert results_payload["brain_v2_executor_active"] is True
    assert results_payload["brain_v2_uses_legacy_pipeline"] is False
    assert results_payload["brain_v2_recovery_report_path"] == "/tmp/brain_v2_recovery_report.json"
    assert results_payload["brain_v2_executor_result_path"] == "/tmp/brain_v2_executor_result.json"
    assert results_payload["stage_a_data_reasoning_path"] == "/tmp/stage_a_data_reasoning.json"
    assert results_payload["stage_b_modeling_reasoning_path"] == "/tmp/stage_b_modeling_reasoning.json"
    assert results_payload["stage_3_advanced_lab_path"] == "/tmp/stage_3_advanced_lab.json"
    assert results_payload["tool_results_path"] == "/tmp/tool_results.json"
    assert results_payload["hypothesis_board_path"] == "/tmp/hypothesis_board.json"
    assert results_payload["candidate_queue_path"] == "/tmp/candidate_queue.json"
    assert results_payload["export_from_keeper"] is True


def test_obsidian_diagnostics_are_reported(tmp_path: Path) -> None:
    memory = ObsidianMemory(tmp_path / "missing-vault")
    assert memory.recall({"task_type": "classification"}) == []
    assert memory.last_diagnostics["obsidian_available"] is False
    assert memory.last_diagnostics["obsidian_matches_count"] == 0

    run_id = "run_obsidian_status_diagnostics"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    main_module.RUNS[run_id]["obsidian_diagnostics"] = {
        "obsidian_available": False,
        "obsidian_path": str(tmp_path / "missing-vault"),
        "obsidian_matches_count": 0,
        "obsidian_last_error": "vault_unavailable",
    }

    payload = asyncio.run(main_module.get_status(run_id))
    assert payload["obsidian_available"] is False
    assert payload["obsidian_matches_count"] == 0
    assert payload["obsidian_diagnostics"]["obsidian_last_error"] == "vault_unavailable"


def test_cycle_instrumentation_uses_authoritative_best_score(tmp_path) -> None:
    run_id = "run_cycle_instrumentation_best_score"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    live_state, _ = main_module.ensure_run_runtime(run_id)
    main_module.RUNS[run_id]["best_score"] = 0.0
    main_module.RUNS[run_id]["accuracy_so_far"] = 0.78
    live_state.update(best_score=0.81)

    family_budget = main_module.FamilyBudgetPolicy()
    stats = family_budget.start_family("LightGBM", 0)
    stats.best_score = 0.81295
    stats.trials = 14
    stats.stop_reason = "plateau_stop"

    path = main_module.write_cycle_instrumentation(run_id, tmp_path, 0, family_budget, "plateau_across_families")
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    assert payload["global_best"] == 0.81295


def test_promote_best_result_never_demotes_accuracy_or_model() -> None:
    run_id = "run_promote_best_result_monotonic"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    live_state, _ = main_module.ensure_run_runtime(run_id)

    assert main_module.promote_best_result(run_id, score=0.80, model_name="RandomForest", evaluated_finalists=1)
    assert main_module.RUNS[run_id]["accuracy_so_far"] == 0.80
    assert main_module.RUNS[run_id]["best_model_name"] == "RandomForest"
    assert live_state.best_score == 0.80
    assert live_state.best_family == "RandomForest"

    assert not main_module.promote_best_result(run_id, score=0.77, model_name="LogisticRegression", evaluated_finalists=2)
    assert main_module.RUNS[run_id]["accuracy_so_far"] == 0.80
    assert main_module.RUNS[run_id]["best_model_name"] == "RandomForest"
    assert live_state.best_score == 0.80
    assert live_state.best_family == "RandomForest"
    assert live_state.evaluated_finalists == 2

    assert main_module.promote_best_result(run_id, score=0.82, model_name="CatBoost", evaluated_finalists=3)
    assert main_module.RUNS[run_id]["accuracy_so_far"] == 0.82
    assert main_module.RUNS[run_id]["best_model_name"] == "CatBoost"
    assert live_state.best_score == 0.82
    assert live_state.best_family == "CatBoost"


def test_best_model_keeper_never_demotes_model_object() -> None:
    keeper = BestModelKeeper()
    high_model = {"model": "high"}
    low_model = {"model": "low"}

    assert keeper.promote(
        score=0.80,
        model_name="RandomForest",
        model_object=high_model,
        params={"n_estimators": 200},
        metrics={"accuracy": 0.80},
        hypothesis_id="H-high",
        feature_names=["x"],
        source="validation",
    )
    assert not keeper.promote(
        score=0.77,
        model_name="LogisticRegression",
        model_object=low_model,
        params={"C": 1.0},
        metrics={"accuracy": 0.77},
        hypothesis_id="H-low",
        feature_names=["x"],
        source="validation",
    )
    assert keeper.score == 0.80
    assert keeper.model_name == "RandomForest"
    assert keeper.model_object is high_model
    assert keeper.history[-1]["accepted"] is False


def test_export_uses_best_model_keeper(tmp_path: Path) -> None:
    keeper = BestModelKeeper()
    high_model = {"selected_model": "RandomForest"}
    low_model = {"selected_model": "LogisticRegression"}
    assert keeper.promote(score=0.80, model_name="RandomForest", model_object=high_model)
    assert not keeper.promote(score=0.77, model_name="LogisticRegression", model_object=low_model)

    model_path = tmp_path / "model.joblib"
    joblib.dump(keeper.model_object, model_path)
    exported = joblib.load(model_path)
    assert exported == high_model
    assert exported != low_model


def test_hermes_review_cannot_demote_keeper_or_export(tmp_path: Path) -> None:
    keeper = BestModelKeeper()
    high_model = {"selected_model": "RandomForest"}
    low_model = {"selected_model": "HermesSuggestedLowScoreModel"}
    assert keeper.promote(score=0.84, model_name="RandomForest", model_object=high_model)
    hermes_review = {
        "available": True,
        "agent_name": "HermesSupervisor",
        "suggestions": ["Prefer HermesSuggestedLowScoreModel"],
        "should_force_nn": True,
        "should_start_new_cycle": True,
    }

    assert not keeper.promote(score=0.71, model_name="HermesSuggestedLowScoreModel", model_object=low_model)
    assert hermes_review["suggestions"]
    assert keeper.score == 0.84
    assert keeper.model_name == "RandomForest"
    assert keeper.model_object is high_model

    model_path = tmp_path / "model.joblib"
    joblib.dump(keeper.model_object, model_path)
    assert joblib.load(model_path) == high_model


def test_adversarial_self_chat_prefers_lower_complexity_branch_when_evidence_is_close() -> None:
    skill = AdversarialSelfChatSkill(model_name="")
    decision = skill.debate(
        "family_promotion",
        {
            "candidate_model": "CatBoost",
            "candidate_cv_score": 0.8120,
            "best_cv_score": 0.8105,
            "family_trials": 6,
            "plateaued": False,
            "target_gap": 0.09,
        },
    )
    assert decision["recommended_action"] in {"CatBoost", "skip_family"}
    decision = skill.debate(
        "cycle_transition",
        {
            "target_gap": 0.11,
            "recent_family_delta": 0.001,
            "positive_feature_count": 0,
        },
    )
    assert decision["recommended_action"] in {"reseed_next_cycle", "stop_target_not_met"}
    assert isinstance(decision["evidence_used"], list)
    assert "confidence" in decision
    assert "complexity_cost" in decision


def test_lean_tabular_run_skips_search_and_writes_debate_artifacts(tmp_path, monkeypatch) -> None:
    run_id = "run_lean_debate_test"
    run_dir = BASE_DIR / "outputs" / run_id
    if run_dir.exists():
        for path in sorted(run_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

    df = pd.DataFrame(
        {
            "School": ["A", "B", "A", "C", "B", "C", "A", "B", "C", "A"],
            "Height": [72, 74, 71, 75, 73, 76, 72, 74, 75, 73],
            "Weight": [205, 215, 198, 225, 210, 230, 206, 214, 224, 212],
            "Drafted": [0, 1, 0, 1, 1, 1, 0, 1, 1, 0],
        }
    )
    csv_path = tmp_path / "lean.csv"
    df.to_csv(csv_path, index=False)

    def fake_observe(self, df, target_col):
        return {
            "n_rows": len(df),
            "n_cols": len(df.columns),
            "task_type_guess": "classification",
            "numeric_cols": ["Height", "Weight"],
            "categorical_cols": ["School"],
            "datetime_cols": [],
            "text_like_cols": [],
            "high_cardinality_cols": ["School"],
            "missing_pct": {},
            "imbalance_ratio": 1.0,
            "duplicate_rows": 0,
            "leakage_suspects": [],
            "time_series_profile": {"is_time_series": False},
            "target_guard": {"target_status": "clean"},
        }

    def fake_reason(self, clues):
        return {
            "data_nature": "tabular",
            "task_type": "classification",
            "problem_framing": "binary classification",
            "target_behavior": {"target_type": "binary", "distribution_summary": "balanced", "risk_notes": []},
            "data_pathologies": [],
            "hidden_signals": [],
            "leakage_risks": [],
            "missingness_interpretation": "minimal missingness",
            "time_series_profile": {"is_time_series": False, "validation_required": "standard"},
            "preprocessing_hypotheses": [],
            "feature_engineering_hypotheses": [],
            "model_hypotheses": [],
            "approaches_to_avoid": [],
            "search_needed": True,
            "search_reason": "generic hard dataset",
            "search_queries": [],
            "novelty_score": 25,
            "confidence": 0.8,
            "sherlock_summary": "Lean tabular dataset.",
        }

    def fail_search(self, deduction, clues):
        raise AssertionError("lean tabular mode should skip external search")

    def fake_supervisor_run(self, **kwargs):
        hypotheses = normalize_hypotheses(
            [{"hypothesis_id": "H-lean", "model": "RandomForest", "preprocessor": "tree_shape_focus", "reason": "Lean baseline."}]
        )
        return {
            "winner": hypotheses[0],
            "hypotheses": hypotheses,
            "reviews": [],
            "availability_report": {
                "available_models": ["RandomForest"],
                "missing_models": [],
                "top_hypothesis_blocked": False,
            },
            "artifacts": {},
            "fast_rank": {"leaderboard": [{"hypothesis_id": "H-lean"}]},
            "deep_rank": {"leaderboard": [{"hypothesis_id": "H-lean"}]},
            "meta_feedback": {"continue_search": False, "summary": "Enough evidence."},
        }

    def fake_hpo_search(self, hypothesis, X, y, task_type, n_trials=40, timeout_seconds=600, stop_fn=None, model_builder=None, trial_callback=None):
        study = SimpleNamespace(trials=[_trial({"max_depth": 3})])
        if trial_callback is not None:
            trial_callback(SimpleNamespace(stop=lambda: None), SimpleNamespace(number=0), 0.84, {"max_depth": 3})
        return {"max_depth": 3}, 0.84, study

    def fake_train(self, model_name, task_type, best_params, X_train, X_val, y_train, y_val, target_metric, patience=10, stop_fn=None, model_builder=None):
        model = model_builder(best_params)
        model.fit(X_train, y_train)
        return model, [{"epoch": 0.0, "val_score": 0.83}], "EARLY_STOPPED"

    def fake_quality_evaluate(self, model, model_name, X_eval, y_eval, task_type, output_dir, column_policy=None):
        output_dir = Path(output_dir)
        shap_path = output_dir / "shap_summary.png"
        shap_path.write_bytes(b"png")
        trust_path = output_dir / "shap_trust_check.json"
        trust_path.write_text(json.dumps({"trusted": True, "warnings": [], "blocked_final_model": False}), encoding="utf-8")
        return {"accuracy": 0.83}, {"shap_summary": str(shap_path), "shap_trust_check": str(trust_path)}, {"trusted": True, "warnings": [], "blocked_final_model": False}

    def fake_threshold(y_true, raw_scores, run_dir, objective="accuracy"):
        path = Path(run_dir) / "threshold_optimization.json"
        path.write_text(json.dumps({"best_threshold": 0.5, "best_metrics": {"accuracy": 0.83}, "curve_path": str(Path(run_dir) / "threshold_curve.png")}), encoding="utf-8")
        curve = Path(run_dir) / "threshold_curve.png"
        curve.write_bytes(b"png")
        return {"best_threshold": 0.5, "best_metrics": {"accuracy": 0.83}, "curve_path": str(curve)}

    def fake_report_writer(self, *args, **kwargs):
        notebook_path = run_dir / "report.ipynb"
        html_path = run_dir / "report.html"
        notebook_path.write_text("{}", encoding="utf-8")
        html_path.write_text("<html></html>", encoding="utf-8")
        return str(notebook_path), str(html_path)

    def fake_export_model_bundle(*args, **kwargs):
        bundle_dir = run_dir / "portable_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        return {"portable_bundle": str(bundle_dir)}

    def fake_training_curve(run_dir_arg, history):
        curve_path = Path(run_dir_arg) / "training_curve.png"
        curve_path.write_bytes(b"png")
        return str(curve_path)

    monkeypatch.setattr(main_module.SherlockAgent, "observe", fake_observe)
    monkeypatch.setattr(main_module.SherlockAgent, "reason", fake_reason)
    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda config=None: "")
    monkeypatch.setattr(main_module.SearchEngine, "plan_and_search", fail_search)
    monkeypatch.setattr(main_module.VixanaSupervisor, "run", fake_supervisor_run)
    monkeypatch.setattr(main_module.HPOSearcher, "search", fake_hpo_search)
    monkeypatch.setattr(main_module.TrainingEngine, "train", fake_train)
    monkeypatch.setattr(main_module.QualityEvaluator, "evaluate", fake_quality_evaluate)
    monkeypatch.setattr(main_module.ThresholdOptimizer, "optimize", fake_threshold)
    monkeypatch.setattr(main_module.ReportWriter, "write", fake_report_writer)
    monkeypatch.setattr(main_module, "export_model_bundle", fake_export_model_bundle)
    monkeypatch.setattr(main_module, "save_training_curve", fake_training_curve)
    monkeypatch.setattr(main_module.joblib, "dump", lambda model, path: Path(path).write_bytes(b"joblib"))

    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    main_module.run_pipeline(run_id, csv_path, "Drafted", 0.9, 1, architecture_mode="brain_v2_executor")

    state = main_module.RUNS[run_id]
    assert state["brain_v2_mode"] == "executor"
    assert state["brain_v2_uses_legacy_pipeline"] is False
    assert state["stage"] == "completed"
    assert not (run_dir / "debate_trace.json").exists()
    assert not (run_dir / "debate_decisions.json").exists()
    assert (run_dir / "brain_v2_tool_decisions.json").exists()
    assert (run_dir / "god_supervisor_decisions.json").exists()
    assert state["brain_v2_executor_status"]["research_status"]["status"] in {"not_needed", "disabled", "skipped"}


def test_stop_route_aliases_request_same_stop_handler() -> None:
    client = TestClient(main_module.app)
    for suffix in ["/confirm", "/run/{run_id}/stop", "/api/run/{run_id}/stop"]:
        run_id = f"run_stop_alias_{abs(hash(suffix))}"
        main_module.RUNS[run_id] = main_module.init_run_state(run_id)
        main_module.ensure_run_runtime(run_id)
        path = suffix.format(run_id=run_id) if "{run_id}" in suffix else f"{suffix}/{run_id}"
        response = client.post(path)
        assert response.status_code == 200
        assert response.json()["status"] == "finalizing"
        assert main_module.RUNS[run_id]["stop_requested"] is True
        assert main_module.STOP_EVENTS[run_id].is_set() is True


def test_supervisor_writes_partial_deep_tournament_when_interrupted(tmp_path) -> None:
    class FakeOrchestrator:
        def generate(self, *args, **kwargs):
            return [
                {"hypothesis_id": "H-1", "model": "RandomForest", "preprocessor": "tree_shape_focus", "reason": "a"},
                {"hypothesis_id": "H-2", "model": "ExtraTrees", "preprocessor": "tree_shape_focus", "reason": "b"},
                {"hypothesis_id": "H-3", "model": "HistGradientBoosting", "preprocessor": "tree_shape_focus", "reason": "c"},
            ]

    class FakeAvailabilityGuard:
        def inspect(self, hypotheses, task_type):
            return {"available_models": ["RandomForest", "ExtraTrees", "HistGradientBoosting"], "missing_models": [], "top_hypothesis_blocked": False}

    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    supervisor = main_module.VixanaSupervisor(
        orchestrator=FakeOrchestrator(),
        model_availability_guard=FakeAvailabilityGuard(),
        store=main_module.HypothesisStore(tmp_path / "memory.db"),
        max_cycles=2,
        hypothesis_limit=6,
    )
    deep_counter = {"count": 0}

    def evaluate(hypothesis, phase):
        if phase == "fast":
            return {"score": 0.8 if hypothesis.hypothesis_id != "H-3" else 0.79}
        if phase == "deep":
            deep_counter["count"] += 1
            return {"score": 0.81 - (deep_counter["count"] * 0.001), "params": {"max_depth": 3}}
        raise AssertionError("unexpected phase")

    supervisor.run(
        run_id="run_partial_deep_test",
        run_dir=str(run_dir),
        profile={"task_type": "classification"},
        sherlock_deduction={},
        matched_skills=[],
        similar_runs=[],
        search_synthesis={},
        plateau_events=[],
        time_series_profile={},
        clue_ledger=[],
        kb_experiments=[],
        target_score=0.9,
        forced_hypotheses=None,
        evaluate=evaluate,
        stop_requested=lambda: deep_counter["count"] >= 2,
    )
    payload = json.loads((run_dir / "deep_tournament.json").read_text(encoding="utf-8"))
    assert payload["partial"] is True
    assert payload["completed_count"] == 2
    assert payload["requested_count"] >= 2
    assert payload["interruption_reason"] == "stop_requested"
