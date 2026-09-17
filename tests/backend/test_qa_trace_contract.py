from __future__ import annotations

import json

from backend.qa.trace_contract import AppendOnlyArtifactStore, AgentTraceEvent, DecisionRecord, redact_payload


def test_trace_redacts_rows_paths_and_secrets(tmp_path):
    store = AppendOnlyArtifactStore(tmp_path)
    event = AgentTraceEvent(
        run_id="run_x", manifest_id="manifest_x", stage="stage2", agent_id="S2Debater",
        prompt_version="v1", prompt_hash="p", input_artifact_hash="i", output_artifact_hash="o",
        observable={"row_values": [{"target": 1}], "path": "/home/shady/train.csv", "decision": "continue_local"},
    )
    store.append("agent_trace.jsonl", event)
    saved = json.loads((tmp_path / "agent_trace.jsonl").read_text().splitlines()[0])
    assert saved["observable"]["row_values"] == "[REDACTED]"
    assert saved["observable"]["path"] == "[REDACTED]"
    assert saved["observable"]["decision"] == "continue_local"


def test_decision_record_rejects_holdout_evidence():
    record = DecisionRecord("continue_local", "plateau", ("holdout:error",), "Use local evidence", "low", (), "continue")
    assert record.validate() == (False, "forbidden_evidence")


def test_decision_record_accepts_compact_observable_evidence():
    record = DecisionRecord("request_research", "hpo_schema_uncertainty", ("diagnostic:dev-002",), "API support is unresolved", "medium", ("change parameter directly",), "Create one bounded ResearchRequest")
    assert record.validate() == (True, "valid")
    assert redact_payload({"target": [0, 1], "summary": "ok"})["target"] == "[REDACTED]"
