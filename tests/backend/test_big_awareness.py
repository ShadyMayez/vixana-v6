from __future__ import annotations

import json
from pathlib import Path

from backend.awareness.big_awareness import (
    build_big_awareness_board,
    build_coding_agent_status,
    build_stage3_action_plan,
    build_team_consensus,
    build_team_proposals,
)
from backend.awareness.schemas import (
    BudgetAwarenessState,
    CurrentAnchorState,
    DatasetPersonality,
    RunWeaknessProfile,
    TaskAwarenessContext,
    TaskAwarenessDecision,
    TaskAwarenessReport,
)


def _report() -> TaskAwarenessReport:
    context = TaskAwarenessContext(
        run_id="run-awareness",
        stage="stage_2_modeling",
        task_type="classification",
        target_metric="accuracy",
        target_score=0.9,
        current_anchor=CurrentAnchorState(
            anchor_model_family="logistic_regression",
            anchor_model_name="LogisticRegression",
            anchor_score=0.79,
            is_strong_anchor=False,
        ),
        dataset_personality=DatasetPersonality(task_type="classification", overfit_risk="medium"),
        weakness_profile=RunWeaknessProfile(
            primary_weakness="plateau_below_target",
            repeated_paths=["CatBoost"],
            stage3_candidate_needed=True,
        ),
        budget_state=BudgetAwarenessState(budget_level="medium"),
        stage3_evidence={"plateau_evidence": True, "requested": True, "gate_unlocked": False},
        model_history=[{"family": "CatBoost", "model": "CatBoost", "status": "failed"}],
    )
    decision = TaskAwarenessDecision(
        run_id="run-awareness",
        stage="stage_2_modeling",
        decision="request_stage3_gate",
        strategy_mode="stage3_appeal",
        current_anchor_action="establish_anchor",
        next_best_action="request_stage3_gate",
        complexity_level_allowed="medium",
        model_breadth_allowed="bounded",
        threshold_tuning_required=False,
        calibration_required=False,
        feature_expansion_allowed=False,
        search_allowed=True,
        stage3_gate_recommended=True,
        stop_recommended=False,
        blocked_actions=["enter_stage3_without_gate"],
    )
    return TaskAwarenessReport(
        context=context,
        decision=decision,
        failure_mode_summary=[{"label": "plateau_below_target"}],
        evidence_summary=[{"artifact": "trace.jsonl"}],
    )


def test_big_awareness_board_sanitizes_artifacts_and_paths() -> None:
    board = build_big_awareness_board(
        {
            "run_id": "run-awareness",
            "stage": "stage_2_modeling",
            "task_type": "classification",
            "target_metric": "accuracy",
            "best_score": 0.79,
            "trusted_best_score": 0.79,
            "trusted_best_model": "LogisticRegression",
            "artifacts": {"trace_file": str(Path(__file__).resolve().parents[2] / "backend/outputs/trace.jsonl"), "raw_rows": [{"x": 1}]},
            "hpo_status": {"status": "timeout", "stop_reason": "budget_exhausted"},
        },
        _report(),
    )

    payload = board.to_dict()
    assert payload["sanitized_artifacts"]["trace_file"].startswith("[REDACTED_PATH]/")
    assert payload["sanitized_artifacts"]["raw_rows"] == "[REDACTED]"


def test_big_awareness_consensus_uses_deterministic_fallback_and_blocks_gate_bypass() -> None:
    report = _report()
    board = build_big_awareness_board({"run_id": "run-awareness"}, report)
    proposals = build_team_proposals(board, report)
    consensus = build_team_consensus(board, proposals)

    assert consensus.fallback_used is True
    assert consensus.llm_used is False
    assert "enter_stage3_without_gate" in consensus.blocked_actions
    assert consensus.recommended_next_action in {"request_stage3_gate", "reduce_model_breadth"}


class _FakeLLMResponse:
    def __init__(self, text: str, metadata: dict[str, object] | None = None) -> None:
        self.text = text
        self.metadata = dict(metadata or {})


class _FakeLLMClient:
    def __init__(self, response: _FakeLLMResponse) -> None:
        self.response = response

    def generate_text(self, **_: object) -> _FakeLLMResponse:
        return self.response


def test_big_awareness_consensus_can_use_llm_advisory_deliberation() -> None:
    report = _report()
    board = build_big_awareness_board(
        {
            "run_id": "run-awareness",
            "available_capabilities": {"team_deliberation_enabled": True},
        },
        report,
    )
    proposals = build_team_proposals(board, report)
    response = _FakeLLMResponse(
        json.dumps(
            {
                "selected_agent_name": "Skeptic",
                "decision": "stop_repeated_family",
                "recommended_next_action": "reduce_model_breadth",
                "recommended_actions": ["reduce_model_breadth", "request_stage3_gate"],
                "supporting_agents": ["Skeptic", "TaskAwarenessGovernor"],
                "dissenting_agents": ["HPOEvidence"],
                "blocked_actions": ["enter_stage3_without_gate"],
                "blocked_model_families": ["CatBoost"],
                "missing_evidence": ["stage_3_gate_report.json"],
                "confidence": 0.74,
            }
        ),
        metadata={"fallback_used": False, "warnings": []},
    )

    consensus = build_team_consensus(board, proposals, llm_client=_FakeLLMClient(response))

    assert consensus.llm_used is True
    assert consensus.fallback_used is False
    assert consensus.status == "llm_advisory"
    assert consensus.recommended_next_action == "reduce_model_breadth"
    assert consensus.selected_proposal["agent_name"] == "Skeptic"


def test_big_awareness_consensus_falls_back_when_llm_output_is_invalid() -> None:
    report = _report()
    board = build_big_awareness_board(
        {
            "run_id": "run-awareness",
            "available_capabilities": {"team_deliberation_enabled": True},
        },
        report,
    )
    proposals = build_team_proposals(board, report)
    response = _FakeLLMResponse("not-json", metadata={"fallback_used": False, "warnings": []})

    consensus = build_team_consensus(board, proposals, llm_client=_FakeLLMClient(response))

    assert consensus.llm_used is False
    assert consensus.fallback_used is True
    assert consensus.status == "fallback_deterministic"
    assert any("LLM team deliberation returned no valid advisory decision" in item for item in consensus.warnings)


def test_stage3_action_plan_keeps_search_and_neural_after_cheaper_actions() -> None:
    report = _report()
    board = build_big_awareness_board(
        {
            "run_id": "run-awareness",
            "hpo_status": {"status": "completed", "completed_trials": 8, "requested_trials": 8},
            "stage3_evidence": {"plateau_evidence": True, "requested": True, "gate_unlocked": True},
        },
        report,
    )
    consensus = build_team_consensus(board, build_team_proposals(board, report))
    action_plan = build_stage3_action_plan(board, consensus)

    names = [item["action"] for item in action_plan if item["selected"]]
    assert names[:2] == ["stage3_hypothesis_retries", "physics_math_retry"] or names[:2] == ["stronger_hpo_retries", "stage3_hypothesis_retries"]
    assert names.index("search") > names.index("ensemble")


class _FakeCompleted:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_coding_agent_dev_lane_blocks_when_dev_mode_is_off(tmp_path: Path) -> None:
    status = build_coding_agent_status(
        run_dir=tmp_path,
        repo_root=tmp_path,
        patch_intents=[{"patch": "diff --git a/a b/a"}],
        env={"VIXANA_CODING_AGENT_DEV_MODE": "0"},
    )

    assert status.allowed is False
    assert status.stop_reason == "dev_mode_disabled"


def test_coding_agent_dev_lane_blocks_unsafe_patch_intents(tmp_path: Path) -> None:
    status = build_coding_agent_status(
        run_dir=tmp_path,
        repo_root=tmp_path,
        patch_intents=[{"patch": "diff --git a/backend/main.py b/backend/main.py", "note": "touch BestModelKeeper"}],
        env={"VIXANA_CODING_AGENT_DEV_MODE": "1"},
    )

    assert status.allowed is False
    assert status.stop_reason.startswith("unsafe_patch_intent")


def test_coding_agent_dev_lane_uses_isolated_worktree_and_reports_tests(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()

    def fake_runner(command, cwd=None, capture_output=True, text=True, check=False, shell=False):  # noqa: ANN001
        text_command = command if isinstance(command, str) else " ".join(command)
        if "worktree add" in text_command:
            target = Path(command[4]) if isinstance(command, list) and len(command) > 4 else Path(tmp_path / "run" / "coding_agent_dev_worktree")
            target.mkdir(parents=True, exist_ok=True)
            return _FakeCompleted(0)
        if "git apply --check" in text_command or text_command.startswith("git apply "):
            return _FakeCompleted(0)
        if shell and text_command == "pytest -q":
            return _FakeCompleted(0, stdout="ok")
        return _FakeCompleted(0)

    status = build_coding_agent_status(
        run_dir=tmp_path / "run",
        repo_root=repo_root,
        patch_intents=[{"patch": "diff --git a/file.txt b/file.txt\nindex 0000000..1111111 100644\n--- a/file.txt\n+++ b/file.txt\n@@ -0,0 +1 @@\n+hello\n"}],
        test_commands=["pytest -q"],
        env={"VIXANA_CODING_AGENT_DEV_MODE": "1"},
        command_runner=fake_runner,
    )

    assert status.status == "completed"
    assert status.worktree_path.endswith("coding_agent_dev_worktree")
    assert status.executed_tests[0]["returncode"] == 0
    assert status.mutated_live_repo is False
