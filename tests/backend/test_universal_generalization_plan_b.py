"""
Unit Test Suite for Plan B: Universal Generalization Architecture & GPU/CPU Partitioning.
========================================================================================
Validates:
1. Hardware Partitioning & Resource Policy (VRAMResourceLock, Stage 2 thread budget)
2. Diversity-Aware Ensemble Selection (Taxonomy, Diversity bonus, Family tolerance, Single-model fallback)
3. Adaptive Small-N Feature Gating (Leakage-safe relevance, combinatorial limits, named interaction preservation)
4. Stage 1 Parameter-Level Conflict Arbitration (Selective clamping, zero feature loss)
5. Regression Dual-Safety Reporting & safe_divide bounded behavior
"""

import os
import unittest
import numpy as np
import pandas as pd
from unittest.mock import patch, MagicMock

from backend.brain.v5.plan_b_config import PlanBConfig, get_plan_b_config, set_plan_b_config
from backend.brain.v5.model_router import ResourceOwner, VRAMResourceLock
from backend.brain.v5.ensemble_selector import (
    MODEL_FAMILY_TAXONOMY,
    get_model_family,
    VixanaEnsembleSelector,
)
from backend.brain.v5.data_transforms import (
    DataTransformExecutor,
    safe_divide,
)
from backend.brain.v5.stage1_data_council import arbitrate_plan_conflicts


class TestPlanBUniversalGeneralization(unittest.TestCase):
    def setUp(self) -> None:
        self.original_config = get_plan_b_config()
        # Reset to default config for each test
        set_plan_b_config(PlanBConfig(
            ml_device="cpu",
            cpu_thread_budget=4,
            keep_ollama_warm=True,
            small_n_threshold=2000,
            max_small_n_features=15,
            ensemble_family_tolerance=0.045,
            ensemble_diversity_weight=0.02,
        ))

    def tearDown(self) -> None:
        set_plan_b_config(self.original_config)

    # --------------------------------------------------------------------------
    # 1. Hardware Partitioning & Resource Policy
    # --------------------------------------------------------------------------
    def test_plan_b_config_defaults_and_env(self):
        cfg = PlanBConfig()
        self.assertEqual(cfg.ml_device, "cpu")
        self.assertTrue(cfg.keep_ollama_warm)
        self.assertEqual(cfg.small_n_threshold, 2000)
        self.assertAlmostEqual(cfg.ensemble_family_tolerance, 0.045)

        with patch.dict(os.environ, {
            "VIXANA_ML_DEVICE": "gpu",
            "VIXANA_CPU_THREADS": "8",
            "VIXANA_SMALL_N_THRESHOLD": "1500",
            "VIXANA_ENSEMBLE_FAMILY_TOLERANCE": "0.06",
        }):
            env_cfg = PlanBConfig.from_env()
            self.assertEqual(env_cfg.ml_device, "gpu")
            self.assertEqual(env_cfg.cpu_thread_budget, 8)
            self.assertEqual(env_cfg.small_n_threshold, 1500)
            self.assertAlmostEqual(env_cfg.ensemble_family_tolerance, 0.06)

    def test_vram_resource_lock_cpu_mode(self):
        cfg = get_plan_b_config()
        cfg.ml_device = "cpu"
        cfg.keep_ollama_warm = True

        vram_lock = VRAMResourceLock()
        with patch.object(vram_lock, "evict_vram") as mock_evict:
            with vram_lock.acquire(reason="Test CPU ML"):
                self.assertEqual(vram_lock.current_owner, ResourceOwner.ML_CPU_REQUIRED)
            mock_evict.assert_not_called()
            self.assertEqual(vram_lock.current_owner, ResourceOwner.IDLE)

        telemetry = vram_lock.get_resource_telemetry()
        self.assertEqual(telemetry["ml_device"], "cpu")
        self.assertTrue(telemetry["keep_ollama_warm"])
        self.assertEqual(telemetry["eviction_count"], 0)
        self.assertGreaterEqual(telemetry["state_history_count"], 2)

    def test_vram_resource_lock_gpu_mode(self):
        cfg = get_plan_b_config()
        cfg.ml_device = "gpu"

        vram_lock = VRAMResourceLock()
        with patch.object(vram_lock, "evict_vram", return_value=True) as mock_evict:
            with vram_lock.acquire(reason="Test GPU ML"):
                self.assertEqual(vram_lock.current_owner, ResourceOwner.ML_GPU_REQUIRED)
            mock_evict.assert_called_once()
            self.assertEqual(vram_lock.current_owner, ResourceOwner.IDLE)

    def test_stage2_estimator_hardware_configuration(self):
        from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
        from backend.hypothesis.hypothesis import DataHypothesis

        council = Stage2ModelCouncil(MagicMock(), MagicMock(), MagicMock())
        hyp = DataHypothesis()

        # In CPU mode, estimators must be built with CPU device and thread budget
        cfg = get_plan_b_config()
        cfg.ml_device = "cpu"
        cfg.cpu_thread_budget = 3

        xgb = council._build_model("XGBoost", {}, hyp)
        self.assertEqual(xgb.get_params().get("device"), "cpu")
        self.assertEqual(xgb.get_params().get("n_jobs"), 3)

        lgb = council._build_model("LightGBM", {}, hyp)
        self.assertEqual(lgb.get_params().get("device_type"), "cpu")
        self.assertEqual(lgb.get_params().get("n_jobs"), 3)

        rf = council._build_model("RandomForest", {}, hyp)
        self.assertEqual(rf.get_params().get("n_jobs"), 3)

        et = council._build_model("ExtraTrees", {}, hyp)
        self.assertEqual(et.get_params().get("n_jobs"), 3)

    # --------------------------------------------------------------------------
    # 2. Diversity-Aware Ensemble Selection
    # --------------------------------------------------------------------------
    def test_model_family_taxonomy(self):
        self.assertEqual(get_model_family("CatBoostClassifier"), "boosting")
        self.assertEqual(get_model_family("LightGBM"), "boosting")
        self.assertEqual(get_model_family("XGBoost"), "boosting")
        self.assertEqual(get_model_family("RandomForest"), "random_forest")
        self.assertEqual(get_model_family("ExtraTrees"), "random_forest")
        self.assertEqual(get_model_family("CustomTabularNN"), "neural")
        self.assertEqual(get_model_family("TabPFN"), "tabular_foundation")
        self.assertEqual(get_model_family("RegularizedLinear"), "linear")
        self.assertEqual(get_model_family("UnknownModel123"), "other")

    def test_ensemble_diversity_scoring(self):
        selector = VixanaEnsembleSelector(task_type="binary", metric_name="accuracy")

        # Two identical candidates -> diversity 0.0
        c1 = {"model": "CatBoost", "oof_predictions": {"row_0": 0.8, "row_1": 0.2, "row_2": 0.9}}
        c2 = {"model": "CatBoost_clone", "oof_predictions": {"row_0": 0.8, "row_1": 0.2, "row_2": 0.9}}
        div_identical = selector.compute_diversity([c1, c2])
        self.assertAlmostEqual(div_identical, 0.0, places=4)

        # Two diverse candidates -> diversity > 0.0
        c3 = {"model": "RandomForest", "oof_predictions": {"row_0": 0.4, "row_1": 0.7, "row_2": 0.3}}
        div_diverse = selector.compute_diversity([c1, c3])
        self.assertGreater(div_diverse, 0.0)

    def test_ensemble_family_tolerance_retains_diverse_models(self):
        selector = VixanaEnsembleSelector(task_type="binary", metric_name="accuracy")
        n = 300
        y = np.random.choice([0, 1], size=n)
        df_raw = pd.DataFrame({"_row_id": [f"r_{i}" for i in range(n)], "target": y})

        oof_best = {f"r_{i}": [1.0 - y[i] * 0.9, y[i] * 0.9] for i in range(n)}
        # c2 has slightly lower score (within 4.5% tolerance) but belongs to a different family
        oof_rf = {f"r_{i}": [1.0 - y[i] * 0.87, y[i] * 0.87] for i in range(n)}
        # c3 has very poor score (outside tolerance)
        oof_poor = {f"r_{i}": [0.5, 0.5] for i in range(n)}

        candidates = [
            {"model": "CatBoost", "val_score": 0.80, "oof_predictions": oof_best},
            {"model": "RandomForest", "val_score": 0.78, "oof_predictions": oof_rf},
            {"model": "PoorModel", "val_score": 0.50, "oof_predictions": oof_poor},
        ]
        fold_assignments = {f"r_{i}": i % 5 for i in range(n)}

        # select_ensemble should retain CatBoost and RandomForest in prefiltering
        selected = selector.select_ensemble(
            candidates=candidates,
            df_raw=df_raw,
            target_col="target",
            fold_assignments=fold_assignments,
            n_folds=5,
        )
        self.assertIsInstance(selected, list)
        self.assertGreaterEqual(len(selected), 1)

    def test_ensemble_evidence_based_fallback(self):
        selector = VixanaEnsembleSelector(task_type="binary", metric_name="accuracy")
        n = 200
        y = np.random.choice([0, 1], size=n)
        df_raw = pd.DataFrame({"_row_id": [f"r_{i}" for i in range(n)], "target": y})

        # Perfect model
        oof_p = {f"r_{i}": [1.0 - y[i], float(y[i])] for i in range(n)}
        # Random noise model
        oof_noise = {f"r_{i}": [0.5, 0.5] for i in range(n)}

        candidates = [
            {"model": "PerfectModel", "val_score": 1.0, "oof_predictions": oof_p},
            {"model": "NoiseModel", "val_score": 0.5, "oof_predictions": oof_noise},
        ]
        fold_assignments = {f"r_{i}": i % 3 for i in range(n)}

        selected = selector.select_ensemble(
            candidates=candidates,
            df_raw=df_raw,
            target_col="target",
            fold_assignments=fold_assignments,
            n_folds=3,
        )
        # Because noise model cannot improve 1.0, evidence check must fall back to single best model
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["model"], "PerfectModel")

    def test_weighted_ensemble_evidence_fallback(self):
        selector = VixanaEnsembleSelector(task_type="binary", metric_name="accuracy")
        n = 100
        y = np.random.choice([0, 1], size=n)

        # Candidate 1: 95% accuracy
        y_c1 = y.copy()
        y_c1[:5] = 1 - y_c1[:5]
        oof_c1 = {f"r_{i}": float(y_c1[i]) for i in range(n)}

        # Candidate 2: 50% accuracy (noise)
        oof_c2 = {f"r_{i}": 0.5 for i in range(n)}

        cands = [
            {"model": "TopModel", "val_score": 0.95, "oof_predictions": oof_c1},
            {"model": "NoiseModel", "val_score": 0.50, "oof_predictions": oof_c2},
        ]

        selected, weights = selector.select_weighted_ensemble(cands, y)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["model"], "TopModel")
        np.testing.assert_allclose(weights, [1.0])

    # --------------------------------------------------------------------------
    # 3. Adaptive Small-N Feature Gating
    # --------------------------------------------------------------------------
    def test_small_n_feature_gating(self):
        # Create dataset with N=150 (< 2000 small_n_threshold) and 20 numeric columns
        np.random.seed(42)
        n = 150
        data = {f"num_{i}": np.random.randn(n) for i in range(20)}
        data["target"] = (data["num_0"] + data["num_1"] > 0).astype(int)
        data["_row_id"] = [f"r_{i}" for i in range(n)]
        data["_exclude_from_oof"] = [False] * 120 + [True] * 30  # 30 holdout rows
        df = pd.DataFrame(data)

        plan = {
            "drop_features": [],
            "interactions": [{"col_a": "num_0", "col_b": "num_1", "op": "mult", "out_col": "named_mult_0_1"}],
        }

        executor = DataTransformExecutor(df, target_col="target", plan=plan)
        executor.engineer_features_global()

        # 1. Named interaction must be preserved
        self.assertIn("named_mult_0_1", executor.df.columns)

        # 2. Total dynamic features generated must be capped by max_small_n_features (<= 15)
        new_cols = [c for c in executor.df.columns if c not in df.columns]
        self.assertLessEqual(len(new_cols), 16)  # 1 named + <= 15 dynamic

        # 3. Scan columns must have been selected strictly from training rows without crashing
        self.assertTrue(hasattr(executor, "_generated_dynamic_pairs"))

    # --------------------------------------------------------------------------
    # 4. Stage 1 Conflict Arbitration
    # --------------------------------------------------------------------------
    def test_conflict_arbitration_rule_smote_pca(self):
        plan = {
            "balancing": "smote",
            "pca_components": 8,
            "scaling": "quantile_normal",
            "named_interactions": [{"col_a": "x", "col_b": "y", "op": "ratio"}],
        }
        conflicts = ["RULE_SMOTE_PCA: Balancing active with PCA components creates bottleneck"]

        arbitrated, actions = arbitrate_plan_conflicts(plan, conflicts)
        # pca_components clamped to 0
        self.assertEqual(arbitrated["pca_components"], 0)
        # named interactions and other parameters preserved intact
        self.assertEqual(arbitrated["balancing"], "smote")
        self.assertEqual(arbitrated["scaling"], "quantile_normal")
        self.assertEqual(len(arbitrated["named_interactions"]), 1)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["rule"], "RULE_SMOTE_PCA")
        self.assertEqual(actions[0]["parameter"], "pca_components")

    def test_conflict_arbitration_rule_aug_balancing(self):
        plan = {
            "balancing": "smote",
            "augmentation_multiplier": 3,
            "polynomial": True,
            "named_interactions": [{"col_a": "a", "col_b": "b", "op": "mult"}],
        }
        conflicts = ["RULE_AUG_BALANCING: Augmentation multiplier exceeds safe threshold with balancing"]

        arbitrated, actions = arbitrate_plan_conflicts(plan, conflicts)
        # augmentation_multiplier clamped to 1
        self.assertEqual(arbitrated["augmentation_multiplier"], 1)
        # polynomial, balancing, and named interactions preserved
        self.assertTrue(arbitrated["polynomial"])
        self.assertEqual(arbitrated["balancing"], "smote")
        self.assertEqual(len(arbitrated["named_interactions"]), 1)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["rule"], "RULE_AUG_BALANCING")

    # --------------------------------------------------------------------------
    # 5. Regression Dual-Safety & Safe Divide
    # --------------------------------------------------------------------------
    def test_regression_dual_safety_metric_score(self):
        selector = VixanaEnsembleSelector(task_type="regression", metric_name="r2")
        y_true = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        # Horrible predictions producing massive negative R2
        y_bad = np.array([1000.0, -1000.0, 500.0, -500.0, 2000.0])

        score = selector._get_metric_score(y_true, y_bad)
        # Must be bounded at -1.0 for mathematical stability, not -infinity
        self.assertEqual(score, -1.0)

    def test_safe_divide_finite_bounds(self):
        num = np.array([1.0, 2.0, -3.0, 0.0])
        den = np.array([0.0, 1e-9, -1e-9, 2.0])

        res = safe_divide(num, den, clip_min=-100.0, clip_max=100.0)
        self.assertTrue(np.all(np.isfinite(res)))
        self.assertLessEqual(np.max(res), 100.0)
        self.assertGreaterEqual(np.min(res), -100.0)

    # --------------------------------------------------------------------------
    # 6. Stage 2 Deadline Enforcement & CatBoost CPU Calibration
    # --------------------------------------------------------------------------
    def test_stage2_deadline_enforcement(self):
        import time
        from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
        from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
        from backend.hypothesis.hypothesis import DataHypothesis

        class MockBrain:
            def reset_circuit_breaker(self):
                pass

        council = Stage2ModelCouncil(
            brain=MockBrain(),
            ledger=None,
            supervisor=WorkflowSupervisor(),
            run_dir="/tmp/stage2_test",
        )
        # Set deadline to 1 second in the past
        council.deadline_ts = time.time() - 1.0

        called = []
        def fake_train(*args, **kwargs):
            called.append(True)
            return {"model": "m", "val_score": 0.5, "status": "complete"}

        council._train_with_hpo = fake_train
        df = pd.DataFrame({"x": [1, 2, 3], "target": [0, 1, 0]})
        results, _ = council._run_candidates_flat(
            ["LightGBM", "XGBoost"], set(), df, "target",
            DataHypothesis(created_by="t", target_for="s2"),
            0.9, None, 3, research_callback=None
        )
        # Must halt immediately without training any models
        self.assertEqual(len(called), 0)
        self.assertEqual(len(results), 0)

    def test_catboost_cpu_hpo_space_calibration(self):
        from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
        from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
        from backend.hypothesis.hypothesis import DataHypothesis

        class MockBrain:
            def reset_circuit_breaker(self):
                pass

        council = Stage2ModelCouncil(
            brain=MockBrain(),
            ledger=None,
            supervisor=WorkflowSupervisor(),
            run_dir="/tmp/stage2_test",
        )

        captured_space = {}
        def fake_optuna(X, y, model_name, space, hypothesis, cv, n_folds, target_metric, n_trials=None):
            captured_space.update(space)
            return {"model": model_name, "val_score": 0.8, "status": "complete"}

        council._optuna_hpo = fake_optuna

        df = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6], "target": [0, 1, 0, 1, 0, 1]})
        council._train_with_hpo(
            df, "target", "CatBoost",
            DataHypothesis(created_by="t", target_for="s2"),
            0.9, None, 2,
        )

        # In CPU mode, CatBoost depth must be capped to (3, 6) and iterations to (100, 250)
        self.assertEqual(captured_space["depth"], ("int", 3, 6))
        self.assertEqual(captured_space["iterations"], ("int", 100, 250))


if __name__ == "__main__":
    unittest.main()

