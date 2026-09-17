from __future__ import annotations

from pathlib import Path

from backend.brain.context_loop_governance import run_context_loop_governance
from backend.brain.kb_registry import make_kb_registry
from backend.brain.skill_registry import make_skill_registry
from backend.brain.tools import ToolRegistry


def _safe_context() -> dict:
    return {
        "run_id": "governance_test_safe",
        "stage": "stage_2_modeling",
        "role": "modeling_reasoner",
        "objective": "Continue safe Stage 2 modeling.",
        "fragments": [
            {
                "fragment_id": "safe_keeper_summary",
                "fragment_type": "keeper_state",
                "content_summary": "BestModelKeeper summary exists. Target is not met yet.",
                "source_artifact": "best_model_keeper_state.json",
                "source_tool": "BestModelKeeper",
                "source_stage": "stage_2_modeling",
                "trust_level": "best_model_keeper",
                "visibility_scope": "stage_2_only",
                "privacy_level": "safe_aggregate",
                "freshness_status": "recent",
            }
        ],
        "best_model_keeper_summary": {
            "target_met": False,
            "candidate_count": 3,
            "artifact_name": "best_model_keeper_state.json",
        },
        "remaining_action_summary": {"safe_high_value_actions": ["continue_stage_2"]},
    }


def test_context_loop_governance_tools_are_discoverable() -> None:
    records = ToolRegistry().as_records({"include_context_loop_governance_tools": True})
    tools = {record["tool"] for record in records}

    expected = {
        "ContextManifestBuilderTool",
        "ContextQualityScorerTool",
        "ContextCompilerTool",
        "ContextIsolationGuardTool",
        "ContextBudgetOptimizerTool",
        "ContextProvenanceLedgerTool",
        "ContextRotDetectorTool",
        "AgentLoopStateMachineTool",
        "LoopProgressEvaluatorTool",
        "LoopTerminationGuardTool",
        "SpecificationCorpusValidatorTool",
        "ContextLoopCapabilityCatalog",
    }

    assert expected.issubset(tools)


def test_context_loop_skills_and_kb_are_discoverable() -> None:
    skills = set(make_skill_registry().names())
    kb_cards = set(make_kb_registry().names())

    assert {
        "context_os_architect",
        "context_quality_auditor",
        "loop_engineering_controller",
        "intent_engineering_governor",
        "specification_engineering_curator",
    }.issubset(skills)

    assert {
        "context_engineering_from_prompts_to_mas",
        "loop_engineering_control_policy",
        "intent_tradeoff_hierarchy",
    }.issubset(kb_cards)


def test_context_loop_governance_helper_writes_artifacts(tmp_path: Path) -> None:
    report = run_context_loop_governance(_safe_context(), tmp_path)

    assert report["keeper_safety"]["promotion_rule"] == "BestModelKeeper only"
    assert report["privacy_check"]["passed"] is True
    assert Path(report["artifacts"]["summary"]).exists()
    for key in [
        "context_manifest",
        "context_provenance",
        "context_budget",
        "context_isolation",
        "context_compile",
        "context_quality",
        "context_rot",
        "loop_state",
        "loop_progress",
        "loop_termination",
        "capability_catalog",
    ]:
        assert Path(report["artifacts"][key]).exists()


def test_context_loop_governance_blocks_raw_rows(tmp_path: Path) -> None:
    report = run_context_loop_governance(
        {
            "run_id": "governance_test_unsafe",
            "stage": "stage_2_modeling",
            "raw_rows": [{"private": "data"}],
        },
        tmp_path,
    )

    assert report["privacy_check"]["passed"] is False
    assert report["should_stop"] is True
    assert "block" in str(report).lower()
    assert report["keeper_safety"]["can_promote_model"] is False
    assert report["keeper_safety"]["can_export_model"] is False
    assert report["keeper_safety"]["can_mutate_best_model_keeper"] is False
    assert report["keeper_safety"]["can_mutate_scores"] is False
