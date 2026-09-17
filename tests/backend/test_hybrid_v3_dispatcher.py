from pathlib import Path

import pandas as pd

import backend.main as main_module
import backend.brain.v4.v4_pipeline as v4_pipeline_module
from backend.agents.adversarial_self_chat_skill import AdversarialSelfChatSkill
from backend.agents.hypothesis_orchestrator import HypothesisOrchestrator
from backend.agents.report_writer import ReportWriter
from backend.agents.sherlock_agent import SherlockAgent


class _Registry:
    def load_prompt(self, name):
        return ""


def _setup_run(monkeypatch, tmp_path):
    monkeypatch.setattr(main_module, "OUTPUTS_DIR", tmp_path)
    run_id = "run_dispatch"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    csv_path = tmp_path / "data.csv"
    pd.DataFrame({"x": [1, 2, 3, 4], "target": [0, 1, 0, 1]}).to_csv(csv_path, index=False)
    return run_id, csv_path


def test_dispatcher_calls_legacy_linear(monkeypatch, tmp_path):
    run_id, csv_path = _setup_run(monkeypatch, tmp_path)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    calls = []

    def fake_legacy(*args, **kwargs):
        calls.append(("legacy", args, kwargs))

    monkeypatch.setattr(main_module, "run_legacy_linear_pipeline", fake_legacy)
    main_module.run_pipeline(run_id, csv_path, "target", 0.9, 1, architecture_mode="legacy_linear")

    assert calls and calls[0][0] == "legacy"
    assert main_module.RUNS[run_id]["architecture_mode"] == "legacy_linear"


def test_dispatcher_calls_brain_v2_executor(monkeypatch, tmp_path):
    run_id, csv_path = _setup_run(monkeypatch, tmp_path)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    calls = []

    def fake_brain(*args, **kwargs):
        calls.append(("brain", args, kwargs))

    monkeypatch.setattr(main_module, "run_brain_v2_executor", fake_brain)
    main_module.run_pipeline(run_id, csv_path, "target", 0.9, 1, architecture_mode="brain_v2_executor")

    assert calls and calls[0][0] == "brain"
    assert main_module.RUNS[run_id]["architecture_mode"] == "brain_v2_executor"


def test_dispatcher_defaults_to_v5_pipeline(monkeypatch, tmp_path):
    run_id, csv_path = _setup_run(monkeypatch, tmp_path)
    calls = []

    def fake_v5(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.delenv("VIXANA_ARCHITECTURE_MODE", raising=False)
    monkeypatch.setattr(main_module, "_run_v5_pipeline", fake_v5)
    main_module.run_pipeline(run_id, csv_path, "target", 0.9, 1)

    assert calls
    assert main_module.RUNS[run_id]["architecture_mode"] == "v5_pipeline"


def test_default_agent_brain_model_is_qwen(monkeypatch):
    monkeypatch.delenv("VIXANA_AGENT_BRAIN_MODEL", raising=False)
    monkeypatch.setattr(main_module, "get_available_ollama_models", lambda: ["qwen3:4b-q4_K_M"])

    assert main_module.resolve_ollama_model({"llm_routing": {}}) == "qwen3:4b-q4_K_M"
    assert SherlockAgent(_Registry()).model_name == "qwen3:4b-q4_K_M"
    assert HypothesisOrchestrator().model_name == "qwen3:4b-q4_K_M"
    assert ReportWriter().model_name == "qwen3:4b-q4_K_M"
    assert AdversarialSelfChatSkill().model_name == "qwen3:4b-q4_K_M"


def test_main_module_exposes_logger_for_pipeline_error_paths():
    assert main_module.logger.name == "backend.main"


def test_v4_status_callback_accepts_trust_and_awareness_fields(monkeypatch, tmp_path):
    run_id, csv_path = _setup_run(monkeypatch, tmp_path)
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")

    class FakePipeline:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, *, status_callback, **kwargs):
            status_callback(
                event="stage_1_data_reasoning",
                current_round=1,
                best_score=0.81,
                best_model="LogisticRegression",
                messages=["status ok"],
                trusted_validation_summary={
                    "validation_backend": "fold_local_rebuild",
                    "validation_fold_scores": [0.8, 0.82],
                    "validation_refit_per_fold": True,
                    "validation_leakage_safe": True,
                },
                ceiling_confidence="medium",
                awareness_status={"state": "running"},
                big_awareness_board={"active": True},
                agent_proposals=[{"action": "continue"}],
                team_consensus={"decision": "continue"},
                god_supervisor_decision={"decision": "continue"},
                stage3_action_plan=[{"action": "skip"}],
                coding_agent_status={"enabled": False},
                coding_agent_patch_report_path=str(tmp_path / "coding_agent_patch_report.json"),
            )
            return {
                "best_score": 0.81,
                "best_model": "LogisticRegression",
                "best_selection_score": 0.8,
                "trusted_best_score": 0.79,
                "trusted_best_model": "LogisticRegression",
                "raw_best_score": 0.81,
                "raw_best_model": "LogisticRegression",
                "raw_best_experiment_id": "exp_1",
                "status": "completed",
                "target_met": False,
                "trusted_validation_summary": {
                    "validation_backend": "fold_local_rebuild",
                    "validation_fold_scores": [0.8, 0.82],
                    "validation_refit_per_fold": True,
                    "validation_leakage_safe": True,
                },
                "ceiling_confidence": "medium",
                "validation_backend": "fold_local_rebuild",
                "validation_fold_scores": [0.8, 0.82],
                "validation_refit_per_fold": True,
                "validation_leakage_safe": True,
                "target_repair_bias_report": {"material_shift": False},
                "duplicate_grouping_audit": {"exact_duplicate_rows": 0},
                "ceiling_assessment": {"outcome": "validation_uncertain"},
                "ceiling_assessment_path": str(tmp_path / "ceiling_assessment.json"),
                "domain_branch_comparison_path": str(tmp_path / "domain_branch_comparison.json"),
                "awareness_status": {"state": "completed"},
                "big_awareness_board": {"active": True},
                "agent_proposals": [{"action": "continue"}],
                "team_consensus": {"decision": "continue"},
                "god_supervisor_decision": {"decision": "continue"},
                "stage3_action_plan": [{"action": "skip"}],
                "coding_agent_status": {"enabled": False},
                "coding_agent_patch_report_path": str(tmp_path / "coding_agent_patch_report.json"),
                "awareness_artifacts": {"board_path": "big_awareness_board.json"},
                "hpo_status": {"status": "skipped"},
                "hpo_history": [],
                "hpo_active_trial": {},
                "hpo_best_cv_score": 0.0,
                "hpo_stop_reason": "skipped",
            }

    monkeypatch.setattr(v4_pipeline_module, "V4Pipeline", FakePipeline)
    monkeypatch.setattr(main_module, "resolve_ollama_model", lambda *args, **kwargs: "qwen3:4b-q4_K_M")

    main_module._run_v4_pipeline(run_id, csv_path, "target", 0.9)

    state = main_module.RUNS[run_id]
    assert state["stage"] == "completed"
    assert state["trusted_validation_summary"]["validation_backend"] == "fold_local_rebuild"
    assert state["validation_leakage_safe"] is True
    assert state["ceiling_confidence"] == "medium"
    assert state["big_awareness_board"] == {"active": True}
    assert state["coding_agent_status"] == {"enabled": False}
