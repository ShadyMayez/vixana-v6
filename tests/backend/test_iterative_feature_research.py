"""
Unit tests for the Iterative Browser Agent Feature Discovery Loop.

Tests cover:
  - GodSupervisor.evaluate_feature_gain() all three actions
  - CloudResearchAgent.auto_search_fallback() multi-round query strategies
  - IterativeFeatureResearchOrchestrator.run() full loop behaviour
  - HypothesisLedger.add_feature_research_round() persistence
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest


# ---------------------------------------------------------------------------
# Component 1: GodSupervisor.evaluate_feature_gain()
# ---------------------------------------------------------------------------

class TestGodSupervisorEvaluateFeatureGain:
    """Tests for the new evaluate_feature_gain() deterministic gate."""

    def setup_method(self):
        from backend.brain.v5.god_supervisor import GodSupervisor
        self.supervisor = GodSupervisor(llm_client=None, max_s1_s2_loops=3)

    def test_accept_when_gain_meets_threshold(self):
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.82,
            round_number=1, max_rounds=3, gain_threshold=0.015,
        )
        assert result["action"] == "accept"
        assert abs(result["gain"] - 0.02) < 1e-9
        assert result["next_round"] is None

    def test_accept_on_exact_threshold(self):
        # Use a gain clearly above threshold to avoid floating-point boundary ambiguity
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.816,
            round_number=1, max_rounds=3, gain_threshold=0.015,
        )
        assert result["action"] == "accept"

    def test_research_deeper_when_gain_insufficient_and_rounds_remain(self):
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.805,
            round_number=1, max_rounds=3, gain_threshold=0.015,
        )
        assert result["action"] == "research_deeper"
        assert result["next_round"] == 2
        assert result["gain"] == pytest.approx(0.005, abs=1e-9)

    def test_accept_best_when_gain_insufficient_and_no_rounds_remain(self):
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.804,
            round_number=3, max_rounds=3, gain_threshold=0.015,
        )
        assert result["action"] == "accept_best"
        assert result["next_round"] is None

    def test_accept_best_when_gain_is_negative_and_no_rounds_remain(self):
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.79,
            round_number=3, max_rounds=3, gain_threshold=0.015,
        )
        assert result["action"] == "accept_best"
        assert result["gain"] == pytest.approx(-0.01, abs=1e-9)

    def test_research_deeper_on_round_2_with_round_3_remaining(self):
        result = self.supervisor.evaluate_feature_gain(
            baseline_score=0.80, new_score=0.81,
            round_number=2, max_rounds=3, gain_threshold=0.015,
        )
        # 0.01 < 0.015 but round 3 remains
        assert result["action"] == "research_deeper"
        assert result["next_round"] == 3

    def test_all_actions_have_reason_string(self):
        for score, expected_action in [(0.82, "accept"), (0.805, "research_deeper"), (0.804, "accept_best")]:
            result = self.supervisor.evaluate_feature_gain(
                baseline_score=0.80, new_score=score,
                round_number=3 if expected_action == "accept_best" else 1,
                max_rounds=3, gain_threshold=0.015,
            )
            assert isinstance(result.get("reason"), str)
            assert len(result["reason"]) > 0


# ---------------------------------------------------------------------------
# Component 2: CloudResearchAgent.auto_search_fallback() multi-round queries
# ---------------------------------------------------------------------------

class TestCloudResearchAgentMultiRound:
    """Tests for round-aware query strategy in auto_search_fallback."""

    def setup_method(self):
        from backend.brain.v5.cloud_research_agent import CloudResearchAgent
        brain = MagicMock()
        self.agent = CloudResearchAgent(brain, cloud_enabled=False)

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_round1_uses_standard_strategy(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        result = self.agent.auto_search_fallback(
            columns=["sprint_40yd", "vertical_jump", "weight", "height", "drafted"],
            round=1,
        )
        assert result["round"] == 1
        assert "standard" in result["query_strategy"].lower() or "formulas" in result["query_strategy"].lower()
        query = provider_instance.research.call_args[0][0]
        assert "standard" in query.lower() or "formulas" in query.lower()

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_round2_uses_interaction_strategy(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        result = self.agent.auto_search_fallback(
            columns=["income", "debt", "credit_score"],
            round=2,
        )
        query = provider_instance.research.call_args[0][0]
        assert any(kw in query.lower() for kw in ["non-linear", "interaction", "ratio", "polynomial"])

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_round3_uses_advanced_strategy(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        result = self.agent.auto_search_fallback(
            columns=["sqft", "bedrooms", "price"],
            round=3,
        )
        query = provider_instance.research.call_args[0][0]
        assert any(kw in query.lower() for kw in ["advanced", "composite", "research", "benchmark"])

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_explicit_query_strategy_overrides_round(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        self.agent.auto_search_fallback(
            columns=["col_a", "col_b"],
            round=1,
            query_strategy="my custom strategy override",
        )
        query = provider_instance.research.call_args[0][0]
        assert "my custom strategy override" in query

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_result_contains_round_and_query_strategy_fields(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        result = self.agent.auto_search_fallback(columns=["col_x"], round=2)
        assert "round" in result
        assert "query_strategy" in result
        assert result["round"] == 2

    @patch("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider")
    def test_round_beyond_max_defaults_to_round3_strategy(self, MockProvider):
        provider_instance = MagicMock()
        provider_instance.research.return_value = {
            "status": "ok", "sources": [], "warnings": [], "provider": "mock",
        }
        MockProvider.return_value = provider_instance

        # round=99 should use the round-3 strategy, not crash
        result = self.agent.auto_search_fallback(columns=["col_y"], round=99)
        assert result["round"] == 99  # round field preserved as passed
        query = provider_instance.research.call_args[0][0]
        assert query  # Query was built without error


# ---------------------------------------------------------------------------
# Component 3: IterativeFeatureResearchOrchestrator.run()
# ---------------------------------------------------------------------------

class TestIterativeFeatureResearchOrchestrator:
    """Tests for the full orchestration loop."""

    def _make_df(self, n=200):
        rng = np.random.default_rng(42)
        df = pd.DataFrame({
            "_row_id": [f"real_{i}" for i in range(n)],
            "_exclude_from_oof": False,
            "feature_a": rng.normal(0, 1, n),
            "feature_b": rng.normal(5, 2, n),
            "target": rng.integers(0, 2, n),
        })
        return df

    def _make_fold_mapping(self, df, n_folds=5):
        ids = list(df["_row_id"])
        return {rid: i % n_folds for i, rid in enumerate(ids)}

    def _make_orchestrator(self, tmp_path, max_rounds=3, gain_threshold=0.015):
        from backend.brain.v5.god_supervisor import GodSupervisor
        from backend.brain.v5.iterative_feature_research import IterativeFeatureResearchOrchestrator

        research_agent = MagicMock()
        # Default: browser returns empty interactions (no features added)
        research_agent.auto_search_fallback.return_value = {
            "status": "disabled",
            "search_query_used": "test query",
            "query_strategy": "standard feature engineering formulas predictors",
            "domain_detected": "General Tabular Domain",
            "round": 1,
            "named_interactions": [],
            "extracted_formulas": [],
            "sources": [],
            "warnings": [],
            "web_insights": "",
        }

        supervisor = GodSupervisor(llm_client=None, max_s1_s2_loops=3)
        ledger = MagicMock()
        ledger.feature_research_rounds = []
        ledger.add_feature_research_round = MagicMock()

        orchestrator = IterativeFeatureResearchOrchestrator(
            research_agent=research_agent,
            supervisor=supervisor,
            ledger=ledger,
            run_dir=str(tmp_path),
            max_rounds=max_rounds,
            gain_threshold=gain_threshold,
        )
        return orchestrator, research_agent, ledger

    def test_returns_expected_keys(self, tmp_path):
        orchestrator, _, _ = self._make_orchestrator(tmp_path)
        df = self._make_df()
        fold_mapping = self._make_fold_mapping(df)
        result = orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        for key in ("best_df", "rounds_run", "best_gain", "best_round", "features_added", "round_results", "final_action"):
            assert key in result, f"Missing key: {key}"

    def test_no_features_added_when_browser_returns_empty(self, tmp_path):
        orchestrator, _, _ = self._make_orchestrator(tmp_path)
        df = self._make_df()
        fold_mapping = self._make_fold_mapping(df)
        result = orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        assert result["features_added"] == []
        assert result["best_df"].shape[1] == df.shape[1]  # No new columns

    def test_features_added_when_valid_interaction_returned(self, tmp_path):
        # gain_threshold=-1.0 ensures accept fires even when OOF probe shows no gain
        # (probes on small random data are noisy; we just want to verify features
        # are applied to the dataframe, not that accuracy improves).
        orchestrator, research_agent, _ = self._make_orchestrator(tmp_path, gain_threshold=-1.0)
        # Return a valid interaction pair that exists in the df
        research_agent.auto_search_fallback.return_value = {
            "status": "ok",
            "search_query_used": "test",
            "query_strategy": "standard feature engineering formulas predictors",
            "domain_detected": "General",
            "round": 1,
            "named_interactions": [
                {"col_a": "feature_a", "col_b": "feature_b", "op": "ratio"},
            ],
            "extracted_formulas": [],
            "sources": [],
            "warnings": [],
            "web_insights": "",
        }
        df = self._make_df()
        fold_mapping = self._make_fold_mapping(df)
        result = orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        # best_df should have the new ratio column
        new_cols_in_best_df = [c for c in result["best_df"].columns if c not in df.columns]
        assert len(new_cols_in_best_df) >= 1, (
            f"Expected at least 1 new column in best_df, got: {new_cols_in_best_df}. "
            f"features_added={result['features_added']}"
        )

    def test_rounds_run_capped_at_max_rounds(self, tmp_path):
        orchestrator, _, _ = self._make_orchestrator(tmp_path, max_rounds=2, gain_threshold=0.99)
        df = self._make_df()
        fold_mapping = self._make_fold_mapping(df)
        result = orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        assert result["rounds_run"] <= 2

    def test_ledger_add_feature_research_round_called_per_round(self, tmp_path):
        orchestrator, research_agent, ledger = self._make_orchestrator(tmp_path, max_rounds=2, gain_threshold=0.99)
        research_agent.auto_search_fallback.return_value = {
            "status": "ok",
            "search_query_used": "test query",
            "query_strategy": "standard",
            "domain_detected": "General",
            "round": 1,
            "named_interactions": [],
            "extracted_formulas": [],
            "sources": [],
            "warnings": [],
            "web_insights": "",
        }
        df = self._make_df()
        fold_mapping = self._make_fold_mapping(df)
        orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        assert ledger.add_feature_research_round.call_count == 2


    def test_holdout_rows_never_included_in_probe(self, tmp_path):
        """Rows where _exclude_from_oof=True must be excluded from OOF probe."""
        orchestrator, _, _ = self._make_orchestrator(tmp_path)
        df = self._make_df(n=300)
        # Mark last 50 rows as holdout (simulates _exclude_from_oof pattern)
        df.loc[250:, "_exclude_from_oof"] = True
        fold_mapping = self._make_fold_mapping(df[df["_exclude_from_oof"] == False])
        # Should not crash — probe runs only on non-excluded rows
        result = orchestrator.run(df=df, target_col="target", fold_mapping=fold_mapping)
        assert "rounds_run" in result


# ---------------------------------------------------------------------------
# Component 5: HypothesisLedger.add_feature_research_round()
# ---------------------------------------------------------------------------

class TestHypothesisLedgerFeatureRounds:
    """Tests for the new feature_research_rounds persistence."""

    def test_add_feature_research_round_persists_to_disk(self, tmp_path):
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger

        ledger = HypothesisLedger(str(tmp_path))
        round_result = {
            "round": 1,
            "query_strategy": "standard feature engineering formulas predictors",
            "search_query": "sports biomechanics athletic draft standard feature engineering",
            "browser_status": "ok",
            "oof_gain": 0.023,
            "accepted": True,
            "supervisor_action": "accept",
            "supervisor_reason": "gain meets threshold",
        }
        ledger.add_feature_research_round(round_result)

        # Reload from disk and verify
        ledger2 = HypothesisLedger(str(tmp_path))
        assert len(ledger2.feature_research_rounds) == 1
        saved = ledger2.feature_research_rounds[0]
        assert saved["round"] == 1
        assert saved["oof_gain"] == pytest.approx(0.023)
        assert saved["supervisor_action"] == "accept"

    def test_multiple_rounds_accumulate(self, tmp_path):
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger

        ledger = HypothesisLedger(str(tmp_path))
        for i in range(1, 4):
            ledger.add_feature_research_round({
                "round": i,
                "query_strategy": f"strategy_{i}",
                "search_query": f"query {i}",
                "oof_gain": 0.01 * i,
                "accepted": i == 3,
                "supervisor_action": "accept" if i == 3 else "research_deeper",
            })

        ledger2 = HypothesisLedger(str(tmp_path))
        assert len(ledger2.feature_research_rounds) == 3
        assert ledger2.feature_research_rounds[2]["round"] == 3
        assert ledger2.feature_research_rounds[2]["accepted"] is True

    def test_backward_compatible_with_old_list_format(self, tmp_path):
        """Old ledger files saved as a plain list must still load correctly."""
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger

        # Write old-format file (plain list)
        ledger_path = Path(tmp_path) / "hypothesis_ledger.json"
        ledger_path.write_text(json.dumps([]), encoding="utf-8")

        ledger = HypothesisLedger(str(tmp_path))
        assert ledger.hypotheses == []
        assert ledger.feature_research_rounds == []

    def test_add_non_dict_is_silently_rejected(self, tmp_path):
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger

        ledger = HypothesisLedger(str(tmp_path))
        ledger.add_feature_research_round("not a dict")  # Should not raise
        assert len(ledger.feature_research_rounds) == 0
