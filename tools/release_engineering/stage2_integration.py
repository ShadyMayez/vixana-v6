"""Synthetic Stage 2 integration across existing custody, broker and replay seams.

No protected controller/coordinator import, worker launch, fit, genuine token,
real dataset or production credential is permitted by this module.
"""
from __future__ import annotations

from typing import Any

from .stage2_evidence import DatasetCustodyExpectation, verify_dataset_custody
from .stage2_offline_session import OfflineBrokerSession
from tools.recovery.historical_replay import recheck_archived_oof


def _controller_handoff(value: Any, custody: DatasetCustodyExpectation,
                        run_id: str, candidate_id: str) -> dict[str, Any]:
    fields = {'schema', 'run_id', 'candidate_id', 'source_sha256', 'content_commitment',
              'split_digest', 'execution_kind', 'protected_controller_executed'}
    if type(value) is not dict or set(value) != fields:
        raise PermissionError('inert controller handoff fields missing or unexpected')
    expected = {
        'schema': 'vixana.stage2.inert-controller-handoff/1',
        'run_id': run_id,
        'candidate_id': candidate_id,
        'source_sha256': custody.source_sha256,
        'content_commitment': custody.content_commitment,
        'split_digest': custody.split_digest,
        'execution_kind': 'INERT_NON_FITTING_SUBSTITUTE',
        'protected_controller_executed': False,
    }
    if value != expected:
        raise PermissionError('inert controller handoff identity substitution')
    return value


def run_synthetic_rehearsal(*, custody: DatasetCustodyExpectation,
                            source_bytes: bytes, target_bytes: bytes,
                            controller_handoff: dict[str, Any],
                            session: OfflineBrokerSession,
                            fold_steps: tuple[dict[str, Any], ...],
                            replay_records: list[dict[str, Any]],
                            replay_options: dict[str, Any]) -> dict[str, Any]:
    """Exercise the connected non-fitting contracts using inert supplied facts."""
    custody_result = verify_dataset_custody(custody, source_bytes=source_bytes,
                                            target_bytes=target_bytes)
    if type(session) is not OfflineBrokerSession or type(fold_steps) is not tuple or not fold_steps:
        raise PermissionError('explicit offline session and fold steps required')
    expectations = session.expectations
    run_id = expectations[0].run_id
    candidate_id = expectations[0].candidate_id
    if (len(fold_steps) != len(expectations)
            or any(item.run_id != run_id or item.candidate_id != candidate_id
                   or item.source_sha256 != custody.source_sha256 for item in expectations)):
        raise PermissionError('custody/session identity mismatch')
    _controller_handoff(controller_handoff, custody, run_id, candidate_id)
    lifecycle = []
    for step, expected in zip(fold_steps, expectations):
        required = {'park_frame', 'ingest_frame', 'peer_uid', 'now_ms', 'armed_ns',
                    'run_deadline_ns', 'invocation_id', 'pid', 'pid_start_ticks',
                    'control_group', 'evidence'}
        if type(step) is not dict or set(step) != required:
            raise PermissionError('fold integration step fields missing or unexpected')
        parked = session.submit(step['park_frame'], peer_uid=step['peer_uid'], now_ms=step['now_ms'])
        session.record_collector_arm(fold_idx=expected.fold_idx, armed_ns=step['armed_ns'],
                                     run_deadline_ns=step['run_deadline_ns'])
        session.record_unit_observation(fold_idx=expected.fold_idx,
            invocation_id=step['invocation_id'], pid=step['pid'],
            pid_start_ticks=step['pid_start_ticks'], control_group=step['control_group'])
        ingested = session.submit(step['ingest_frame'], peer_uid=step['peer_uid'],
                                  now_ms=step['now_ms'], evidence=step['evidence'])
        if (parked.get('synthetic_peer_authenticated') is not True
                or ingested.get('synthetic_peer_authenticated') is not True):
            raise PermissionError('synthetic peer verification missing')
        lifecycle.append({'fold_idx': expected.fold_idx, 'park': parked['status'],
                          'ingest': ingested['status']})
    replay = recheck_archived_oof(replay_records, **replay_options)
    if not replay.within_tolerance or replay.current_admission or replay.authenticated:
        raise PermissionError('offline OOF replay did not remain consistent and non-admitting')
    durable = session.recover()
    return {
        'status': 'SYNTHETIC_STAGE2_INTEGRATION_PASSED',
        'dataset_custody': custody_result['status'],
        'folds': tuple(lifecycle),
        'journal_count': durable['count'],
        'oof_rows': replay.rows_covered,
        'synthetic_peer_authenticated': True,
        'protected_controller_executed': False,
        'protected_coordinator_executed': False,
        'worker_launched': False,
        'physical_fit_performed': False,
        'authenticated': False,
        'actually_qualified': False,
        'science_accepted': False,
    }
