import pytest
import tempfile
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import DataSummary, HypothesisLedger


def test_data_summary_fingerprint_dict():
    summary_dict = {
        "task_type": "binary_classification",
        "n_rows": 800,
        "n_cols": 12,
        "max_feature_skew": 2.345,
        "min_class_ratio": 0.123,
    }
    fp = DataSummary.fingerprint(summary_dict)
    assert fp == ("binary_classification", "small", "low", 2.3, 0.12)


def test_data_summary_fingerprint_buckets():
    # Medium rows, medium cols
    fp_med = DataSummary.fingerprint({
        "task_type": "regression",
        "n_rows": 5500,
        "n_cols": 30,
        "max_skewness": 0.42,
        "imbalance_ratio": 0.5,
    })
    assert fp_med == ("regression", "medium", "medium", 0.4, 0.5)

    # Large rows, high cols
    fp_large = DataSummary.fingerprint({
        "task_type": "multiclass",
        "n_rows": 15000,
        "n_cols": 60,
    })
    assert fp_large == ("multiclass", "large", "high", 0.0, 1.0)


def test_query_similar_runs():
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger = HypothesisLedger(tmp_dir)

        h1 = DataHypothesis(
            data_summary={
                "task_type": "binary_classification",
                "n_rows": 800,
                "n_cols": 12,
                "max_feature_skew": 2.3,
                "min_class_ratio": 0.12,
            }
        )
        h2 = DataHypothesis(
            data_summary={
                "task_type": "regression",
                "n_rows": 800,
                "n_cols": 12,
                "max_feature_skew": 2.3,
                "min_class_ratio": 0.12,
            }
        )
        ledger.add(h1)
        ledger.add(h2)

        curr_fp = ("binary_classification", "small", "low", 2.2, 0.14)
        results = ledger.query_similar_runs(curr_fp, threshold=0.8)

        # h1 should match: task (+0.4) + rows (+0.2) + cols (+0.2) + skew (+0.1) + ratio (+0.1) = 1.0 score
        # h2 task mismatch: 0.6 score < 0.8
        assert len(results) == 1
        assert results[0]["data_summary"]["task_type"] == "binary_classification"
        assert results[0]["similarity_score"] == 1.0
