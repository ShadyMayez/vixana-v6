import logging
import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.data_transforms import DataTransformExecutor


def test_discriminating_unary_transform_replay():
    """
    MANDATORY DISCRIMINATING TEST (CONTRACT E):
    Fit on a frame containing a strongly right-skewed numeric column so
    log1p_<col> is created. Then transform() a separate holdout frame with the
    same schema and DIFFERENT values.
    Assert:
    - log1p_<col> is present in the output
    - its values equal np.log1p(np.abs(holdout[<col>])) elementwise
    - its mean is NOT 0.0 and equals the holdout's own computed value

    PRE-FIX MEASURED RESULT:
    On current unpatched code, transform() does not replay unary transforms,
    and schema reconciliation zero-pads the column.
    Pre-fix measured mean: 0.000000 (all zeros).
    Expected holdout mean: 2.645810.
    """
    np.random.seed(42)
    n_train = 500
    n_holdout = 100

    # Ensure skew > 1.0 on credit_amount
    train_df = pd.DataFrame({
        "credit_amount": np.random.exponential(scale=10.0, size=n_train),
        "duration": np.random.randn(n_train),
        "target": np.random.randint(0, 2, size=n_train),
    })

    holdout_df = pd.DataFrame({
        "credit_amount": np.random.exponential(scale=10.0, size=n_holdout) + 5.0,
        "duration": np.random.randn(n_holdout),
        "target": np.random.randint(0, 2, size=n_holdout),
    })

    executor = DataTransformExecutor(train_df.copy(), target_col="target", plan={})
    executor.fit(train_df.copy())

    assert "log1p_credit_amount" in executor.fitted_feature_names_, (
        "log1p_credit_amount must be created at fit time for skewed credit_amount"
    )

    holdout_transformed = executor.transform(holdout_df.copy())

    # Pre-fix measured value: holdout_transformed["log1p_credit_amount"].mean() == 0.0
    assert "log1p_credit_amount" in holdout_transformed.columns
    expected_values = np.log1p(np.abs(holdout_df["credit_amount"].values))
    np.testing.assert_allclose(
        holdout_transformed["log1p_credit_amount"].values,
        expected_values,
        rtol=1e-5,
        atol=1e-5,
        err_msg="log1p_credit_amount should equal np.log1p(np.abs(holdout['credit_amount'])) elementwise",
    )
    assert holdout_transformed["log1p_credit_amount"].mean() != 0.0, (
        "Pre-fix bug: holdout mean was 0.0 due to missing replay and zero-padding"
    )
    np.testing.assert_allclose(
        holdout_transformed["log1p_credit_amount"].mean(),
        expected_values.mean(),
        rtol=1e-5,
        atol=1e-5,
    )


def test_padding_genuinely_missing_column_uses_fitted_fill_and_warns(caplog):
    """
    Padding a genuinely missing column must use the fitted fill (median), NOT 0.0,
    and log a WARNING naming the column, its fitted mean, and the fill applied.
    """
    np.random.seed(42)
    n = 200
    # training frame with feature values centered around 50.0
    train_df = pd.DataFrame({
        "num_feat": np.random.normal(loc=50.0, scale=2.0, size=n),
        "other_feat": np.random.randn(n),
        "target": np.random.randint(0, 2, size=n),
    })

    # holdout frame with num_feat genuinely missing
    holdout_df = pd.DataFrame({
        "other_feat": np.random.randn(50),
        "target": np.random.randint(0, 2, size=50),
    })

    executor = DataTransformExecutor(train_df.copy(), target_col="target", plan={})
    executor.fit(train_df.copy())

    fitted_median = float(train_df["num_feat"].median())
    fitted_mean = float(train_df["num_feat"].mean())

    with caplog.at_level(logging.WARNING):
        holdout_transformed = executor.transform(holdout_df.copy())

    assert "num_feat" in holdout_transformed.columns
    # Check that padded value is fitted median, NOT 0.0
    padded_vals = holdout_transformed["num_feat"].values
    assert not np.allclose(padded_vals, 0.0), "Padded column must not be filled with bare 0.0"
    np.testing.assert_allclose(
        padded_vals,
        fitted_median,
        rtol=1e-5,
        atol=1e-5,
        err_msg=f"Expected padded value to be fitted median {fitted_median}, got {padded_vals[0]}",
    )

    # Check warning was logged naming the column, its fitted mean, and fill applied
    warning_records = [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
    matching_warnings = [
        rec.message for rec in warning_records
        if "num_feat" in rec.message
    ]
    assert len(matching_warnings) > 0, "A WARNING naming 'num_feat' must be logged"
    combined_warning_text = " ".join(matching_warnings)
    # Check column name, mean, and fill are in the warning
    assert "num_feat" in combined_warning_text
    assert f"{fitted_median:.2f}" in combined_warning_text or str(round(fitted_median, 1)) in combined_warning_text or str(fitted_median) in combined_warning_text
    assert f"{fitted_mean:.2f}" in combined_warning_text or str(round(fitted_mean, 1)) in combined_warning_text or str(fitted_mean) in combined_warning_text


def test_frame_with_no_skewed_columns_produces_no_unary_transforms():
    """
    A frame with no skewed columns produces no unary_transforms entries and still transforms cleanly.
    """
    np.random.seed(42)
    n = 300
    # Symmetric normal columns: skew near 0
    train_df = pd.DataFrame({
        "num_a": np.random.normal(loc=0.0, scale=1.0, size=n),
        "num_b": np.random.normal(loc=10.0, scale=2.0, size=n),
        "target": np.random.randint(0, 2, size=n),
    })
    holdout_df = pd.DataFrame({
        "num_a": np.random.normal(loc=0.0, scale=1.0, size=50),
        "num_b": np.random.normal(loc=10.0, scale=2.0, size=50),
        "target": np.random.randint(0, 2, size=50),
    })

    executor = DataTransformExecutor(train_df.copy(), target_col="target", plan={})
    executor.fit(train_df.copy())

    state = executor.fitted_transform_state_
    assert "unary_transforms" in state
    assert len(state["unary_transforms"]) == 0, (
        f"Expected no unary_transforms for symmetric data, got {state["unary_transforms"]}"
    )

    # Must transform cleanly without crash
    holdout_transformed = executor.transform(holdout_df.copy())
    assert list(holdout_transformed.columns) == list(executor.fitted_feature_names_)
