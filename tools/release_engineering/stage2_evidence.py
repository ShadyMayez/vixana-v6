"""Offline completeness checks; caller-provided records are not authentic evidence.

Recover the conservative missing/contradictory-terminal principle of REC-2293
without its services, kernel reads, privileged storage, journal or IPC paths.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

from backend.automl.v6.prediction_contracts import prediction_vectors, verify_prediction_payload
from backend.automl.v6.canonical import canonical_digest
from .stage2_terminal import TerminalWindow


class EvidenceRefused(ValueError):
    """Incomplete or inconsistent offline evidence bundle."""


@dataclass(frozen=True)
class DatasetCustodyExpectation:
    """Independent synthetic dataset and partition pins; never real admission."""
    source_id: str
    target_column: str
    source_sha256: str
    target_sha256: str
    content_commitment: str
    split_digest: str
    row_ids: tuple[str, ...]
    development_row_ids: tuple[str, ...]
    protected_row_ids: tuple[str, ...]
    folds: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]

    def __post_init__(self):
        if (type(self.source_id) is not str or not re.fullmatch('[A-Za-z0-9_.-]{1,128}', self.source_id)
                or type(self.target_column) is not str or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}', self.target_column)):
            raise EvidenceRefused('Malformed source or target identity')
        for name in ('source_sha256', 'target_sha256', 'content_commitment', 'split_digest'):
            if type(getattr(self, name)) is not str or not re.fullmatch('[0-9a-f]{64}', getattr(self, name)):
                raise EvidenceRefused('Malformed dataset custody digest')
        groups = (self.row_ids, self.development_row_ids, self.protected_row_ids)
        if any(type(group) is not tuple or any(type(x) is not str or not x for x in group)
               or len(set(group)) != len(group) for group in groups):
            raise EvidenceRefused('Dataset row identities must be unique immutable strings')
        if (not self.row_ids or not self.development_row_ids or not self.protected_row_ids
                or set(self.development_row_ids) & set(self.protected_row_ids)
                or set(self.development_row_ids) | set(self.protected_row_ids) != set(self.row_ids)):
            raise EvidenceRefused('Development/protected partition coverage mismatch')
        if type(self.folds) is not tuple or not self.folds:
            raise EvidenceRefused('At least one explicit fold is required')
        validation = []
        for fold in self.folds:
            if (type(fold) is not tuple or len(fold) != 2
                    or any(type(rows) is not tuple or len(set(rows)) != len(rows) for rows in fold)):
                raise EvidenceRefused('Malformed fold rows')
            train, val = fold
            if (not train or not val or set(train) & set(val)
                    or not (set(train) | set(val)) <= set(self.development_row_ids)):
                raise EvidenceRefused('Fold overlap or out-of-partition row')
            validation.extend(val)
        if len(validation) != len(set(validation)) or set(validation) != set(self.development_row_ids):
            raise EvidenceRefused('Full OOF validation coverage required')


def verify_dataset_custody(expected: DatasetCustodyExpectation, *, source_bytes: bytes,
                           target_bytes: bytes) -> dict[str, Any]:
    """Verify synthetic byte and split custody against independent expectations."""
    if type(expected) is not DatasetCustodyExpectation:
        raise EvidenceRefused('Explicit dataset custody expectation required')
    if (type(source_bytes) is not bytes or not 0 < len(source_bytes) <= 64 * 1024 * 1024
            or type(target_bytes) is not bytes or not 0 < len(target_bytes) <= 64 * 1024 * 1024):
        raise EvidenceRefused('Bounded synthetic source and target bytes required')
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    target_sha = hashlib.sha256(target_bytes).hexdigest()
    content = canonical_digest({'source_id': expected.source_id, 'target_column': expected.target_column,
                                'source_sha256': source_sha, 'target_sha256': target_sha,
                                'row_ids': expected.row_ids})
    split = canonical_digest({'development_row_ids': expected.development_row_ids,
                              'protected_row_ids': expected.protected_row_ids,
                              'folds': expected.folds})
    if (source_sha != expected.source_sha256 or target_sha != expected.target_sha256
            or content != expected.content_commitment or split != expected.split_digest):
        raise EvidenceRefused('Dataset source, target, content or split custody mismatch')
    return {'status': 'SYNTHETIC_DATASET_CUSTODY_VERIFIED', 'source_id': expected.source_id,
            'target_column': expected.target_column, 'content_commitment': content,
            'split_digest': split, 'rows': len(expected.row_ids),
            'synthetic_only': True, 'authenticated': False, 'science_accepted': False}


@dataclass(frozen=True)
class FoldExpectation:
    run_id: str
    candidate_id: str
    fold_idx: int
    task: str
    request_sha256: str
    source_sha256: str
    dependency_sha256: str
    authorization_sha256: str
    predictions_sha256: str
    launch_id: str
    boot_id: str
    labels: tuple[str, ...]
    y_pred: tuple[Any, ...]
    y_proba: tuple[tuple[float, ...], ...] | None

    def __post_init__(self):
        for name in ('run_id', 'launch_id', 'boot_id'):
            value = getattr(self, name)
            if (type(value) is not str or not re.fullmatch('[0-9a-f]{32}', value)
                    or value == '0' * 32):
                raise EvidenceRefused('Malformed ' + name)
        for name in ('request_sha256', 'source_sha256', 'dependency_sha256',
                     'authorization_sha256', 'predictions_sha256'):
            value = getattr(self, name)
            if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
                raise EvidenceRefused('Malformed ' + name)
        if (type(self.candidate_id) is not str or not re.fullmatch('[A-Za-z0-9_-]{1,128}', self.candidate_id)
                or type(self.fold_idx) is not int or self.fold_idx not in (0, 1, 2)
                or type(self.task) is not str or self.task not in ('classification', 'regression')):
            raise EvidenceRefused('Malformed candidate, fold or task')
        if (type(self.labels) is not tuple or any(type(x) is not str for x in self.labels)
                or type(self.y_pred) is not tuple or not self.y_pred
                or (self.y_proba is not None and (type(self.y_proba) is not tuple
                    or any(type(row) is not tuple for row in self.y_proba)))):
            raise EvidenceRefused('Expected vectors must be nonempty immutable tuples')
        if self.task == 'classification':
            if not self.labels or self.y_proba is None or any(type(x) is not str for x in self.y_pred):
                raise EvidenceRefused('Classification expected vectors incomplete')
            if any(type(x) not in (int, float) for row in self.y_proba for x in row):
                raise EvidenceRefused('Expected probabilities must be numbers')
        elif self.labels or self.y_proba is not None or any(type(x) not in (int, float) for x in self.y_pred):
            raise EvidenceRefused('Regression expected vectors malformed')
        try:
            decoded, _ = prediction_vectors(self.y_proba if self.labels else self.y_pred, self.labels)
            if decoded != self.y_pred:
                raise EvidenceRefused('Expected predictions contradict probability vectors')
        except (ValueError, TypeError, OverflowError) as exc:
            raise EvidenceRefused('Invalid expected prediction semantics') from exc

    def binding(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in (
            'run_id', 'candidate_id', 'fold_idx', 'task', 'request_sha256',
            'source_sha256', 'dependency_sha256', 'authorization_sha256', 'launch_id', 'boot_id')}


def _exact(record: Any, fields: set[str], label: str) -> None:
    if type(record) is not dict or set(record) != fields:
        raise EvidenceRefused(label + ' fields missing or unknown')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceRefused('Duplicate prediction JSON key')
        result[key] = value
    return result


def _constant(value):
    raise EvidenceRefused('Non-finite JSON constant ' + value)


def verify_fold_evidence(*, expected: FoldExpectation, records: list[dict[str, Any]],
                         artifacts: dict[str, bytes], custody_receipts: list[dict[str, Any]],
                         deadline_window: TerminalWindow | None = None) -> dict[str, Any]:
    """Compare a complete synthetic/offline fold to independently supplied pins.

    Exactly one request, terminal and response is necessary; digest equality is
    byte consistency only. No receipt, authorization digest or terminal claim is
    authenticated. A successful return cannot authorize retry, execution or fit.
    The optional independent run window supports the historical minimum of
    fold and run deadlines. Without it the existing exact 60-second rule holds.
    """
    if type(expected) is not FoldExpectation:
        raise EvidenceRefused('Explicit FoldExpectation required')
    if type(records) is not list or len(records) != 3:
        raise EvidenceRefused('Exactly three evidence records required')
    binding = expected.binding()
    by_kind = {}
    for record in records:
        if type(record) is not dict or type(record.get('kind')) is not str:
            raise EvidenceRefused('Malformed evidence record')
        kind = record['kind']
        if kind not in ('request', 'terminal', 'response') or kind in by_kind:
            raise EvidenceRefused('Missing, duplicate or unknown evidence kind')
        extra = {'artifact_name', 'artifact_sha256'} if kind == 'response' else set()
        if kind == 'terminal':
            extra = {'exit_code', 'worker_oom', 'aggregate_oom', 'descendants',
                     'armed_ns', 'observed_ns', 'deadline_ns'}
        _exact(record, set(binding) | {'kind', 'status'} | extra, kind)
        if any(type(record[key]) is not type(value) or record[key] != value for key, value in binding.items()):
            raise EvidenceRefused(kind + ' identity substitution')
        statuses = {'request': 'REQUEST_BOUND', 'terminal': 'TERMINAL_CAPTURED', 'response': 'COMPLETED'}
        if type(record['status']) is not str or record['status'] != statuses[kind]:
            raise EvidenceRefused(kind + ' missing successful status')
        by_kind[kind] = record
    terminal = by_kind['terminal']
    counters = ('exit_code', 'worker_oom', 'aggregate_oom', 'descendants', 'armed_ns', 'observed_ns', 'deadline_ns')
    if any(type(terminal[x]) is not int or terminal[x] < 0 for x in counters):
        raise EvidenceRefused('Malformed terminal counters')
    if deadline_window is not None:
        if (type(deadline_window) is not TerminalWindow
                or terminal['armed_ns'] != deadline_window.armed_ns
                or terminal['deadline_ns'] != deadline_window.effective_deadline_ns):
            raise EvidenceRefused('Terminal differs from independent run/fold window')
    if (any(terminal[x] != 0 for x in ('exit_code', 'worker_oom', 'aggregate_oom', 'descendants'))
            or not terminal['armed_ns'] <= terminal['observed_ns'] <= terminal['deadline_ns']
            or terminal['armed_ns'] <= 0
            or (deadline_window is None
                and terminal['deadline_ns'] - terminal['armed_ns'] != 60_000_000_000)):
        raise EvidenceRefused('Contradictory terminal success or time bounds')
    name = f'fold_{expected.fold_idx}_predictions.json'
    response = by_kind['response']
    if (type(response['artifact_name']) is not str or type(response['artifact_sha256']) is not str
            or response['artifact_name'] != name or response['artifact_sha256'] != expected.predictions_sha256):
        raise EvidenceRefused('Response artifact substitution')
    _exact(artifacts, {name}, 'Artifact inventory')
    raw = artifacts[name]
    if type(raw) is not bytes or not 0 < len(raw) <= 64 * 1024 * 1024:
        raise EvidenceRefused('Artifact byte type or size invalid')
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected.predictions_sha256:
        raise EvidenceRefused('Artifact differs from independent expected digest')
    if type(custody_receipts) is not list or len(custody_receipts) != 1:
        raise EvidenceRefused('Exactly one custody receipt required')
    receipt = custody_receipts[0]
    _exact(receipt, {'name', 'sha256', 'bytes', 'status'}, 'Custody receipt')
    if (type(receipt['bytes']) is not int or receipt['bytes'] != len(raw)
            or any(type(receipt[key]) is not str for key in ('name', 'sha256', 'status'))
            or receipt['name'] != name or receipt['sha256'] != digest
            or receipt['status'] != 'COPIED_UNVERIFIED_SCIENCE'):
        raise EvidenceRefused('Incomplete or contradictory custody receipt')
    try:
        payload = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_constant)
        _exact(payload, {'class_order', 'y_pred', 'y_proba'}, 'Prediction payload')
        if (type(payload['class_order']) is not list or type(payload['y_pred']) is not list
                or any(type(x) is not str for x in payload['class_order'])
                or (expected.labels and (type(payload['y_proba']) is not list
                    or any(type(row) is not list for row in payload['y_proba'])))):
            raise EvidenceRefused('Malformed prediction vectors')
        if expected.labels:
            if any(type(x) is not str for x in payload['y_pred']):
                raise EvidenceRefused('Classification labels must be strings')
            if any(type(x) not in (int, float) for row in payload['y_proba'] for x in row):
                raise EvidenceRefused('Probability values must be numbers')
        elif any(type(x) not in (int, float) for x in payload['y_pred']):
            raise EvidenceRefused('Regression values must be numbers')
        verify_prediction_payload(payload, y_pred=expected.y_pred, y_proba=expected.y_proba, labels=expected.labels)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise EvidenceRefused('Invalid prediction artifact semantics') from exc
    return {'status': 'OFFLINE_CONSISTENT_UNAUTHENTICATED', **binding,
            'artifact_name': name, 'artifact_sha256': digest, 'rows': len(expected.y_pred),
            'authenticated': False, 'execution_authorized': False, 'science_accepted': False}
