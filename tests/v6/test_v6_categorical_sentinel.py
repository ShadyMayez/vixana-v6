"""Dedicated unit tests for Vixana V6 Categorical Sentinel Runtime Invariant.

Verifies STEP_ID: VIXANA_V6_CATEGORICAL_EXECUTION_BUG_FORENSICS_AND_FIX.
Tests Cases A through I as mandated by Section 7.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.preprocessing import OrdinalEncoder

from backend.automl.v6.preprocessing_executor import (
    safe_fill_categorical_dataframe,
    safe_fill_categorical_sentinel,
)
from backend.automl.v6.dataset_processing_profile import normalize_to_arrow_table


def test_case_a_categorical_with_missing_and_no_sentinel():
    """CASE A: Categorical dtype with missing values and no existing '__MISSING__' category.
    Expected: sentinel category added, missing values filled, no exception.
    """
    s = pd.Series(["apple", np.nan, "banana"], dtype="category")
    assert "__MISSING__" not in s.cat.categories
    assert s.isna().sum() == 1

    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert isinstance(res.dtype, pd.CategoricalDtype)
    assert "__MISSING__" in res.cat.categories
    assert res.isna().sum() == 0
    assert res.iloc[0] == "apple"
    assert res.iloc[1] == "__MISSING__"
    assert res.iloc[2] == "banana"


def test_case_b_categorical_with_existing_sentinel():
    """CASE B: Categorical dtype where '__MISSING__' already exists in categories.
    Expected: no duplicate category, fill succeeds.
    """
    cat_dtype = pd.CategoricalDtype(categories=["apple", "banana", "__MISSING__"])
    s = pd.Series(["apple", np.nan, "__MISSING__"], dtype=cat_dtype)
    assert s.cat.categories.tolist() == ["apple", "banana", "__MISSING__"]

    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert isinstance(res.dtype, pd.CategoricalDtype)
    assert res.cat.categories.tolist() == ["apple", "banana", "__MISSING__"]
    assert res.isna().sum() == 0
    assert res.iloc[1] == "__MISSING__"


def test_case_c_categorical_zero_missing_values():
    """CASE C: Categorical dtype with zero missing values.
    Expected: values and categories strictly preserved (sentinel is NOT added).
    """
    s = pd.Series(["red", "green", "blue"], dtype="category")
    original_categories = s.cat.categories.tolist()

    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert isinstance(res.dtype, pd.CategoricalDtype)
    assert res.cat.categories.tolist() == original_categories
    assert "__MISSING__" not in res.cat.categories
    assert res.tolist() == ["red", "green", "blue"]


def test_case_d_object_dtype_with_missing_values():
    """CASE D: object dtype with missing values.
    Expected: existing supported behavior preserved.
    """
    s = pd.Series(["cat", None, "dog"], dtype=object)
    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert res.isna().sum() == 0
    assert res.iloc[0] == "cat"
    assert res.iloc[1] == "__MISSING__"
    assert res.iloc[2] == "dog"


def test_case_e_string_dtype_with_missing_values():
    """CASE E: string dtype with missing values.
    Expected: existing supported behavior preserved.
    """
    s = pd.Series(["first", pd.NA, "second"], dtype="string")
    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert res.isna().sum() == 0
    assert res.iloc[0] == "first"
    assert res.iloc[1] == "__MISSING__"
    assert res.iloc[2] == "second"


def test_case_f_mixed_numeric_and_categorical_dataframe():
    """CASE F: mixed numeric + categorical dataframe.
    Expected: numeric dtype remains numeric; categorical is safely filled.
    """
    df = pd.DataFrame({
        "num_float": [1.5, np.nan, 3.5],
        "num_int": [10, 20, 30],
        "cat_val": pd.Series(["low", np.nan, "high"], dtype="category"),
        "obj_val": ["x", None, "z"]
    })

    res_df = safe_fill_categorical_dataframe(df, sentinel="__MISSING__")

    # Numeric columns remain numeric
    assert pd.api.types.is_float_dtype(res_df["num_float"].dtype)
    assert np.isnan(res_df["num_float"].iloc[1])
    assert pd.api.types.is_integer_dtype(res_df["num_int"].dtype)

    # Categorical columns safely filled
    assert res_df["cat_val"].isna().sum() == 0
    assert res_df["cat_val"].iloc[1] == "__MISSING__"
    assert "__MISSING__" in res_df["cat_val"].cat.categories

    # Object column safely filled
    assert res_df["obj_val"].isna().sum() == 0
    assert res_df["obj_val"].iloc[1] == "__MISSING__"


def test_case_g_all_missing_categorical_column():
    """CASE G: all-missing categorical column.
    Expected: safe deterministic representation without exception.
    """
    s = pd.Series(pd.Categorical([np.nan, np.nan, np.nan], categories=["opt1", "opt2"]))
    res = safe_fill_categorical_sentinel(s, sentinel="__MISSING__")

    assert res.isna().sum() == 0
    assert (res == "__MISSING__").all()
    assert "__MISSING__" in res.cat.categories


def test_case_h_train_has_missing_val_does_not():
    """CASE H: train fold contains missing values but validation does not.
    Expected: no leakage, encoder fits train sentinel, transforms validation cleanly.
    """
    tr = pd.Series(["A", np.nan, "B"], dtype="category")
    val = pd.Series(["A", "B", "A"], dtype="category")

    tr_filled = safe_fill_categorical_sentinel(tr).astype(str).to_frame(name="col")
    val_filled = safe_fill_categorical_sentinel(val).astype(str).to_frame(name="col")

    enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
    tr_enc = enc.fit_transform(tr_filled)
    val_enc = enc.transform(val_filled)

    # Verify train categories include '__MISSING__'
    categories_learned = enc.categories_[0].tolist()
    assert "__MISSING__" in categories_learned
    assert tr_enc.shape == (3, 1)
    assert val_enc.shape == (3, 1)
    # Validation has no unknown categories (-1)
    assert (val_enc >= 0).all()


def test_case_i_val_has_missing_train_does_not():
    """CASE I: validation fold contains missing values but train does not.
    Expected: no leakage, train does not see sentinel during fit; validation sentinel maps to unknown (-1).
    """
    tr = pd.Series(["A", "B", "A"], dtype="category")
    val = pd.Series(["A", np.nan, "B"], dtype="category")

    tr_filled = safe_fill_categorical_sentinel(tr).astype(str).to_frame(name="col")
    val_filled = safe_fill_categorical_sentinel(val).astype(str).to_frame(name="col")

    enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
    tr_enc = enc.fit_transform(tr_filled)
    val_enc = enc.transform(val_filled)

    # Verify train categories DO NOT include '__MISSING__' (no fold leakage)
    categories_learned = enc.categories_[0].tolist()
    assert "__MISSING__" not in categories_learned

    # Validation missing sentinel maps to unknown value -1
    assert val_enc[1, 0] == -1.0
    assert val_enc[0, 0] >= 0.0
    assert val_enc[2, 0] >= 0.0


def test_normalize_to_arrow_table_with_categorical_missing():
    """Verify normalize_to_arrow_table no longer raises ArrowTypeError on Categorical with NaNs."""
    df = pd.DataFrame({
        "cat_col": pd.Series(["Private", np.nan, "Self-emp"], dtype="category"),
        "num_col": [1.0, 2.0, 3.0]
    })
    table = normalize_to_arrow_table(df)

    cat_field = table.schema.field("cat_col")
    assert cat_field.metadata is None or b"UNSUPPORTED" not in cat_field.metadata.get(b"vixana.inferred_type", b"")
    assert table.column("cat_col").null_count == 1
    assert table.num_rows == 3
