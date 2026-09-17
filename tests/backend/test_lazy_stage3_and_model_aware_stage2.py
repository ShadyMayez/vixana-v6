import os
import sys
import unittest
import pandas as pd
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.canonical_contract import (
    CanonicalDataContract, TargetContract, ColumnRoles, PreparationKernel, compute_dataset_fingerprint
)
from backend.brain.v5.model_capability_profile import (
    Stage2Outcome, ModelCapabilityProfile, get_profile_for_model, validate_hyperparameters
)
from backend.brain.v5.stage3_preparation import Stage3Preparation, NeuralPreparationRecipe


class TestLazyStage3AndModelAwareStage2(unittest.TestCase):
    """Test suite for Vixana Lazy Stage 3 and Model-Aware Stage 2 architecture."""

    def setUp(self):
        # Create synthetic dataset
        np.random.seed(42)
        n = 100
        self.df = pd.DataFrame({
            "_row_id": [str(i) for i in range(n)],
            "feature_num1": np.random.randn(n),
            "feature_num2": np.random.randn(n) * 10,
            "feature_cat1": np.random.choice(["A", "B", "C"], size=n),
            "Drafted": np.random.choice([0, 1], size=n)
        })
        self.fold_mapping = {str(i): i % 5 for i in range(n)}
        
        self.contract = CanonicalDataContract(
            dataset_fingerprint=compute_dataset_fingerprint(self.df, "Drafted"),
            target_contract=TargetContract(name="Drafted", task_type="binary"),
            column_roles=ColumnRoles(numeric=["feature_num1", "feature_num2"], categorical=["feature_cat1"]),
            development_row_ids=[str(i) for i in range(n)],
            fold_assignments=self.fold_mapping
        )

    def test_canonical_contract_creation(self):
        """Verify CanonicalDataContract fingerprint and fold mapping integrity."""
        self.assertIsNotNone(self.contract.dataset_fingerprint)
        self.assertEqual(len(self.contract.development_row_ids), 100)
        self.assertEqual(self.contract.target_contract.task_type, "binary")

    def test_preparation_kernel_fold_splitting(self):
        """Verify PreparationKernel splits train and validation using locked fold mapping."""
        kernel = PreparationKernel(self.contract)
        train_df, val_df = kernel.get_fold_split(self.df, fold_idx=0)
        
        # 20% validation, 80% train
        self.assertEqual(len(val_df), 20)
        self.assertEqual(len(train_df), 80)

    def test_model_capability_profiles(self):
        """Verify model profiles and alias parameter validation."""
        cb_profile = get_profile_for_model("catboost")
        self.assertEqual(cb_profile.model_id, "catboost")
        self.assertIn("depth", cb_profile.parameter_groups.topology)

        # Test alias resolution & parameter validation
        params = {"n_estimators": 500, "max_depth": 6, "reg_lambda": 3.0}
        clean = validate_hyperparameters("catboost", params)
        self.assertEqual(clean["depth"], 6)
        self.assertEqual(clean["iterations"], 500)
        self.assertEqual(clean["l2_leaf_reg"], 3.0)

    def test_lightgbm_leaf_wise_depth_cap_validation(self):
        """Verify LightGBM num_leaves is capped by 2^max_depth."""
        params = {"max_depth": 3, "num_leaves": 50}  # 2^3 = 8 < 50
        clean = validate_hyperparameters("lightgbm", params)
        self.assertEqual(clean["num_leaves"], 8)

    def test_xgboost_dart_parameter_rejection(self):
        """Verify XGBoost DART parameters are rejected for gbtree booster."""
        params = {"booster": "gbtree", "rate_drop": 0.2, "max_depth": 5}
        clean = validate_hyperparameters("xgboost", params)
        self.assertNotIn("rate_drop", clean)
        self.assertEqual(clean["max_depth"], 5)

    def test_lazy_stage3_fold_local_preparation(self):
        """Verify NeuralPreparationRecipe prepares folds lazily with fold-local scaling."""
        prep = Stage3Preparation(self.contract)
        artifacts = prep.prepare_all_folds(self.df, target_col="Drafted", n_folds=5)
        
        self.assertEqual(len(artifacts), 5)
        art0 = artifacts[0]
        self.assertEqual(len(art0.y_val), 20)
        self.assertIn("feature_num1", art0.X_train.columns)
        self.assertIn("feature_cat1", art0.X_train.columns)


if __name__ == "__main__":
    unittest.main()
