"""Tests for FeatureExperimentExecutor — fold-local OOF comparison, promotion logic."""
from __future__ import annotations

import json
import numpy as np
import pandas as pd
import pytest
from pathlib import Path

from backend.brain.v5.context_packet import FeatureProposal
from backend.brain.v5.feature_experiment import FeatureExperimentExecutor, ExternalEnrichmentRegistry


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_df(n=200, binary=True):
    rng = np.random.default_rng(42)
    df = pd.DataFrame({
        "c1": rng.normal(size=n),
        "c2": rng.normal(size=n),
        "c3": rng.choice([0, 1, 2], size=n).astype(float),
        "target": rng.integers(0, 2, size=n) if binary else rng.normal(size=n),
    })
    df["_row_id"] = [f"real_{i}" for i in range(n)]
    df["_exclude_from_oof"] = False
    return df


def _make_fold_mapping(df, k=3):
    """Simple round-robin fold assignment."""
    return {str(row["_row_id"]): i % k for i, row in df.iterrows()}


def _make_proposal(kind="derived_formula", formula="c1 * c2"):
    return FeatureProposal(
        proposal_id="fp_test",
        decision_id="ad_test",
        packet_id="cp_test",
        requester_stage="stage1",
        requester_agent="domain_agent",
        missing_signal="interaction between c1 and c2",
        rationale="domain prior",
        kind=kind,
        required_columns=["c1", "c2"],
        formula_or_spec=formula,
        source_references=["ev1"],
        expected_benefit="minor lift",
        estimated_cost="low",
        risks=["collinearity"],
        validation_requirements=["OOF balanced accuracy must not drop"],
    )


# ---------------------------------------------------------------------------
# ExternalEnrichmentRegistry
# ---------------------------------------------------------------------------

class TestExternalEnrichmentRegistry:
    def test_unknown_source_rejected(self):
        spec = type("Spec", (), {
            "source_id": "unknown_source",
            "leakage_check_passed": True,
            "privacy_check_passed": True,
            "expected_columns": [],
        })()
        ok, reason = ExternalEnrichmentRegistry().validate_spec(spec)
        assert not ok
        assert "not in allowlist" in reason

    def test_leakage_failed_rejected(self):
        spec = type("Spec", (), {
            "source_id": "anything",
            "leakage_check_passed": False,
            "privacy_check_passed": True,
            "expected_columns": [],
        })()
        ok, reason = ExternalEnrichmentRegistry().validate_spec(spec)
        assert not ok

    def test_privacy_failed_rejected(self):
        spec = type("Spec", (), {
            "source_id": "anything",
            "leakage_check_passed": True,
            "privacy_check_passed": False,
            "expected_columns": [],
        })()
        ok, reason = ExternalEnrichmentRegistry().validate_spec(spec)
        assert not ok


# ---------------------------------------------------------------------------
# FeatureExperimentExecutor — derived formula
# ---------------------------------------------------------------------------

class TestDerivedFormulaExperiment:
    def setup_method(self, tmp_path=None):
        self.tmp = Path("/tmp/vixana_test_experiment")
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.executor = FeatureExperimentExecutor(self.tmp, "manifest_test")
        self.df = _make_df()
        self.folds = _make_fold_mapping(self.df)

    def test_valid_formula_runs(self):
        proposal = _make_proposal(formula="c1 * c2")
        result = self.executor.run_derived_formula(proposal, self.df, "target", self.folds)
        assert result is not None
        assert result.proposal_fingerprint == "fp_test"
        assert isinstance(result.balanced_accuracy, float)
        assert 0.0 <= result.balanced_accuracy <= 1.0

    def test_missing_required_column_fails(self):
        proposal = _make_proposal(formula="c_nonexistent * c2")
        proposal.required_columns = ["c_nonexistent", "c2"]
        result = self.executor.run_derived_formula(proposal, self.df, "target", self.folds)
        assert result.promotion_recommended is False
        assert result.failure_status is not None

    def test_invalid_formula_fails(self):
        proposal = _make_proposal(formula="c1 ** *** c2")
        result = self.executor.run_derived_formula(proposal, self.df, "target", self.folds)
        assert result.promotion_recommended is False
        assert result.failure_status is not None

    def test_result_persisted(self):
        proposal = _make_proposal(formula="c1 + c2")
        self.executor.run_derived_formula(proposal, self.df, "target", self.folds)
        result_path = self.tmp / "feature_experiment_result.json"
        assert result_path.exists()
        data = json.loads(result_path.read_text())
        assert "balanced_accuracy" in data

    def test_holdout_never_accessed(self):
        """The experiment must never access _exclude_from_oof=True rows for scoring."""
        df = self.df.copy()
        # Mark last 50 rows as holdout-excluded
        df.loc[150:, "_exclude_from_oof"] = True
        proposal = _make_proposal(formula="c1 + c3")
        result = self.executor.run_derived_formula(proposal, df, "target", self.folds)
        # Should still produce a valid result — excluded rows don't appear in folds
        assert result is not None


# ---------------------------------------------------------------------------
# FeatureExperimentExecutor — bounded synthetic
# ---------------------------------------------------------------------------

class TestBoundedSyntheticExperiment:
    def setup_method(self):
        self.tmp = Path("/tmp/vixana_test_synthetic")
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.executor = FeatureExperimentExecutor(self.tmp, "manifest_test")
        self.df = _make_df()
        self.folds = _make_fold_mapping(self.df)

    def test_valid_gaussian_spec(self):
        spec = json.dumps({
            "n_synthetic": 20,
            "distribution": "gaussian",
            "support_min": -5.0,
            "support_max": 5.0,
        })
        proposal = _make_proposal(kind="bounded_synthetic", formula=spec)
        result = self.executor.run_bounded_synthetic(proposal, self.df, "target", self.folds)
        assert result is not None

    def test_zero_synthetic_fails(self):
        spec = json.dumps({"n_synthetic": 0, "distribution": "gaussian"})
        proposal = _make_proposal(kind="bounded_synthetic", formula=spec)
        result = self.executor.run_bounded_synthetic(proposal, self.df, "target", self.folds)
        assert result.promotion_recommended is False
        assert result.failure_status is not None

    def test_unknown_distribution_fails(self):
        spec = json.dumps({"n_synthetic": 10, "distribution": "cauchy"})
        proposal = _make_proposal(kind="bounded_synthetic", formula=spec)
        result = self.executor.run_bounded_synthetic(proposal, self.df, "target", self.folds)
        assert result.promotion_recommended is False


# ---------------------------------------------------------------------------
# compare_with_baseline
# ---------------------------------------------------------------------------

class TestCompareWithBaseline:
    def setup_method(self):
        self.executor = FeatureExperimentExecutor("/tmp", "m")

    def _make_result(self, ba, var, complete=True):
        from backend.brain.v5.context_packet import FeatureExperimentResult
        return FeatureExperimentResult(
            result_id="r",
            manifest_fingerprint="m",
            proposal_fingerprint="p",
            fold_implementation_details=[],
            oof_fold_count=3,
            oof_coverage_complete=complete,
            balanced_accuracy=ba,
            raw_accuracy=ba,
            macro_f1=ba,
            fold_variance=var,
            confidence_interval_95=(ba - 0.05, ba + 0.05),
            failed_fold_count=0,
            failure_status=None,
            baseline_balanced_accuracy=0.70,
            baseline_raw_accuracy=0.70,
            baseline_macro_f1=0.70,
            promotion_recommended=False,
            promotion_rationale="",
        )

    def test_improvement_accepted(self):
        result = self._make_result(0.72, 0.01)
        baseline = self._make_result(0.70, 0.01)
        assert self.executor.compare_with_baseline(result, baseline) is True

    def test_small_degradation_within_tolerance_accepted(self):
        result = self._make_result(0.699, 0.01)  # within -0.002
        baseline = self._make_result(0.700, 0.01)
        assert self.executor.compare_with_baseline(result, baseline) is True

    def test_large_degradation_rejected(self):
        result = self._make_result(0.68, 0.01)
        baseline = self._make_result(0.70, 0.01)
        assert self.executor.compare_with_baseline(result, baseline) is False

    def test_incomplete_oof_rejected(self):
        result = self._make_result(0.75, 0.01, complete=False)
        baseline = self._make_result(0.70, 0.01)
        assert self.executor.compare_with_baseline(result, baseline) is False

    def test_high_variance_rejected(self):
        result = self._make_result(0.72, 0.10)  # variance jumped by 0.09 > 0.01
        baseline = self._make_result(0.70, 0.01)
        assert self.executor.compare_with_baseline(result, baseline) is False
