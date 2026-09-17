import json
from pathlib import Path

from backend.brain.governance_summary import (
    build_governance_summary,
    load_governance_artifact,
    sanitize_artifact_label,
    sanitize_governance_text,
)


def test_governance_summary_source_fields_are_safe() -> None:
    summary = build_governance_summary(
        {
            "stage": "stage_2_modeling",
            "governance_mode": True,
            "stage_transition_reason": "Continue safe modeling",
            "best_score": 0.91,
            "target_score": 0.9,
            "context_quality_report": {"decision": "pass", "scores": {"relevance": 0.9}},
            "context_rot_report": {"decision": "clean", "rot_types_detected": []},
            "loop_state": {"current_decision": "continue_stage_2"},
            "loop_progress_report": {"decision": "meaningful_progress"},
            "loop_termination_report": {"decision": "continue_loop"},
            "specification_corpus_report": {"decision": "specification_passed"},
            "stage_3_gate_report": {"stage_3_gate_passed": False},
            "artifacts": ["/home/user/private/train.csv", "/tmp/run/context_quality_report.json"],
            "warnings": ["Contact admin@example.com", "Path /home/user/private/project"],
        }
    )

    assert summary["activeStage"] == "stage_2_modeling"
    assert summary["governanceMode"] is True
    assert summary["governanceModeLabel"] == "On"
    assert summary["contextQualityStatus"] == "pass"
    assert summary["contextQualityScores"]["relevance"] == 0.9
    assert summary["contextRotStatus"] == "clean"
    assert summary["loopDecision"] == "continue_stage_2"
    assert summary["loopProgressDecision"] == "meaningful_progress"
    assert summary["loopTerminationDecision"] == "continue_loop"
    assert summary["specificationValidationStatus"] == "specification_passed"
    assert summary["stage3Status"] == "Locked"
    assert summary["stage3GatePassed"] is False
    assert summary["bestModelScore"] == 0.91
    assert summary["bestModelTargetMet"] is True

    text = str(summary)
    assert "admin@example.com" not in text
    assert "/home/user" not in text
    assert "train.csv" not in text


def test_governance_summary_prefers_governed_stage_over_brain_v2_stage() -> None:
    summary = build_governance_summary(
        {
            "stage": "blocked",
            "brain_v2_stage": "unvalidated_shadow_value",
        }
    )

    assert summary["activeStage"] == "blocked"


def test_governance_summary_loads_artifact_dir(tmp_path: Path) -> None:
    (tmp_path / "context_quality_report.json").write_text(
        json.dumps({"decision": "pass", "scores": {"sufficiency": 0.8}}),
        encoding="utf-8",
    )
    nested = tmp_path / "context_loop_governance" / "before_final_export" / "loop_progress"
    nested.mkdir(parents=True)
    (nested / "loop_progress_report.json").write_text(
        json.dumps({"decision": "target_met", "recommended_next_action": "export_keeper_model"}),
        encoding="utf-8",
    )
    (tmp_path / "best_model_keeper_state.json").write_text(
        json.dumps({"best_score": 0.84, "target_met": False}),
        encoding="utf-8",
    )

    assert load_governance_artifact(tmp_path, "context_quality_report.json")["decision"] == "pass"
    summary = build_governance_summary({"stage": "completed"}, artifact_dir=tmp_path)

    assert summary["contextQualityStatus"] == "pass"
    assert summary["loopProgressDecision"] == "target_met"
    assert summary["bestModelScore"] == 0.84
    assert summary["bestModelTargetMet"] is False
    assert "context_quality_report.json" in summary["artifacts"]


def test_governance_summary_missing_artifacts_do_not_crash(tmp_path: Path) -> None:
    summary = build_governance_summary({}, artifact_dir=tmp_path)

    assert summary["contextQualityStatus"] == "Not available yet"
    assert summary["contextRotTypes"] == []
    assert summary["stage3GatePassed"] is None
    assert summary["governanceMode"] is None
    assert summary["governanceModeLabel"] == "Not available yet"


def test_governance_summary_off_mode_stays_minimal(tmp_path: Path) -> None:
    (tmp_path / "context_quality_report.json").write_text(
        json.dumps({"decision": "pass"}),
        encoding="utf-8",
    )

    summary = build_governance_summary({"governance_mode": False, "stage": "stage_2_modeling"}, artifact_dir=tmp_path)

    assert summary["governanceMode"] is False
    assert summary["governanceModeLabel"] == "Off"
    assert summary["contextQualityStatus"] == "Not available yet"
    assert "context_quality_report.json" not in summary["artifacts"]


def test_governance_summary_sanitizers_redact_private_values() -> None:
    text = sanitize_governance_text(
        "email admin@example.com token=abc123 path /home/user/private/test.csv unredacted_stdout: secret logs"
    )

    assert "admin@example.com" not in text
    assert "token=abc123" not in text
    assert "/home/user" not in text
    assert "test.csv" not in text
    assert "secret logs" not in text
    assert "[redacted]" in text

    assert sanitize_artifact_label("/home/user/private/context_quality_report.json") == "context_quality_report.json"
    assert sanitize_artifact_label("/home/user/private/submission.csv") == "[redacted-file]"
