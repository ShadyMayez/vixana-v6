"""Phase 6 — typed model-family adapters with deterministic OOF contracts.

"Adding three GBDTs is ~50 lines" understates this. Per family the contract is: a typed
configuration schema, deterministic seeding across every randomness source, deterministic
serialization, an OOF prediction contract carrying row identities, a fold-safety proof
that is a test rather than a comment, a custody receipt, and a resource envelope.

Nothing here names a column or a study. Categorical handling is discovered from dtypes at
fit time and carried per fold, so the same adapter serves any study the manifest describes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

DEFAULT_SEED = 42
DEFAULT_TIMEOUT_SECONDS = 900.0


class ModelFamilyError(ValueError):
    """A family cannot be configured or fitted safely."""


class FoldSafetyViolation(ModelFamilyError):
    """A statistic computed inside a fold escaped it."""


@dataclass(frozen=True)
class ParamSpec:
    """One hyperparameter: type, legal range, default. Validated before any fit."""

    name: str
    kind: str  # "int" | "float" | "categorical"
    low: float | None = None
    high: float | None = None
    choices: tuple[Any, ...] = ()
    default: Any = None
    log: bool = False

    def validate(self, value: Any) -> Any:
        if self.kind == "categorical":
            if value not in self.choices:
                raise ModelFamilyError(
                    f"{self.name}={value!r} not in {list(self.choices)}"
                )
            return value
        if isinstance(value, bool):
            raise ModelFamilyError(f"{self.name} must be numeric, got a bool")
        if self.kind == "int":
            if int(value) != value:
                raise ModelFamilyError(f"{self.name}={value!r} must be an integer")
            value = int(value)
        else:
            value = float(value)
        if self.low is not None and value < self.low:
            raise ModelFamilyError(f"{self.name}={value} below minimum {self.low}")
        if self.high is not None and value > self.high:
            raise ModelFamilyError(f"{self.name}={value} above maximum {self.high}")
        return value


@dataclass(frozen=True)
class OOFPredictions:
    """Per-fold probabilities with row identities attached.

    Identities travel with the predictions so any downstream threshold, calibration or
    ensemble step can be proved fold-safe rather than assumed to be.
    """

    family: str
    row_ids: tuple[str, ...]
    probabilities: tuple[float, ...]
    fold_of_row: tuple[int, ...]
    fit_row_digest_per_fold: Mapping[int, str]
    seed: int

    def as_mapping(self) -> dict[str, float]:
        return dict(zip(self.row_ids, self.probabilities))

    def digest(self) -> str:
        payload = "|".join(
            f"{r}:{p:.12g}:{f}" for r, p, f in
            zip(self.row_ids, self.probabilities, self.fold_of_row)
        )
        return sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class ModelFamily:
    """A typed adapter. ``build`` returns an unfitted estimator for a validated config."""

    name: str
    space: tuple[ParamSpec, ...]
    build: Callable[[Mapping[str, Any], int, Sequence[str]], Any]
    supports_native_categoricals: bool = False
    handles_missing_natively: bool = False
    resource: Mapping[str, Any] = field(default_factory=lambda: {
        "timeout_seconds": DEFAULT_TIMEOUT_SECONDS, "n_jobs": 1
    })

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.space if p.default is not None}

    def validate(self, config: Mapping[str, Any]) -> dict[str, Any]:
        by_name = {p.name: p for p in self.space}
        unknown = sorted(set(config) - set(by_name))
        if unknown:
            raise ModelFamilyError(f"{self.name}: unknown hyperparameters {unknown}")
        return {name: by_name[name].validate(value) for name, value in config.items()}


def _categorical_columns(frame: pd.DataFrame) -> list[str]:
    """Discovered from dtypes, never from a name list."""
    return [
        c for c in frame.columns
        if not pd.api.types.is_numeric_dtype(frame[c]) or isinstance(
            frame[c].dtype, pd.CategoricalDtype
        )
    ]


def _ordinal_encode_fold_local(
    train: pd.DataFrame, valid: pd.DataFrame, columns: Sequence[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Encode categoricals using the TRAINING fold's vocabulary only.

    An unseen category in validation maps to -1 rather than extending the vocabulary,
    because extending it would let the validation fold define part of the encoder.
    """
    train_out, valid_out = train.copy(), valid.copy()
    for column in columns:
        vocabulary = {v: i for i, v in enumerate(sorted(train[column].dropna().unique(), key=str))}
        train_out[column] = train[column].map(vocabulary).fillna(-1).astype(int)
        valid_out[column] = valid[column].map(vocabulary).fillna(-1).astype(int)
    return train_out, valid_out


def _impute_fold_local(
    train: pd.DataFrame, valid: pd.DataFrame, columns: Sequence[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Median-impute numeric columns using the TRAINING fold's medians only.

    An imputation statistic is a Pass B quantity: it estimates a parameter from data. A
    median computed over the whole frame would carry validation-fold information into the
    model that scores those rows, which is the same leak as a globally fitted encoder and
    just as invisible in the artifacts.
    """
    train_out, valid_out = train.copy(), valid.copy()
    for column in columns:
        median = train[column].median()
        if pd.isna(median):
            median = 0.0
        train_out[column] = train[column].fillna(median)
        valid_out[column] = valid[column].fillna(median)
    return train_out, valid_out


def _lightgbm(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from lightgbm import LGBMClassifier

    return LGBMClassifier(
        random_state=seed, n_jobs=1, deterministic=True, force_row_wise=True,
        verbose=-1, **config,
    )


def _xgboost(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from xgboost import XGBClassifier

    return XGBClassifier(
        random_state=seed, n_jobs=1, tree_method="hist", enable_categorical=False,
        eval_metric="logloss", verbosity=0, **config,
    )


def _catboost(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from catboost import CatBoostClassifier

    # cat_features is passed through so CatBoost's ordered target statistics stay on the
    # native path. Pre-encoding here would discard the exact property the family is
    # chosen for.
    return CatBoostClassifier(
        random_seed=seed, thread_count=1, verbose=False, allow_writing_files=False,
        cat_features=list(categoricals), **config,
    )


def _random_forest(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from sklearn.ensemble import RandomForestClassifier

    return RandomForestClassifier(random_state=seed, n_jobs=1, **config)


def _extra_trees(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from sklearn.ensemble import ExtraTreesClassifier

    return ExtraTreesClassifier(random_state=seed, n_jobs=1, **config)


def _linear(config: Mapping[str, Any], seed: int, categoricals: Sequence[str]) -> Any:
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(random_state=seed, max_iter=2000, solver="liblinear", **config)


FAMILIES: dict[str, ModelFamily] = {
    "lightgbm": ModelFamily(
        name="lightgbm",
        space=(
            ParamSpec("n_estimators", "int", 50, 2000, default=200),
            ParamSpec("learning_rate", "float", 1e-3, 0.5, default=0.1, log=True),
            ParamSpec("num_leaves", "int", 4, 255, default=31),
            ParamSpec("min_child_samples", "int", 5, 200, default=20),
            ParamSpec("subsample", "float", 0.4, 1.0, default=1.0),
            ParamSpec("colsample_bytree", "float", 0.4, 1.0, default=1.0),
            ParamSpec("reg_alpha", "float", 0.0, 10.0, default=0.0),
            ParamSpec("reg_lambda", "float", 0.0, 10.0, default=0.0),
        ),
        build=_lightgbm,
        supports_native_categoricals=True,
        handles_missing_natively=True,
    ),
    "xgboost": ModelFamily(
        name="xgboost",
        space=(
            ParamSpec("n_estimators", "int", 50, 2000, default=200),
            ParamSpec("learning_rate", "float", 1e-3, 0.5, default=0.3, log=True),
            ParamSpec("max_depth", "int", 2, 12, default=6),
            ParamSpec("min_child_weight", "float", 0.0, 20.0, default=1.0),
            ParamSpec("subsample", "float", 0.4, 1.0, default=1.0),
            ParamSpec("colsample_bytree", "float", 0.4, 1.0, default=1.0),
            ParamSpec("reg_alpha", "float", 0.0, 10.0, default=0.0),
            ParamSpec("reg_lambda", "float", 0.0, 10.0, default=1.0),
        ),
        build=_xgboost,
        handles_missing_natively=True,
    ),
    "catboost": ModelFamily(
        name="catboost",
        space=(
            ParamSpec("iterations", "int", 50, 2000, default=200),
            ParamSpec("learning_rate", "float", 1e-3, 0.5, default=0.1, log=True),
            ParamSpec("depth", "int", 2, 10, default=6),
            ParamSpec("l2_leaf_reg", "float", 1.0, 30.0, default=3.0),
            ParamSpec("random_strength", "float", 0.0, 10.0, default=1.0),
        ),
        build=_catboost,
        supports_native_categoricals=True,
        handles_missing_natively=True,
    ),
    "random_forest": ModelFamily(
        name="random_forest",
        space=(
            ParamSpec("n_estimators", "int", 50, 2000, default=300),
            ParamSpec("max_depth", "int", 2, 40, default=None),
            ParamSpec("min_samples_leaf", "int", 1, 50, default=1),
        ),
        build=_random_forest,
    ),
    "extra_trees": ModelFamily(
        name="extra_trees",
        space=(
            ParamSpec("n_estimators", "int", 50, 2000, default=300),
            ParamSpec("min_samples_leaf", "int", 1, 50, default=1),
        ),
        build=_extra_trees,
    ),
    "linear": ModelFamily(
        name="linear",
        space=(ParamSpec("C", "float", 1e-4, 100.0, default=1.0, log=True),),
        build=_linear,
    ),
}


def fit_oof(
    family: ModelFamily,
    features: pd.DataFrame,
    labels: pd.Series,
    row_ids: Sequence[str],
    folds: Sequence[tuple[Sequence[int], Sequence[int]]],
    *,
    config: Mapping[str, Any] | None = None,
    seed: int = DEFAULT_SEED,
) -> OOFPredictions:
    """Produce out-of-fold probabilities with identities and per-fold custody digests.

    Every fold's encoder is fitted on that fold's training rows only. The validation rows
    of a fold never contribute a statistic to the model that scores them.
    """
    resolved = family.validate({**family.defaults(), **(config or {})})
    categoricals = _categorical_columns(features)
    probabilities = np.full(len(features), np.nan, dtype=float)
    fold_of_row = np.full(len(features), -1, dtype=int)
    digests: dict[int, str] = {}

    for fold_index, (train_idx, valid_idx) in enumerate(folds, start=1):
        train_idx = list(train_idx)
        valid_idx = list(valid_idx)
        overlap = set(train_idx) & set(valid_idx)
        if overlap:
            raise FoldSafetyViolation(
                f"fold {fold_index} shares {len(overlap)} row positions between train "
                f"and validation"
            )
        train_x, valid_x = features.iloc[train_idx], features.iloc[valid_idx]
        if not family.handles_missing_natively:
            numeric = [c for c in features.columns if c not in categoricals]
            train_x, valid_x = _impute_fold_local(train_x, valid_x, numeric)
        if categoricals and not family.supports_native_categoricals:
            train_x, valid_x = _ordinal_encode_fold_local(train_x, valid_x, categoricals)
        elif categoricals and family.name == "catboost":
            train_x, valid_x = train_x.copy(), valid_x.copy()
            for column in categoricals:
                train_x[column] = train_x[column].astype(str).fillna("__NA__")
                valid_x[column] = valid_x[column].astype(str).fillna("__NA__")
        elif categoricals and family.name == "lightgbm":
            train_x, valid_x = _ordinal_encode_fold_local(train_x, valid_x, categoricals)
            for column in categoricals:
                train_x[column] = train_x[column].astype("category")
                valid_x[column] = valid_x[column].astype(
                    pd.CategoricalDtype(categories=train_x[column].cat.categories)
                )

        model = family.build(resolved, seed, categoricals)
        model.fit(train_x, labels.iloc[train_idx])
        probabilities[valid_idx] = model.predict_proba(valid_x)[:, 1]
        fold_of_row[valid_idx] = fold_index
        digests[fold_index] = sha256(
            "|".join(sorted(str(row_ids[i]) for i in train_idx)).encode()
        ).hexdigest()

    scored = fold_of_row > 0
    return OOFPredictions(
        family=family.name,
        row_ids=tuple(str(row_ids[i]) for i in np.flatnonzero(scored)),
        probabilities=tuple(float(p) for p in probabilities[scored]),
        fold_of_row=tuple(int(f) for f in fold_of_row[scored]),
        fit_row_digest_per_fold=digests,
        seed=seed,
    )
