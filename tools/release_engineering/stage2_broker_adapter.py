"""Inactive authenticated Stage 2 broker adapter with non-launching dispatch.

This module implements the production-capable protocol and custody boundary but
cannot launch a process. Protected deployment, credentials and journal paths
remain separately authorized operations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import socket
import struct
import time
from typing import Any, Callable

from .stage2_broker_plan import FrozenBrokerPolicy, fixed_systemd_command
from .stage2_journal import ProtectedBrokerJournal
from .stage2_protocol import (
    MAX_IPC_BYTES, Ed25519PeerVerifier, PeerCredentials, encode_ipc_message,
    hex_value, identity, parse_canonical_ipc_message,
)
from .stage2_local_authorization import LocalAuthorizationVerifier


RECEIPT_SCHEMA = 'vixana.stage2.inactive-authenticated-broker-receipt/1'
DISPATCH_SCHEMA = 'vixana.stage2.inert-dispatch-intent/1'


class DispatchRefused(RuntimeError):
    """The inert recorder refused an intent without launching anything."""


@dataclass
class InertDispatchRecorder:
    """The only accepted development dispatcher; records bytes and never launches."""
    fail_code: str | None = None
    intents: list[dict[str, Any]] = field(default_factory=list, init=False)
    non_launching: bool = field(default=True, init=False)

    def dispatch(self, intent: dict[str, Any]) -> dict[str, Any]:
        if (type(intent) is not dict or intent.get('schema') != DISPATCH_SCHEMA
                or intent.get('reservation_committed') is not True
                or intent.get('worker_launch_authorized') is not False
                or type(intent.get('command')) is not list
                or not intent['command']):
            raise DispatchRefused('INVALID_INERT_DISPATCH_INTENT')
        self.intents.append(intent)
        if self.fail_code is not None:
            raise DispatchRefused(self.fail_code)
        dispatch_id = identity(intent)[:32]
        if dispatch_id == '0' * 32:
            raise DispatchRefused('INVALID_DISPATCH_ID')
        return {
            'schema': 'vixana.stage2.inert-dispatch-result/1',
            'status': 'RECORDED_NOT_LAUNCHED',
            'dispatch_id': dispatch_id,
            'dispatch_sha256': identity(intent),
            'worker_launched': False,
        }


class AuthenticatedBrokerAdapter:
    """Authenticate one peer frame, commit custody, then record dispatch intent."""

    def __init__(self, *, policy: FrozenBrokerPolicy,
                 verifier: Ed25519PeerVerifier | LocalAuthorizationVerifier,
                 journal: ProtectedBrokerJournal, dispatcher: InertDispatchRecorder,
                 clock_ms: Callable[[], int] | None = None):
        if (type(policy) is not FrozenBrokerPolicy
                or type(verifier) not in (Ed25519PeerVerifier, LocalAuthorizationVerifier)
                or type(journal) is not ProtectedBrokerJournal
                or type(dispatcher) is not InertDispatchRecorder):
            raise TypeError('exact authenticated broker dependencies required')
        policy.validate()
        if journal.policy != policy:
            raise PermissionError('broker dependency policy identity mismatch')
        if (type(verifier) is Ed25519PeerVerifier
                and (policy.authorization_mode != 'ED25519_PINNED_PUBLIC_KEY'
                     or verifier.public_key_hex != policy.supervisor_public_key_hex)):
            raise PermissionError('Ed25519 verifier differs from frozen policy')
        if (type(verifier) is LocalAuthorizationVerifier
                and policy.authorization_mode != 'LOCAL_ROOT_POLICY_PEER'):
            raise PermissionError('local verifier differs from frozen policy')
        if dispatcher.non_launching is not True:
            raise PermissionError('development broker dispatcher must be non-launching')
        self.policy = policy
        self.verifier = verifier
        self.journal = journal
        self.dispatcher = dispatcher
        self.clock_ms = (lambda: time.time_ns() // 1_000_000) if clock_ms is None else clock_ms

    @staticmethod
    def _peer_credentials(peer: socket.socket) -> PeerCredentials:
        if not isinstance(peer, socket.socket) or peer.family != socket.AF_UNIX:
            raise PermissionError('AF_UNIX peer socket required')
        size = struct.calcsize('3i')
        raw = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size)
        if len(raw) != size:
            raise PermissionError('kernel peer credentials unavailable')
        return PeerCredentials(*struct.unpack('3i', raw))

    @staticmethod
    def _receive_one(peer: socket.socket) -> bytes:
        raw = bytearray()
        while b'\n' not in raw and len(raw) <= MAX_IPC_BYTES:
            chunk = peer.recv(min(4096, MAX_IPC_BYTES + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_IPC_BYTES or raw.count(b'\n') != 1 or not raw.endswith(b'\n'):
            raise PermissionError('broker requires exactly one bounded frame')
        return bytes(raw)

    def _dispatch_intent(self, request: dict[str, Any], reservation: dict[str, Any]) -> dict[str, Any]:
        command = fixed_systemd_command(
            self.policy, run_id=request['run_id'], fold_idx=request['fold_idx'])
        command_sha256 = hashlib.sha256(encode_ipc_message({'command': command})[:-1]).hexdigest()
        return {
            'schema': DISPATCH_SCHEMA,
            'dispatch_kind': 'INERT_RECORD_ONLY',
            'run_id': request['run_id'],
            'fold_idx': request['fold_idx'],
            'token_id': request['token_id'],
            'request_sha256': request['worker_request_sha256'],
            'envelope_sha256': identity(request),
            'reservation_tail': reservation['tail'],
            'reservation_count': reservation['count'],
            'command': list(command),
            'command_sha256': command_sha256,
            'reservation_committed': True,
            'worker_launch_authorized': False,
            'production_activation': False,
        }

    @staticmethod
    def _peer_binding(authentication: dict[str, Any]) -> dict[str, Any]:
        return {key: authentication[key] for key in (
            'verifier_id','peer_pid','peer_uid','peer_gid',
            'unsigned_request_sha256','envelope_sha256')}

    def process_connected(self, peer: socket.socket) -> dict[str, Any]:
        credentials = self._peer_credentials(peer)
        frame = self._receive_one(peer)
        request = parse_canonical_ipc_message(frame)
        if request.get('operation') != 'PARK_FROZEN_FOLD':
            raise PermissionError('inactive adapter accepts only park reservations')
        now_ms = self.clock_ms()
        if type(now_ms) is not int or now_ms < 0:
            raise PermissionError('broker clock failed closed')
        authentication = self.verifier.verify(
            request, peer_credentials=credentials, policy=self.policy, now_ms=now_ms)
        if (authentication.get('authenticated') is not True
                or authentication.get('execution_authorized') is not False
                or authentication.get('worker_launch_authorized') is not False):
            raise PermissionError('broker authentication result invalid')
        before = self.journal.recover()
        park = {
            'event': 'PARK_RESERVED',
            'run_id': request['run_id'],
            'fold_idx': request['fold_idx'],
            'nonce': request['nonce'],
            'token_id': request['token_id'],
            'worker_request_sha256': request['worker_request_sha256'],
            'park_envelope_sha256': authentication['envelope_sha256'],
            'ordinal': before['reserved_attempts'] + 1,
        }
        self.journal.append(park)
        _raw, reservation_tail, reservation_count = self.journal.snapshot()
        reservation = self.journal.verify_committed(
            expected_tail=reservation_tail, expected_count=reservation_count)
        intent = self._dispatch_intent(request, reservation)
        dispatch_sha256 = identity(intent)
        peer_sha256 = identity(self._peer_binding(authentication))
        try:
            dispatch = self.dispatcher.dispatch(intent)
            if (type(dispatch) is not dict
                    or dispatch != {
                        'schema': 'vixana.stage2.inert-dispatch-result/1',
                        'status': 'RECORDED_NOT_LAUNCHED',
                        'dispatch_id': dispatch.get('dispatch_id'),
                        'dispatch_sha256': dispatch_sha256,
                        'worker_launched': False,
                    }
                    or not hex_value(dispatch.get('dispatch_id'),32)
                    or dispatch['dispatch_id'] == '0' * 32):
                raise DispatchRefused('INVALID_INERT_DISPATCH_RESULT')
            transition = {
                'event': 'LAUNCH_OBSERVED',
                'run_id': request['run_id'],
                'fold_idx': request['fold_idx'],
                'token_id': request['token_id'],
                'park_request_sha256': request['worker_request_sha256'],
                'dispatch_sha256': dispatch_sha256,
                'dispatch_id': dispatch['dispatch_id'],
                'authenticated_peer_sha256': peer_sha256,
            }
            status = 'AUTHENTICATED_INERT_DISPATCH_RECORDED'
        except Exception as exc:
            code = str(exc) if type(exc) is DispatchRefused else 'DISPATCH_EXCEPTION'
            if (type(code) is not str or not code or len(code) > 64
                    or any(character not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for character in code)):
                code = 'DISPATCH_REFUSED'
            dispatch = {
                'schema': 'vixana.stage2.inert-dispatch-result/1',
                'status': 'FAILED_NOT_LAUNCHED',
                'dispatch_id': '0' * 32,
                'dispatch_sha256': dispatch_sha256,
                'worker_launched': False,
            }
            transition = {
                'event': 'LAUNCH_FAILED',
                'run_id': request['run_id'],
                'fold_idx': request['fold_idx'],
                'token_id': request['token_id'],
                'park_request_sha256': request['worker_request_sha256'],
                'dispatch_sha256': dispatch_sha256,
                'dispatch_id': '0' * 32,
                'authenticated_peer_sha256': peer_sha256,
                'failure_code': code,
            }
            status = 'AUTHENTICATED_INERT_DISPATCH_FAILED'
        self.journal.append(transition)
        _raw, terminal_tail, terminal_count = self.journal.snapshot()
        terminal = self.journal.verify_committed(
            expected_tail=terminal_tail, expected_count=terminal_count)
        receipt = {
            'schema': RECEIPT_SCHEMA,
            'status': status,
            'authenticated': True,
            'execution_authorized': False,
            'worker_launch_authorized': False,
            'worker_launched': False,
            'production_activated': False,
            'science_accepted': False,
            'peer': self._peer_binding(authentication),
            'request': {
                'run_id': request['run_id'], 'fold_idx': request['fold_idx'],
                'nonce': request['nonce'], 'token_id': request['token_id'],
                'worker_request_sha256': request['worker_request_sha256'],
                'envelope_sha256': authentication['envelope_sha256'],
            },
            'reservation': {
                'tail': reservation['tail'], 'count': reservation['count'],
                'journal_sha256': reservation['journal_sha256'],
            },
            'dispatch': dispatch,
            'terminal': {
                'event': transition['event'], 'tail': terminal['tail'],
                'count': terminal['count'], 'journal_sha256': terminal['journal_sha256'],
            },
        }
        encoded = encode_ipc_message(receipt)
        if len(encoded) > MAX_IPC_BYTES:
            raise PermissionError('broker receipt exceeds protocol bound')
        return receipt

    def handle_connection(self, peer: socket.socket) -> dict[str, Any]:
        try:
            receipt = self.process_connected(peer)
        except Exception:
            refusal = encode_ipc_message({
                'schema': RECEIPT_SCHEMA,
                'status': 'REFUSED',
                'authenticated': False,
                'execution_authorized': False,
                'worker_launch_authorized': False,
                'worker_launched': False,
                'production_activated': False,
                'science_accepted': False,
            })
            peer.sendall(refusal)
            raise
        peer.sendall(encode_ipc_message(receipt))
        return receipt

    def serve_one(self, listener: socket.socket) -> dict[str, Any]:
        if (not isinstance(listener, socket.socket) or listener.family != socket.AF_UNIX
                or listener.type & socket.SOCK_STREAM != socket.SOCK_STREAM):
            raise PermissionError('listening AF_UNIX stream socket required')
        peer, _address = listener.accept()
        with peer:
            return self.handle_connection(peer)
