"""Fixed, versioned deterministic probe model set for V6 preprocessing search.

Implements Section 2 and Section 18 of STEP_ID: V6-PREPROC-FOUNDATION-3.
Architectural Contract:
    Preprocessing quality is model-dependent.
    Probe models are measurement instruments for preprocessing candidates,
    not the final modeling search.
    Capability-based compatibility replaces ad-hoc model checks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Sequence

import numpy as np
import scipy.sparse as sp
from .canonical import canonical_digest, to_primitive
from .contracts import TaskType
from .preprocessing_executor import MaterializedFeatureView

PROBE_REGISTRY_VERSION = "vixana.v6.preprocessing-probe-registry/1.0"


class ProbeFamily(str, Enum):
    LINEAR = "linear"
    TREE_GBDT = "tree_gbdt"
    TREE_FOREST = "tree_forest"


@dataclass(frozen=True, slots=True)
class ProbeModelDescriptor:
    probe_id: str
    display_name: str
    family: ProbeFamily
    supported_tasks: tuple[TaskType, ...]
    supports_native_categorical: bool
    requires_scaling: bool
    supports_sparse: bool
    default_parameters: dict[str, Any]
    version: str = "1.0.0"

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def is_compatible(self, view: MaterializedFeatureView) -> tuple[bool, str | None]:
        """Validates capability compatibility between the probe model and a feature view."""
        if view.has_native_categoricals and not self.supports_native_categorical:
            return (
                False,
                f"Probe {self.probe_id!r} of family {self.family.value!r} does not support "
                f"native categorical columns; requires one-hot or ordinal encoding.",
            )
        if view.is_sparse and not self.supports_sparse:
            # Note: sparse views can be safely densified if memory permits
            pass
        return (True, None)


# Frozen, deterministic probe models
PROBE_LINEAR = ProbeModelDescriptor(
    probe_id="probe_linear",
    display_name="Linear Model Probe (Logistic/Ridge)",
    family=ProbeFamily.LINEAR,
    supported_tasks=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
    supports_native_categorical=False,
    requires_scaling=True,
    supports_sparse=True,
    default_parameters={"max_iter": 200, "C": 1.0, "alpha": 1.0},
)

PROBE_GBDT = ProbeModelDescriptor(
    probe_id="probe_gbdt",
    display_name="Gradient Boosted Trees Probe (HistGBDT)",
    family=ProbeFamily.TREE_GBDT,
    supported_tasks=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
    supports_native_categorical=True,
    requires_scaling=False,
    supports_sparse=False,
    default_parameters={"max_iter": 40, "max_depth": 6, "min_samples_leaf": 5},
)

PROBE_EXTRA_TREES = ProbeModelDescriptor(
    probe_id="probe_extra_trees",
    display_name="Randomized Decision Trees Probe (ExtraTrees)",
    family=ProbeFamily.TREE_FOREST,
    supported_tasks=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
    supports_native_categorical=False,
    requires_scaling=False,
    supports_sparse=False,
    default_parameters={"n_estimators": 25, "max_depth": 6, "min_samples_leaf": 3},
)

PROBE_MODELS: tuple[ProbeModelDescriptor, ...] = (
    PROBE_LINEAR,
    PROBE_GBDT,
    PROBE_EXTRA_TREES,
)

PROBE_MODEL_MAP: dict[str, ProbeModelDescriptor] = {p.probe_id: p for p in PROBE_MODELS}


def get_task_compatible_probes(task_type: TaskType) -> tuple[ProbeModelDescriptor, ...]:
    """Returns fixed probe models that support the given task type."""
    return tuple(p for p in PROBE_MODELS if task_type in p.supported_tasks)


def fit_probe_model(
    probe: ProbeModelDescriptor,
    task_type: TaskType,
    train_view: MaterializedFeatureView,
    train_y: Sequence[Any],
    *,
    seed: int = 42,
    max_allowed_bytes: int | None = None,
) -> Any:
    """Fits a deterministic probe estimator on a materialized feature view."""
    raise PermissionError("DIRECT_PROBE_FIT_DISABLED: no supervisor-bound execution authority contract")

    # Obtain dense or sparse matrix
    if train_view.is_sparse and probe.supports_sparse:
        train_X = train_view.sparse_matrix
    else:
        train_X = train_view.to_dense_matrix(max_allowed_bytes=max_allowed_bytes)

    if task_type is TaskType.REGRESSION:
        y_arr = np.array(train_y, dtype=np.float64)
    else:
        # Class labels are identities, not quantities: int coercion can merge
        # labels such as "01" and "1" and changes probability-column order.
        y_arr = np.asarray([str(y) for y in train_y])

    params = probe.default_parameters

    if probe.family is ProbeFamily.LINEAR:
        from sklearn.linear_model import LogisticRegression, Ridge
        if task_type is TaskType.REGRESSION:
            model = Ridge(alpha=float(params.get("alpha", 1.0)), random_state=seed)
        else:
            model = LogisticRegression(
                C=float(params.get("C", 1.0)),
                max_iter=int(params.get("max_iter", 200)),
                random_state=seed,
            )
        model.fit(train_X, y_arr)
        return model

    if probe.family is ProbeFamily.TREE_GBDT:
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
        cat_indices = list(train_view.native_categorical_indices) if train_view.has_native_categoricals else None
        if task_type is TaskType.REGRESSION:
            model = HistGradientBoostingRegressor(
                max_iter=int(params.get("max_iter", 40)),
                max_depth=int(params.get("max_depth", 6)),
                min_samples_leaf=int(params.get("min_samples_leaf", 5)),
                categorical_features=cat_indices,
                random_state=seed,
            )
        else:
            model = HistGradientBoostingClassifier(
                max_iter=int(params.get("max_iter", 40)),
                max_depth=int(params.get("max_depth", 6)),
                min_samples_leaf=int(params.get("min_samples_leaf", 5)),
                categorical_features=cat_indices,
                random_state=seed,
            )
        model.fit(train_X, y_arr)
        return model

    if probe.family is ProbeFamily.TREE_FOREST:
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        if task_type is TaskType.REGRESSION:
            model = ExtraTreesRegressor(
                n_estimators=int(params.get("n_estimators", 25)),
                max_depth=int(params.get("max_depth", 6)),
                min_samples_leaf=int(params.get("min_samples_leaf", 3)),
                random_state=seed,
            )
        else:
            model = ExtraTreesClassifier(
                n_estimators=int(params.get("n_estimators", 25)),
                max_depth=int(params.get("max_depth", 6)),
                min_samples_leaf=int(params.get("min_samples_leaf", 3)),
                random_state=seed,
            )
        model.fit(train_X, y_arr)
        return model

    raise ValueError(f"Unsupported probe family: {probe.family}")


def predict_probe_model(
    model: Any,
    probe: ProbeModelDescriptor,
    task_type: TaskType,
    val_view: MaterializedFeatureView,
    *,
    max_allowed_bytes: int | None = None,
    class_order: Sequence[str] | None = None,
) -> np.ndarray:
    """Produces probabilities in the declared class order when provided."""
    if val_view.is_sparse and probe.supports_sparse:
        val_X = val_view.sparse_matrix
    else:
        val_X = val_view.to_dense_matrix(max_allowed_bytes=max_allowed_bytes)

    if task_type is TaskType.REGRESSION:
        preds = model.predict(val_X)
        return np.asarray(preds, dtype=np.float64)

    if class_order is not None:
        labels = tuple(str(label) for label in class_order)
        if len(labels) != len(set(labels)) or len(labels) < 2:
            raise ValueError("Prediction class_order must contain unique classes")
        if task_type is TaskType.BINARY and len(labels) != 2:
            raise ValueError("Binary predictions require two classes")
        if not hasattr(model, "predict_proba") or not hasattr(model, "classes_"):
            raise ValueError("Probe must expose probability class identities")
        observed = tuple(str(label) for label in model.classes_)
        if len(observed) != len(set(observed)) or not set(observed).issubset(set(labels)):
            raise ValueError("Probe classes do not match the declared class order")
        probs = np.asarray(model.predict_proba(val_X), dtype=np.float64)
        if probs.shape != (val_view.row_count, len(observed)) or not np.isfinite(probs).all():
            raise ValueError("Probe returned malformed probabilities")
        aligned = np.zeros((val_view.row_count, len(labels)), dtype=np.float64)
        for source_idx, label in enumerate(observed):
            aligned[:, labels.index(label)] = probs[:, source_idx]
        return aligned[:, 1] if task_type is TaskType.BINARY else aligned

    if task_type is TaskType.BINARY:
        # Predict probability of positive class (label 1)
        if hasattr(model, "predict_proba"):
            probs = model.predict_proba(val_X)
            # If classes_ has 2 classes, column 1 is class 1
            if probs.shape[1] >= 2:
                return probs[:, 1].astype(np.float64)
            return probs[:, 0].astype(np.float64)
        if hasattr(model, "decision_function"):
            raw_scores = model.decision_function(val_X)
            # Sigmoid transform
            return 1.0 / (1.0 + np.exp(-raw_scores))
        preds = model.predict(val_X)
        return np.asarray(preds, dtype=np.float64)

    if task_type is TaskType.MULTICLASS:
        if hasattr(model, "predict_proba"):
            probs = model.predict_proba(val_X)
            return probs.astype(np.float64)
        preds = model.predict(val_X)
        return np.asarray(preds, dtype=np.float64)

    raise ValueError(f"Unsupported task type for probe prediction: {task_type}")
