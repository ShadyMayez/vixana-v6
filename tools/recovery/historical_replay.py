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


# These identity fields are the same cross-fold equality boundary used by R29's
# IndependentNumericalReplayVerifier, with explicit schema and class metadata.
OOF_IDENTITY_FIELDS = (
    'experiment_id', 'step_id', 'fixture_id', 'candidate_id', 'candidate_digest',
    'learner_id', 'task_type', 'metric_name', 'schema_version', 'class_order',
)
_MANIFEST_FIELDS = frozenset((
    'fold_idx', 'complete_payload_digest', 'source_digest', 'dependency_digest',
    'split_digest', 'train_row_ids', 'val_row_ids',
))


@dataclass(frozen=True)
class OutOfFoldDiagnostic:
    """Complete offline numerical consistency; never authentic fit evidence."""
    complete_input_digest: str
    reconstructed_payload_digest: str
    metric_version: str
    schema_version: str
    folds_verified: int
    rows_covered: int
    per_fold: tuple[tuple[int, CurrentMetricDiagnostic], ...]
    recomputed_oof_metric: float
    primary_metric_discrepancy: float
    recomputed_fold_std: float
    fold_std_discrepancy: float
    fold_std_convention: str
    within_tolerance: bool
    provenance_origin: str = 'caller_supplied_unauthenticated_manifest'
    authenticated: bool = False
    current_admission: bool = False


def _digest_string(value: Any, name: str) -> None:
    if type(value) is not str or len(value) != 64 or set(value) - _HEX:
        raise HistoricalEvidenceError(name + ' must be a lowercase SHA-256 digest')


def _finite_claim(value: Any, name: str, *, nonnegative: bool = False) -> None:
    if type(value) not in (float, int):
        raise HistoricalEvidenceError(name + ' must be finite')
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or (nonnegative and value < 0):
        raise HistoricalEvidenceError(name + ' must be finite' + (' and nonnegative' if nonnegative else ''))


def _row_list(value: Any, name: str, *, nonempty: bool = True) -> None:
    if (type(value) is not list or (nonempty and not value)
            or any(type(x) is not str or not x for x in value)
            or len(set(value)) != len(value)):
        raise HistoricalEvidenceError(name + ' must contain unique nonempty string IDs')


def recheck_archived_oof(
    records: list[dict[str, Any]], *, development_rows: list[str],
    development_targets: list[Any], expected_identity: dict[str, Any],
    expected_source_digest: str, expected_dependency_digest: str,
    expected_split_digest: str, fold_manifest: list[dict[str, Any]],
    metric_direction: str, claimed_oof_metric: float, claimed_fold_std: float,
    tolerance: float = 1e-6,
) -> OutOfFoldDiagnostic:
    """Reconstruct complete OOF arrays, preserving current metric safeguards.

    ``expected_identity`` has exactly OOF_IDENTITY_FIELDS. For schema 1.0 its
    class_order is an explicit external interpretation, not an automatic upgrade.
    Each fold_manifest row has exactly _MANIFEST_FIELDS. Empirical schemas do
    not embed source/dependency/split identities: this separate manifest merely
    binds caller-supplied assertions to a complete supplied record digest. An
    attacker who can replace the entire bundle can replace these assertions.

    Structural/identity errors refuse. Numerically inconsistent claims return
    within_tolerance=False. Both outcomes preserve all input records. No file,
    authority, controller, empirical-evidence or coordinator operation occurs.
    """
    _finite_claim(tolerance, 'Tolerance', nonnegative=True)
    _finite_claim(claimed_oof_metric, 'Claimed OOF metric')
    _finite_claim(claimed_fold_std, 'Claimed fold dispersion', nonnegative=True)
    _row_list(development_rows, 'Development rows')
    if type(development_targets) is not list or len(development_targets) != len(development_rows):
        raise HistoricalEvidenceError('Development targets must align with rows')
    _json_value(development_targets)
    if type(records) is not list or not records or type(fold_manifest) is not list or not fold_manifest:
        raise HistoricalEvidenceError('OOF requires nonempty record and manifest lists')
    if type(expected_identity) is not dict or set(expected_identity) != set(OOF_IDENTITY_FIELDS):
        raise HistoricalEvidenceError('Expected identity fields missing or unexpected')
    _json_value(expected_identity)
    for field in OOF_IDENTITY_FIELDS:
        if field != 'class_order' and (type(expected_identity[field]) is not str or not expected_identity[field]):
            raise HistoricalEvidenceError('Expected identity strings must be nonempty')
    _digest_string(expected_identity['candidate_digest'], 'Candidate digest')
    if expected_identity['schema_version'] not in (LEGACY_SCHEMA, CURRENT_SCHEMA):
        raise HistoricalEvidenceError('Unsupported explicit OOF schema')
    classes = expected_identity['class_order']
    if (type(classes) is not list or any(type(c) is not str or not c for c in classes)
            or len(set(classes)) != len(classes)):
        raise HistoricalEvidenceError('Expected class order must contain unique strings')
    task, metric = expected_identity['task_type'], expected_identity['metric_name']
    try:
        validate_task_metric(task, metric, metric_direction)
    except (TypeError, ValueError) as exc:
        raise HistoricalEvidenceError('Invalid OOF task, metric or direction') from exc
    if (task == 'REGRESSION' and classes) or (task != 'REGRESSION' and not classes):
        raise HistoricalEvidenceError('OOF class order does not match task')
    external = dict(source_digest=expected_source_digest,
                    dependency_digest=expected_dependency_digest, split_digest=expected_split_digest)
    for field, value in external.items():
        _digest_string(value, field)
    manifest_by_fold = {}
    for entry in fold_manifest:
        if type(entry) is not dict or set(entry) != _MANIFEST_FIELDS:
            raise HistoricalEvidenceError('Fold manifest fields missing or unexpected')
        _json_value(entry)
        idx = entry['fold_idx']
        if type(idx) is not int or idx < 0 or idx in manifest_by_fold:
            raise HistoricalEvidenceError('Invalid or duplicate manifest fold')
        _digest_string(entry['complete_payload_digest'], 'Complete payload digest')
        for field, expected in external.items():
            if entry[field] != expected:
                raise HistoricalEvidenceError('Cross-fold ' + field + ' mismatch')
        _row_list(entry['train_row_ids'], 'Expected training rows', nonempty=False)
        _row_list(entry['val_row_ids'], 'Expected validation rows')
        manifest_by_fold[idx] = entry
    if len(records) != len(manifest_by_fold):
        raise HistoricalEvidenceError('Missing or unexpected fold records')

    target_by_row = dict(zip(development_rows, development_targets))
    predictions_by_row: dict[str, Any] = {}
    seen_folds: set[int] = set()
    seen_requests: set[str] = set()
    seen_worker_requests: set[str] = set()
    seen_tokens: set[str] = set()
    diagnostics: list[tuple[int, CurrentMetricDiagnostic]] = []
    for record in records:
        audit = audit_historical_identity(record)
        idx = record['fold_idx']
        if idx in seen_folds or idx not in manifest_by_fold:
            raise HistoricalEvidenceError('Invalid, duplicate or unexpected evidence fold')
        seen_folds.add(idx)
        for field in OOF_IDENTITY_FIELDS:
            if field == 'class_order' and record['schema_version'] == LEGACY_SCHEMA:
                continue
            if not _same_json(record[field], expected_identity[field]):
                raise HistoricalEvidenceError('Cross-fold evaluation identity mismatch: ' + field)
        entry = manifest_by_fold[idx]
        if audit.complete_payload_digest != entry['complete_payload_digest']:
            raise HistoricalEvidenceError('Complete payload differs from expected manifest')
        for field in ('train_row_ids', 'val_row_ids'):
            if record[field] != entry[field]:
                raise HistoricalEvidenceError('Record differs from expected split: ' + field)
        for field, seen in (('request_id', seen_requests), ('worker_request_digest', seen_worker_requests),
                            ('token_id', seen_tokens)):
            if record[field] in seen:
                raise HistoricalEvidenceError('Cross-fold reused execution identity: ' + field)
            seen.add(record[field])
        rows = record['val_row_ids']
        if any(row not in target_by_row for row in rows):
            raise HistoricalEvidenceError('Validation row outside development population')
        if any(row in predictions_by_row for row in rows):
            raise HistoricalEvidenceError('Duplicate OOF validation row')
        # Do not allow external/non-development training rows in this full-CV diagnostic.
        if any(row not in target_by_row for row in record['train_row_ids']):
            raise HistoricalEvidenceError('Training row outside development population')
        targets = [target_by_row[row] for row in rows]
        if record['schema_version'] == CURRENT_SCHEMA and task != 'REGRESSION':
            # The accepted empirical 1.1 verifier requires full probability matrices,
            # even for accuracy metrics whose general pure scorer also accepts labels.
            from backend.automl.v6.prediction_contracts import prediction_vectors
            try:
                prediction_vectors(record['worker_predictions'], classes)
            except (ValueError, TypeError, OverflowError) as exc:
                raise HistoricalEvidenceError('Schema 1.1 requires declared probability vectors') from exc
        diagnostic = recheck_archived_fold(
            record, metric_direction=metric_direction, expected_validation_rows=rows,
            expected_targets=targets, historical_class_order=classes if task != 'REGRESSION' else None,
            tolerance=tolerance,
        )
        diagnostics.append((idx, diagnostic))
        predictions_by_row.update(zip(rows, record['worker_predictions']))
    if seen_folds != set(manifest_by_fold) or set(predictions_by_row) != set(development_rows):
        raise HistoricalEvidenceError('Incomplete OOF fold or development-row coverage')
    diagnostics.sort(key=lambda item: item[0])
    predictions = [predictions_by_row[row] for row in development_rows]
    try:
        data = validate_metric_input(task, metric, development_targets, predictions,
                                     classes or None, metric_version=METRIC_VERSION)
        primary = float(independent_score(data))
        # Preserve accepted R29's NumPy sample-first / population fallback rule.
        import numpy as np
        scores = [d.recomputed_metric for _, d in diagnostics]
        sample = float(np.std(scores, ddof=1)) if len(scores) > 1 else float(np.std(scores))
        population = float(np.std(scores))
    except (ValueError, TypeError, OverflowError) as exc:
        raise HistoricalEvidenceError('OOF numerical reconstruction refused') from exc
    if not all(math.isfinite(x) for x in (primary, sample, population)):
        raise HistoricalEvidenceError('OOF arithmetic must remain finite')
    std, convention = sample, 'sample' if len(scores) > 1 else 'singleton_population'
    if abs(claimed_fold_std - sample) > tolerance and abs(claimed_fold_std - population) <= tolerance:
        std, convention = population, 'historical_population_compatibility'
    primary_diff, std_diff = abs(claimed_oof_metric - primary), abs(claimed_fold_std - std)
    # Sort by fold identity, making the consistency receipt independent of delivery order.
    input_payload = dict(identity=expected_identity, development_rows=development_rows,
                         development_targets=development_targets,
                         fold_manifest=[manifest_by_fold[i] for i in sorted(manifest_by_fold)],
                         metric_direction=metric_direction, metric_version=METRIC_VERSION,
                         claimed_oof_metric=claimed_oof_metric, claimed_fold_std=claimed_fold_std,
                         tolerance=tolerance, **external)
    reconstructed = dict(rows=development_rows, targets=development_targets,
                         predictions=predictions, class_order=classes, metric_version=METRIC_VERSION)
    return OutOfFoldDiagnostic(
        _canonical(input_payload), _canonical(reconstructed), METRIC_VERSION,
        expected_identity['schema_version'], len(diagnostics), len(predictions), tuple(diagnostics),
        primary, primary_diff, std, std_diff, convention,
        primary_diff <= tolerance and std_diff <= tolerance and all(d.within_tolerance for _, d in diagnostics),
    )
