import pytest
import pandas as pd
import numpy as np
from backend.brain.v5.data_transforms import DataTransformExecutor, GroupStatTransformer

def test_phase3_transforms_positional_percentiles_and_ras():
    df = pd.DataFrame({
        "_row_id": list(range(10)),
        "_exclude_from_oof": [False] * 10,
        "Pos": ["WR", "WR", "WR", "WR", "WR", "RB", "RB", "RB", "RB", "RB"],
        "School": ["Alabama", "Ohio St", "Georgia", "LSU", "Alabama", "Texas", "Michigan", "Penn St", "Oregon", "USC"],
        "40yd": [4.32, 4.45, 4.50, 4.38, 4.42, 4.40, 4.52, 4.48, 4.55, 4.60],
        "Vertical": [38.0, 36.5, 34.0, 39.0, 37.5, 35.0, 33.0, 36.0, 32.0, 31.0],
        "Drafted": [1, 1, 0, 1, 1, 1, 0, 1, 0, 0]
    })

    # 1. Pass A (Global) must NOT compute positional stats pre-split
    executor = DataTransformExecutor(df, target_col="Drafted", plan={})
    df_pass_a = executor.engineer_features_global()
    assert "40yd_pos_pct" not in df_pass_a.columns

    # 2. Pass B (GroupStatTransformer) computes fold-isolated group percentiles and the
    #    composite index.  The grouping column is CONFIGURED: the transformer no longer
    #    defaults to "Position" nor falls back to scanning for ["Position","pos","Pos",
    #    "position"], because a default grouping column is a dataset assumption baked into
    #    the engine (master plan §7.4).  This frame's column is "Pos", so it says so.
    gst = GroupStatTransformer(group_col="Pos")
    df_out = gst.fit_transform(df_pass_a)

    assert "40yd_pos_pct" in df_out.columns
    assert "Vertical_pos_pct" in df_out.columns
    assert "ras_composite_index" in df_out.columns

    # Verify 40yd_pos_pct inversion (lower time = higher percentile)
    wr_df = df_out[df_out["Pos"] == "WR"]
    fastest_wr_pct = wr_df.loc[wr_df["40yd"] == 4.32, "40yd_pos_pct"].values[0]
    slowest_wr_pct = wr_df.loc[wr_df["40yd"] == 4.50, "40yd_pos_pct"].values[0]
    assert fastest_wr_pct > slowest_wr_pct
