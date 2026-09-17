from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from backend.brain.v5.research_contract import ResearchBroker
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.stage3_advanced_lab import SearchAgent, Stage3AdvancedLab
from backend.brain.v5.god_supervisor import GodSupervisor
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


class RecordingProvider:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def research(self, query: str, **_kwargs):
        self.queries.append(query)
        return {
            "status": "ok",
            "sources": [{"url": "https://arxiv.org/abs/1234.5678", "domain": "arxiv.org"}],
            "events": [{"event": "research_started", "url": "https://www.google.com/search?q=tabular"}],
            "current_url": "https://arxiv.org/abs/1234.5678",
            "screenshot_path": "",
            "page_excerpt": "Primary-source excerpt about tabular neural architecture.",
            "source_excerpts": [{"url": "https://arxiv.org/abs/1234.5678", "excerpt": "Architecture evidence."}],
        }


def _dataset() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "_row_id": [f"r{i}" for i in range(8)],
            "age": [21, 31, 26, 42, 22, 35, 29, 38],
            "team": ["a", "b", "a", "c", "b", "c", "a", "b"],
            "target": [0, 1, 0, 1, 0, 1, 0, 1],
        }
    )


def _broker(tmp_path: Path, provider: RecordingProvider) -> ResearchBroker:
    return ResearchBroker(
        tmp_path,
        run_id="run_activation",
        manifest_id="manifest_activation",
        enabled=True,
        provider=provider,
    )


def test_stage2_research_decision_waits_then_resumes_with_browser_brief(tmp_path: Path) -> None:
    provider = RecordingProvider()
    stage = Stage2ModelCouncil(
        brain=SimpleNamespace(),
        ledger=HypothesisLedger(str(tmp_path / "ledger.json")),
        supervisor=SimpleNamespace(),
        run_dir=str(tmp_path),
    )
    stage.configure_research(_broker(tmp_path, provider))

    brief = stage._maybe_request_research(
        {
            "research_decision": {
                "action": "research_needed",
                "reason_code": "hpo_schema_uncertainty",
                "question": "Which installed estimator parameters are safe for this binary task?",
                "decision_to_change": "stage2_hpo_plan",
                "evidence_refs": ["oof_disagreement:0.18"],
                "blocking": True,
            }
        },
        {"research_decision": {"action": "continue_local"}},
        {},
        _dataset(),
        "target",
        DataHypothesis(),
    )

    assert provider.queries
    assert brief["status"] == "complete"
    assert brief["hpo_review"]["mode"] == "research_only"
    assert brief["source_excerpts"][0]["excerpt"] == "Architecture evidence."


def test_stage2_run_reaches_browser_then_trains_anchor(tmp_path: Path) -> None:
    provider = RecordingProvider()
    stage = Stage2ModelCouncil(
        brain=SimpleNamespace(),
        ledger=HypothesisLedger(str(tmp_path / "ledger.json")),
        supervisor=SimpleNamespace(),
        run_dir=str(tmp_path),
    )
    stage.configure_research(_broker(tmp_path, provider))
    stage.agents["memory"].recall = lambda *_args, **_kwargs: ""
    stage.agents["strategist"].plan = lambda *_args, **_kwargs: {"model_families": ["RandomForest"], "research_decision": {"action": "continue_local"}}
    stage.agents["analyst"].assess_risk = lambda *_args, **_kwargs: {"risks": [], "severity": "low", "analysis": ""}
    stage.agents["debate"].deliberate = lambda *_args, **_kwargs: {
        "model_families": ["RandomForest"],
        "avoid_families": [],
        "prioritize_efficiency": False,
        "ensemble": False,
        "research_decision": {
            "action": "research_needed",
            "reason_code": "plateau",
            "question": "Which representations address the observed plateau?",
            "decision_to_change": "stage2_hpo_plan",
            "evidence_refs": ["diag_category:PLATEAU", "cv_score:0.62"],
            "blocking": False,
        },
    }
    train_calls: list[str] = []

    def train_anchor(df, target_col, model_name="RandomForest", *_args, **_kwargs):
        research = None
        if _kwargs.get("research_callback"):
            research = _kwargs["research_callback"]({"evidence_refs": ["diag_category:PLATEAU"]})
        assert provider.queries, "browser research must activate before anchor training"
        train_calls.append(model_name)
        return {
            "model": model_name, "val_score": 0.62, "val_std": 0.03, "train_score": 0.67,
            "metric_name": "accuracy", "pipeline": object(), "oof_predictions": {},
            "oof_evidence_complete": True,
            "browser_research": research,
        }

    stage._train_with_hpo = train_anchor
    stage._train_candidate = train_anchor

    result = stage.run(_dataset(), "target", DataHypothesis(), 0.9)

    assert provider.queries
    assert train_calls
    assert result["status"] == "DEVELOPMENT_OOF_EVIDENCE"
    assert result["browser_research"]["status"] == "complete"

    query_count = len(provider.queries)
    skipped = stage._maybe_request_research(
        {
            "research_decision": {
                "action": "continue_local",
                "reason_code": "plateau",
                "question": "Which representations address the observed plateau?",
                "decision_to_change": "stage2_hpo_plan",
                "evidence_refs": ["diag_category:PLATEAU"],
            }
        },
        {},
        {},
        _dataset(),
        "target",
        DataHypothesis(),
    )
    assert skipped["status"] == "skipped"
    assert len(provider.queries) == query_count


def test_stage3_search_failure_creates_bounded_browser_request(tmp_path: Path) -> None:
    provider = RecordingProvider()
    stage = Stage3AdvancedLab(
        brain=SimpleNamespace(),
        ledger=HypothesisLedger(str(tmp_path / "ledger.json")),
        supervisor=SimpleNamespace(),
        run_dir=str(tmp_path),
    )
    stage.configure_research(_broker(tmp_path, provider))

    findings = SearchAgent(SimpleNamespace(), SimpleNamespace(request_search=lambda *_args: {"status": "search_failed", "search_summary_cards": []})).find_sota("Stage 3 architecture briefing")
    brief = stage._maybe_request_research(findings, _dataset(), "target", "binary", 1)

    assert findings["research_decision"]["action"] == "research_needed"
    assert provider.queries
    assert brief["status"] == "complete"
    assert brief["provider_status"] == "ok"


def test_stage3_run_reaches_browser_before_neural_training(tmp_path: Path) -> None:
    provider = RecordingProvider()
    stage = Stage3AdvancedLab(
        brain=SimpleNamespace(),
        ledger=HypothesisLedger(str(tmp_path / "ledger.json")),
        supervisor=SimpleNamespace(),
        run_dir=str(tmp_path),
    )
    stage.configure_research(_broker(tmp_path, provider))
    stage.agents["search"].find_sota = lambda _briefing: {
        "summary": "search unavailable",
        "research_decision": {
            "action": "research_needed",
            "reason_code": "external_standard",
            "question": "Which credible primary sources support a safe tabular neural architecture choice for this dataset?",
            "decision_to_change": "stage3_neural_architecture_and_training_plan",
            "evidence_refs": ["stage3_search_status:search_failed"],
            "blocking": True,
        },
    }
    stage.agents["architect"].design = lambda *_args, **_kwargs: {
        "try_tabpfn": False, "try_ft_transformer": True, "try_tabnet": False,
        "try_residual_mlp": False, "chosen_arch": "ft_transformer", "hpo_priority": {},
    }
    stage.agents["judge"].pre_audit = lambda *_args, **_kwargs: {"approved": True, "issues": []}
    stage._evict_ollama_model = lambda: "cpu"
    train_calls: list[int] = []

    def train_neural(*args, **kwargs):
        seed = kwargs.get("seed", args[8] if len(args) > 8 else 42)
        assert provider.queries, "browser research must activate before neural training"
        train_calls.append(seed)
        return {
            "model": "ft_transformer", "val_score": 0.70, "val_std": 0.02,
            "pipeline": object(),
            "oof_predictions": {row_id: 0.5 for row_id in _dataset()["_row_id"]},
        }

    stage._train_neural = train_neural

    result = stage.run(_dataset(), "target", DataHypothesis(), 0.9, task_type="binary")

    assert provider.queries
    assert train_calls == [42, 43]
    assert result["status"] == "DEVELOPMENT_OOF_EVIDENCE"
    assert result["browser_research"]["status"] == "complete"

    query_count = len(provider.queries)
    skipped = stage._maybe_request_research(
        {
            "research_decision": {
                "action": "continue_local",
                "reason_code": "external_standard",
                "question": "Which sources support this architecture choice?",
                "decision_to_change": "stage3_neural_architecture_and_training_plan",
                "evidence_refs": ["stage3_search_status:complete"],
            }
        },
        _dataset(),
        "target",
        "binary",
        1,
    )
    assert skipped["status"] == "skipped"
    assert len(provider.queries) == query_count


def test_enabled_v5_broker_turns_on_provider_without_env_flag(monkeypatch, tmp_path: Path) -> None:
    import backend.brain.v5.browser_use_research_provider as provider_module

    captured: dict[str, object] = {}

    class ConfigProbeProvider:
        def __init__(self, config):
            captured["enabled"] = config.enabled

        def research(self, _query, **_kwargs):
            return {"status": "timeout", "warnings": ["test"]}

    monkeypatch.delenv("VIXANA_BROWSER_RESEARCH_ENABLED", raising=False)
    monkeypatch.setattr(provider_module, "BrowserUseResearchProvider", ConfigProbeProvider)
    broker = ResearchBroker(tmp_path, "run_config", "manifest_config", enabled=True)
    request = broker.create_request(
        requester_stage="stage2",
        requester_agent="S2Debater",
        reason_code="hpo_schema_uncertainty",
        question="Which installed estimator parameters are safe for this binary task?",
        decision_to_change="stage2_hpo_plan",
        evidence_refs=["oof_disagreement:0.18"],
        df=_dataset(),
        target_col="target",
        task_type="binary",
    )

    brief = broker.request(request)

    assert captured["enabled"] is True
    assert brief.status == "timed_out"
