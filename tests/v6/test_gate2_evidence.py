from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
STATUS_PATH = ROOT / "docs" / "architecture" / "v6" / "audits" / "gate_status.json"
GATE2_PATH = (
    ROOT
    / "docs"
    / "architecture"
    / "v6"
    / "gates"
    / "gate2_competitive_cpu_engine.md"
)


def test_gate2_verified_evidence_preserves_review_history_and_execution_limits() -> None:
    gate = json.loads(STATUS_PATH.read_text(encoding="utf-8"))["gates"]["2"]

    assert gate["status"] == "VERIFIED"
    assert [item["status"] for item in gate["review_history"]] == [
        "IMPLEMENTED_UNVERIFIED",
        "VERIFIED",
    ]
    assert gate["validation"]["real_fit_run"] is False
    assert gate["validation"]["benchmark_run"] is False
    assert gate["validation"]["comparative_experiment_run"] is False
    assert gate["validation"]["live_ollama_run"] is False
    assert gate["validation"]["production_dispatch_changed"] is False
    assert gate["validation"]["v5_behavior_changed"] is False
    assert gate["validation"]["commit_or_push_performed"] is False
    for evidence_path in gate["evidence"]:
        assert (ROOT / evidence_path).exists(), evidence_path


def test_gate2_evidence_distinguishes_engineering_from_scientific_success() -> None:
    evidence = GATE2_PATH.read_text(encoding="utf-8")

    assert "Status: **VERIFIED**" in evidence
    assert "IMPLEMENTED_UNVERIFIED" in evidence
    assert "It is not scientific evidence." in evidence
    assert "No estimator" in evidence
