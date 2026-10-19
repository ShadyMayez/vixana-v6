"""Detached Stage 2 request-signing boundary.

The broker never imports or calls a signer.  This module constructs canonical
unsigned bytes and accepts only a detached signature returned by a separately
authorized external signer.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from backend.automl.v6.canonical import canonical_bytes

from .stage2_broker_plan import FrozenBrokerPolicy
from .stage2_protocol import build_park_payload, encode_ipc_message, parse_canonical_ipc_message


SIGNING_SCHEMA = 'vixana.stage2.external-signing-request/1'


@dataclass(frozen=True)
class ExternalSigningRequest:
    unsigned_request: dict[str, Any]
    canonical_unsigned_bytes: bytes
    unsigned_sha256: str
    pinned_public_key_sha256: str

    def __post_init__(self):
        if (type(self.unsigned_request) is not dict
                or type(self.canonical_unsigned_bytes) is not bytes
                or self.canonical_unsigned_bytes != canonical_bytes(self.unsigned_request)
                or hashlib.sha256(self.canonical_unsigned_bytes).hexdigest() != self.unsigned_sha256
                or re.fullmatch(r'[0-9a-f]{64}', self.pinned_public_key_sha256) is None):
            raise PermissionError('invalid external signing request')

    def receipt(self) -> dict[str, Any]:
        return {
            'schema': SIGNING_SCHEMA,
            'unsigned_request_sha256': self.unsigned_sha256,
            'pinned_public_key_sha256': self.pinned_public_key_sha256,
            'canonical_bytes_length': len(self.canonical_unsigned_bytes),
            'signer_present': False,
            'private_key_loaded_by_broker': False,
            'execution_authorized': False,
        }


def construct_external_signing_request(
        policy: FrozenBrokerPolicy, *, run_id: str, fold_idx: int, nonce: str,
        token_id: str, grant_digest: str, worker_request_bytes: bytes,
        expires_at_ms: int, now_ms: int) -> ExternalSigningRequest:
    policy.validate()
    if nonce == '0' * 32:
        raise PermissionError('zero nonce is not permitted')
    unsigned = build_park_payload(
        policy, run_id=run_id, fold_idx=fold_idx, nonce=nonce,
        token_id=token_id, grant_digest=grant_digest,
        worker_request_bytes=worker_request_bytes, expires_at_ms=expires_at_ms,
        now_ms=now_ms)
    raw = canonical_bytes(unsigned)
    public_key = bytes.fromhex(policy.supervisor_public_key_hex)
    return ExternalSigningRequest(
        unsigned_request=unsigned, canonical_unsigned_bytes=raw,
        unsigned_sha256=hashlib.sha256(raw).hexdigest(),
        pinned_public_key_sha256=hashlib.sha256(public_key).hexdigest(),
    )


def request_detached_signature(
        request: ExternalSigningRequest,
        signer: Callable[[bytes], bytes] | None) -> bytes:
    """Call an injected external signer; no key object or key path is accepted."""
    if type(request) is not ExternalSigningRequest or signer is None or not callable(signer):
        raise PermissionError('separately supplied external signer required')
    signature = signer(request.canonical_unsigned_bytes)
    if type(signature) is not bytes or len(signature) != 64:
        raise PermissionError('external signer returned malformed Ed25519 signature')
    return signature


def attach_detached_signature(
        request: ExternalSigningRequest, *, signature: bytes,
        pinned_public_key_hex: str) -> bytes:
    """Verify the detached result before producing one canonical broker frame."""
    if (type(request) is not ExternalSigningRequest or type(signature) is not bytes
            or len(signature) != 64 or type(pinned_public_key_hex) is not str
            or re.fullmatch(r'[0-9a-f]{64}', pinned_public_key_hex) is None):
        raise PermissionError('invalid detached signature or pinned public key')
    public_bytes = bytes.fromhex(pinned_public_key_hex)
    if hashlib.sha256(public_bytes).hexdigest() != request.pinned_public_key_sha256:
        raise PermissionError('external signer public-key identity mismatch')
    try:
        Ed25519PublicKey.from_public_bytes(public_bytes).verify(
            signature, request.canonical_unsigned_bytes)
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise PermissionError('external signer signature verification failed') from exc
    frame = encode_ipc_message({**request.unsigned_request, 'signature': signature.hex()})
    parse_canonical_ipc_message(frame)
    return frame
