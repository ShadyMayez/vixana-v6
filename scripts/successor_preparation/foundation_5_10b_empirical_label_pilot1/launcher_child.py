"""Restricted child for generated-fixture qualification; receives one bounded contract."""

from __future__ import annotations

import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import signal
import socket
import sys
import time

import verifier

RUNTIME_VERSIONS = {'numpy': '2.3.5', 'scipy': '1.15.3', 'scikit-learn': '1.8.0',
                    'rfc8785': '0.1.4', 'joblib': '1.5.3', 'threadpoolctl': '3.6.0',
                    'catboost': '1.2.10', 'charset-normalizer': '3.4.7',
                    'cloudpickle': '3.1.2', 'python-dateutil': '2.9.0.post0',
                    'pandas': '2.3.3', 'psutil': '7.2.2', 'pyarrow': '23.0.1',
                    'pytz': '2026.2', 'traitlets': '5.15.0', 'six': '1.17.0'}


def _read_contract() -> dict:
    raw = sys.stdin.buffer.readline(16385)
    if not raw.endswith(b'\n') or len(raw) > 16384:
        raise RuntimeError('CONTRACT_BYTE_CAP')
    contract = json.loads(raw)
    if not isinstance(contract, dict):
        raise RuntimeError('CONTRACT_STRUCTURE')
    return contract


def _read_bundle(path: Path, cap: int, budget: verifier.Budget) -> tuple[dict, str, int]:
    stream, identity = verifier.nofollow_regular(path)
    with stream:
        payload = stream.read(cap)
        if len(payload) > cap - 1 or not payload:
            raise RuntimeError('BUNDLE_BYTE_CAP')
        budget.charge(len(payload))
        if stream.read(1):
            raise RuntimeError('BUNDLE_BYTE_CAP')
        verifier.assert_stable(stream, identity)
    document = json.loads(payload)
    if not isinstance(document, dict):
        raise RuntimeError('BUNDLE_STRUCTURE')
    return document, hashlib.sha256(payload).hexdigest(), len(payload)


def _pilot(contract: dict) -> dict:
    budget = verifier.Budget(contract['aggregate_cap'])
    receipt_file, receipt_id = verifier.nofollow_regular(Path('/inputs/receipt'))
    with receipt_file:
        receipt, receipt_info = verifier.scan_receipt(
            receipt_file, file_cap=contract['caps']['receipt'], budget=budget)
        verifier.assert_stable(receipt_file, receipt_id)
    batch_map = receipt['root'].get('batch_receipt_sha256')
    if not isinstance(batch_map, dict):
        raise RuntimeError('BATCH_REFERENCE_MISSING')
    for path, digest in batch_map.items():
        if (not re.fullmatch(r'artifacts/llm_finetune/foundation_5_10b/batches/46979/\d{5}\.json', path)
                or not re.fullmatch(r'[a-f0-9]{64}', digest)):
            raise RuntimeError('BATCH_REFERENCE_INVALID')
    records_file, records_id = verifier.nofollow_regular(Path('/inputs/records'))
    with records_file:
        records, records_info = verifier.scan_records(
            records_file, file_cap=contract['caps']['records'], budget=budget)
        verifier.assert_stable(records_file, records_id)
    expected = contract['expected_oof']
    if expected is None:
        expected = verifier.OOF_REFERENCES
    elif not contract.get('synthetic_fixture'):
        raise RuntimeError('HISTORICAL_OOF_OVERRIDE_FORBIDDEN')
    result = verifier.verify_selected(receipt, records, expected_oof=tuple(expected))
    return {
        'status': 'PASS_SYNTHETIC', 'input_sha256': {
            'receipt': receipt_info['sha256'], 'records': records_info['sha256']},
        'physical_bytes': {'receipt': receipt_info['physical_bytes'], 'records': records_info['physical_bytes']},
        'scientific_gates': {key: value for key, value in result.items() if key.isupper()},
    }


def _type_b(contract: dict) -> dict:
    from backend.automl.v6.modeling_evaluation_evidence import digest, validate_response

    for name, expected in RUNTIME_VERSIONS.items():
        if version(name) != expected:
            raise RuntimeError('RUNTIME_VERSION_DRIFT')
    import backend.automl.v6.modeling_evaluation_evidence as production_validator
    if not Path(production_validator.__file__).is_relative_to('/frozen/backend/automl/v6'):
        raise RuntimeError('VALIDATOR_SOURCE_SUBSTITUTION')

    document, bundle_digest, size = _read_bundle(
        Path('/inputs/bundle'), contract['caps']['bundle'], verifier.Budget(contract['aggregate_cap']))
    parent = document['parent']
    correction = document['correction']
    if (parent['example_type'] != 'TYPE_A_PROPOSAL'
            or correction['example_type'] != 'TYPE_B_CORRECTION'
            or correction['parent_example_id'] != parent['example_id']):
        raise RuntimeError('TYPE_B_PARENT_IDENTITY')
    detail = correction['correction']
    if not isinstance(detail['invalid_response'], str) or not isinstance(parent['active_survivor_ids'], list):
        raise RuntimeError('TYPE_B_INPUT_INVALID')
    rejected = validate_response(
        detail['invalid_response'], task_type=parent['task_type'],
        survivor_ids=parent['active_survivor_ids'], round_number=1, max_rounds=2)
    feedback = rejected.get('feedback')
    if (rejected.get('accepted') is not False or not isinstance(feedback, dict)
            or feedback.get('hard_stop') is not False
            or feedback.get('rejection_code') != detail.get('expected_rejection_code')
            or feedback != detail.get('feedback')
            or digest(feedback) != detail.get('feedback_sha256')
            or feedback.get('feedback_digest') != detail.get('feedback_digest')):
        raise RuntimeError('TYPE_B_FEEDBACK_MISMATCH')
    accepted = validate_response(
        correction['target'], task_type=parent['task_type'],
        survivor_ids=parent['active_survivor_ids'], round_number=2, max_rounds=2)
    if accepted.get('accepted') is not True:
        raise RuntimeError('TYPE_B_CORRECTED_TARGET_REJECTED')
    original = json.loads(parent['target'])
    repaired = json.loads(correction['target'])
    expected = dict(original, round_number=2, parent_proposal_id=original['proposal_id'],
                    proposal_id=original['proposal_id'] + '_repair')
    if repaired != expected:
        raise RuntimeError('TYPE_B_REPAIR_TARGET_MISMATCH')
    # A declared index is not evidence of the historical correction-loop position.
    return {
        'status': 'PASS_SYNTHETIC', 'input_sha256': {'bundle': bundle_digest},
        'physical_bytes': {'bundle': size},
        'scientific_gates': {
            'TYPE_B_VALIDATOR_SEMANTIC_REPLAY': 'PASS_SYNTHETIC',
            'TYPE_B_HISTORICAL_PROVENANCE': 'UNVERIFIED',
            'TYPE_B_CORRECTION_INDEX_PROVENANCE': 'UNVERIFIED',
        },
    }


def _probe(contract: dict) -> dict:
    kind = contract['probe']
    if kind == 'network':
        try:
            socket.create_connection(('1.1.1.1', 80), timeout=1)
        except OSError:
            return {'status': 'PASS_SYNTHETIC', 'probe_result': 'NETWORK_DENIED'}
        raise RuntimeError('NETWORK_WAS_AVAILABLE')
    if kind == 'fs':
        if Path('/host-secret/unauthorized').exists():
            raise RuntimeError('UNAUTHORIZED_PATH_VISIBLE')
        return {'status': 'PASS_SYNTHETIC', 'probe_result': 'UNAUTHORIZED_PATH_DENIED'}
    if kind == 'memory':
        blocks = []
        while True:
            blocks.append(bytearray(16 << 20))
            for i in range(0, len(blocks[-1]), 4096):
                blocks[-1][i] = 1
    if kind == 'timeout':
        time.sleep(10)
    if kind == 'output':
        sys.stdout.buffer.write(b'x' * (2 << 20) + b'\n')
        sys.stdout.buffer.flush()
        os._exit(0)
    if kind == 'interrupt':
        os.kill(os.getpid(), signal.SIGTERM)
    raise RuntimeError('UNEXPECTED_PROBE')


def main() -> None:
    if len(os.sched_getaffinity(0)) != 1 or Path('/dev/dri').exists():
        raise RuntimeError('CPU_ONLY_OR_AFFINITY_NOT_ENFORCED')
    sys.stdout.buffer.write(b'READY\n')
    sys.stdout.buffer.flush()
    contract = _read_contract()
    mode = contract['mode']
    if mode == 'pilot':
        result = _pilot(contract)
    elif mode == 'type_b':
        result = _type_b(contract)
    elif mode == 'probe':
        result = _probe(contract)
    else:
        raise RuntimeError('MODE_DENIED')
    sys.stdout.buffer.write(json.dumps(result, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()+b'\n')
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
