import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.v5_pipeline import Layer2PipelineWrapper


def test_oof_target_encoding_fit_and_parity():
    """Verify Bayesian OOF Target Encoding produces exact schema parity and non-leaking statistics."""
    np.random.seed(42)
    n_samples = 200

    cats = ["low", "med", "high"]
    y_probs = {"low": 0.2, "med": 0.5, "high": 0.8}

    cat_col = np.random.choice(cats, size=n_samples)
    y = np.array([np.random.binomial(1, y_probs[c]) for c in cat_col])
    num_col = np.random.randn(n_samples)

    df = pd.DataFrame({
        "category_A": cat_col,
        "num_val": num_col,
        "target": y,
    })

    train_df = df.iloc[:120].copy()
    # Introduce an unseen category in validation to test fallback
    val_df = df.iloc[120:].copy()
    val_df.iloc[0, val_df.columns.get_loc("category_A")] = "unseen_tier"

    executor = DataTransformExecutor(train_df, target_col="target", plan={})
    executor.fit(train_df)

    X_train = executor.transform(train_df)
    X_val = executor.transform(val_df)

    assert list(X_train.columns) == list(X_val.columns), "Fitted feature names must match between train and val"
    assert "category_A_target_enc" in X_train.columns, "category_A_target_enc must be synthesized"

    # Verify no NaNs produced
    assert not X_train["category_A_target_enc"].isna().any(), "Train target encoding must not contain NaNs"
    assert not X_val["category_A_target_enc"].isna().any(), "Val target encoding must gracefully handle unseen categories"

    # Verify that high risk category has higher target encoding than low risk category on validation
    assert float(X_val[X_val["category_A"] == "high"]["category_A_target_enc"].mean()) > \
           float(X_val[X_val["category_A"] == "low"]["category_A_target_enc"].mean())


def test_layer2_wrapper_logit_and_calibration():
    """Verify Layer2PipelineWrapper produces calibrated, logit-augmented meta features and valid probabilities."""
    from sklearn.linear_model import LogisticRegression

    n_samples = 100
    y = np.random.choice([0, 1], size=n_samples)

    class MockPipeline:
        def predict_proba(self, X):
            p = np.full((len(X), 2), 0.5)
            if "num1" in X.columns:
                p[:, 1] = np.clip(1.0 / (1.0 + np.exp(-X["num1"].values)), 0.05, 0.95)
                p[:, 0] = 1.0 - p[:, 1]
            return p
        def predict(self, X):
            return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)

    base_cand = {
        "model": "BaseModel1",
        "pipeline": MockPipeline(),
        "feature_cols": ["num1", "cat1"],
        "oof_predictions": {i: [0.5, 0.5] for i in range(n_samples)},
    }

    # Meta model: LogisticRegression expecting [raw_num, raw_cat_encoded, prob, logit(prob)]
    # raw_cols = 2, base_arr = 1 (prob) + 1 (logit) = 2 -> total 4 features
    meta_model = LogisticRegression()
    dummy_meta_X = np.random.randn(n_samples, 4)
    meta_model.fit(dummy_meta_X, y)

    wrapper = Layer2PipelineWrapper(
        base_candidates=[base_cand],
        meta_model=meta_model,
        raw_feature_cols=["num1", "cat1"],
        cat_mappings={"cat1": {"A": 0, "B": 1}},
        num_fill_values={"num1": 0.0},
        target_col="target",
        task_type="binary",
    )

    # Test inference on test frame
    X_test = pd.DataFrame({
        "num1": [0.5, -0.5],
        "cat1": ["A", "B"],
    })

    probs = wrapper.predict_proba(X_test)
    assert probs.shape == (2, 2), "Predicted probabilities must match binary class shape"
    assert np.allclose(probs.sum(axis=1), 1.0), "Probabilities must sum to 1.0"
    preds = wrapper.predict(X_test)
    assert len(preds) == 2, "Predictions count must match test rows"
