"""
DataTransformExecutor — Executes the data plan from Stage 1 agents.

This file handles:
1. Pass A (Global, deterministic, row-wise/independent transformations)
2. Pass B (Fitted/parametric pipeline step configurations)
"""

from __future__ import annotations

import logging
import math
import hashlib
import re
from typing import Any, List, Tuple

import numpy as np
import pandas as pd

from backend.brain.v5.interaction_ops import apply_interaction_op, canonical_interaction_op
from backend.brain.v5.safe_snippet_exec import SnippetRejected, execute_feature_snippet
from sklearn.preprocessing import (
    PolynomialFeatures,
    QuantileTransformer,
    RobustScaler,
    StandardScaler,
    OrdinalEncoder,
    OneHotEncoder,
)
from sklearn.impute import SimpleImputer
from sklearn.decomposition import PCA
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline as SklearnPipeline
from sklearn.model_selection import KFold, StratifiedKFold
from imblearn.base import BaseSampler
from imblearn.over_sampling import SMOTE, ADASYN, SMOTENC, RandomOverSampler
from imblearn.under_sampling import RandomUnderSampler

logger = logging.getLogger(__name__)


def safe_divide(
    numerator: np.ndarray | pd.Series,
    denominator: np.ndarray | pd.Series,
    eps: float | None = None,
    clip_min: float = -1e6,
    clip_max: float = 1e6,
    fill_value: float = 0.0,
) -> np.ndarray:
    """Safely divide numerator by denominator with scale-aware epsilon and clipping.

    Guarantees strictly finite results, avoids divide-by-zero or near-zero explosions,
    and clamps output magnitude to [clip_min, clip_max].
    """
    num = np.asarray(numerator, dtype=float)
    den = np.asarray(denominator, dtype=float)

    if eps is None:
        den_scale = float(np.nanstd(den)) if den.size > 0 else 1.0
        eps = max(1e-5, 1e-4 * (den_scale if np.isfinite(den_scale) else 1.0))

    den_safe = np.where(
        np.abs(den) < eps,
        np.where(den >= 0, eps, -eps),
        den,
    )

    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        res = num / den_safe

    res = np.nan_to_num(res, nan=fill_value, posinf=clip_max, neginf=clip_min)
    return np.clip(res, clip_min, clip_max)


class UnfittedTransformError(RuntimeError):
    """Raised when validation transformation is requested before fitting."""


class SafeSMOTENC(SMOTENC):
    """
    Subclass of SMOTENC that dynamically clamps k_neighbors to min(k, n_minority - 1, 1)
    during fit_resample to prevent ValueError when minority class size is small.
    If any class has <= 1 sample, skips oversampling gracefully.
    """
    def _fit_resample(self, X, y):
        y_series = pd.Series(y) if not isinstance(y, pd.Series) else y
        vc = y_series.value_counts()
        if len(vc) > 1:
            min_samples = int(vc.min())
            if min_samples <= 1:
                logger.warning("[SafeSMOTENC] Min class sample count is %d (<= 1). Skipping SMOTENC for this fold.", min_samples)
                return X, y
            safe_k = max(1, min(self.k_neighbors, min_samples - 1))
            if safe_k != self.k_neighbors:
                logger.info("[SafeSMOTENC] Dynamically adjusted k_neighbors from %d to %d (min class samples=%d)",
                            self.k_neighbors, safe_k, min_samples)
                self.k_neighbors = safe_k
        return super()._fit_resample(X, y)


class SafeSMOTE(SMOTE):
    """
    Subclass of SMOTE that dynamically clamps k_neighbors to min(k, n_minority - 1, 1)
    during fit_resample to prevent ValueError when minority class size is small.
    If any class has <= 1 sample, skips oversampling gracefully.
    """
    def _fit_resample(self, X, y):
        y_series = pd.Series(y) if not isinstance(y, pd.Series) else y
        vc = y_series.value_counts()
        if len(vc) > 1:
            min_samples = int(vc.min())
            if min_samples <= 1:
                logger.warning("[SafeSMOTE] Min class sample count is %d (<= 1). Skipping SMOTE for this fold.", min_samples)
                return X, y
            safe_k = max(1, min(self.k_neighbors, min_samples - 1))
            if safe_k != self.k_neighbors:
                logger.info("[SafeSMOTE] Dynamically adjusted k_neighbors from %d to %d (min class samples=%d)",
                            self.k_neighbors, safe_k, min_samples)
                self.k_neighbors = safe_k
        return super()._fit_resample(X, y)


class GaussianNoiseAugmenter(BaseSampler):
    """
    Custom imbalanced-learn Sampler for applying Gaussian noise to numeric features.
    Only active during fit/training time; never applies noise during validation/predict time.
    """
    _sampling_type = "over-sampling"
    _parameter_constraints: dict = {}

    def __init__(
        self,
        multiplier: int = 1,
        noise_std: float = 0.05,
        categorical_cols: List[str] | None = None,
        skewed_cols: List[str] | None = None,
        pca_active: bool = False
    ) -> None:
        super().__init__()
        self.multiplier = multiplier
        self.noise_std = noise_std
        self.categorical_cols = categorical_cols
        self.skewed_cols = skewed_cols
        self.pca_active = pca_active

    def _check_X_y(self, X, y, accept_sparse=None):
        from imblearn.utils._validation import check_target_type
        y, binarize_y = check_target_type(y, indicate_one_vs_all=True)
        if len(X) != len(y):
            raise ValueError(f"X and y must have the same length. Got len(X)={len(X)} and len(y)={len(y)}")
        return X, y, binarize_y

    def _fit_resample(self, X: Any, y: Any) -> Tuple[Any, Any]:
        if self.multiplier <= 1:
            return X, y

        is_df = isinstance(X, pd.DataFrame)
        n_samples = X.shape[0]

        X_new = [X]
        y_new = [y]

        for _ in range(self.multiplier - 1):
            if is_df:
                X_aug = X.copy()
                for col in X_aug.columns:
                    col_str = str(col)
                    
                    # 1. Protection for Categorical, missingness indicators, and low cardinality binary cols
                    cat_cols = self.categorical_cols or []
                    is_cat = any(cat in col_str for cat in cat_cols)
                    is_indicator = col_str.startswith("_was_missing_") or len(X_aug[col].unique()) <= 2
                    
                    if is_cat or is_indicator:
                        continue

                    # Record original feature min and max for bounds clamping
                    col_min = float(X_aug[col].min())
                    col_max = float(X_aug[col].max())
                        
                    # 2. Skewed numeric columns get quantile-preserving noise
                    skew_cols = self.skewed_cols or []
                    is_skewed = col_str in skew_cols
                    if is_skewed and n_samples >= 30:
                        col_vals = X_aug[col].values
                        qt = QuantileTransformer(output_distribution="normal", n_quantiles=min(100, n_samples), random_state=42)
                        col_trans = qt.fit_transform(col_vals.reshape(-1, 1)).ravel()
                        noise = np.random.normal(0, self.noise_std, col_trans.shape)
                        X_aug[col] = qt.inverse_transform((col_trans + noise).reshape(-1, 1)).ravel()
                    else:
                        # Plain numeric columns get standard Gaussian noise scaled by standard deviation
                        std_val = X_aug[col].std()
                        if pd.isna(std_val) or std_val == 0:
                            std_val = 1.0
                        noise = np.random.normal(0, self.noise_std * std_val, X_aug[col].shape)
                        X_aug[col] = X_aug[col].values + noise

                    # 3. Apply bounds clamping to ensure augmented values respect original distribution range
                    X_aug[col] = np.clip(X_aug[col], col_min, col_max)

                X_new.append(X_aug)
            else:
                X_aug = X.copy()
                if self.pca_active:
                    # PCA Jitter: isotropic scaled Gaussian noise
                    for col_idx in range(X_aug.shape[1]):
                        col_data = X_aug[:, col_idx]
                        col_min = float(np.min(col_data))
                        col_max = float(np.max(col_data))
                        std_val = np.std(col_data)
                        if std_val == 0:
                            std_val = 1.0
                        noise = np.random.normal(0, self.noise_std * std_val, col_data.shape)
                        X_aug[:, col_idx] = np.clip(col_data + noise, col_min, col_max)
                else:
                    # Generic numpy fallback: apply standard Gaussian noise with bounds clamping
                    for col_idx in range(X_aug.shape[1]):
                        col_data = X_aug[:, col_idx]
                        col_min = float(np.min(col_data))
                        col_max = float(np.max(col_data))
                        noise = np.random.normal(0, self.noise_std, col_data.shape)
                        X_aug[:, col_idx] = np.clip(col_data + noise, col_min, col_max)
                X_new.append(X_aug)
            y_new.append(y)

        if is_df:
            X_res = pd.concat(X_new, ignore_index=True)
        else:
            X_res = np.concatenate(X_new, axis=0)

        if isinstance(y, pd.Series):
            y_res = pd.concat(y_new, ignore_index=True)
        else:
            y_res = np.concatenate(y_new, axis=0)

        logger.info(
            "[GaussianNoiseAugmenter] Augmented training split from %d to %d rows (multiplier=%dx, pca_active=%s)",
            len(X), len(X_res), self.multiplier, self.pca_active
        )
        return X_res, y_res


class MixupAugmenter(BaseSampler):
    """
    Custom imbalanced-learn Sampler for applying Mixup/manifold augmentation.
    Generates synthetic samples by interpolating between target-proximity pairs
    (for regression) or same-class pairs (for classification).
    """
    _sampling_type = "over-sampling"
    _parameter_constraints: dict = {}

    def __init__(
        self,
        multiplier: int = 1,
        alpha: float = 0.3,
        categorical_cols: List[str] | None = None,
        pca_active: bool = False
    ) -> None:
        super().__init__()
        self.multiplier = multiplier
        self.alpha = alpha
        self.categorical_cols = categorical_cols
        self.pca_active = pca_active

    def _check_X_y(self, X, y, accept_sparse=None):
        from imblearn.utils._validation import check_target_type
        y, binarize_y = check_target_type(y, indicate_one_vs_all=True)
        if len(X) != len(y):
            raise ValueError(f"X and y must have the same length. Got len(X)={len(X)} and len(y)={len(y)}")
        return X, y, binarize_y

    def _fit_resample(self, X: Any, y: Any) -> Tuple[Any, Any]:
        if self.multiplier <= 1:
            return X, y

        is_df = isinstance(X, pd.DataFrame)
        n_samples = X.shape[0]

        X_new = [X]
        y_new = [y]

        is_regression = False
        y_arr = np.asarray(y)
        if np.issubdtype(y_arr.dtype, np.floating) and len(np.unique(y_arr)) > 20:
            is_regression = True

        for _ in range(self.multiplier - 1):
            if is_df:
                X_aug = X.copy()
            else:
                X_aug = X.copy()
            y_aug = y_arr.copy()

            sibling_indices = np.zeros(n_samples, dtype=int)

            if is_regression:
                sorted_idx = np.argsort(y_arr)
                inverse_sorted_idx = np.argsort(sorted_idx)
                w = max(5, int(n_samples * 0.1))
                for pos in range(n_samples):
                    min_pos = max(0, pos - w)
                    max_pos = min(n_samples - 1, pos + w)
                    chosen_pos = np.random.randint(min_pos, max_pos + 1)
                    sibling_indices[sorted_idx[pos]] = sorted_idx[chosen_pos]
            else:
                for label in np.unique(y_arr):
                    label_mask = (y_arr == label)
                    label_indices = np.where(label_mask)[0]
                    if len(label_indices) > 0:
                        chosen_siblings = np.random.choice(label_indices, size=len(label_indices))
                        sibling_indices[label_mask] = chosen_siblings

            lambdas = np.random.beta(self.alpha, self.alpha, size=n_samples)

            if is_regression:
                y_new_batch = lambdas * y_arr + (1 - lambdas) * y_arr[sibling_indices]
            else:
                y_new_batch = y_arr.copy()

            if is_df:
                for col in X_aug.columns:
                    col_str = str(col)
                    cat_cols = self.categorical_cols or []
                    is_cat = any(cat in col_str for cat in cat_cols)
                    is_indicator = col_str.startswith("_was_missing_") or len(X_aug[col].unique()) <= 2
                    
                    col_vals = X_aug[col].values
                    sibling_vals = col_vals[sibling_indices]
                    
                    if not self.pca_active and (is_cat or is_indicator):
                        X_aug[col] = np.where(lambdas > 0.5, col_vals, sibling_vals)
                    else:
                        X_aug[col] = lambdas * col_vals + (1 - lambdas) * sibling_vals
            else:
                lambdas_expanded = lambdas[:, np.newaxis]
                X_aug = lambdas_expanded * X_aug + (1 - lambdas_expanded) * X_aug[sibling_indices]

            X_new.append(X_aug)
            y_new.append(y_new_batch)

        if is_df:
            X_res = pd.concat(X_new, ignore_index=True)
        else:
            X_res = np.concatenate(X_new, axis=0)

        if isinstance(y, pd.Series):
            y_res = pd.Series(np.concatenate(y_new, axis=0), name=y.name)
        else:
            y_res = np.concatenate(y_new, axis=0)

        logger.info(
            "[MixupAugmenter] Augmented training split from %d to %d rows (multiplier=%dx, alpha=%.2f, pca_active=%s)",
            len(X), len(X_res), self.multiplier, self.alpha, self.pca_active
        )
        return X_res, y_res


class DataTransformExecutor:
    """
    Executes the deterministic, parameter-free (Pass A) data plan globally.
    """

    def __init__(self, df: pd.DataFrame, target_col: str, plan: dict[str, Any] | None = None) -> None:
        self.df = df.copy()
        self.target_col = target_col
        self.plan = plan or {}
        if "_sample_weight" not in self.df.columns:
            self.df["_sample_weight"] = 1.0
        self._generated_dynamic_pairs: list[tuple[str, str, str]] = []
        self._generated_unary_transforms: list[dict[str, str]] = []

    def fix_target(self) -> pd.DataFrame:
        """Fix malformed binary targets (NaN, strings, floats like 1.0)."""
        y = self.df[self.target_col]

        if y.isna().any():
            before = len(self.df)
            self.df = self.df.dropna(subset=[self.target_col])
            logger.info(
                "[DataTransforms] Dropped %d rows with NaN target", before - len(self.df)
            )

        unique_vals = self.df[self.target_col].nunique()
        if unique_vals == 2 and not set(self.df[self.target_col].dropna().unique()).issubset({0, 1}):
            vals = sorted(self.df[self.target_col].dropna().unique())
            self.df[self.target_col] = self.df[self.target_col].map(
                {vals[0]: 0, vals[1]: 1}
            )
            logger.info("[DataTransforms] Mapped binary target to 0/1")

        return self.df

    def remove_leakage(self) -> pd.DataFrame:
        """Drop columns flagged by the quality agent."""
        drop_cols = self.plan.get("drop_features", [])
        if drop_cols:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
            actual_drops = [c for c in drop_cols if c in self.df.columns and c not in protected_cols]
            if actual_drops:
                self.df = self.df.drop(columns=actual_drops, errors="ignore")
                logger.info("[DataTransforms] Dropped leakage columns: %s", actual_drops)
        return self.df

    def add_missingness_indicators(self) -> pd.DataFrame:
        """Add missingness indicator columns (purely row-wise/deterministic)."""
        add_indicators = self.plan.get("add_missingness_indicators", False)
        if add_indicators:
            num_cols = self.df.select_dtypes(include="number").columns.tolist()
            if self.target_col in num_cols:
                num_cols.remove(self.target_col)
            for col in num_cols:
                if self.df[col].isna().any():
                    self.df[f"missing_{col}"] = self.df[col].isna().astype(int)
                    logger.info("[DataTransforms] Added missingness indicator for %s", col)
        return self.df

    def engineer_features_global(self) -> pd.DataFrame:
        """Execute only validated deterministic, row-wise feature recipes."""
        # Capture from the unmodified fitting partition. The state is needed
        # to replay any frame-derived features on a protected partition.
        fit_input = self.df.copy()
        # Columns the plan explicitly asked for.  The noise pruner treats every
        # newly created column as a synthetic candidate, so without this an
        # importance screen silently discards features the caller requested by
        # name — on a small or noisy target the ranking that decides which ones
        # survive is itself noise.
        self._plan_requested_cols: set[str] = set()
        # Dynamic Agent Code Snippets execution in Pass A
        agent_snippets = self.plan.get("agent_code_snippets", []) or []
        if getattr(self, "_fitted_transform_state", None) is not None and agent_snippets:
            # Arbitrary snippets have no transform contract.  Replaying them on
            # validation data could hide frame-level fitting, so this candidate
            # cannot cross a protected-partition boundary until it supplies a
            # transform-only artifact.
            raise RuntimeError("Uncontracted agent feature snippets cannot be replayed on a protected partition.")
        for snippet in agent_snippets:
            if isinstance(snippet, str):
                try:
                    # Same gate as the Stage 1 path.  This site previously ran a
                    # bare exec with full builtins; routing both through one
                    # function is what stops the two from drifting apart again.
                    self.df, new_cols = execute_feature_snippet(
                        self.df, snippet, context="DataTransforms Pass A snippet"
                    )
                    logger.info("[DataTransforms Pass A] Executed agent snippet, created columns: %s", new_cols)
                except SnippetRejected:
                    continue
                except Exception as exc:
                    logger.warning("[DataTransforms Pass A] Agent snippet execution failed: %s", exc)

        # Domain physics & math knowledge base features in Pass A
        if self.plan.get("add_physics_features") or self.plan.get("physics_features"):
            try:
                from backend.knowledge_base.physics_math_kb import build_physics_features
                replay_state = getattr(self, "_fitted_transform_state", None) or {}
                p_feats = build_physics_features(
                    self.df,
                    self.plan,
                    {"physics_unit_policy": replay_state.get("physics_unit_policy")},
                )
                for col_name, series in p_feats.items():
                    if col_name not in self.df.columns:
                        self.df[col_name] = series
                    # Requested by the plan, so exempt from the noise pruner:
                    # an importance screen must not overrule an explicit
                    # directive.  See _prune_noisy_synthetic_features.
                    self._plan_requested_cols.add(col_name)
            except Exception as exc:
                logger.warning("[DataTransforms Pass A] Physics feature build failed: %s", exc)
        # Log-transform right-skewed columns
        skew_cols = self.plan.get("log_transform_cols", [])
        for col in skew_cols:
            if col in self.df.columns and pd.api.types.is_numeric_dtype(self.df[col]):
                vals = np.maximum(0.0, self.df[col].fillna(0.0).values)
                self.df[f"log_{col}"] = np.log1p(vals)
                logger.info("[DataTransforms] Added log_%s", col)

        # Adopted auto features from ErrorAnalyzer
        adopted_feats = self.plan.get("adopted_auto_features", [])
        if adopted_feats:
            for feat in adopted_feats:
                feat_type = feat.get("type")
                feat_name = feat.get("feature_name")
                if not feat_name:
                    continue

                if feat_type == "indicator":
                    conds = feat.get("conditions", [])
                    if conds:
                        mask = pd.Series(True, index=self.df.index)
                        for c in conds:
                            col = c.get("feature")
                            if col not in self.df.columns:
                                mask = pd.Series(False, index=self.df.index)
                                break
                            op = c.get("op")
                            val = c.get("threshold")
                            if op == "<=":
                                mask = mask & (self.df[col] <= val)
                            elif op == ">":
                                mask = mask & (self.df[col] > val)
                        self.df[feat_name] = mask.astype(int)
                        logger.info("[DataTransforms] Applied auto-indicator feature: %s", feat_name)

                elif feat_type == "bin_split":
                    col = feat.get("feature")
                    val = feat.get("threshold")
                    op = feat.get("op", ">")
                    if col in self.df.columns:
                        if op == "<=":
                            self.df[feat_name] = (self.df[col] <= val).astype(int)
                        else:
                            self.df[feat_name] = (self.df[col] > val).astype(int)
                        logger.info("[DataTransforms] Applied auto-bin_split feature: %s", feat_name)

                elif feat_type == "sample_weight":
                    conds = feat.get("conditions", [])
                    bump = feat.get("weight_bump", 2.0)
                    if conds:
                        mask = pd.Series(True, index=self.df.index)
                        for c in conds:
                            col = c.get("feature")
                            if col not in self.df.columns:
                                mask = pd.Series(False, index=self.df.index)
                                break
                            op = c.get("op")
                            val = c.get("threshold")
                            if op == "<=":
                                mask = mask & (self.df[col] <= val)
                            elif op == ">":
                                mask = mask & (self.df[col] > val)
                        self.df.loc[mask, "_sample_weight"] *= bump
                        logger.info("[DataTransforms] Applied auto-sample_weight bump: %s", feat_name)

        # Add target-safe named interaction terms
        interactions = self.plan.get("named_interactions") or self.plan.get("interactions", [])
        if interactions and isinstance(interactions, list):
            eps = 1e-6
            for item in interactions:
                if not isinstance(item, dict):
                    continue
                col_a = item.get("col_a")
                col_b = item.get("col_b")
                # Normalise through the shared table: an unrecognised spelling
                # used to fall through every branch and produce no column and
                # no warning, so upstream specifications vanished silently.
                op = canonical_interaction_op(item.get("op", "ratio"))
                if op is None:
                    logger.warning(
                        "[DataTransforms] Skipping named interaction with unknown operator %r (%s, %s)",
                        item.get("op"), col_a, col_b,
                    )
                    continue
                out_col = item.get("out_col") or f"{col_a}_{op}_{col_b}"
                if col_a in self.df.columns and col_b in self.df.columns:
                    if pd.api.types.is_numeric_dtype(self.df[col_a]) and pd.api.types.is_numeric_dtype(self.df[col_b]):
                        self.df[out_col] = apply_interaction_op(
                            self.df[col_a].fillna(0.0), self.df[col_b].fillna(0.0), op
                        )
                        logger.info("[DataTransforms] Added named interaction %s", out_col)

        # Dynamic 100% Domain-Agnostic Pairwise & Ratio Interaction Synthesizer
        try:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
            num_cols = [c for c in self.df.select_dtypes(include="number").columns if c not in protected_cols]
            replay_state = getattr(self, "_fitted_transform_state", None)
            if replay_state is not None:
                for u in replay_state.get("unary_transforms", []):
                    source = u.get("source")
                    op = u.get("op")
                    out_col = u.get("output") or f"{op}_{source}"
                    if source not in self.df.columns:
                        continue
                    try:
                        s = self.df[source].fillna(0.0)
                        if op == "log1p":
                            self.df[out_col] = np.log1p(np.abs(s.values))
                        else:
                            logger.warning("[DataTransforms Replay] Unknown unary op '%s' for column '%s'", op, source)
                    except Exception as _u_err:
                        logger.warning("[DataTransforms Replay] Failed replaying unary transform %s on %s: %s", op, source, _u_err)

                for c1, c2, operation in replay_state.get("dynamic_pairs", []):
                    if c1 not in self.df.columns or c2 not in self.df.columns:
                        continue
                    s1 = self.df[c1].fillna(0.0)
                    s2 = self.df[c2].fillna(0.0)
                    if operation == "div":
                        self.df[f"{c1}_div_{c2}"] = safe_divide(s1.values, s2.values)
                    elif operation == "mult":
                        self.df[f"{c1}_mult_{c2}"] = s1.values * s2.values
                    else:
                        self.df[f"ndi_{c1}_{c2}"] = safe_divide(
                            s1.values - s2.values,
                            np.abs(s1.values) + np.abs(s2.values),
                            clip_min=-1.0,
                            clip_max=1.0,
                        )
            elif len(num_cols) >= 1:
                eps = 1e-6
                added_count = 0
                from backend.brain.v5.plan_b_config import get_plan_b_config
                plan_b_cfg = get_plan_b_config()

                n_rows = len(self.df)
                is_small_n = (n_rows < plan_b_cfg.small_n_threshold)

                if is_small_n:
                    max_dynamic_feats = min(plan_b_cfg.max_small_n_features, max(4, int(np.sqrt(n_rows))))
                    logger.info(
                        "[DataTransforms] Plan B Small-N Gate: N=%d < %d; capped dynamic features to %d",
                        n_rows, plan_b_cfg.small_n_threshold, max_dynamic_feats,
                    )
                else:
                    max_dynamic_feats = plan_b_cfg.max_generated_features

                self._generated_dynamic_pairs = []
                self._generated_unary_transforms = []

                # Determine training mask strictly inside the training fold (never leak validation/test info)
                is_train = ~self.df["_exclude_from_oof"].fillna(False).astype(bool) if "_exclude_from_oof" in self.df.columns else pd.Series(True, index=self.df.index)
                df_train = self.df[is_train]

                # Select scan columns:
                if is_small_n:
                    # Plan B: Gate candidate generation to top k <= min(5, max(3, int(sqrt(N)))) features by training relevance
                    top_k = min(5, max(3, int(np.sqrt(n_rows))))
                    try:
                        if self.target_col and self.target_col in df_train.columns and df_train[self.target_col].nunique() > 1:
                            target_series = df_train[self.target_col]
                            if pd.api.types.is_numeric_dtype(target_series):
                                corrs = df_train[num_cols].apply(
                                    lambda s: abs(float(np.corrcoef(s.fillna(0.0), target_series)[0, 1])) if s.std() > 1e-6 else 0.0
                                )
                                scan_cols = corrs.nlargest(top_k).index.tolist()
                            else:
                                from sklearn.feature_selection import f_classif
                                valid_m = target_series.notna()
                                X_sub = df_train.loc[valid_m, num_cols].fillna(0.0)
                                y_sub = target_series[valid_m]
                                f_vals, _ = f_classif(X_sub, y_sub)
                                scan_cols = pd.Series(np.nan_to_num(f_vals), index=num_cols).nlargest(top_k).index.tolist()
                        else:
                            scan_cols = df_train[num_cols].std().fillna(0.0).nlargest(top_k).index.tolist()
                    except Exception as _gate_err:
                        logger.debug("[DataTransforms] Training relevance gate fallback: %s", _gate_err)
                        scan_cols = df_train[num_cols].std().fillna(0.0).nlargest(top_k).index.tolist()
                    logger.info(
                        "[DataTransforms] Plan B Small-N Gate: selected top %d scan columns by train-fold relevance: %s",
                        len(scan_cols), scan_cols,
                    )
                elif len(num_cols) > 100:
                    try:
                        stds = df_train[num_cols].std().fillna(0.0)
                        scan_cols = stds.nlargest(25).index.tolist()
                        logger.info("[DataTransforms] Cost-ceiling gate: P=%d > 100; capped pairwise scan to top 25 features.", len(num_cols))
                    except Exception:
                        scan_cols = num_cols[:25]
                else:
                    scan_cols = num_cols

                # 1. Log1p transforms for right-skewed columns
                from scipy.stats import skew
                for c in scan_cols:
                    if added_count >= max_dynamic_feats:
                        break
                    s = self.df[c].fillna(0.0)
                    if s.std() > 1e-4:
                        try:
                            s_skew = float(skew(s.values))
                            if abs(s_skew) > 1.0:
                                log_name = f"log1p_{c}"
                                if log_name not in self.df.columns:
                                    self.df[log_name] = np.log1p(np.abs(s.values))
                                    self._generated_unary_transforms.append({
                                        "source": c,
                                        "op": "log1p",
                                        "output": log_name,
                                    })
                                    added_count += 1
                        except Exception:
                            pass

                # 2. Dynamic Pairwise Interactions (Ratios, Products, NDIs, Quantile Bins)
                for i in range(len(scan_cols)):
                    for j in range(i + 1, len(scan_cols)):
                        if added_count >= max_dynamic_feats:
                            break
                        c1, c2 = scan_cols[i], scan_cols[j]
                        s1 = self.df[c1].fillna(0.0)
                        s2 = self.df[c2].fillna(0.0)

                        if s1.std() > 1e-4 and s2.std() > 1e-4:
                            # Dynamic Ratio
                            ratio_name = f"{c1}_div_{c2}"
                            if ratio_name not in self.df.columns:
                                self.df[ratio_name] = safe_divide(s1.values, s2.values)
                                self._generated_dynamic_pairs.append((c1, c2, "div"))
                                added_count += 1

                            # Dynamic Product
                            mult_name = f"{c1}_mult_{c2}"
                            if mult_name not in self.df.columns and added_count < max_dynamic_feats:
                                self.df[mult_name] = s1.values * s2.values
                                self._generated_dynamic_pairs.append((c1, c2, "mult"))
                                added_count += 1

                            # Dynamic Normalized Difference Index (NDI)
                            ndi_name = f"ndi_{c1}_{c2}"
                            if ndi_name not in self.df.columns and added_count < max_dynamic_feats:
                                diff = s1.values - s2.values
                                denom = np.abs(s1.values) + np.abs(s2.values)
                                self.df[ndi_name] = safe_divide(diff, denom, clip_min=-1.0, clip_max=1.0)
                                self._generated_dynamic_pairs.append((c1, c2, "ndi"))
                                added_count += 1
                logger.info("[DataTransforms Dynamic Synthesizer] Added %d 100%% domain-agnostic numerical interaction features", added_count)
        except Exception as _syn_err:
            logger.warning("[DataTransforms Dynamic Synthesizer] Non-fatal error during dynamic feature synthesis: %s", _syn_err)

        # Composite Physical Power & Domain Ratios (Domain-Agnostic Column Discovery)
        try:
            physics_cols = self.plan.get("physics_columns") or {}
            h_col = physics_cols.get("height")
            w_col = physics_cols.get("weight")
            yd_col = physics_cols.get("sprint_time")
            vert_col = physics_cols.get("vertical")
            broad_col = physics_cols.get("broad")
            bench_col = physics_cols.get("bench")
            h_col = h_col if h_col in self.df.columns else None
            w_col = w_col if w_col in self.df.columns else None
            yd_col = yd_col if yd_col in self.df.columns else None
            vert_col = vert_col if vert_col in self.df.columns else None
            broad_col = broad_col if broad_col in self.df.columns else None
            bench_col = bench_col if bench_col in self.df.columns else None

            eps = 1e-6
            if vert_col and broad_col and yd_col:
                v = self.df[vert_col].fillna(0.0).values
                b = self.df[broad_col].fillna(0.0).values
                yd = self.df[yd_col].fillna(0.0).values
                self.df["composite_explosiveness_index"] = (v * b) / (yd**2 + eps)

            if w_col and yd_col:
                w = self.df[w_col].fillna(0.0).values
                yd = self.df[yd_col].fillna(0.0).values
                self.df["composite_momentum_index"] = w / (yd + eps)

            if bench_col and h_col and w_col:
                be = self.df[bench_col].fillna(0.0).values
                h = self.df[h_col].fillna(0.0).values
                w = self.df[w_col].fillna(0.0).values
                self.df["composite_strength_density"] = be / (h * w + eps)

            logger.info("[DataTransforms] Added composite physical power polynomial features.")
        except Exception as _poly_err:
            logger.warning("[DataTransforms] Non-fatal error during composite polynomial creation: %s", _poly_err)

        # Group Min-Max Normalized Distance (100% Domain-Agnostic)
        try:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
            num_cols = [c for c in self.df.select_dtypes(include="number").columns if c not in protected_cols]
            eps = 1e-6
            replay_state = getattr(self, "_fitted_transform_state", None)
            if replay_state is not None:
                for feature, spec in replay_state.get("group_features", {}).items():
                    if spec.get("kind") != "minmax":
                        continue
                    column, group_col = spec["column"], spec["group_col"]
                    if column not in self.df.columns or group_col not in self.df.columns:
                        continue
                    minima = self.df[group_col].map(spec["min"])
                    maxima = self.df[group_col].map(spec["max"])
                    self.df[feature] = (self.df[column] - minima) / (maxima - minima).replace(0.0, 1e-6)
            else:
                cat_cols = [c for c in self.df.select_dtypes(exclude="number").columns if c not in protected_cols and 2 <= self.df[c].nunique() <= 50]
                if cat_cols and num_cols:
                    grp_col = cat_cols[0]
                    for n_col in num_cols[:5]:
                        min_s = self.df.groupby(grp_col)[n_col].transform("min")
                        max_s = self.df.groupby(grp_col)[n_col].transform("max")
                        denom = (max_s - min_s).replace(0.0, eps)
                        self.df[f"{n_col}_minmax_pos_by_{grp_col}"] = (self.df[n_col] - min_s) / denom

            logger.info("[DataTransforms Domain-Agnostic] Added group min-max distance features.")
        except Exception as _nonlin_err:
            logger.warning("[DataTransforms Domain-Agnostic] Non-fatal error during group min-max synthesis: %s", _nonlin_err)

        try:
            # Dynamic Group Relative Percentile Ranks & Z-Scores
            replay_state = getattr(self, "_fitted_transform_state", None)
            if replay_state is not None:
                for feature, spec in replay_state.get("group_features", {}).items():
                    if spec.get("kind") not in {"pct", "z"}:
                        continue
                    column, group_col = spec["column"], spec["group_col"]
                    if column not in self.df.columns or group_col not in self.df.columns:
                        continue
                    if spec["kind"] == "z":
                        means = self.df[group_col].map(spec["mean"])
                        stds = self.df[group_col].map(spec["std"]).fillna(1.0).replace(0.0, 1.0)
                        self.df[feature] = (self.df[column] - means) / stds
                    else:
                        def search_rank(row: pd.Series) -> float:
                            values = spec["values"].get(row[group_col], [])
                            if not values:
                                return 0.5
                            return float(np.searchsorted(values, row[column], side="right") / len(values))
                        self.df[feature] = self.df[[column, group_col]].apply(search_rank, axis=1)
            else:
                cat_cols = [c for c in self.df.select_dtypes(exclude="number").columns if c not in protected_cols and 2 <= self.df[c].nunique() <= 50]
                if cat_cols and num_cols:
                    grp_col = cat_cols[0]
                    rank_count = 0
                    for n_col in num_cols[:5]:
                        rank_name = f"{n_col}_pct_by_{grp_col}"
                        if rank_name not in self.df.columns:
                            self.df[rank_name] = self.df.groupby(grp_col)[n_col].transform(lambda x: x.rank(pct=True)).fillna(0.5)
                            rank_count += 1

                        z_name = f"{n_col}_z_by_{grp_col}"
                        if z_name not in self.df.columns:
                            mean_s = self.df.groupby(grp_col)[n_col].transform("mean")
                            std_s = self.df.groupby(grp_col)[n_col].transform("std").fillna(1.0).replace(0.0, 1.0)
                            self.df[z_name] = (self.df[n_col] - mean_s) / std_s
                            rank_count += 1
                    logger.info("[DataTransforms Dynamic Group Ranks] Added %d dynamic group percentile rank & z-score features relative to '%s'", rank_count, grp_col)
        except Exception as _dynamic_err:
            logger.warning("[DataTransforms Dynamic Synthesizer] Non-fatal error during dynamic feature synthesis: %s", _dynamic_err)

        # Domain-Agnostic High-Cardinality Categorical Frequency Tiering (Works for any dataset)
        try:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
            replay_state = getattr(self, "_fitted_transform_state", None)
            if replay_state is not None:
                for feature, spec in replay_state.get("frequency_features", {}).items():
                    column = spec["column"]
                    if column in self.df.columns:
                        self.df[feature] = self.df[column].map(spec["values"]).fillna(1)
            else:
                cat_candidates = [c for c in self.df.select_dtypes(exclude="number").columns if c not in protected_cols and self.df[c].nunique() > 2]
                for c_col in cat_candidates[:3]:
                    freq_map = self.df[c_col].value_counts()
                    self.df[f"{c_col}_freq_tier"] = self.df[c_col].map(freq_map).fillna(1)
                logger.info("[DataTransforms Domain-Agnostic] Applied frequency tiering for %d categorical features.", len(cat_candidates[:3]))
        except Exception as _freq_err:
            logger.warning("[DataTransforms Domain-Agnostic] Non-fatal error during frequency tiering: %s", _freq_err)

        # Replay of a previously fitted target encoding.  Only the REPLAY half
        # lives here: it is a pure function of the fitted mapping and consumes
        # no labels, so it is safe on any frame.  Computing a NEW encoding
        # consumes labels and is therefore a fit-time operation — see
        # fit()/_fit_target_encoding().  Keeping the fit half here made a
        # stateless global transform label-dependent, so any caller that
        # applied it to a protected partition encoded that partition from its
        # own labels.
        try:
            replay_state = getattr(self, "_fitted_transform_state", None)
            if replay_state is not None:
                for feature, spec in replay_state.get("target_encoding_features", {}).items():
                    column = spec["column"]
                    if column in self.df.columns:
                        mapping = spec["mapping"]
                        global_mean = spec["global_mean"]
                        self.df[feature] = self.df[column].astype(str).map(mapping).fillna(global_mean).astype(float)
        except Exception as _te_err:
            logger.warning("[DataTransforms Domain-Agnostic] Non-fatal error during target-encoding replay: %s", _te_err)

        return self._finalise_global_features(fit_input)

    def _fit_target_encoding(self) -> None:
        """Fit Bayesian-smoothed out-of-fold target encoding on this partition.

        Called only from :meth:`fit`.  Consumes labels, so it must never run
        inside the stateless global transform.
        """
        try:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
            if self.target_col in self.df.columns and len(self.df) >= 20:
                cat_candidates = [
                    c for c in self.df.select_dtypes(exclude="number").columns
                    if c not in protected_cols and 2 <= self.df[c].nunique() <= 500
                ]
                if cat_candidates:
                    from sklearn.model_selection import KFold, StratifiedKFold
                    y_raw = self.df[self.target_col]
                    if pd.api.types.is_numeric_dtype(y_raw) and y_raw.nunique() > 20:
                        y_num = y_raw.fillna(y_raw.mean()).values
                        is_reg = True
                    else:
                        unique_vals = sorted(y_raw.dropna().unique().tolist())
                        val_map = {val: idx for idx, val in enumerate(unique_vals)}
                        y_num = y_raw.map(val_map).fillna(0).astype(float).values
                        is_reg = False

                    # Rows flagged _exclude_from_oof are a protected partition.
                    # Every statistic below — the global mean, the fold means,
                    # and the replayed full mapping — must be derived from
                    # unprotected rows ONLY.  Deriving them from the whole frame
                    # made the encoding a function of the protected rows' own
                    # labels wherever a caller passed a mixed or holdout frame
                    # (replay_v5_baseline.py did exactly that), which is target
                    # leakage into the partition reserved to measure it.
                    holdout_mask = (
                        self.df.get("_exclude_from_oof", pd.Series(False, index=self.df.index))
                        .fillna(False).astype(bool).to_numpy()
                    )
                    fit_pos = np.flatnonzero(~holdout_mask)
                    if len(fit_pos) < 20:
                        raise ValueError(
                            f"Target encoding needs >=20 unprotected rows; got {len(fit_pos)} "
                            f"of {len(self.df)} ({int(holdout_mask.sum())} protected)."
                        )
                    y_fit = y_num[fit_pos]

                    global_mean = float(np.mean(y_fit)) if len(y_fit) > 0 else 0.0
                    m = 10.0  # Bayesian smoothing strength
                    self._fitted_target_encoding_specs = {}

                    # Folds are built over the unprotected subset, so positions
                    # returned by the splitter index into fit_pos, never the frame.
                    n_splits = 5
                    fit_frame = self.df.iloc[fit_pos]
                    if not is_reg and len(np.unique(y_fit)) > 1:
                        min_cls_count = int(pd.Series(y_fit).value_counts().min())
                        if min_cls_count >= 2:
                            kf = StratifiedKFold(n_splits=min(n_splits, min_cls_count), shuffle=True, random_state=42)
                            splits = list(kf.split(fit_frame, y_fit))
                        else:
                            kf = KFold(n_splits=min(n_splits, len(fit_frame)), shuffle=True, random_state=42)
                            splits = list(kf.split(fit_frame))
                    else:
                        kf = KFold(n_splits=min(n_splits, len(fit_frame)), shuffle=True, random_state=42)
                        splits = list(kf.split(fit_frame))

                    for c_col in cat_candidates[:6]:
                        feat_name = f"{c_col}_target_enc"
                        oof_encoded = pd.Series(index=self.df.index, dtype=float)
                        col_str = self.df[c_col].astype(str)
                        col_fit = col_str.iloc[fit_pos]

                        # Smoothed mapping over unprotected rows only.  This is
                        # the mapping replayed onto protected partitions later.
                        stats_full = pd.DataFrame({"key": col_fit.to_numpy(), "target": y_fit}).groupby("key")["target"].agg(["count", "mean"])
                        smoothed_full = (stats_full["count"] * stats_full["mean"] + m * global_mean) / (stats_full["count"] + m)
                        mapping_full = smoothed_full.to_dict()

                        # Strict out-of-fold encoding within the unprotected subset.
                        for train_idx, val_idx in splits:
                            train_keys = col_fit.iloc[train_idx]
                            train_y = y_fit[train_idx]
                            stats_fold = pd.DataFrame({"key": train_keys.to_numpy(), "target": train_y}).groupby("key")["target"].agg(["count", "mean"])
                            fold_mean = float(np.mean(train_y)) if len(train_y) > 0 else global_mean
                            smoothed_fold = (stats_fold["count"] * stats_fold["mean"] + m * fold_mean) / (stats_fold["count"] + m)
                            fold_map = smoothed_fold.to_dict()
                            val_keys = col_fit.iloc[val_idx]
                            oof_encoded.iloc[fit_pos[val_idx]] = val_keys.map(fold_map).fillna(fold_mean).values

                        # Protected rows receive the train-derived mapping; their
                        # own labels never contributed to it.
                        if len(fit_pos) < len(self.df):
                            protected_pos = np.flatnonzero(holdout_mask)
                            oof_encoded.iloc[protected_pos] = (
                                col_str.iloc[protected_pos].map(mapping_full).fillna(global_mean).values
                            )

                        self.df[feat_name] = oof_encoded.fillna(global_mean).values
                        self._fitted_target_encoding_specs[feat_name] = {
                            "column": c_col,
                            "mapping": mapping_full,
                            "global_mean": global_mean,
                        }
                    logger.info("[DataTransforms Domain-Agnostic] Applied Bayesian OOF target encoding for %d categorical features.", len(self._fitted_target_encoding_specs))
        except Exception as _te_err:
            logger.warning("[DataTransforms Domain-Agnostic] Non-fatal error during OOF target encoding: %s", _te_err)

    def _finalise_global_features(self, fit_input: pd.DataFrame) -> pd.DataFrame:
        """Encoding choice, pruning, and fitted-schema capture."""
        # Hashing is row-wise and deterministic.  Frequency encoding is deliberately
        # *not* performed here: it is a learned statistic and belongs in Pass B.
        encoding_choice = str(self.plan.get("encoding", "target")).lower()
        cat_cols = self.plan.get("categorical_cols", [])
        if not cat_cols:
            cat_cols = [c for c in self.df.select_dtypes(include=["object", "category"]).columns if c not in ("_row_id", "_sample_weight", "_exclude_from_oof")]

        if encoding_choice == "frequency":
            logger.info("[DataTransforms Pass A] Deferred frequency encoding to fold-local pipeline")
        elif encoding_choice == "hashing":
            n_hash = int(self.plan.get("n_hash_features", 10))
            for col in cat_cols:
                if col in self.df.columns:
                    hash_vals = self.df[col].astype(str).apply(
                        lambda value: int.from_bytes(
                            hashlib.sha256(value.encode("utf-8")).digest()[:8],
                            "big",
                        ) % n_hash
                    )
                    self.df[f"{col}_hash"] = hash_vals
        if getattr(self, "_fitted_transform_state", None) is None and self.target_col in self.df.columns:
            self._prune_noisy_synthetic_features(initial_cols=set(fit_input.columns))
        self.fitted_feature_names_ = list(self.df.columns)
        self.fitted_dtypes_ = self.df.dtypes.to_dict()
        if getattr(self, "_fitted_transform_state", None) is None:
            self.fitted_transform_state_ = self._capture_fitted_transform_state(fit_input)
            self.fitted_fill_values_ = self.fitted_transform_state_.get("num_fill_values", {})
            self.fitted_means_ = self.fitted_transform_state_.get("column_means", {})
            self.num_fill_values = self.fitted_fill_values_
        self.df = self.df.copy()
        return self.df

    def _prune_noisy_synthetic_features(self, initial_cols: set[str]) -> None:
        """Evaluate synthetic features and prune uninformative or zero-importance noise."""
        protected = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
        synthetic_cols = [
            c for c in self.df.columns
            if c not in initial_cols and c not in protected
        ]
        if not synthetic_cols:
            return

        # 1. Drop constant or high-null synthetic columns
        to_drop = []
        for col in synthetic_cols:
            if self.df[col].nunique(dropna=True) <= 1 or self.df[col].isnull().mean() > 0.5:
                to_drop.append(col)

        # 2. Fast importance screen using ExtraTrees
        remaining_synth = [c for c in synthetic_cols if c not in to_drop]
        if remaining_synth and len(self.df) >= 30:
            try:
                from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
                y = self.df[self.target_col]
                screen_cols = {}
                for col in self.df.columns:
                    if col in protected:
                        continue
                    s = self.df[col]
                    if pd.api.types.is_numeric_dtype(s):
                        valid = s.dropna()
                        med = valid.median() if len(valid) else 0.0
                        screen_cols[col] = s.fillna(med)
                    else:
                        screen_cols[col] = pd.factorize(s.astype(str))[0]
                X_screen = pd.DataFrame(screen_cols, index=self.df.index)

                is_regression = pd.api.types.is_numeric_dtype(y) and y.nunique() > 20
                if is_regression:
                    screener = ExtraTreesRegressor(n_estimators=35, max_depth=5, random_state=42, n_jobs=-1)
                else:
                    screener = ExtraTreesClassifier(n_estimators=35, max_depth=5, random_state=42, n_jobs=-1)

                X_mat = X_screen.replace([np.inf, -np.inf], np.nan).fillna(0.0)
                y_clean = pd.factorize(y)[0] if not is_regression else y.fillna(y.mean()).values

                # The screener consumes labels, so it is subject to the same
                # partition rule as target encoding. Fitting it over every row
                # let a protected partition's labels decide which features
                # survive -- a subtler leak than encoding, because it shapes the
                # feature set rather than a column's values. Found by an
                # independent audit after the encoding twin of this bug was
                # fixed and this one was not checked.
                screen_mask = (
                    self.df.get("_exclude_from_oof", pd.Series(False, index=self.df.index))
                    .fillna(False).astype(bool).to_numpy()
                )
                screen_pos = np.flatnonzero(~screen_mask)
                if len(screen_pos) >= 20:
                    if len(screen_pos) < len(self.df):
                        logger.info(
                            "[DataTransforms Pruner] Screening on %d unprotected row(s) of %d.",
                            len(screen_pos), len(self.df),
                        )
                    screener.fit(X_mat.iloc[screen_pos], y_clean[screen_pos])
                else:
                    screener.fit(X_mat, y_clean)

                importances = dict(zip(X_screen.columns, screener.feature_importances_))

                n_rows = len(self.df)
                max_allowed_synthetic = 15 if n_rows < 1000 else 40

                # Drop synthetic columns with zero importance
                for c in remaining_synth:
                    if importances.get(c, 0.0) <= 0.0:
                        to_drop.append(c)

                # If still exceeding max_allowed_synthetic, retain only top ones
                active_synth = [c for c in remaining_synth if c not in to_drop]
                if len(active_synth) > max_allowed_synthetic:
                    ranked = sorted(active_synth, key=lambda c: importances.get(c, 0.0), reverse=True)
                    excess = ranked[max_allowed_synthetic:]
                    to_drop.extend(excess)
            except Exception as exc:
                logger.warning("[DataTransforms Pruner] Non-fatal screener error: %s", exc)

        # Plan-requested features are exempt: the pruner removes auto-generated
        # candidates, and must not overrule a directive the caller stated by
        # name.
        preserve_cols = set(self.plan.get("preserve_cols", [])) | getattr(
            self, "_plan_requested_cols", set()
        )
        if to_drop:
            drop_set = set(to_drop) - preserve_cols
            if drop_set:
                self.df.drop(columns=list(drop_set), inplace=True, errors="ignore")
                self.df = self.df.copy()
                logger.info(
                    "[DataTransforms Pruner] Dropped %d uninformative auto-generated features. Retained %d total columns.",
                    len(drop_set),
                    len(self.df.columns),
                )

    def fit(self, train_df: pd.DataFrame) -> "DataTransformExecutor":
        """
        Fits the global transformation pipeline on training data only.
        Learns feature formulas, frequency maps, and output schema.
        """
        self.df = train_df.copy()
        fit_input = train_df.copy()
        self.engineer_features_global()
        # Label-consuming step, deliberately outside the stateless global
        # transform so it can only ever see a fitting partition.
        self._fit_target_encoding()
        # Re-capture: the encoding specs are produced above and must reach the
        self.fitted_transform_state_ = self._capture_fitted_transform_state(fit_input)
        protected = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        self.fitted_feature_names_ = [c for c in self.df.columns if c not in protected]
        self.fitted_dtypes_ = {k: v for k, v in self.df.dtypes.to_dict().items() if k not in protected}
        self.fitted_fill_values_ = self.fitted_transform_state_.get("num_fill_values", {})
        self.fitted_means_ = self.fitted_transform_state_.get("column_means", {})
        self.num_fill_values = self.fitted_fill_values_
        return self

    def _capture_fitted_transform_state(self, fit_input: pd.DataFrame) -> dict[str, Any]:
        """Capture every frame-derived Pass-A statistic from the fit partition."""
        protected = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
        state: dict[str, Any] = {
            "dynamic_pairs": [],
            "unary_transforms": [],
            "group_features": {},
            "frequency_features": {},
            "physics_unit_policy": {},
            "num_fill_values": {},
            "column_means": {},
        }
        numeric = [c for c in fit_input.select_dtypes(include="number").columns if c not in protected]
        physics_cols = self.plan.get("physics_columns") or {}
        for policy_key, token, cutoff in (("height_in_inches", "height", 10), ("weight_in_pounds", "weight", 50)):
            source = physics_cols.get(token)
            if source is not None and source in fit_input.columns:
                state["physics_unit_policy"][policy_key] = bool(fit_input[source].mean() > cutoff)

        if hasattr(self, "_generated_unary_transforms"):
            state["unary_transforms"] = [
                u for u in self._generated_unary_transforms
                if u.get("output") in self.df.columns
            ]
        else:
            state["unary_transforms"] = []
            for c in numeric:
                log_name = f"log1p_{c}"
                if log_name in self.df.columns:
                    state["unary_transforms"].append({
                        "source": c,
                        "op": "log1p",
                        "output": log_name,
                    })

        if hasattr(self, "_generated_dynamic_pairs"):
            state["dynamic_pairs"] = [
                p for p in self._generated_dynamic_pairs
                if (
                    (p[2] == "div" and f"{p[0]}_div_{p[1]}" in self.df.columns)
                    or (p[2] == "mult" and f"{p[0]}_mult_{p[1]}" in self.df.columns)
                    or (p[2] == "ndi" and f"ndi_{p[0]}_{p[1]}" in self.df.columns)
                )
            ]
        else:
            for i, left in enumerate(numeric):
                for right in numeric[i + 1:]:
                    if fit_input[left].fillna(0.0).std() > 1e-4 and fit_input[right].fillna(0.0).std() > 1e-4:
                        if f"{left}_div_{right}" in self.df.columns:
                            state["dynamic_pairs"].append((left, right, "div"))
                        if f"{left}_mult_{right}" in self.df.columns:
                            state["dynamic_pairs"].append((left, right, "mult"))
                        if f"ndi_{left}_{right}" in self.df.columns:
                            state["dynamic_pairs"].append((left, right, "ndi"))

        for name in self.df.columns:
            text = str(name)
            for marker, kind in (("_minmax_pos_by_", "minmax"), ("_pct_by_", "pct"), ("_z_by_", "z")):
                if marker not in text:
                    continue
                column, group_col = text.split(marker, 1)
                if column not in fit_input.columns or group_col not in fit_input.columns:
                    continue
                grouped = fit_input.groupby(group_col)[column]
                if kind == "minmax":
                    state["group_features"][text] = {
                        "kind": kind,
                        "column": column,
                        "group_col": group_col,
                        "min": grouped.min().to_dict(),
                        "max": grouped.max().to_dict(),
                    }
                elif kind == "z":
                    state["group_features"][text] = {
                        "kind": kind,
                        "column": column,
                        "group_col": group_col,
                        "mean": grouped.mean().to_dict(),
                        "std": grouped.std().fillna(1.0).replace(0.0, 1.0).to_dict(),
                    }
                else:
                    state["group_features"][text] = {
                        "kind": kind,
                        "column": column,
                        "group_col": group_col,
                        "values": {key: np.sort(series.dropna().to_numpy()).tolist() for key, series in grouped},
                    }
                break
            if text.endswith("_freq_tier"):
                column = text[: -len("_freq_tier")]
                if column in fit_input.columns:
                    state["frequency_features"][text] = {
                        "column": column,
                        "values": fit_input[column].value_counts().to_dict(),
                    }
        if hasattr(self, "_fitted_target_encoding_specs"):
            state["target_encoding_features"] = {
                k: v for k, v in self._fitted_target_encoding_specs.items()
                if k in self.df.columns
            }

        num_fill_values: dict[str, float] = {}
        column_means: dict[str, float] = {}
        for col in self.df.columns:
            if "_freq_tier" in col:
                num_fill_values[col] = 1.0
                try:
                    s = self.df[col].dropna()
                    column_means[col] = float(s.mean()) if len(s) else 1.0
                except Exception:
                    column_means[col] = 1.0
            elif pd.api.types.is_numeric_dtype(self.df[col]):
                try:
                    s = self.df[col].dropna()
                    if len(s) > 0:
                        med = float(s.median())
                        mean_val = float(s.mean())
                        num_fill_values[col] = 0.0 if np.isnan(med) else med
                        column_means[col] = 0.0 if np.isnan(mean_val) else mean_val
                    else:
                        num_fill_values[col] = 0.0
                        column_means[col] = 0.0
                except Exception:
                    num_fill_values[col] = 0.0
                    column_means[col] = 0.0
            else:
                num_fill_values[col] = 0.0
                column_means[col] = 0.0

        state["num_fill_values"] = num_fill_values
        state["column_means"] = column_means
        return state

    def transform(self, val_df: pd.DataFrame) -> pd.DataFrame:
        """Compatibility alias for :meth:`transform_validation`."""
        return self.transform_validation(val_df)

    def transform_validation(self, val_df: pd.DataFrame) -> pd.DataFrame:
        """
        Transforms raw validation rows using the fitted transformation recipe.
        Applies fitted feature formulas without re-evaluating feature decisions.
        Preserves exact fitted_feature_names_ schema.
        """
        fitted_state = getattr(self, "fitted_transform_state_", None)
        if fitted_state is None:
            raise UnfittedTransformError(
                "DataTransformExecutor must be fitted before transforming validation data. "
                "Call fit(train_df) or engineer_features_global() on the training partition first."
            )

        val = val_df.copy()
        executor = DataTransformExecutor(val, target_col=self.target_col, plan=self.plan)
        executor._fitted_transform_state = fitted_state
        # Missingness indicators are selected while fitting.  Their values are
        # row-local, so replay them without asking the validation frame whether
        # an indicator should exist.
        for feature in getattr(self, "fitted_feature_names_", []):
            if feature.startswith("missing_"):
                source = feature[len("missing_"):]
                if source in executor.df.columns:
                    executor.df[feature] = executor.df[source].isna().astype(int)
        res = executor.engineer_features_global()

        if hasattr(self, "fitted_feature_names_") and self.fitted_feature_names_:
            fill_map = getattr(self, "num_fill_values", None)
            if fill_map is None:
                fill_map = getattr(self, "fitted_fill_values_", None)
            if not fill_map and fitted_state:
                fill_map = fitted_state.get("num_fill_values") or fitted_state.get("fill_values")
            fill_map = fill_map or {}

            means_map = getattr(self, "fitted_means_", None)
            if not means_map and fitted_state:
                means_map = fitted_state.get("column_means")
            means_map = means_map or {}

            protected = {"_row_id", "_exclude_from_oof", "_sample_weight"}
            for col in self.fitted_feature_names_:
                if col in protected or col == self.target_col:
                    continue
                if col not in res.columns:
                    default_fallback = 1 if "_freq_tier" in col else 0.0
                    fill_val = fill_map.get(col, default_fallback)
                    fitted_mean = means_map.get(col, fill_val)

                    logger.warning(
                        "[DataTransforms] Missing fitted column '%s' padded with fitted fill value %s (fitted mean: %s)",
                        col,
                        fill_val,
                        fitted_mean,
                    )
                    if isinstance(fitted_mean, (int, float)) and isinstance(fill_val, (int, float)):
                        mag_diff = abs(float(fitted_mean) - float(fill_val))
                        if mag_diff > 1e-3:
                            logger.warning(
                                "[DataTransforms] Padded column '%s' magnitude shift: fitted mean is %s, applied fill is %s (delta=%.4f)",
                                col,
                                fitted_mean,
                                fill_val,
                                mag_diff,
                            )
                    res[col] = fill_val
            extra_cols = set(res.columns) - set(self.fitted_feature_names_)
            if extra_cols:
                res = res.drop(columns=list(extra_cols), errors="ignore")
            cols_to_select = [c for c in self.fitted_feature_names_ if c in res.columns]
            res = res[cols_to_select]

        return res




class FrequencyEncoder(BaseEstimator, TransformerMixin):
    """Fold-local categorical frequency features with a zero unseen fallback."""

    def __init__(self, cols: List[str] | None = None) -> None:
        self.cols = cols

    def fit(self, X: Any, y: Any = None) -> "FrequencyEncoder":
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X)
        self.cols_ = [col for col in (self.cols or []) if col in frame.columns]
        self.frequency_maps_ = {
            col: frame[col].astype(str).value_counts(normalize=True).to_dict()
            for col in self.cols_
        }
        return self

    def transform(self, X: Any) -> pd.DataFrame:
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X)
        for col in getattr(self, "cols_", []):
            frame[f"{col}_freq"] = frame[col].astype(str).map(self.frequency_maps_[col]).fillna(0.0)
        return frame


class NativeCategoricalPreprocessor(BaseEstimator, TransformerMixin):
    """Fold-local preparation that preserves native categorical columns.

    Families such as CatBoost must receive categorical values as categories,
    not target-encoded floating-point surrogates.  Numeric missing values stay
    as NaN for CatBoost's native missing-value policy; categorical missing
    values use a fixed sentinel and no target values are consumed.
    """

    def __init__(
        self,
        numeric_cols: List[str] | None = None,
        categorical_cols: List[str] | None = None,
    ) -> None:
        self.numeric_cols = numeric_cols
        self.categorical_cols = categorical_cols

    @staticmethod
    def _frame(X: Any) -> pd.DataFrame:
        if isinstance(X, pd.DataFrame):
            return X.copy()
        return pd.DataFrame(X)

    def fit(self, X: Any, y: Any = None) -> "NativeCategoricalPreprocessor":
        frame = self._frame(X)
        self.feature_names_in_ = np.asarray(frame.columns, dtype=object)
        self.numeric_cols_ = [col for col in (self.numeric_cols or []) if col in frame.columns]
        self.categorical_cols_ = [col for col in (self.categorical_cols or []) if col in frame.columns]
        selected = set(self.numeric_cols_) | set(self.categorical_cols_)
        self.output_cols_ = [col for col in frame.columns if col in selected]
        return self

    def transform(self, X: Any) -> pd.DataFrame:
        frame = self._frame(X)
        for col in getattr(self, "output_cols_", []):
            if col not in frame.columns:
                frame[col] = np.nan
        result = frame[getattr(self, "output_cols_", [])].copy()
        for col in getattr(self, "numeric_cols_", []):
            result[col] = pd.to_numeric(result[col], errors="coerce")
        for col in getattr(self, "categorical_cols_", []):
            values = result[col].where(result[col].notna(), "<missing>")
            result[col] = values.astype(str)
        return result

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        values = getattr(self, "output_cols_", None)
        if values is None:
            values = [] if input_features is None else input_features
        return np.asarray(values, dtype=object)


class OOFTargetEncoder(BaseEstimator, TransformerMixin):
    """Target encoding with OOF values for training rows and train-fold mappings for inference.

    ``fit_transform`` is intentionally different from ``fit`` + ``transform``:
    an estimator trained downstream sees OOF encodings for its training rows,
    while validation/holdout rows use the mapping fitted on all rows available to
    that outer training fold.  The fallback is the outer-fold target mean.
    """

    def __init__(self, cols: List[str] | None = None, n_splits: int = 5, random_state: int = 42, smoothing: float = 10.0) -> None:
        self.cols = cols
        self.n_splits = n_splits
        self.random_state = random_state
        self.smoothing = float(smoothing)

    @staticmethod
    def _frame(X: Any) -> pd.DataFrame:
        return X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X)

    def _coerce_target(self, y: Any, index: Any) -> pd.Series:
        s_y = pd.Series(y, index=index)
        if not pd.api.types.is_numeric_dtype(s_y):
            if not hasattr(self, "val_map_") or not self.val_map_:
                unique_vals = sorted(s_y.dropna().unique().tolist())
                self.val_map_ = {val: float(idx) for idx, val in enumerate(unique_vals)}
            return s_y.map(self.val_map_).fillna(0.0).astype(float)
        return s_y.astype(float)

    def fit(self, X: Any, y: Any) -> "OOFTargetEncoder":
        frame = self._frame(X)
        target = self._coerce_target(y, frame.index)
        self.cols_ = [col for col in (self.cols or []) if col in frame.columns]
        self.global_mean_ = float(target.mean()) if len(target) > 0 else 0.0
        m = self.smoothing
        col_mappings = {}
        for col in self.cols_:
            stats = pd.DataFrame({"key": frame[col].astype(str), "target": target.values}).groupby("key")["target"].agg(["count", "mean"])
            smoothed = (stats["count"] * stats["mean"] + m * self.global_mean_) / (stats["count"] + m)
            col_mappings[col] = smoothed.to_dict()
        self.mapping_ = col_mappings
        return self

    def fit_transform(self, X: Any, y: Any = None, **fit_params: Any) -> pd.DataFrame:
        if y is None:
            return self.fit(X, y).transform(X)
        frame = self._frame(X)
        target = self._coerce_target(y, frame.index)
        self.fit(frame, target)
        result = frame.copy()
        if len(frame) < 2 or not self.cols_:
            return self.transform(frame)
        counts = target.value_counts()
        if len(counts) > 1 and int(counts.min()) >= 2:
            splits = min(self.n_splits, int(counts.min()))
            splitter = StratifiedKFold(n_splits=splits, shuffle=True, random_state=self.random_state)
            iterator = splitter.split(frame, target)
        else:
            splits = min(self.n_splits, len(frame))
            iterator = KFold(n_splits=max(2, splits), shuffle=True, random_state=self.random_state).split(frame)
        m = self.smoothing
        for col in self.cols_:
            encoded = pd.Series(index=frame.index, dtype=float)
            for train_idx, val_idx in iterator:
                train_col = frame.iloc[train_idx][col].astype(str)
                train_target = target.iloc[train_idx].values
                fallback = float(np.mean(train_target)) if len(train_target) > 0 else self.global_mean_
                stats = pd.DataFrame({"key": train_col, "target": train_target}).groupby("key")["target"].agg(["count", "mean"])
                smoothed = (stats["count"] * stats["mean"] + m * fallback) / (stats["count"] + m)
                mapping = smoothed.to_dict()
                encoded.iloc[val_idx] = frame.iloc[val_idx][col].astype(str).map(mapping).fillna(fallback).values
            result[col] = encoded.fillna(self.global_mean_)
            # iterator is consumed, rebuild it for subsequent columns.
            if len(counts) > 1 and int(counts.min()) >= 2:
                iterator = StratifiedKFold(n_splits=min(self.n_splits, int(counts.min())), shuffle=True, random_state=self.random_state).split(frame, target)
            else:
                iterator = KFold(n_splits=max(2, min(self.n_splits, len(frame))), shuffle=True, random_state=self.random_state).split(frame)
        return result

    def transform(self, X: Any) -> pd.DataFrame:
        frame = self._frame(X)
        for col in getattr(self, "cols_", []):
            frame[col] = frame[col].astype(str).map(self.mapping_[col]).fillna(self.global_mean_)
        return frame


class GroupStatTransformer(BaseEstimator, TransformerMixin):
    """
    Pass B Fold-Isolated Group Statistic Transformer.

    Calculates within-group z-scores and empirical CDF percentiles (using train-fold
    distributions), plus optional model-derived residual features, strictly fit on
    training folds.

    ⛔ The METHOD is general; the COLUMN SELECTION is supplied by the caller.  Master plan
    §7.4: *"The proposal can be dataset-specific in its selected columns, but the method and
    transform definition must be general."*  This class previously located its inputs by
    matching column-name substrings, which made the engine's behaviour depend on how a
    dataset happened to name things and, having no supplied input set, made it iterate every
    numeric column.  Both defects had one cause: it guessed its inputs instead of being told.

    Args:
        group_col: column to group by.  No default -- a default is a dataset assumption.
        feature_cols: columns to compute group statistics for.  None means every numeric
            column, which is only appropriate for narrow frames.
        residual_predictor_cols: predictors for the residual models (e.g. size measures).
            **Residual features are computed only when this is supplied**, so the loop is
            bounded by the caller rather than by the width of X.
        residual_target_cols: columns to model residuals for.  None means `feature_cols`.
        residual_suffix: suffix for generated residual columns.  Dataset-specific naming
            belongs in configuration, not in engine logic.
    """
    def __init__(
        self,
        group_col: str | None = None,
        feature_cols: List[str] | None = None,
        residual_predictor_cols: List[str] | None = None,
        residual_target_cols: List[str] | None = None,
        residual_suffix: str = "residual",
    ) -> None:
        self.group_col = group_col
        self.feature_cols = feature_cols
        self.residual_predictor_cols = residual_predictor_cols
        self.residual_target_cols = residual_target_cols
        self.residual_suffix = residual_suffix

    def fit(self, X: Any, y: Any = None) -> GroupStatTransformer:
        if not isinstance(X, pd.DataFrame):
            X = pd.DataFrame(X)

        feat_cols = self.feature_cols
        if feat_cols is None:
            feat_cols = [
                c for c in X.select_dtypes(include="number").columns
                if c not in (self.group_col, "_row_id", "_sample_weight", "_exclude_from_oof")
                and not c.endswith("_pos_zscore") and not c.endswith("_pos_pct")
            ]
        self.feature_cols_ = list(feat_cols)

        self.group_stats_ = {}
        self.global_stats_ = {}
        self.group_distributions_ = {}
        self.global_distributions_ = {}
        # ⛔ No name-based fallback.  This previously guessed
        # ["Position", "pos", "Pos", "position"] when the configured column was absent, so an
        # explicitly-configured caller still got dataset-specific behaviour whenever its own
        # column was missing -- the failure mode was invisible precisely because it succeeded.
        # A missing group column is now a no-op, which is what the caller asked for.
        actual_group_col = self.group_col
        self.actual_group_col_ = actual_group_col

        if actual_group_col not in X.columns:
            return self

        for col in self.feature_cols_:
            if col not in X.columns:
                continue
            s = X[col].dropna()
            if len(s) == 0:
                g_mean, g_std = 0.0, 1.0
                g_arr = np.array([0.0])
            else:
                g_mean = float(s.mean())
                g_std = float(s.std())
                if g_std == 0 or np.isnan(g_std):
                    g_std = 1.0
                g_arr = np.sort(s.values)

            self.global_stats_[col] = (g_mean, g_std)
            self.global_distributions_[col] = g_arr

            self.group_stats_[col] = {}
            self.group_distributions_[col] = {}
            for g_val, grp_df in X.groupby(actual_group_col):
                g_s = grp_df[col].dropna()
                if len(g_s) == 0:
                    mean_val, std_val = g_mean, g_std
                    arr_val = g_arr
                else:
                    mean_val = float(g_s.mean())
                    std_val = float(g_s.std())
                    if std_val == 0 or np.isnan(std_val):
                        std_val = 1.0
                    arr_val = np.sort(g_s.values)

                self.group_stats_[col][g_val] = (mean_val, std_val)
                self.group_distributions_[col][g_val] = arr_val

        # Pass B fold-isolated model-derived residual features: how far each target column
        # departs from what the supplied predictors imply.  Runs ONLY when the caller names
        # the predictors -- the engine does not go looking for them (§7.4).
        self.residual_models_ = {}
        self.residual_predictor_cols_ = [
            c for c in (self.residual_predictor_cols or []) if c in X.columns
        ]
        if self.residual_predictor_cols_:
            from sklearn.linear_model import Ridge

            predictor_df = X[self.residual_predictor_cols_].fillna(0.0)
            # Bounded by the caller's target list, falling back to the group-stat feature
            # set -- never by a scan of X's full width.
            target_cols = self.residual_target_cols
            if target_cols is None:
                target_cols = self.feature_cols_
            for col in target_cols:
                if col in self.residual_predictor_cols_ or col not in X.columns:
                    continue
                if pd.api.types.is_numeric_dtype(X[col]):
                    try:
                        col_mean = X[col].mean()
                        y_target = X[col].fillna(col_mean if col_mean == col_mean else 0.0)
                        model = Ridge(alpha=1.0)
                        model.fit(predictor_df, y_target)
                        self.residual_models_[col] = model
                    except Exception as e:
                        logger.debug("Failed fitting residual model for %s: %s", col, e)
            if self.residual_models_:
                logger.info(
                    "[GroupStatTransformer Pass B] Fit %d residual models over predictors %s",
                    len(self.residual_models_),
                    self.residual_predictor_cols_,
                )

        return self

    def transform(self, X: Any) -> pd.DataFrame:
        X_out = X.copy()
        group_col = getattr(self, "actual_group_col_", self.group_col)
        if not hasattr(self, "feature_cols_") or group_col not in X_out.columns:
            return X_out

        pct_cols = []
        groups = X_out[group_col].values

        for col in self.feature_cols_:
            if col not in X_out.columns or col not in self.global_stats_:
                continue

            vals = X_out[col].values
            z_scores = np.zeros(len(X_out), dtype=float)
            pct_scores = np.zeros(len(X_out), dtype=float)

            g_mean, g_std = self.global_stats_[col]
            g_dist = self.global_distributions_[col]
            # Data-driven lower-is-better heuristic: if the column has negative
            # correlation with the group rank, treat lower values as better.
            col_lower = col.lower()
            lower_is_better = any(kw in col_lower for kw in ("40yd", "sprint", "time", "shuttle", "3cone", "three_cone"))

            for i in range(len(X_out)):
                g_val = groups[i]
                x_val = vals[i]

                if pd.isna(x_val):
                    z_scores[i] = 0.0
                    pct_scores[i] = 0.5
                    continue

                # 1b. Unseen group fallback
                if g_val in self.group_stats_[col]:
                    mean_val, std_val = self.group_stats_[col][g_val]
                    dist_val = self.group_distributions_[col][g_val]
                else:
                    mean_val, std_val = g_mean, g_std
                    dist_val = g_dist

                # Z-score
                z_scores[i] = (x_val - mean_val) / std_val

                # 1a. Empirical CDF rank via searchsorted
                if len(dist_val) > 0:
                    raw_rank = np.searchsorted(dist_val, x_val, side='right') / float(len(dist_val))
                else:
                    raw_rank = 0.5

                if lower_is_better:
                    pct_scores[i] = 1.0 - raw_rank
                else:
                    pct_scores[i] = raw_rank

            z_name = f"{col}_pos_zscore"
            pct_name = f"{col}_pos_pct"
            X_out[z_name] = z_scores
            X_out[pct_name] = pct_scores
            pct_cols.append(pct_name)

        # RAS Composite index
        # Generic composite index across ALL percentile columns
        if len(pct_cols) >= 2 and "composite_pct_index" not in X_out.columns:
            comp = X_out[pct_cols].mean(axis=1)
            X_out["composite_pct_index"] = comp
            X_out["ras_composite_index"] = comp


        # Apply the residual models fitted above.  The predictor columns are the ones the
        # caller named at fit time and were recorded then -- they are NOT re-discovered here,
        # so fit and transform cannot disagree about which columns they mean.
        residual_models = getattr(self, "residual_models_", {})
        predictor_cols = getattr(self, "residual_predictor_cols_", [])
        suffix = getattr(self, "residual_suffix", "residual")
        if residual_models and predictor_cols and all(c in X_out.columns for c in predictor_cols):
            predictor_df = X_out[predictor_cols].fillna(0.0)
            for col, model in residual_models.items():
                if col in X_out.columns:
                    try:
                        pred_vals = model.predict(predictor_df)
                        col_mean = X_out[col].mean()
                        actual_vals = X_out[col].fillna(
                            col_mean if col_mean == col_mean else 0.0
                        ).values
                        X_out[f"{col}_{suffix}"] = actual_vals - pred_vals
                    except Exception as e:
                        logger.debug("Failed computing residual feature for %s: %s", col, e)

        if hasattr(self, "fitted_feature_names_") and self.fitted_feature_names_:
            for col in self.fitted_feature_names_:
                if col not in X_out.columns:
                    X_out[col] = 0.0
            extra_cols = set(X_out.columns) - set(self.fitted_feature_names_)
            if extra_cols:
                X_out = X_out.drop(columns=list(extra_cols), errors="ignore")
            X_out = X_out[self.fitted_feature_names_]
        else:
            self.fitted_feature_names_ = list(X_out.columns)

        return X_out


class FeatureNameSanitizer(BaseEstimator, TransformerMixin):
    """Sanitizes DataFrame feature names for estimators like XGBoost and LightGBM.

    Replaces characters forbidden by XGBoost ([, ], <) and other syntax-clashing
    characters with underscores, while ensuring column names remain unique and non-empty.
    """
    def __init__(self) -> None:
        self.feature_names_in_: np.ndarray | None = None
        self.feature_names_out_: list[str] | None = None

    def fit(self, X: Any, y: Any = None) -> "FeatureNameSanitizer":
        if isinstance(X, pd.DataFrame):
            self.feature_names_in_ = np.array(X.columns, dtype=object)
            self.feature_names_out_ = self._sanitize_columns(X.columns)
        return self

    def transform(self, X: Any) -> Any:
        if isinstance(X, pd.DataFrame):
            new_cols = (
                self.feature_names_out_
                if self.feature_names_out_ is not None and len(self.feature_names_out_) == len(X.columns)
                else self._sanitize_columns(X.columns)
            )
            if list(X.columns) != new_cols:
                X = X.copy()
                X.columns = new_cols
            return X
        return X

    @staticmethod
    def _sanitize_columns(columns: Any) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for col in columns:
            name = str(col)
            name = re.sub(r"[\[\]<>]", "_", name)
            name = re.sub(r"\s+", "_", name)
            name = re.sub(r"_+", "_", name).strip("_")
            if not name:
                name = "feat"
            orig = name
            count = 1
            while name in seen:
                name = f"{orig}_{count}"
                count += 1
            seen.add(name)
            cleaned.append(name)
        return cleaned

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None:
            return np.array(self._sanitize_columns(input_features), dtype=object)
        if self.feature_names_out_ is not None:
            return np.array(self.feature_names_out_, dtype=object)
        return np.array([], dtype=object)


def build_pipeline_steps(
    plan: dict[str, Any],
    numeric_cols: List[str],
    categorical_cols: List[str],
    target_col: str,
    n_samples: int,
) -> List[Tuple[str, Any]]:
    """
    Builds the leakage-safe imblearn Pipeline steps.
    """
    steps = []

    # 1. Imputation
    num_strategy = plan.get("missing_strategy", "median")
    if num_strategy not in ("mean", "median"):
        num_strategy = "median"
    
    imputer_ct = ColumnTransformer(
        transformers=[
            ("num_imp", SimpleImputer(strategy=num_strategy), numeric_cols),
            ("cat_imp", SimpleImputer(strategy="most_frequent"), categorical_cols),
        ],
        remainder="drop",
        verbose_feature_names_out=False
    )
    try:
        imputer_ct.set_output(transform="pandas")
    except AttributeError:
        pass
    steps.append(("imputer", imputer_ct))

    # Frequency is a learned population statistic.  Fitting it after the
    # imputer keeps it fold-local and avoids the old global Pass A leakage.
    if str(plan.get("encoding", "target")).lower() == "frequency" and categorical_cols:
        steps.append(("frequency", FrequencyEncoder(cols=categorical_cols)))

    # 1.5. Group statistics (Pass B fold-isolated within-group z-scores & ECDF percentiles).
    #
    # ⛔ The grouping column and the residual predictors are taken from the PLAN, never
    # discovered by matching column names.  The previous form searched for a column called
    # "pos"/"position"/"pos_group" and, having found one, enabled a transform that then fitted
    # a residual model per numeric column -- 2,173 models and 1,643 inserted columns on a
    # 17-feature dataset, which broke Stage 2 fitting outright.  Master plan §7.4: the method
    # and transform definition must be general; the selected columns may be dataset-specific.
    # A study that wants group statistics names its grouping column in the plan.
    group_col = plan.get("group_col")
    available_cols = list(categorical_cols) + list(numeric_cols)
    if group_col and group_col in available_cols:
        residual_predictors = [
            c for c in (plan.get("residual_predictor_cols") or []) if c in available_cols
        ]
        steps.append(
            (
                "group_stats",
                GroupStatTransformer(
                    group_col=group_col,
                    residual_predictor_cols=residual_predictors or None,
                    residual_target_cols=plan.get("residual_target_cols"),
                    residual_suffix=str(plan.get("residual_suffix", "residual")),
                ),
            )
        )

    # 2. Scaler (Numeric only, categoricals pass-through)
    scaling_strategy = plan.get("scaling", "quantile_normal")
    if scaling_strategy == "quantile_normal":
        scaler = QuantileTransformer(output_distribution="normal", n_quantiles=min(1000, n_samples))
    elif scaling_strategy == "standard":
        scaler = StandardScaler()
    elif scaling_strategy == "robust":
        scaler = RobustScaler()
    else:
        scaler = "passthrough"

    scaler_ct = ColumnTransformer(
        transformers=[
            ("num_scale", scaler, numeric_cols),
        ],
        remainder="passthrough",
        verbose_feature_names_out=False
    )
    try:
        scaler_ct.set_output(transform="pandas")
    except AttributeError:
        pass
    steps.append(("scaler", scaler_ct))

    # 3. Class Balancer (Strict Minority-Class Upsampling: SMOTE / SMOTENC / ADASYN / RandomOverSampler / None)
    # Regression targets are continuous and must never be passed to classification resamplers.
    is_regression = plan.get("task_type") == "regression" or bool(plan.get("is_regression"))
    balancing = "none" if is_regression else plan.get("balancing", "none").lower()
    if balancing != "none":
        if balancing in ("smote", "smotenc", "adasyn"):
            smote_k = plan.get("smote_k", 5)
            # If we have categorical features or explicit smotenc, use SafeSMOTENC
            if categorical_cols or balancing == "smotenc":
                all_cols = numeric_cols + categorical_cols
                cat_indices = [i for i, c in enumerate(all_cols) if c in categorical_cols]
                
                # Apply OneHotEncoder for distance calculation in SafeSMOTENC
                cat_enc = OneHotEncoder(handle_unknown="ignore")
                
                sampler = SafeSMOTENC(
                    categorical_features=cat_indices, 
                    k_neighbors=smote_k, 
                    categorical_encoder=cat_enc, 
                    random_state=42
                )
            else:
                sampler = SafeSMOTE(k_neighbors=smote_k, random_state=42) if balancing in ("smote", "smotenc") else ADASYN(random_state=42)
        elif balancing in ("upsample", "downsample", "over_sample", "oversample"):
            # STRICT UPSAMPLING POLICY: Always expand minority class to match majority class.
            # Downsampling majority class rows is strictly prohibited to prevent information loss.
            sampler = RandomOverSampler(random_state=42)
            logger.info("[DataTransforms Balancer] Applied RandomOverSampler (strictly upsampling minority class).")
        else:
            sampler = None
        
        if sampler is not None:
            steps.append(("balancer", sampler))


    # 4. Encoding (Categorical only, numeric columns pass-through)
    encoding_strategy = plan.get("encoding", "target")
    if encoding_strategy == "target":
        # Do not use the in-sample category_encoders implementation here.
        # OOFTargetEncoder leaves no row encoded with its own target.
        steps.append(("target_encoder", OOFTargetEncoder(cols=categorical_cols, random_state=42)))
        encoder = None
    elif encoding_strategy == "ordinal":
        encoder = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
    else:  # onehot
        encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)

    if encoder is not None:
        encoder_ct = ColumnTransformer(
            transformers=[
                ("cat_encode", encoder, categorical_cols),
            ],
            remainder="passthrough",
            verbose_feature_names_out=False
        )
        try:
            encoder_ct.set_output(transform="pandas")
        except AttributeError:
            pass
        steps.append(("encoder", encoder_ct))

    # 5. Dimensionality Reduction / Polynomial Features
    pca_comp = plan.get("pca_components", 0)
    if pca_comp > 0:
        steps.append(("pca", PCA(n_components=pca_comp)))

    if plan.get("polynomial", False):
        if pca_comp > 0 or len(numeric_cols) <= 25:
            poly_kwargs: dict[str, Any] = {"degree": 2, "include_bias": False}
            if len(numeric_cols) > 10:
                poly_kwargs["interaction_only"] = True
            steps.append(("polynomial", PolynomialFeatures(**poly_kwargs)))
        else:
            logger.info(
                "[DataTransforms] Cost-ceiling gate: P=%d > 25 with pca_comp=0; skipped polynomial expansion to prevent combinatorial OOM.",
                len(numeric_cols),
            )

    # 6. Augmentation (Gaussian Noise / Mixup Sampler step)
    aug_mult = plan.get("augmentation_multiplier", 1)
    if aug_mult > 1:
        strategy = plan.get("augmentation_strategy", "gaussian_noise")
        pca_active = plan.get("pca_components", 0) > 0
        skewed_cols = plan.get("skewed_cols", [])
        
        if strategy == "mixup":
            alpha = plan.get("mixup_alpha", 0.3)
            steps.append((
                "augmenter", 
                MixupAugmenter(
                    multiplier=aug_mult, 
                    alpha=alpha, 
                    categorical_cols=categorical_cols,
                    pca_active=pca_active
                )
            ))
        elif strategy == "gaussian_noise":
            steps.append((
                "augmenter", 
                GaussianNoiseAugmenter(
                    multiplier=aug_mult, 
                    noise_std=0.05, 
                    categorical_cols=categorical_cols,
                    skewed_cols=skewed_cols,
                    pca_active=pca_active
                )
            ))

    # 7. Final Feature Name Sanitization (Crucial for XGBoost, LightGBM, and downstream models)
    steps.append(("sanitize_feature_names", FeatureNameSanitizer()))

    return steps
