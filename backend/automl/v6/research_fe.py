"""RESEARCH_ONLY automatic feature generation (vs_autogluon_v1 Stage L loss review, cause T9). On nafld1 (6 features)
and open_payments (5 features) AutoGluon extreme's winner is a single PrepLightGBM: LightGBM over generated
features (group-by statistics, arithmetic combinations, categorical interactions, out-of-fold target encoding). This
is a general version for narrow tables, fitted on the training rows only:

- ``arith``: for pairs of the ``max_numeric`` most varied numeric columns, a*b, a/b and a-b;
- ``groupby``: for each categorical column with at most ``max_levels`` levels and each numeric column, the training
  group mean of the numeric column and the row's difference from it;
- ``cat pairs``: for pairs of the ``max_cats`` categorical columns with the fewest levels, the joint level, as a
  categorical column with its levels fixed on the training rows. On the benchmarked path (``feature_prep`` off) it
  reaches LightGBM as a native category and Extra Trees as an ordinal code; nothing here uses the target.

    fe = FeatureGen().fit(X_train); X_train2, X_eval2 = fe.transform(X_train), fe.transform(X_eval)
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np


class FeatureGen:
    def __init__(self, max_numeric: int = 8, max_levels: int = 50, max_cats: int = 4, max_new: int = 200):
        self.max_numeric, self.max_levels, self.max_cats, self.max_new = max_numeric, max_levels, max_cats, max_new
        self.num: list[str] = []
        self.groups: list[tuple[str, str, dict, float]] = []
        self.pairs: list[tuple[str, str, list[str]]] = []

    def fit(self, X: Any) -> "FeatureGen":
        import pandas as pd
        nums = [c for c in X.columns if pd.api.types.is_numeric_dtype(X[c]) and X[c].nunique() > 2]
        cats = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
        spread = {c: float(np.nanstd(X[c].to_numpy(dtype=float)) / (abs(np.nanmean(X[c].to_numpy(dtype=float))) + 1e-9))
                  for c in nums}
        self.num = sorted(nums, key=lambda c: -spread[c])[:self.max_numeric]
        budget = self.max_new - 3 * len(list(combinations(self.num, 2)))
        for g in [c for c in cats if X[c].nunique() <= self.max_levels]:
            for v in nums:
                if budget < 2:
                    break
                means = X.groupby(g, observed=True)[v].mean().to_dict()
                self.groups.append((g, v, means, float(X[v].mean())))
                budget -= 2
        small = sorted(cats, key=lambda c: X[c].nunique())[:self.max_cats]
        self.pairs = [(a, b, sorted(set(X[a].astype(str) + "|" + X[b].astype(str))))
                      for a, b in list(combinations(small, 2))[:max(0, budget)]]  # levels fixed on training rows
        return self

    def transform(self, X: Any) -> Any:
        import pandas as pd
        new = {}
        for a, b in combinations(self.num, 2):
            x, y = X[a].to_numpy(dtype=float), X[b].to_numpy(dtype=float)
            new[f"{a}__x__{b}"] = x * y
            with np.errstate(divide="ignore", invalid="ignore"):
                new[f"{a}__div__{b}"] = np.where(np.abs(y) > 1e-12, x / y, np.nan)
            new[f"{a}__minus__{b}"] = x - y
        for g, v, means, overall in self.groups:
            m = X[g].map(means).astype(float).fillna(overall).to_numpy()
            new[f"{v}__mean_by__{g}"] = m
            new[f"{v}__dev_by__{g}"] = X[v].to_numpy(dtype=float) - m
        for a, b, levels in self.pairs:
            new[f"{a}__and__{b}"] = pd.Categorical(X[a].astype(str) + "|" + X[b].astype(str), categories=levels)
        if not new:
            return X
        out = pd.concat([X.reset_index(drop=True), pd.DataFrame(new)], axis=1)
        out.index = X.index
        return out.replace([np.inf, -np.inf], np.nan)
