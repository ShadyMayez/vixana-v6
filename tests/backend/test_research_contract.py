from __future__ import annotations

import json

import pandas as pd

from backend.brain.v5.research_contract import ResearchBroker, build_redacted_schema_profile


class FakeProvider:
    def __init__(self, status: str = "ok") -> None:
        self.status = status
        self.calls = 0

    def research(self, query: str, *, event_callback=None, artifact_dir=None):
        self.calls += 1
        if event_callback:
            event_callback({"event": "research_started", "current_url": "https://arxiv.org", "activity": "Browsing"})
        return {"status": self.status, "sources": [{"url": "https://arxiv.org/abs/1", "domain": "arxiv.org"}], "warnings": [], "events": [{"event": "research_started", "activity": "Browsing"}], "current_url": "https://arxiv.org/abs/1"}


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"height": [70, 71, 72, 73], "weight": [180, 190, 200, 210], "target": [0, 1, 0, 1]})


def _request(broker: ResearchBroker):
    return broker.create_request(
        requester_stage="stage2", requester_agent="S2Debater", reason_code="hpo_schema_uncertainty",
        question="Is max_depth valid for the installed estimator API?", decision_to_change="stage2_hpo_plan",
        evidence_refs=["diagnostic:fold_variance"], df=_frame(), target_col="target", task_type="binary",
    )


def test_redacted_profile_has_no_raw_labels_or_column_names():
    profile = build_redacted_schema_profile(_frame(), "target", "binary")
    raw_columns = json.dumps(profile.columns)
    assert "height" not in raw_columns and "weight" not in raw_columns and "target" not in raw_columns
    assert profile.columns[0]["id"] == "c1"


def test_broker_coalesces_and_persists_complete_brief(tmp_path):
    provider = FakeProvider()
    events = []
    broker = ResearchBroker(str(tmp_path), "run_x", "manifest_x", enabled=True, provider=provider, event_callback=events.append)
    first = broker.request(_request(broker))
    second = broker.request(_request(broker))
    assert first.status == "complete"
    assert second.status == "complete"
    assert provider.calls == 1
    assert any(event["event"] == "research_requested" for event in events)
    artifact = json.loads((tmp_path / "cloud_research.json").read_text())
    assert artifact["brief"]["status"] == "complete"


def test_disabled_or_invalid_request_falls_back_without_provider(tmp_path):
    provider = FakeProvider()
    broker = ResearchBroker(str(tmp_path), "run_x", "manifest_x", enabled=False, provider=provider)
    brief = broker.request(_request(broker))
    assert brief.status == "skipped"
    assert brief.hpo_review["mode"] == "fallback_local_schema"
    assert provider.calls == 0

    enabled = ResearchBroker(str(tmp_path), "run_y", "manifest_y", enabled=True, provider=provider)
    bad = enabled.create_request(requester_stage="stage2", requester_agent="S2Debater", reason_code="plateau", question="too short", decision_to_change="hpo", evidence_refs=[], df=_frame(), target_col="target", task_type="binary")
    assert enabled.request(bad).status == "skipped"


def test_provider_failure_uses_bounded_local_fallback(tmp_path):
    broker = ResearchBroker(str(tmp_path), "run_x", "manifest_x", enabled=True, provider=FakeProvider("timeout"))
    brief = broker.request(_request(broker))
    assert brief.status == "timed_out"
    assert brief.hpo_review["mode"] == "fallback_local_schema"
