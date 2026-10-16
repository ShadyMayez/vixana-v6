"""Internal native transport: declared labels remain authoritative end to end."""
from __future__ import annotations
import math
from typing import Any, Sequence
import numpy as np


def class_order(labels: Sequence[Any]) -> tuple[str, ...]:
    if any(isinstance(v, (float, np.floating)) and not math.isfinite(v) for v in labels):
        raise ValueError('Class labels must be finite')
    order = tuple(str(v) for v in labels)
    if len(order) < 2 or len(set(order)) != len(order):
        raise ValueError('Classification requires unique declared class labels')
    return order


def encode_targets(targets: Sequence[Any], labels: Sequence[Any]) -> np.ndarray:
    order = class_order(labels)
    indices = {v: i for i, v in enumerate(order)}
    try:
        return np.asarray([indices[str(v)] for v in targets], dtype=np.int64)
    except KeyError as exc:
        raise ValueError('Target absent from declared class order') from exc


def prediction_vectors(predictions: Any, labels: Sequence[Any] = ()) -> tuple[tuple[Any, ...], tuple[tuple[float, ...], ...] | None]:
    values = np.asarray(predictions, dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError('Predictions must be finite')
    if not labels:
        if values.ndim != 1:
            raise ValueError('Regression predictions must be scalar per row')
        return tuple(values.tolist()), None
    order = class_order(labels)
    if values.ndim != 2 or values.shape[1] != len(order):
        raise ValueError('Probability width differs from declared class order')
    if (np.any(values < 0) or np.any(values > 1)
            or not np.allclose(values.sum(axis=1), 1., atol=1e-8, rtol=0)):
        raise ValueError('Invalid probability values or row sums')
    return tuple(order[int(i)] for i in values.argmax(axis=1)), tuple(tuple(row) for row in values.tolist())


def align_encoded_probabilities(predictions: Any, encoded_classes: Sequence[Any], labels: Sequence[Any]) -> np.ndarray:
    order = class_order(labels)
    encoded = np.asarray(encoded_classes)
    if (encoded.ndim != 1 or not np.issubdtype(encoded.dtype, np.integer)
            or sorted(encoded.tolist()) != list(range(len(order)))):
        raise ValueError('Estimator classes do not exactly cover declared encoded classes')
    values = np.asarray(predictions, dtype=np.float64)
    prediction_vectors(values, order)
    return values[:, np.argsort(encoded)]


def verify_prediction_payload(payload: dict[str, Any], *, y_pred: Sequence[Any],
                              y_proba: Any, labels: Sequence[Any] | None) -> None:
    """Authenticate vector semantics after the caller authenticates file bytes."""
    if tuple(payload.get('class_order') or ()) != tuple(labels or ()):
        raise ValueError('Prediction artifact class order mismatch')
    if list(payload.get('y_pred', ())) != list(y_pred):
        raise ValueError('Prediction artifact label vector mismatch')
    if labels:
        if payload.get('y_proba') is None or y_proba is None:
            raise ValueError('Classification artifact requires probability vectors')
        file_labels, file_probs = prediction_vectors(payload['y_proba'], labels)
        expected_labels, expected_probs = prediction_vectors(y_proba, labels)
        if file_probs != expected_probs or tuple(str(v) for v in y_pred) != file_labels or file_labels != expected_labels:
            raise ValueError('Prediction artifact probability or decoded label mismatch')
    else:
        prediction_vectors(y_pred)
        if payload.get('y_proba') is not None or y_proba is not None:
            raise ValueError('Regression artifact cannot carry class probabilities')
