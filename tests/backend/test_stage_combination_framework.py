"""
Stage Combination Framework Test Suite (Tiers A & B).

Exercises stage boundaries in isolation using versioned boundary fixtures and small real-data subsets (Tier B)
or synthetic micro datasets (Tier A).
"""

import sys
import os
import json
import pickle
from pathlib import Path
import pandas as pd
import numpy as np
import pytest

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab, compute_neural_architecture_config
from backend.brain.v5.stage4_code_lab import Stage4CodeLab
from backend.brain.v5.stage2_hpo import MetricPolicy
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.hypothesis.hypothesis_ledger import HypothesisLedger
from backend.hypothesis.hypothesis import DataHypothesis
from backend.brain.v5.god_supervisor import GodSupervisor


class DummyBrain:
    """Mock OllamaBrain for fast, deterministic unit test execution."""
    def __init__(self):
        self.model_name = "qwen3:4b-q4_K_M"

    def reason(self, system: str = "", prompt: str = "", response_schema: dict = None, model_override: str = None) -> dict:
        return {
            "analysis": "Unit test mock analysis",
            "recommendations": ["physics_features", "power5"],
            "confidence": 0.9,
            "hypothesis": "Unit test hypothesis",
            "decision": "proceed",
            "proposed_transforms": ["physics_features", "power5"],
            "suggested_models": ["LightGBM", "RandomForest"],
            "code": "def custom_feature(df):\n    return df['Height'] + df['Weight']\n",
            "verification": {"passed": True, "reason": "Passed mock verification"}
        }

    def ask_agent(self, agent_name: str, prompt: str) -> dict:
        return self.reason(prompt=prompt)

    def generate_json(self, prompt: str, schema: dict = None) -> dict:
        return self.reason(prompt=prompt, response_schema=schema)


@pytest.fixture
def tier_b_dataset():
    """Load Tier B real-data subset (200 rows)."""
    tier_b_path = Path(__file__).resolve().parents[1] / "fixtures" / "stage_boundaries" / "tier_b_slice.csv"
    if not tier_b_path.exists():
        pytest.skip(f"Tier B slice not found at {tier_b_path}")
    return pd.read_csv(tier_b_path)


# ============================================================================
# STAGE 1 TESTS
# ============================================================================
@pytest.mark.stage1
@pytest.mark.tier_b
def test_stage1_tier_b_execution(tier_b_dataset, tmp_path):
    brain = DummyBrain()
    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    stage1 = Stage1DataCouncil(brain=brain, ledger=ledger, run_dir=str(tmp_path))

    df_proc, h1 = stage1.run(tier_b_dataset, target_col="Drafted")

    assert len(df_proc) == len(tier_b_dataset)
    # Domain features are opt-in: the validated Stage 1 plan must explicitly
    # approve formulas before they can be materialised.  A generic/malformed
    # specialist response must not inject sports features globally.
    assert "phys_bmi" not in df_proc.columns
    assert "is_power5_school" not in df_proc.columns
    # Ensure zero pre-split position z-scores in Pass A output
    assert not any(c.endswith("_pos_zscore") for c in df_proc.columns)


@pytest.mark.stage1
@pytest.mark.tier_b
def test_tier_b_reproduces_and_catches_pre_fix_leaks(tier_b_dataset):
    """
    Verification Requirement: Prove Tier B real-data slice (200 rows) is sensitive enough
    to catch pre-fix leakage bugs, failing on pre-fix code and passing on post-fix code.
    """
    # --- Pre-Fix Bug 1 & 2 Reproduction using exact commit 5a059be logic ---
    from backend.knowledge_base.physics_math_kb import build_physics_features, _build_sports_features as post_fix_sports

    # Re-create exact historical 5a059be _build_sports_features logic
    def prefix_sports_5a059be(df, cols):
        from sklearn.preprocessing import StandardScaler
        from backend.knowledge_base.physics_math_kb import _first_available
        feats = {}
        def get(name):
            for k, v in cols.items():
                if name in k:
                    return df[v]
            return None

        forty = _first_available(get, "forty", "40")
        vertical = _first_available(get, "vertical", "vert")
        broad = _first_available(get, "broad", "broad_jump")
        weight = get("weight")
        if forty is not None and weight is not None:
            feats["phys_speed_score"] = (10.0 / forty) * 100.0 - (weight - 200.0) * 0.1
        if vertical is not None and broad is not None:
            feats["phys_burst_score"] = vertical + broad

        available = [f for f in ["phys_speed_score", "phys_burst_score"] if f in feats]
        if len(available) >= 2:
            vals = pd.DataFrame({k: feats[k] for k in available}).fillna(0)
            scaler = StandardScaler()
            scaled_vals = scaler.fit_transform(vals)
            feats["phys_athleticism_index"] = scaled_vals.mean(axis=1)

        position_col = _first_available(get, "position", "pos")
        if position_col is not None:
            for feat_name in list(feats.keys()):
                series = feats[feat_name]
                try:
                    grouped = series.groupby(position_col)
                    mean = grouped.transform("mean")
                    std = grouped.transform("std").replace(0, 1.0).fillna(1.0)
                    feats[f"{feat_name}_pos_zscore"] = (series - mean) / std
                except Exception:
                    pass
        return feats

    cols_map = {"forty": "Sprint_40yd", "vertical": "Vertical_Jump", "broad": "Broad_Jump", "weight": "Weight", "position": "Position"}

    # 1. Historical pre-fix code produces position z-score leaks pre-split in Pass A
    pre_fix_feats = prefix_sports_5a059be(tier_b_dataset, cols_map)
    leaked_cols = [c for c in pre_fix_feats.keys() if c.endswith("_pos_zscore")]
    assert len(leaked_cols) > 0, "Tier B failed to detect historical pre-fix position z-score leak!"

    # 2. Historical pre-fix code leaks row population dependencies in StandardScaler
    pre_fix_full = prefix_sports_5a059be(tier_b_dataset, cols_map)
    pre_fix_sub = prefix_sports_5a059be(tier_b_dataset.iloc[:100], cols_map)
    diff_pre_fix = abs(pre_fix_full["phys_athleticism_index"][0] - pre_fix_sub["phys_athleticism_index"][0])
    assert diff_pre_fix > 1e-4, "Tier B failed to detect historical pre-fix StandardScaler row dependency leak!"

    # 3. Post-fix current code has ZERO leaked _pos_zscore in Pass A and is 100% row-wise invariant
    post_fix_feats = post_fix_sports(tier_b_dataset, cols_map)
    assert not any(c.endswith("_pos_zscore") for c in post_fix_feats.keys())

    post_fix_full = post_fix_sports(tier_b_dataset, cols_map)
    post_fix_sub = post_fix_sports(tier_b_dataset.iloc[:100], cols_map)
    diff_post_fix = abs(post_fix_full["phys_athleticism_index"].iloc[0] - post_fix_sub["phys_athleticism_index"].iloc[0])
    assert diff_post_fix == 0.0, "Post-fix sports features is not row-wise invariant!"


# ============================================================================
# STAGE 2 TESTS
# ============================================================================
@pytest.mark.stage2
@pytest.mark.tier_b
def test_stage2_tier_b_from_boundary_fixture(tmp_path, monkeypatch):
    import optuna
    def fast_optimize(self, func, **kwargs):
        kwargs["n_trials"] = 1
        kwargs["timeout"] = 5
        return optuna.Study.optimize.__wrapped__(self, func, **kwargs) if hasattr(optuna.Study.optimize, "__wrapped__") else original_optimize(self, func, **kwargs)

    original_optimize = optuna.Study.optimize
    monkeypatch.setattr(optuna.Study, "optimize", fast_optimize)

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "stage_boundaries"
    s1_parquet = fixtures_dir / "stage1_output_v1.parquet"
    s1_json = fixtures_dir / "stage1_output_v1_hypothesis.json"

    if not s1_parquet.exists() or not s1_json.exists():
        pytest.skip("Stage 1 boundary fixture v1 not found")

    df_train = pd.read_parquet(s1_parquet)
    h1_dict = json.loads(s1_json.read_text(encoding="utf-8"))

    h1 = DataHypothesis(
        created_by=h1_dict.get("created_by", "stage1"),
        iteration=h1_dict.get("iteration", 1),
        target_for="stage2",
        data_instructions=h1_dict.get("data_instructions", {})
    )

    brain = DummyBrain()
    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    supervisor = GodSupervisor(brain, ledger)
    stage2 = Stage2ModelCouncil(brain=brain, ledger=ledger, supervisor=supervisor, run_dir=str(tmp_path))

    res = stage2.run(
        df=df_train,
        target_col="Drafted",
        hypothesis=h1,
        target_metric=0.85,
        fold_assignments=h1_dict["fold_assignments"],
        n_folds=5
    )

    assert res is not None
    assert "candidates" in res or "best" in res


# ============================================================================
# STAGE 3 TESTS
# ============================================================================
@pytest.mark.stage3
@pytest.mark.tier_b
def test_stage3_tier_b_neural_config(tier_b_dataset, tmp_path):
    cfg = compute_neural_architecture_config(n_rows=len(tier_b_dataset), n_cols=len(tier_b_dataset.columns), arch_type="FTTransformer")
    assert isinstance(cfg, dict)
    assert len(cfg) > 0


# ============================================================================
# STAGE 4 TESTS
# ============================================================================
@pytest.mark.stage4
@pytest.mark.tier_b
def test_stage4_tier_b_feature_promotion(tier_b_dataset, tmp_path):
    brain = DummyBrain()
    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    stage4 = Stage4CodeLab(brain=brain, ledger=ledger, config={"stage4_enabled": True})

    df_out, promoted = stage4.run(tier_b_dataset, target_col="Drafted")
    assert len(df_out) == len(tier_b_dataset)


# ============================================================================
# STAGE 5 / HOLDOUT GATE TESTS
# ============================================================================
@pytest.mark.stage5
@pytest.mark.tier_b
def test_stage5_tier_b_holdout_gate(tier_b_dataset, tmp_path):
    brain = DummyBrain()
    pipeline = V5Pipeline(brain=brain, run_dir=str(tmp_path), target_metric=0.85)

    df_train = tier_b_dataset.iloc[:160].copy()
    df_holdout = tier_b_dataset.iloc[160:].copy()

    from sklearn.dummy import DummyClassifier
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    model_pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", DummyClassifier(strategy="most_frequent"))
    ])
    X_tr = df_train[["Height", "Weight", "Sprint_40yd"]]
    y_tr = df_train["Drafted"]
    model_pipe.fit(X_tr, y_tr)

    result = {
        "pipeline": model_pipe,
        "val_score": 0.70,
        "feature_cols": ["Height", "Weight", "Sprint_40yd"],
        "model": "DummyClassifier",
        "metric_name": MetricPolicy.for_target(df_train["Drafted"], "binary").primary,
    }

    score, err = pipeline._evaluate_holdout(result, df_holdout, "Drafted")
    assert err is None
    assert score is not None
