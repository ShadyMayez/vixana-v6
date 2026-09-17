"""Tests for ContextPacket, AgentDecision, FeatureProposal, and ContextPacketAuditor."""
from __future__ import annotations

import json
import pytest
import pandas as pd

from backend.brain.v5.context_packet import (
    AgentDecision,
    ContextPacketAuditor,
    FeatureProposal,
    build_context_packet,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_df(n=100, n_cat=2, n_num=4, binary=True):
    import numpy as np
    rng = np.random.default_rng(42)
    data = {}
    for i in range(n_num):
        data[f"num_{i}"] = rng.normal(size=n)
    for i in range(n_cat):
        data[f"cat_{i}"] = rng.choice(["a", "b", "c"], size=n)
    if binary:
        data["target"] = rng.integers(0, 2, size=n)
    else:
        data["target"] = rng.normal(size=n)
    return pd.DataFrame(data)


def _build_packet(df=None, binary=True):
    if df is None:
        df = _make_df(binary=binary)
    return build_context_packet(
        df_columns=list(df.columns),
        df_dtypes={c: str(df[c].dtype) for c in df.columns},
        n_rows=len(df),
        target_col="target",
        task_type="binary" if binary else "regression",
        profile={
            "missing_ratio": 0.0,
            "class_counts": {"0": 50, "1": 50},
        },
    )


# ---------------------------------------------------------------------------
# Context packet construction
# ---------------------------------------------------------------------------

class TestContextPacketBuild:
    def test_basic_fields(self):
        packet = _build_packet()
        assert packet.task_type == "binary"
        assert packet.row_bucket in ("tiny", "small", "medium", "large")
        assert packet.column_bucket in ("narrow", "moderate", "wide")
        assert packet.numeric_count >= 0
        assert packet.categorical_count >= 0
        assert packet.redaction_applied is True

    def test_packet_id_format(self):
        p = _build_packet()
        assert p.packet_id.startswith("cp_")
        assert len(p.packet_id) > 5

    def test_anonymous_columns_use_cN_ids(self):
        p = _build_packet()
        for col in p.anonymous_columns:
            assert col["id"].startswith("c"), f"Bad id: {col['id']}"

    def test_row_bucket_tiny(self):
        df = _make_df(n=100)
        p = _build_packet(df=df)
        assert p.row_bucket == "tiny"

    def test_row_bucket_large(self):
        import numpy as np
        df = pd.DataFrame({"num_0": np.ones(60_000), "target": np.zeros(60_000)})
        p = build_context_packet(
            df_columns=list(df.columns),
            df_dtypes={c: str(df[c].dtype) for c in df.columns},
            n_rows=len(df),
            target_col="target",
            task_type="binary",
            profile={"missing_ratio": 0.0, "class_counts": {"0": 60000}},
        )
        assert p.row_bucket == "large"

    def test_regression_task(self):
        df = _make_df(binary=False)
        p = _build_packet(df=df, binary=False)
        assert p.task_type == "regression"
        assert p.class_support_buckets["classes"] == "regression"

    def test_briefing_text_contains_no_raw_data(self):
        p = _build_packet()
        text = p.to_briefing_text()
        assert "/home/" not in text
        assert ".csv" not in text
        assert "holdout" not in text.lower()

    def test_to_dict_is_serialisable(self):
        p = _build_packet()
        d = p.to_dict()
        # Must be JSON-serialisable without errors
        json.dumps(d)

    def test_prior_attempts_included(self):
        df = _make_df()
        p = build_context_packet(
            df_columns=list(df.columns),
            df_dtypes={c: str(df[c].dtype) for c in df.columns},
            n_rows=len(df),
            target_col="target",
            task_type="binary",
            profile={"missing_ratio": 0.02},
            prior_attempts=[
                {"score": 0.72, "strategy": "xgb"},
                {"score": 0.68, "strategy": "lgbm"},
            ],
        )
        assert p.prior_attempt_count == 2
        assert p.prior_best_metric == pytest.approx(0.72, abs=1e-6)
        assert "xgb" in p.prior_strategies_tried or "lgbm" in p.prior_strategies_tried


# ---------------------------------------------------------------------------
# Privacy / redaction auditor
# ---------------------------------------------------------------------------

class TestContextPacketAuditor:
    def test_valid_packet_passes_audit(self):
        p = _build_packet()
        ContextPacketAuditor().audit(p)  # must not raise

    def test_forbidden_path_raises(self):
        p = _build_packet()
        # Inject a forbidden pattern into the dict and test serialisation check
        # We test the auditor by calling it with a mutated frozen dict
        import dataclasses
        mutated = dataclasses.replace(
            p,
            domain_hypotheses=["/home/user/secret.csv is suspicious"],
        )
        with pytest.raises(ValueError, match="forbidden pattern"):
            ContextPacketAuditor().audit(mutated)

    def test_holdout_reference_raises(self):
        p = _build_packet()
        import dataclasses
        mutated = dataclasses.replace(p, domain_hypotheses=["the holdout set shows drift"])
        with pytest.raises(ValueError, match="forbidden pattern"):
            ContextPacketAuditor().audit(mutated)

    def test_anonymous_id_violation_raises(self):
        p = _build_packet()
        bad_columns = list(p.anonymous_columns) + [{"id": "real_column_name", "dtype": "numeric"}]
        import dataclasses
        mutated = dataclasses.replace(p, anonymous_columns=bad_columns)
        with pytest.raises(ValueError, match="anonymous"):
            ContextPacketAuditor().audit(mutated)


# ---------------------------------------------------------------------------
# AgentDecision fallback
# ---------------------------------------------------------------------------

class TestAgentDecisionFallback:
    def test_fallback_always_returns_continue_local(self):
        d = AgentDecision.fallback("sherlock", "stage1", "cp_test", "test_reason")
        assert d.decision == "continue_local"
        assert d.fold_safety_confirmed is True
        assert d.fallback_reason == "test_reason"

    def test_fallback_to_dict(self):
        d = AgentDecision.fallback("test_agent", "stage1", "cp_x", "bad_output")
        serialised = json.dumps(d.to_dict())
        assert "continue_local" in serialised


# ---------------------------------------------------------------------------
# FeatureProposal lifecycle
# ---------------------------------------------------------------------------

class TestFeatureProposalLifecycle:
    def _make_proposal(self, kind="derived_formula"):
        return FeatureProposal(
            proposal_id="fp_test001",
            decision_id="ad_test001",
            packet_id="cp_test001",
            requester_stage="stage1",
            requester_agent="domain_agent",
            missing_signal="interaction between c1 and c3 may capture non-linear effect",
            rationale="domain prior indicates multiplicative relationship",
            kind=kind,
            required_columns=["c1", "c3"],
            formula_or_spec="c1 * c3",
            source_references=["domain_hypothesis_1"],
            expected_benefit="balanced accuracy improvement ~0.02",
            estimated_cost="low",
            risks=["mild collinearity with c1"],
            validation_requirements=["OOF balanced accuracy must not decrease"],
            status="pending_user_approval",
        )

    def test_initial_status(self):
        p = self._make_proposal()
        assert p.status == "pending_user_approval"

    def test_approve_transition(self):
        p = self._make_proposal()
        p.status = "approved"
        assert p.status == "approved"

    def test_reject_transition(self):
        p = self._make_proposal()
        p.status = "rejected"
        assert p.status == "rejected"

    def test_to_dict_serialisable(self):
        p = self._make_proposal()
        d = p.to_dict()
        json.dumps(d)

    def test_all_kinds_accepted(self):
        for kind in ("derived_formula", "bounded_synthetic", "external_enrichment"):
            p = self._make_proposal(kind=kind)
            assert p.kind == kind
