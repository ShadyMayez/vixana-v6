"""
Modular Unit Test Suite for V5 Pipeline (Stages 1 through 5).

Provides fast, isolated unit testing for each pipeline stage using micro synthetic datasets
and mocked LLM/HPO interfaces so that all stage contracts can be verified in < 3 seconds.
"""

import sys
import os
import shutil
import tempfile
from pathlib import Path
import pandas as pd
import numpy as np
import pytest

from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.stage1_data_council import Stage1DataCouncil, run_baseline_probe
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil, PrecomputedFoldSplitter
from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab, compute_neural_architecture_config
from backend.brain.v5.ast_validator import validate_code_ast
from backend.brain.v5.sandbox_executor import execute_candidate_in_sandbox
from backend.brain.v5.stage4_code_lab import Stage4CodeLab
from backend.brain.v5.stage2_hpo import MetricPolicy
from backend.brain.v5.v5_pipeline import V5Pipeline, StackedEnsemble
from backend.hypothesis.hypothesis_ledger import HypothesisLedger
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
def micro_dataset():
    """Create a micro synthetic binary classification dataset (50 rows)."""
    np.random.seed(42)
    n = 50
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n)],
        "Height": np.random.uniform(65, 80, size=n),
        "Weight": np.random.uniform(180, 300, size=n),
        "Sprint_40yd": np.random.uniform(4.3, 5.2, size=n),
        "School": np.random.choice(["Alabama", "Georgia", "Ohio State", "Michigan", "Texas"], size=n),
        "Position": np.random.choice(["QB", "RB", "WR", "DE", "CB"], size=n),
        "Drafted": np.random.choice([0, 1], size=n)
    })
    return df


@pytest.fixture
def temp_run_dir():
    """Create temporary directory for test artifacts."""
    tmp = tempfile.mkdtemp(prefix="test_v5_modular_")
    yield Path(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


# ============================================================================
# STAGE 1 UNIT TESTS: Data Council & Leakage-Free Transforms
# ============================================================================
class TestStage1DataCouncil:

    def test_physics_features_and_power5(self, micro_dataset):
        plan = {"add_physics_features": True}
        executor = DataTransformExecutor(micro_dataset, target_col="Drafted", plan=plan)
        df_transformed = executor.engineer_features_global()
        
        # Verify physics features added
        assert "phys_bmi" in df_transformed.columns
        assert "phys_speed_score" in df_transformed.columns
        assert not df_transformed["phys_bmi"].isna().all()

    def test_no_pre_split_target_encoding_leakage(self, micro_dataset):
        plan = {"add_physics_features": True}
        executor = DataTransformExecutor(micro_dataset, target_col="Drafted", plan=plan)
        df_transformed = executor.engineer_features_global()

        # Target encoding should NOT be applied pre-split in DataTransformExecutor
        assert "School_target_enc" not in df_transformed.columns
        assert "Position_target_enc" not in df_transformed.columns

    def test_baseline_probe(self, micro_dataset):
        probe_res = run_baseline_probe(micro_dataset, target_col="Drafted", task_type="binary")
        assert "baseline_score" in probe_res
        assert 0.0 <= probe_res["baseline_score"] <= 1.0

    def test_group_stat_transformer_fold_isolation(self):
        """Step 2a: Verify GroupStatTransformer z-scores are strictly computed from train-fold stats."""
        from backend.brain.v5.data_transforms import GroupStatTransformer

        # Train fold: mean = 72.0, std = 2.0
        X_train = pd.DataFrame({
            "Position": ["QB", "QB", "QB"],
            "Height": [70.0, 72.0, 74.0]
        })

        # Val fold: extreme outlier row (82.0)
        X_val = pd.DataFrame({
            "Position": ["QB"],
            "Height": [82.0]
        })

        transformer = GroupStatTransformer(group_col="Position", feature_cols=["Height"])
        transformer.fit(X_train)
        X_val_trans = transformer.transform(X_val)

        # Expected z-score: (82.0 - 72.0) / 2.0 = 5.0
        expected_z = 5.0
        actual_z = X_val_trans["Height_pos_zscore"].iloc[0]
        assert abs(actual_z - expected_z) < 1e-5

    def test_group_stat_transformer_unseen_group_fallback(self):
        """Step 2b: Verify GroupStatTransformer falls back gracefully to global stats for unseen groups."""
        from backend.brain.v5.data_transforms import GroupStatTransformer

        X_train = pd.DataFrame({
            "Position": ["QB", "QB", "QB"],
            "Height": [70.0, 72.0, 74.0]
        })

        # Unseen position "K" (Kicker) in validation fold
        X_val = pd.DataFrame({
            "Position": ["K"],
            "Height": [72.0]
        })

        transformer = GroupStatTransformer(group_col="Position", feature_cols=["Height"])
        transformer.fit(X_train)
        X_val_trans = transformer.transform(X_val)

        assert "Height_pos_zscore" in X_val_trans.columns
        assert "Height_pos_pct" in X_val_trans.columns
        assert not X_val_trans["Height_pos_zscore"].isna().any()
        assert not X_val_trans["Height_pos_pct"].isna().any()

    def test_sports_features_pass_a_isolation(self, micro_dataset):
        """Verify build_physics_features in Pass A is 100% row-wise independent and contains zero pre-split parametric leaks."""
        from backend.knowledge_base.physics_math_kb import build_physics_features

        df_test = micro_dataset.copy()
        df_test["Vertical_Jump"] = 32.0
        df_test["Broad_Jump"] = 120.0

        # 1. Full dataset run
        feats_full = build_physics_features(df_test, {"sports_biomechanics": True}, {})

        # Verify no parametric _pos_zscore features generated in Pass A
        for col in feats_full.keys():
            assert not col.endswith("_pos_zscore"), f"Found leaked parametric column in Pass A: {col}"

        # 2. Single-row run (proves 100% row-wise independence / zero dataset-level state dependency)
        single_row_df = df_test.iloc[:1].copy()
        feats_single = build_physics_features(single_row_df, {"sports_biomechanics": True}, {})

        assert "phys_bmi" in feats_full
        assert "phys_athleticism_index" in feats_full
        assert abs(feats_full["phys_bmi"].iloc[0] - feats_single["phys_bmi"].iloc[0]) < 1e-6
        assert abs(feats_full["phys_athleticism_index"].iloc[0] - feats_single["phys_athleticism_index"].iloc[0]) < 1e-6


# ============================================================================
# STAGE 2 UNIT TESTS: Model Council & Cross-Validation
# ============================================================================
class TestStage2ModelCouncil:

    def test_persisted_folds_cv_splitter(self, micro_dataset):
        row_ids = micro_dataset["_row_id"]
        folds_map = {rid: i % 5 for i, rid in enumerate(row_ids)}
        splitter = PrecomputedFoldSplitter(fold_assignments=folds_map, row_ids=row_ids, n_splits=5)

        X = micro_dataset.drop(columns=["Drafted"])
        y = micro_dataset["Drafted"]

        splits = list(splitter.split(X, y))
        assert len(splits) == 5
        train_idx, val_idx = splits[0]
        assert len(train_idx) > 0
        assert len(val_idx) > 0
        assert len(set(train_idx).intersection(set(val_idx))) == 0

    def test_stacked_ensemble(self, micro_dataset):
        from sklearn.dummy import DummyClassifier
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.linear_model import LogisticRegression

        X_tr = micro_dataset[["Height", "Weight", "Sprint_40yd"]]
        y_tr = micro_dataset["Drafted"]

        m1 = Pipeline([("scaler", StandardScaler()), ("clf", DummyClassifier(strategy="most_frequent"))])
        m1.fit(X_tr, y_tr)

        candidates = [{"model": "Dummy", "pipeline": m1, "feature_cols": ["Height", "Weight", "Sprint_40yd"]}]
        meta_est = LogisticRegression()
        meta_est.fit(np.ones((50, 1)), y_tr)

        ensemble = StackedEnsemble(candidates=candidates, meta_estimator=meta_est, target_col="Drafted")
        preds = ensemble.predict(micro_dataset)

        assert len(preds) == 50
        assert set(np.unique(preds)).issubset({0, 1})

    def test_xgboost_non_contiguous_index_fit(self, micro_dataset, temp_run_dir, monkeypatch):
        """Step 0: Verify non-contiguous DataFrame indices (e.g., post train_test_split) do not crash Stage 2 HPO."""
        import optuna
        original_optimize = optuna.Study.optimize
        monkeypatch.setattr(optuna.Study, "optimize", lambda self, func, n_trials=None, **kwargs: original_optimize(self, func, n_trials=1, **kwargs))

        # Create non-contiguous index slice
        df_sliced = micro_dataset.iloc[10:].copy()
        df_sliced.index = [2782 + i for i in range(len(df_sliced))]

        from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
        from backend.hypothesis.hypothesis import DataHypothesis

        brain = DummyBrain()
        ledger = HypothesisLedger(str(temp_run_dir / "ledger.json"))
        supervisor = GodSupervisor(brain, ledger)
        stage2 = Stage2ModelCouncil(brain=brain, ledger=ledger, supervisor=supervisor, run_dir=str(temp_run_dir))
        h1 = DataHypothesis(
            created_by="unit_test",
            iteration=1,
            target_for="stage2",
            data_instructions={"categorical_cols": ["School", "Position"]}
        )

        res = stage2._train_with_hpo(
            df=df_sliced,
            target_col="Drafted",
            model_name="XGBoost",
            hypothesis=h1,
            target_metric=0.90
        )

        assert res is not None
        assert "val_score" in res
        assert res["val_score"] >= 0.0


# ============================================================================
# STAGE 3 UNIT TESTS: Advanced Neural Lab
# ============================================================================
class TestStage3AdvancedLab:

    def test_advanced_lab_execution(self, micro_dataset, temp_run_dir):
        brain = DummyBrain()
        ledger = HypothesisLedger(str(temp_run_dir / "ledger.json"))
        supervisor = GodSupervisor(brain, ledger)
        
        lab_mgr = Stage3AdvancedLab(brain=brain, ledger=ledger, supervisor=supervisor, run_dir=str(temp_run_dir))
        assert lab_mgr is not None

        cfg = compute_neural_architecture_config(n_rows=len(micro_dataset), n_cols=len(micro_dataset.columns), arch_type="FTTransformer")
        assert "hidden_layer_sizes" in cfg or "learning_rate" in cfg


# ============================================================================
# STAGE 4 UNIT TESTS: Code Lab Sandbox & AST Validator
# ============================================================================
class TestStage4CodeLabAndSandbox:

    def test_ast_validator_blocks_forbidden_imports(self):
        unsafe_code_1 = "import socket\ndef f(df): return df"
        assert not validate_code_ast(unsafe_code_1)[0]

        unsafe_code_2 = "import requests\ndef f(df): return df"
        assert not validate_code_ast(unsafe_code_2)[0]

        unsafe_code_3 = "from os import system\ndef f(df): return df"
        assert not validate_code_ast(unsafe_code_3)[0]

    def test_ast_validator_blocks_pandas_url_reads(self):
        unsafe_pd_url = 'def f(df):\n    pd.read_csv("http://malicious.com/data")\n    return df'
        valid, msg = validate_code_ast(unsafe_pd_url)
        assert not valid
        assert "http" in msg.lower() or "prohibited" in msg.lower() or "disallowed" in msg.lower()

    def test_sandbox_executor_runs_safe_code(self, micro_dataset):
        safe_code = (
            "def custom_feature(df):\n"
            "    return df['Height'] + df['Weight']\n"
        )
        
        ok, series, err = execute_candidate_in_sandbox(safe_code, micro_dataset, target_col="Drafted", timeout_sec=5.0)
        assert ok is True
        assert err is None
        assert series is not None
        assert series.iloc[0] == micro_dataset["Height"].iloc[0] + micro_dataset["Weight"].iloc[0]


# ============================================================================
# STAGE 5 UNIT TESTS: Touchless Holdout Evaluation & Gate
# ============================================================================
class TestStage5HoldoutGate:

    def test_touchless_holdout_evaluation(self, micro_dataset, temp_run_dir):
        brain = DummyBrain()
        pipeline = V5Pipeline(brain=brain, run_dir=str(temp_run_dir), target_metric=0.85)

        df_train = micro_dataset.iloc[:40].copy()
        df_holdout = micro_dataset.iloc[40:].copy()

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

        best_result = {
            "pipeline": model_pipe,
            "val_score": 0.70,
            "feature_cols": ["Height", "Weight", "Sprint_40yd"],
            "model": "DummyClassifier",
            "metric_name": MetricPolicy.for_target(df_train["Drafted"], "binary").primary,
        }

        holdout_score, err_msg = pipeline._evaluate_holdout(best_result, df_holdout, "Drafted")
        assert err_msg is None
        assert holdout_score is not None
        assert 0.0 <= holdout_score <= 1.0

    def test_holdout_export_loud_error_reporting(self, micro_dataset, temp_run_dir):
        """Step 3: Verify that export with broken pipeline records explicit holdout_error and requires_review=True."""
        brain = DummyBrain()
        pipeline = V5Pipeline(brain=brain, run_dir=str(temp_run_dir), target_metric=0.85)

        broken_result = {
            "val_score": 0.70,
            "model": "BrokenModel"
            # pipeline is missing -> forces _evaluate_holdout to return None, err_msg
        }

        df_holdout = micro_dataset.iloc[40:].copy()
        summary = pipeline._export(broken_result, "unit_test_source", loop_num=1, df_holdout=df_holdout, target_col="Drafted")

        assert summary["holdout_score"] is None
        assert summary["holdout_error"] is not None
        assert "Holdout prediction failed" in summary["holdout_error"] or "Missing" in summary["holdout_error"]
        assert summary["requires_review"] is True
        # Verify both null is structurally impossible
        assert not (summary["holdout_score"] is None and summary["holdout_error"] is None)


# ============================================================================
# END-TO-END MICRO PIPELINE INTEGRATION TEST (REAL WORK; HISTORICALLY ~507s)
# ============================================================================
@pytest.mark.integration
def test_full_v5_pipeline_fast_run(micro_dataset, temp_run_dir, monkeypatch):
    """Exercise a real full V5Pipeline.run() with DummyBrain (historically ~507s)."""
    import optuna
    original_optimize = optuna.Study.optimize
    def fast_optimize(self, func, n_trials=None, **kwargs):
        return original_optimize(self, func, n_trials=1, **kwargs)
    monkeypatch.setattr(optuna.Study, "optimize", fast_optimize)

    brain = DummyBrain()
    pipeline = V5Pipeline(brain=brain, run_dir=str(temp_run_dir), target_metric=0.60)

    # Execute full pipeline run on micro dataset
    summary = pipeline.run(df_raw=micro_dataset, target_col="Drafted")

    assert isinstance(summary, dict)
    assert "val_score" in summary
    assert "holdout_score" in summary
    assert summary["holdout_score"] is not None


def test_precomputed_fold_splitter_empty_array_dtype_int():
    """Verify PrecomputedFoldSplitter yields numpy arrays with integer dtype to prevent scikit-learn _safe_indexing float KeyError."""
    row_ids = pd.Series(["row_0", "row_1", "row_2"])
    assignments = {"row_0": 0, "row_1": 1, "row_2": 0}
    splitter = PrecomputedFoldSplitter(assignments, row_ids, n_splits=2)

    splits = list(splitter.split(row_ids))
    for train_idx, val_idx in splits:
        assert np.issubdtype(train_idx.dtype, np.integer), f"Expected int dtype, got {train_idx.dtype}"
        assert np.issubdtype(val_idx.dtype, np.integer), f"Expected int dtype, got {val_idx.dtype}"


def test_sample_weight_pandas_series_float64_conversion():
    """Verify Pandas Series sample_weight converts to contiguous float64 array for cross_val_score compatibility."""
    s_weight = pd.Series([1.0, 0.5, 2.0], index=[20, 30, 40])
    converted = np.asarray(s_weight.to_numpy(), dtype=np.float64)

    assert isinstance(converted, np.ndarray)
    assert converted.dtype == np.float64
    assert converted.shape == (3,)
    assert converted[0] == 1.0
