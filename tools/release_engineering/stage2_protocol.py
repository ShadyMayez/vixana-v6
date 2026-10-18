"""Offline Stage 2 wire validation, without production verification or admission.

REC-2241/2269/2282 structural contracts, separated from crypto, sockets and host
operations. The optional HMAC fixture is synthetic only. No function grants execution.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from typing import Any
from backend.automl.v6.canonical import canonical_bytes
from .stage2_broker_plan import FrozenBrokerPolicy, SCHEMA, fixed_unit_name, fixed_gate_socket, PROTECTED_LAUNCH_SCHEMA

MAX_IPC_BYTES = 8192
REQUEST_KEYS = frozenset(('schema_version operation run_id fold_idx nonce expires_at_ms token_id '
    'plan_digest source_manifest_sha256 dependency_lock_sha256 activation_digest grant_digest '
    'worker_request_sha256 signature').split())
CONTROL_KEYS = frozenset(('schema_version operation run_id fold_idx token_id park_request_sha256 '
    'nonce expires_at_ms invocation_id control_group signature').split())
RECOVERY_KEYS = frozenset('schema_version operation run_id nonce expires_at_ms activation_digest signature'.split())
LAUNCH_KEYS = frozenset(('schema_version run_id fold_idx unit_name gate_socket token_id worker_request_digest '
    'plan_digest source_manifest_sha256 token_attestation_digest expires_at_ms signature').split())


@dataclass(frozen=True)
class SyntheticPeerVerifier:
    """Inert HMAC peer fixture; never production identity or token authority."""
    key: bytes
    peer_uid: int
    verifier_id: str = 'SYNTHETIC_HMAC_SHA512'

    def __post_init__(self):
        if (type(self.key) is not bytes or len(self.key) < 16
                or type(self.peer_uid) is not int or self.peer_uid <= 0
                or self.verifier_id != 'SYNTHETIC_HMAC_SHA512'):
            raise ValueError('invalid synthetic peer verifier')

    def sign(self, unsigned: dict[str, Any]) -> dict[str, Any]:
        if type(unsigned) is not dict or 'signature' in unsigned:
            raise PermissionError('unsigned synthetic envelope required')
        signature = hmac.new(self.key, canonical_bytes(unsigned), hashlib.sha512).hexdigest()
        return {**unsigned, 'signature': signature}

    def verify(self, envelope: dict[str, Any], *, peer_uid: int) -> dict[str, Any]:
        if type(envelope) is not dict or type(envelope.get('signature')) is not str:
            raise PermissionError('synthetic signature missing')
        if type(peer_uid) is not int or peer_uid != self.peer_uid:
            raise PermissionError('synthetic peer UID mismatch')
        unsigned = {key: value for key, value in envelope.items() if key != 'signature'}
        expected = hmac.new(self.key, canonical_bytes(unsigned), hashlib.sha512).hexdigest()
        if not hmac.compare_digest(envelope['signature'], expected):
            raise PermissionError('synthetic signature mismatch')
        return {'synthetic_peer_authenticated': True, 'authenticated': False,
                'verifier_id': self.verifier_id}


def hex_value(value: Any, length: int) -> bool:
    return type(value) is str and re.fullmatch('[0-9a-f]{'+str(length)+'}', value) is not None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field')
        result[key] = value
    return result


def _constant(value):
    raise ValueError('nonfinite JSON number')


def parse_one_ipc_message(raw: bytes) -> dict[str, Any]:
    """Parse exactly one bounded UTF-8 JSON object, including its newline frame."""
    if type(raw) is not bytes or len(raw) > MAX_IPC_BYTES or not raw.endswith(b'\n') or raw.count(b'\n') != 1:
        raise PermissionError('incomplete or oversized IPC frame')
    try:
        result = json.loads(raw[:-1].decode('utf-8'), object_pairs_hook=_unique, parse_constant=_constant)
        if type(result) is not dict:
            raise ValueError('object required')
        canonical_bytes(result)  # Also refuse nonfinite exponent overflow / surrogate text.
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PermissionError('invalid IPC JSON') from exc
    return result


def encode_ipc_message(value: dict[str, Any]) -> bytes:
    try:
        raw = canonical_bytes(value) + b'\n'
    except (ValueError, TypeError, RecursionError) as exc:
        raise PermissionError('invalid IPC value') from exc
    parse_one_ipc_message(raw)
    return raw


def identity(value: dict[str, Any]) -> str:
    return hashlib.sha256(encode_ipc_message(value)[:-1]).hexdigest()


def _envelope(value, keys, *, now_ms, ttl):
    if type(value) is not dict or set(value) != keys:
        raise PermissionError('missing or extra wire fields')
    if type(now_ms) is not int or now_ms < 0 or type(value['expires_at_ms']) is not int or not now_ms < value['expires_at_ms'] <= now_ms + ttl:
        raise PermissionError('expired or excessive TTL')
    if not hex_value(value['run_id'], 32) or not hex_value(value['signature'], 128):
        raise PermissionError('invalid run or signature encoding')
    if 'nonce' in keys and not hex_value(value['nonce'], 32):
        raise PermissionError('invalid nonce')
    encode_ipc_message(value)


def validate_request_structure(value, policy: FrozenBrokerPolicy, *, peer_uid, now_ms):
    """Validate historical request bindings. Peer UID is a supplied observation.

    Policy activation and cryptographic authentication are deliberately NOT
    inferred. Returned unsigned bytes are only structurally consistent.
    """
    policy.validate()
    if type(peer_uid) is not int or peer_uid != policy.supervisor_uid:
        raise PermissionError('supervisor peer mismatch')
    if type(value) is not dict:
        raise PermissionError('request must be a dict')
    operation = value.get('operation')
    if operation == 'PARK_FROZEN_FOLD':
        _envelope(value, REQUEST_KEYS, now_ms=now_ms, ttl=60000)
        fixed_unit_name(value['run_id'], value['fold_idx'])
        for key in ('plan_digest','source_manifest_sha256','dependency_lock_sha256','activation_digest','grant_digest','worker_request_sha256'):
            if not hex_value(value[key],64):
                raise PermissionError('invalid request digest')
        expected = dict(plan_digest=policy.fold_plan_digests[value['fold_idx']], source_manifest_sha256=policy.source_manifest_sha256,
                        dependency_lock_sha256=policy.dependency_lock_sha256, activation_digest=policy.activation_digest)
        if any(value[key] != item for key,item in expected.items()):
            raise PermissionError('frozen policy binding mismatch')
    elif operation in ('CANCEL_FROZEN_FOLD','INGEST_FROZEN_FOLD'):
        _envelope(value, CONTROL_KEYS, now_ms=now_ms, ttl=30000)
        unit = fixed_unit_name(value['run_id'],value['fold_idx'])
        if not hex_value(value['park_request_sha256'],64) or not hex_value(value['invocation_id'],32) or value['control_group'] != '/vixana-stage2.slice/'+unit:
            raise PermissionError('control binding mismatch')
        if operation == 'INGEST_FROZEN_FOLD' and value['invocation_id'] == '0'*32:
            raise PermissionError('ingest requires observed invocation')
    elif operation == 'RECOVER_FROZEN_RUN':
        _envelope(value, RECOVERY_KEYS, now_ms=now_ms, ttl=30000)
        if value['activation_digest'] != policy.activation_digest:
            raise PermissionError('recovery activation mismatch')
    else:
        raise PermissionError('unknown operation')
    if value['schema_version'] != SCHEMA:
        raise PermissionError('wrong schema')
    if 'token_id' in value and (type(value['token_id']) is not str or re.fullmatch('tok_[0-9a-f]{32}',value['token_id']) is None):
        raise PermissionError('invalid token identity')
    return {k:v for k,v in value.items() if k != 'signature'}


def validate_launch_structure(value, policy, *, expected_run_id, fold_idx, token_id,
                              worker_request_digest, token_attestation_digest, now_ms):
    policy.validate()
    _envelope(value, LAUNCH_KEYS, now_ms=now_ms, ttl=60000)
    unit = fixed_unit_name(expected_run_id, fold_idx)
    expected = dict(schema_version=PROTECTED_LAUNCH_SCHEMA,run_id=expected_run_id,fold_idx=fold_idx,
        unit_name=unit,gate_socket=str(fixed_gate_socket(expected_run_id,fold_idx)),token_id=token_id,
        worker_request_digest=worker_request_digest,token_attestation_digest=token_attestation_digest,
        plan_digest=policy.fold_plan_digests[fold_idx],source_manifest_sha256=policy.source_manifest_sha256)
    if (type(value['fold_idx']) is not int or not hex_value(worker_request_digest,64)
            or not hex_value(token_attestation_digest,64) or type(token_id) is not str
            or re.fullmatch('tok_[0-9a-f]{32}',token_id) is None
            or any(value[k] != v for k,v in expected.items())):
        raise PermissionError('launch binding mismatch')
    return {k:v for k,v in value.items() if k != 'signature'}


def build_park_payload(policy, *, run_id, fold_idx, nonce, token_id, grant_digest, worker_request_bytes, expires_at_ms, now_ms):
    """Produce unsigned identity-preserving data; never signs or creates tokens."""
    if type(worker_request_bytes) is not bytes or not 0 < len(worker_request_bytes) <= 1048576:
        raise PermissionError('bounded worker request bytes required')
    fixed_unit_name(run_id, fold_idx)
    value = dict(schema_version=SCHEMA, operation='PARK_FROZEN_FOLD',run_id=run_id,fold_idx=fold_idx,
        nonce=nonce,expires_at_ms=expires_at_ms,token_id=token_id,plan_digest=policy.fold_plan_digests[fold_idx],
        source_manifest_sha256=policy.source_manifest_sha256,dependency_lock_sha256=policy.dependency_lock_sha256,
        activation_digest=policy.activation_digest,grant_digest=grant_digest,
        worker_request_sha256=hashlib.sha256(worker_request_bytes).hexdigest())
    # An encoding placeholder is used only to reuse structural checks and is not returned.
    validate_request_structure({**value,'signature':'0'*128},policy,peer_uid=policy.supervisor_uid,now_ms=now_ms)
    return value
