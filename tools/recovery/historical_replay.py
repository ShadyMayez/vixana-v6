"""Offline historical evidence identities and current-metric diagnostics.

Adapted from REC-0045's digest projection, with strict JSON validation. These
functions neither load empirical_evidence nor admit an archive to schema 1.1.
A matching unkeyed digest is not authentication. Numeric rechecks explicitly use
current metric semantics, never emulate historical numerical defects.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Any, Mapping

from backend.automl.v6.canonical import CanonicalizationError, canonical_digest
from backend.automl.v6.metric_contract import independent_score, validate_metric_input
from backend.automl.v6.metric_registry import METRIC_VERSION, validate_task_metric

LEGACY_SCHEMA = 'vixana.v6.empirical-fit-evidence/1.0'
CURRENT_SCHEMA = 'vixana.v6.empirical-fit-evidence/1.1'
DIGEST_FIELDS = (
    'experiment_id', 'step_id', 'fixture_id', 'candidate_id', 'candidate_digest',
    'learner_id', 'fold_idx', 'request_id', 'worker_request_digest', 'token_id',
    'train_row_ids_hash', 'val_row_ids_hash', 'train_features_sha256',
    'train_targets_sha256', 'eval_features_sha256', 'eval_targets_sha256',
    'fitted_preprocessing_state_digest', 'artifact_sha256', 'task_type',
    'metric_name', 'worker_fold_metric', 'independent_recomputed_metric',
    'status', 'failure_reason', 'schema_version',
)
UNBOUND_FIELDS = ('train_row_ids', 'val_row_ids', 'worker_receipt', 'artifact_path',
                  'metric_discrepancy')
ARRAY_FIELDS = ('worker_predictions', 'held_out_targets')
_BASE_FIELDS = frozenset(DIGEST_FIELDS + UNBOUND_FIELDS + ARRAY_FIELDS)
_HEX = frozenset('0123456789abcdef')
_STRING_FIELDS = ('experiment_id', 'step_id', 'fixture_id', 'candidate_id',
                  'learner_id', 'request_id', 'token_id', 'task_type', 'metric_name',
                  'artifact_path')
_HASH_FIELDS = ('candidate_digest', 'worker_request_digest', 'train_row_ids_hash',
                'val_row_ids_hash', 'train_features_sha256', 'train_targets_sha256',
                'eval_features_sha256', 'eval_targets_sha256',
                'fitted_preprocessing_state_digest', 'artifact_sha256')


class HistoricalEvidenceError(ValueError):
    """The supplied offline archival contract is malformed or inconsistent."""


def _json_value(value: Any, depth: int = 0) -> None:
    if depth > 32:
        raise HistoricalEvidenceError('JSON nesting exceeds 32 levels')
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _json_value(item, depth + 1)
        return
    if type(value) is dict and all(type(k) is str for k in value):
        for item in value.values():
            _json_value(item, depth + 1)
        return
    raise HistoricalEvidenceError('Only finite JSON primitives are supported')


def _canonical(value: Any) -> str:
    try:
        return canonical_digest(value)
    except (CanonicalizationError, OverflowError, UnicodeError) as exc:
        raise HistoricalEvidenceError('Evidence cannot be represented canonically') from exc


def _same_json(left: Any, right: Any) -> bool:
    # Preserve primitive type distinctions, including bool versus int and 1 vs 1.0.
    if type(left) is not type(right):
        return False
    if type(left) is list:
        return len(left) == len(right) and all(_same_json(a, b) for a, b in zip(left, right))
    if type(left) is dict:
        return left.keys() == right.keys() and all(_same_json(left[k], right[k]) for k in left)
    return left == right


def _record(record: Mapping[str, Any]) -> dict[str, Any]:
    # Closed JSON inputs prohibit custom Mapping accessors and implicit defaults.
    if type(record) is not dict:
        raise HistoricalEvidenceError('Record must be a JSON object')
    _json_value(record)
    schema = record.get('schema_version')
    if schema not in (LEGACY_SCHEMA, CURRENT_SCHEMA):
        raise HistoricalEvidenceError('Unsupported explicit historical evidence schema')
    expected = _BASE_FIELDS | ({'class_order'} if schema == CURRENT_SCHEMA else set())
    if set(record) != expected | {'evidence_digest'}:
        raise HistoricalEvidenceError('Evidence fields missing or unexpected')
    for name in ('evidence_digest',) + _HASH_FIELDS:
        digest = record[name]
        if type(digest) is not str or len(digest) != 64 or set(digest) - _HEX:
            raise HistoricalEvidenceError(name + ' must be a lowercase SHA-256 digest')
    for name in _STRING_FIELDS:
        if type(record[name]) is not str or not record[name]:
            raise HistoricalEvidenceError(name + ' must be a nonempty string')
    if type(record['fold_idx']) is not int or record['fold_idx'] < 0:
        raise HistoricalEvidenceError('fold_idx must be a nonnegative integer')
    if record['status'] not in ('COMPLETED', 'FAILED', 'CANCELLED'):
        raise HistoricalEvidenceError('Unsupported evidence status')
    if record['failure_reason'] is not None and type(record['failure_reason']) is not str:
        raise HistoricalEvidenceError('failure_reason must be null or a string')
    if type(record['worker_receipt']) is not dict:
        raise HistoricalEvidenceError('worker_receipt must be an object')
    for name in ('worker_fold_metric', 'independent_recomputed_metric', 'metric_discrepancy'):
        value = record[name]
        if type(value) not in (int, float):
            raise HistoricalEvidenceError(name + ' must be a finite number')
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise HistoricalEvidenceError(name + ' must be a finite number')
    for name in ARRAY_FIELDS + ('train_row_ids', 'val_row_ids'):
        if type(record[name]) is not list:
            raise HistoricalEvidenceError(name + ' must be an array')
    if schema == CURRENT_SCHEMA:
        classes = record['class_order']
        if type(classes) is not list or any(type(x) is not str for x in classes):
            raise HistoricalEvidenceError('class_order must be a string array')
    # This is intentionally not worker-receipt or scientific admission validation.
    return record


@dataclass(frozen=True)
class HistoricalIdentityAudit:
    schema_version: str
    historical_digest: str
    complete_payload_digest: str
    unbound_fields: tuple[str, ...] = UNBOUND_FIELDS
    authenticated: bool = False
    current_admission: bool = False


def audit_historical_identity(record: Mapping[str, Any]) -> HistoricalIdentityAudit:
    """Verify the exact historical projection and bind the whole provided record.

    The historical nested array hashing intentionally uses json.dumps defaults
    (spaces, ASCII escaping, and 1.0 versus 1 representation). Replacing this
    with canonical JSON would silently change existing archive identities.
    """
    rec = _record(record)
    payload = {name: rec[name] for name in DIGEST_FIELDS}
    if rec['schema_version'] == CURRENT_SCHEMA:
        payload['class_order'] = rec['class_order']
    for name in ARRAY_FIELDS:
        encoded = json.dumps(rec[name], allow_nan=False).encode('utf-8')
        payload[name + '_hash'] = hashlib.sha256(encoded).hexdigest()
    computed = _canonical(payload)
    if computed != rec['evidence_digest']:
        raise HistoricalEvidenceError('Historical evidence digest mismatch')
    return HistoricalIdentityAudit(rec['schema_version'], computed, _canonical(rec))


@dataclass(frozen=True)
class CurrentMetricDiagnostic:
    historical_digest: str
    complete_payload_digest: str
    metric_version: str
    recomputed_metric: float
    worker_claim_discrepancy: float
    independent_claim_discrepancy: float
    stored_discrepancy_error: float
    within_tolerance: bool
    class_order_origin: str
    current_admission: bool = False


def recheck_archived_fold(
    record: Mapping[str, Any], *, metric_direction: str,
    expected_validation_rows: list[str], expected_targets: list[Any],
    historical_class_order: list[str] | None = None, tolerance: float = 1e-6,
) -> CurrentMetricDiagnostic:
    """Recompute one archived fold using unchanged accepted current arithmetic.

    Caller supplies the comparison rows/targets; their authority is not inferred.
    Legacy classification additionally requires explicit external class order.
    Reports mismatched old claims without approving them or rewriting evidence.
    Does not establish complete OOF coverage, split custody, or authentic execution.
    """
    audit = audit_historical_identity(record)
    if type(tolerance) not in (int, float) or tolerance < 0 or tolerance > 1e308 or not math.isfinite(tolerance):
        raise HistoricalEvidenceError('Tolerance must be finite and nonnegative')
    if record['status'] != 'COMPLETED' or record['failure_reason'] is not None:
        raise HistoricalEvidenceError('Numerical diagnostic requires completed, nonfailed evidence')
    for rows in (expected_validation_rows, record['val_row_ids'], record['train_row_ids']):
        if type(rows) is not list or any(type(r) is not str or not r for r in rows) or len(set(rows)) != len(rows):
            raise HistoricalEvidenceError('Row identities must be unique nonempty strings')
    # Both D3 REC-0042 and current R29 coordinator use this exact row hash.
    # Retain json.dumps defaults instead of silently substituting canonical JSON.
    for name in ('train_row_ids', 'val_row_ids'):
        actual = hashlib.sha256(json.dumps(record[name], sort_keys=True).encode('utf-8')).hexdigest()
        if actual != record[name + '_hash']:
            raise HistoricalEvidenceError(name + ' hash mismatch')
    if not expected_validation_rows or record['val_row_ids'] != expected_validation_rows:
        raise HistoricalEvidenceError('Validation row identity/order mismatch')
    _json_value(expected_targets)
    if type(expected_targets) is not list or not _same_json(record['held_out_targets'], expected_targets):
        raise HistoricalEvidenceError('Development target mismatch')
    if len(expected_targets) != len(expected_validation_rows):
        raise HistoricalEvidenceError('Validation rows and targets misaligned')
    if set(record['train_row_ids']) & set(expected_validation_rows):
        raise HistoricalEvidenceError('Training/validation leakage')
    for name in ('worker_fold_metric', 'independent_recomputed_metric', 'metric_discrepancy'):
        v = record[name]
        if type(v) not in (int, float) or not math.isfinite(v):
            raise HistoricalEvidenceError('Metric claims must be finite numbers')
    if record['metric_discrepancy'] < 0:
        raise HistoricalEvidenceError('Stored discrepancy must be nonnegative')
    task, metric = record['task_type'], record['metric_name']
    try:
        validate_task_metric(task, metric, metric_direction)
    except (ValueError, TypeError) as exc:
        raise HistoricalEvidenceError('Invalid task, metric or direction') from exc
    classes = record.get('class_order')
    origin = 'record' if classes is not None else 'not_applicable'
    if task in ('BINARY', 'MULTICLASS'):
        if record['schema_version'] == LEGACY_SCHEMA:
            if not historical_class_order:
                raise HistoricalEvidenceError('Legacy classification requires explicit external class order')
            classes, origin = historical_class_order, 'external_unqualified'
        elif historical_class_order is not None and classes != historical_class_order:
            raise HistoricalEvidenceError('Class order substitution')
    elif historical_class_order is not None or classes:
        raise HistoricalEvidenceError('Regression cannot declare classification order')
    if classes is not None and (type(classes) is not list or any(type(c) is not str for c in classes)):
        raise HistoricalEvidenceError('Class order must be a string array')
    try:
        data = validate_metric_input(task, metric, expected_targets,
                                     record['worker_predictions'], classes,
                                     metric_version=METRIC_VERSION)
        score = float(independent_score(data))
    except (ValueError, TypeError, OverflowError) as exc:
        raise HistoricalEvidenceError('Current scientific metric diagnostic refused') from exc
    if not math.isfinite(score):
        raise HistoricalEvidenceError('Current metric result must be finite')
    worker_diff = abs(record['worker_fold_metric'] - score)
    independent_diff = abs(record['independent_recomputed_metric'] - score)
    stored_error = abs(record['metric_discrepancy'] - worker_diff)
    return CurrentMetricDiagnostic(
        audit.historical_digest, audit.complete_payload_digest, METRIC_VERSION, score,
        worker_diff, independent_diff, stored_error,
        max(worker_diff, independent_diff, stored_error) <= tolerance, origin,
    )
