from __future__ import annotations

from typing import Any

import pandas as pd

from backend.preprocessing.column_policy import evaluate_column_policy


class LeakageGuard:
    def inspect(
        self,
        df: pd.DataFrame,
        target_col: str,
        allow_id_features: bool = False,
    ) -> dict[str, Any]:
        features = df.drop(columns=[target_col], errors="ignore")
        target = df[target_col] if target_col in df.columns else None
        return evaluate_column_policy(features, target, allow_id_features=allow_id_features).to_dict()

