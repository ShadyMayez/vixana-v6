import pytest
import pandas as pd
import numpy as np
from backend.brain.v5.data_transforms import DataTransformExecutor

def test_small_n_gating_and_pruning():
    np.random.seed(42)
    n = 640
    # 7 numerical columns, 2 categorical columns, 1 binary target
    df = pd.DataFrame({
        f"num_{i}": np.random.randn(n) for i in range(7)
    })
    df["cat_0"] = np.random.choice(["A", "B", "C"], size=n)
    df["cat_1"] = np.random.choice(["X", "Y"], size=n)
    # Target correlated with num_0 and num_1
    df["target"] = (df["num_0"] + df["num_1"] + np.random.randn(n) * 0.5 > 0).astype(int)

    executor = DataTransformExecutor(df.copy(), target_col="target", plan={})
    df_transformed = executor.fit(df.copy()).df

    # Verify column count does NOT explode to 91
    assert len(df_transformed.columns) < 40, f"Expected < 40 features, got {len(df_transformed.columns)}"

    # Transform validation split
    df_val = df.iloc[:100].copy()
    val_transformed = executor.transform_validation(df_val)

    # Columns must match exactly in name and order
    assert list(val_transformed.columns) == list(df_transformed.columns)

    # Verify no numeric feature in validation was filled with all zeros due to missing state
    for col in val_transformed.columns:
        if col != "target" and pd.api.types.is_numeric_dtype(df_transformed[col]):
            val_col = val_transformed[col]
            if df_transformed[col].std() > 1e-3:
                assert val_col.std() > 1e-4, f"Column {col} appears to be flat/zeroed in validation!"
