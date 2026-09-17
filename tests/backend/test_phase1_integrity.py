"""
Phase 1 Negative Tests & Integrity Verification (v5.0)
======================================================
"""
import pytest
import pandas as pd
import numpy as np
from backend.brain.v5.split_policy import SplitPolicyEngine, SplitStrategy, IdentifierQuarantine


def test_identifier_quarantine():
    cols = ["Id", "Age", "Player_ID", "Height", "Weight", "Drafted"]
    clean_cols = IdentifierQuarantine.filter_features(cols)
    assert "Id" not in clean_cols
    assert "Player_ID" not in clean_cols
    assert "Age" in clean_cols
    assert "Height" in clean_cols


def test_split_policy_resolution_time_aware():
    df = pd.DataFrame({"Year": [2018, 2019, 2020, 2021, 2022], "target": [0, 1, 0, 1, 1]})
    engine = SplitPolicyEngine()
    policy = engine.resolve_split_policy(df, "time_aware", target_col="target", time_col="Year")
    assert policy.resolved_strategy == SplitStrategy.TIME_AWARE
    assert policy.time_column == "Year"

    splits = engine.generate_fold_assignments(df, "target", policy, n_splits=3)
    assert len(splits) == 3
    # Check that in TimeSeriesSplit validation indices come after training indices
    for train_idx, val_idx in splits:
        assert max(train_idx) < min(val_idx)


def test_split_policy_resolution_stratified():
    df = pd.DataFrame({"feat": np.random.normal(0, 1, 50), "target": np.random.randint(0, 2, 50)})
    engine = SplitPolicyEngine()
    policy = engine.resolve_split_policy(df, "stratified", target_col="target")
    assert policy.resolved_strategy == SplitStrategy.STRATIFIED

    splits = engine.generate_fold_assignments(df, "target", policy, n_splits=5)
    assert len(splits) == 5
