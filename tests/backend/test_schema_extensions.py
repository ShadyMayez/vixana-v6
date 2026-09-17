import pandas as pd
import pytest

from backend.brain.v5.data_transforms import DataTransformExecutor, FrequencyEncoder, GroupStatTransformer
from backend.brain.v5.plan_schema import PlanSchemaV2


def test_plan_schema_v2_extensions_validation():
    raw_plan = {
        "encoding": "frequency",
        "n_hash_features": 15,
        "named_interactions": [
            {"col_a": "Weight", "col_b": "Height", "op": "ratio"},
            {"col_a": "Sprint_40yd", "col_b": "Weight", "op": "product"},
        ],
    }

    plan = PlanSchemaV2(**raw_plan)
    assert plan.encoding == "frequency"
    assert plan.n_hash_features == 15
    assert len(plan.named_interactions) == 2


def test_data_transform_executor_named_interactions_and_encoding():
    df = pd.DataFrame({
        "Height": [70.0, 72.0, 75.0, 68.0],
        "Weight": [200.0, 220.0, 250.0, 180.0],
        "School": ["Ohio St", "Alabama", "Ohio St", "LSU"],
        "Target": [1, 0, 1, 0],
    })

    plan = {
        "named_interactions": [
            {"col_a": "Weight", "col_b": "Height", "op": "ratio"},
        ],
        "encoding": "frequency",
        "categorical_cols": ["School"],
    }

    executor = DataTransformExecutor(df=df, target_col="Target", plan=plan)
    df_out = executor.engineer_features_global()

    assert "Weight_ratio_Height" in df_out.columns or "inter_Weight_ratio_Height" in df_out.columns
    # Frequency is learned inside the fold-local pipeline, never globally in
    # Pass A.  This assertion protects the holdout firewall.
    assert "School_freq" not in df_out.columns

    encoder = FrequencyEncoder(cols=["School"])
    encoder.fit(df.iloc[:2].drop(columns=["Target"]))
    fold_out = encoder.transform(df.iloc[2:].drop(columns=["Target"]))
    assert fold_out["School_freq"].tolist() == [0.5, 0.0]


def test_unapproved_domain_features_are_not_injected():
    df = pd.DataFrame({
        "Height": [70.0, 72.0],
        "Weight": [200.0, 220.0],
        "School": ["Alabama", "Ohio St"],
        "Target": [1, 0],
    })

    output = DataTransformExecutor(
        df=df,
        target_col="Target",
        plan={"add_physics_features": False},
    ).engineer_features_global()

    assert "phys_bmi" not in output.columns
    assert "is_power5_school" not in output.columns
    assert PlanSchemaV2().add_physics_features is False


def test_group_stat_transformer_model_derived_residuals():
    df = pd.DataFrame({
        "Position": ["WR", "WR", "OL", "OL"],
        "Height": [70.0, 72.0, 78.0, 80.0],
        "Weight": [190.0, 200.0, 310.0, 320.0],
        "Sprint_40yd": [4.4, 4.5, 5.2, 5.3],
    })

    # The dataset-specific selection is CONFIGURED here, not discovered by the engine.
    # This test still asserts the football-specific column names, but it now gets them
    # because it asked for them: the transform no longer searches X for columns whose
    # names contain "height"/"weight" (master plan §7.4 -- the method must be general,
    # the selected columns may be dataset-specific).
    transformer = GroupStatTransformer(
        group_col="Position",
        residual_predictor_cols=["Height", "Weight"],
        residual_suffix="hw_residual",
    )
    transformer.fit(df)

    assert hasattr(transformer, "residual_models_")
    assert "Sprint_40yd" in transformer.residual_models_

    df_trans = transformer.transform(df)
    assert "Sprint_40yd_hw_residual" in df_trans.columns


def test_group_stat_transformer_does_not_discover_size_columns_by_name():
    """Discrimination proof for T-070: renaming the columns must change nothing.

    The pre-fix code located its predictors with `"height" in c.lower()`, so this frame --
    identical numbers, neutral names -- produced NO residual models at all.  Behaviour that
    depends on how a dataset spells its columns is the defect; this asserts it is gone.
    """
    renamed = pd.DataFrame({
        "grp": ["WR", "WR", "OL", "OL"],
        "col_a": [70.0, 72.0, 78.0, 80.0],
        "col_b": [190.0, 200.0, 310.0, 320.0],
        "col_c": [4.4, 4.5, 5.2, 5.3],
    })
    transformer = GroupStatTransformer(
        group_col="grp",
        residual_predictor_cols=["col_a", "col_b"],
        residual_suffix="size_residual",
    )
    transformer.fit(renamed)
    assert "col_c" in transformer.residual_models_
    assert "col_c_size_residual" in transformer.transform(renamed).columns

    # And with no predictors named, no residual features are invented.
    bare = GroupStatTransformer(group_col="grp")
    bare.fit(renamed)
    assert bare.residual_models_ == {}
