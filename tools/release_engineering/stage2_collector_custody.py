"""Inert collector-to-protected-journal custody boundary.

This module validates caller-supplied observations and commits only their
identities.  It does not inspect the host, control a service, launch a worker,
or turn an observation into authenticated execution evidence.
"""
from __future__ import annotations

from typing import Any

from backend.automl.v6.canonical import canonical_digest

from .stage2_broker_plan import FrozenBrokerPolicy, fixed_unit_name
from .stage2_evidence import FoldExpectation
from .stage2_journal import ProtectedBrokerJournal
from .stage2_terminal import (
    AttemptIdentity, CancellationExpectation, TerminalWindow,
    classify_terminal_evidence,
)


RESOURCE_SCHEMA = 'vixana.stage2.inert-resource-observation/1'
_RESOURCE_FIELDS = {
    'schema', 'run_id', 'fold_idx', 'invocation_id', 'pid', 'pid_start_ticks',
    'control_group', 'worker_oom', 'aggregate_oom', 'descendants',
    'observed_ns', 'source',
}


class InertCollectorCustody:
    """Bind inert lifecycle observations to an already reserved protected log."""

    def __init__(self, *, policy: FrozenBrokerPolicy, journal: ProtectedBrokerJournal,
                 expectations: tuple[FoldExpectation, ...]):
        if (type(policy) is not FrozenBrokerPolicy
                or type(journal) is not ProtectedBrokerJournal
                or type(expectations) is not tuple or not 1 <= len(expectations) <= 3
                or any(type(item) is not FoldExpectation for item in expectations)):
            raise TypeError('exact protected collector dependencies required')
        policy.validate()
        if (journal.policy != policy
                or len({item.run_id for item in expectations}) != 1
                or len({item.fold_idx for item in expectations}) != len(expectations)
                or any(item.source_sha256 != policy.source_manifest_sha256
                       or item.dependency_sha256 != policy.dependency_lock_sha256
                       for item in expectations)):
            raise PermissionError('collector policy or expectation identity mismatch')
        self.policy = policy
        self.journal = journal
        self._expected = {item.fold_idx: item for item in expectations}

    def _expectation(self, fold_idx: int) -> FoldExpectation:
        if type(fold_idx) is not int or fold_idx not in self._expected:
            raise PermissionError('unknown collector fold')
        return self._expected[fold_idx]

    def arm(self, *, fold_idx: int, armed_ns: int, run_deadline_ns: int) -> dict[str, Any]:
        expected = self._expectation(fold_idx)
        return self.journal.append({
            'event': 'COLLECTOR_ARMED', 'run_id': expected.run_id, 'fold_idx': fold_idx,
            'boot_id': expected.boot_id, 'source_sha256': expected.source_sha256,
            'armed_boottime_ns': armed_ns,
            'fold_deadline_boottime_ns': min(armed_ns + 60_000_000_000,
                                             run_deadline_ns),
            'run_deadline_boottime_ns': run_deadline_ns,
        })

    def observe_process(self, *, fold_idx: int, invocation_id: str, pid: int,
                        pid_start_ticks: int, control_group: str) -> dict[str, Any]:
        expected = self._expectation(fold_idx)
        if invocation_id != expected.launch_id:
            raise PermissionError('collector invocation identity substitution')
        return self.journal.append({
            'event': 'UNIT_OBSERVED', 'run_id': expected.run_id, 'fold_idx': fold_idx,
            'invocation_id': invocation_id, 'pid': pid,
            'pid_start_ticks': pid_start_ticks, 'control_group': control_group,
        })

    @staticmethod
    def _resource_identity(value: Any, *, expected: FoldExpectation,
                           terminal: dict[str, Any], unit: dict[str, Any]) -> str:
        if type(value) is not dict or set(value) != _RESOURCE_FIELDS:
            raise PermissionError('resource observation fields missing or unexpected')
        required = {
            'schema': RESOURCE_SCHEMA, 'run_id': expected.run_id,
            'fold_idx': expected.fold_idx, 'invocation_id': expected.launch_id,
            'pid': unit['pid'], 'pid_start_ticks': unit['pid_start_ticks'],
            'control_group': '/vixana-stage2.slice/' +
                             fixed_unit_name(expected.run_id, expected.fold_idx),
            'worker_oom': terminal['worker_oom'],
            'aggregate_oom': terminal['aggregate_oom'],
            'descendants': terminal['descendants'],
            'observed_ns': terminal['observed_ns'],
            'source': 'INERT_CALLER_SUPPLIED',
        }
        if any(type(value.get(key)) is not type(item) or value.get(key) != item
               for key, item in required.items()):
            raise PermissionError('resource observation identity substitution')
        return canonical_digest(value)

    def record_terminal(self, *, fold_idx: int, window: TerminalWindow,
                        terminal: dict[str, Any], resource_observation: dict[str, Any],
                        cancellation: dict[str, Any] | None = None,
                        expected_cancellation: CancellationExpectation | None = None
                        ) -> dict[str, Any]:
        expected = self._expectation(fold_idx)
        attempt = AttemptIdentity(**expected.binding())
        diagnostic = classify_terminal_evidence(
            expected=attempt, window=window, terminal=terminal,
            cancellation=cancellation, expected_cancellation=expected_cancellation)
        if diagnostic['outcome'] == 'SUCCESS_TERMINAL_CONSISTENT':
            raise PermissionError('successful terminal requires artifact ingest custody')
        state = self.journal.recover()
        key = (expected.run_id, fold_idx)
        parks = [event for event in state['events']
                 if event['event'] == 'PARK_RESERVED'
                 and (event['run_id'], event['fold_idx']) == key]
        units = [event for event in state['events']
                 if event['event'] == 'UNIT_OBSERVED'
                 and (event['run_id'], event['fold_idx']) == key]
        if len(parks) != 1 or len(units) != 1:
            raise PermissionError('terminal custody requires reserved observed process')
        park, unit = parks[0], units[0]
        resource_sha256 = self._resource_identity(
            resource_observation, expected=expected, terminal=terminal, unit=unit)
        recorded = self.journal.append({
            'event': 'TERMINAL_RECORDED', 'run_id': expected.run_id,
            'fold_idx': fold_idx, 'token_id': park['token_id'],
            'park_request_sha256': park['worker_request_sha256'],
            'invocation_id': unit['invocation_id'],
            'control_group': unit['control_group'],
            'terminal_evidence_sha256': canonical_digest(terminal),
            'resource_evidence_sha256': resource_sha256,
            'outcome': diagnostic['outcome'],
        })
        return {
            'status': 'INERT_TERMINAL_CUSTODY_RECORDED', 'event': recorded,
            'outcome': diagnostic['outcome'], 'authenticated': False,
            'execution_authorized': False, 'worker_launched': False,
            'science_accepted': False,
        }
