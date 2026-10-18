"""Connected offline request -> reservation -> evidence validation workflow.

The name and responses deliberately distinguish this from a live broker. There
is no production authority verifier, worker, socket, clock or service adapter.
Injected storage and peer fixtures remain synthetic, never extracted trust claims.
"""
from __future__ import annotations
from .stage2_protocol import validate_request_structure, identity, parse_one_ipc_message
from .stage2_journal import OfflineJournal
from .stage2_evidence import FoldExpectation, verify_fold_evidence
from .stage2_terminal import TerminalWindow


class OfflineBrokerSession:
    def __init__(self, policy, expectations: tuple[FoldExpectation, ...], *, journal=None,
                 peer_verifier=None):
        policy.validate()
        if type(expectations) is not tuple or not 1<=len(expectations)<=3 or any(type(x) is not FoldExpectation for x in expectations):
            raise PermissionError('one to three explicit fold expectations required')
        if (len({x.run_id for x in expectations})!=1 or len({x.launch_id for x in expectations})!=len(expectations)
                or len({x.fold_idx for x in expectations})!=len(expectations)
                or any(x.source_sha256!=policy.source_manifest_sha256 or x.dependency_sha256!=policy.dependency_lock_sha256 for x in expectations)):
            raise PermissionError('expected policy/run/fold mismatch')
        self.policy=policy
        self._expected={x.fold_idx:x for x in expectations}
        self._journal=OfflineJournal() if journal is None else journal
        if not all(hasattr(self._journal, name) for name in ('append', 'recover', 'snapshot')):
            raise TypeError('journal must implement append, recover and snapshot')
        self._peer_verifier=peer_verifier

    def snapshot(self):
        return self._journal.snapshot()

    @property
    def expectations(self):
        return tuple(self._expected[index] for index in sorted(self._expected))

    def recover(self):
        return self._journal.recover()

    def _request(self, frame, peer_uid, now_ms):
        request=parse_one_ipc_message(frame)
        peer = ({'synthetic_peer_authenticated': False, 'authenticated': False}
                if self._peer_verifier is None else self._peer_verifier.verify(request, peer_uid=peer_uid))
        payload=validate_request_structure(request,self.policy,peer_uid=peer_uid,now_ms=now_ms)
        if payload['run_id']!=next(iter(self._expected.values())).run_id:
            raise PermissionError('unexpected run')
        return request,payload,peer

    def submit(self, frame: bytes, *, peer_uid: int, now_ms: int, evidence=None):
        request,payload,peer=self._request(frame,peer_uid,now_ms)
        operation=payload['operation']
        if operation=='RECOVER_FROZEN_RUN':
            if evidence is not None:
                raise PermissionError('recovery cannot ingest evidence')
            return {'status':'OFFLINE_RECOVERY',**peer,**self._journal.recover(),
                    'authenticated':False}
        expected=self._expected.get(payload['fold_idx'])
        if expected is None:
            raise PermissionError('unplanned fold')
        base=dict(run_id=expected.run_id,fold_idx=expected.fold_idx)
        rows=self._journal.recover()['events']
        if operation=='PARK_FROZEN_FOLD':
            if evidence is not None or payload['worker_request_sha256']!=expected.request_sha256 or payload['grant_digest']!=expected.authorization_sha256:
                raise PermissionError('request/authorization scope substitution')
            event=dict(event='PARK_RESERVED',**base,nonce=payload['nonce'],token_id=payload['token_id'],
                       worker_request_sha256=payload['worker_request_sha256'],park_envelope_sha256=identity(request),
                       ordinal=1+sum(r['event']=='PARK_RESERVED' for r in rows))
        else:
            event=dict(event='CANCEL_REQUESTED' if operation=='CANCEL_FROZEN_FOLD' else 'INGEST_RESERVED',**base,
                       **{key:payload[key] for key in ('nonce','token_id','park_request_sha256','invocation_id','control_group')})
            if operation=='INGEST_FROZEN_FOLD':
                if type(evidence) is not dict or set(evidence)!={'records','artifacts','custody_receipts'}:
                    raise PermissionError('complete evidence inputs required')
                arms=[r for r in rows if r['event']=='COLLECTOR_ARMED' and r['fold_idx']==expected.fold_idx]
                first_arms=[r for r in rows if r['event']=='COLLECTOR_ARMED']
                if len(arms)!=1 or not first_arms:
                    raise PermissionError('collector arm missing')
                arm=arms[0]
                window=TerminalWindow(run_started_ns=first_arms[0]['armed_boottime_ns'],
                    armed_ns=arm['armed_boottime_ns'],run_deadline_ns=arm['run_deadline_boottime_ns'])
                verify_fold_evidence(expected=expected,deadline_window=window,**evidence)
                terminal=next(row for row in evidence['records'] if row['kind']=='terminal')
                if (len(arms)!=1 or terminal['armed_ns']!=arms[0]['armed_boottime_ns']
                        or terminal['deadline_ns']!=arms[0]['fold_deadline_boottime_ns']):
                    raise PermissionError('terminal observation differs from collector arm')
                event['terminal_evidence_sha256']=identity(terminal)
                event['collector_evidence_sha256']=identity({'records':evidence['records']})
            elif evidence is not None:
                raise PermissionError('cancellation cannot accept results')
        recorded=self._journal.append(event)
        return {'status':'OFFLINE_RECORDED_UNAUTHENTICATED','event':recorded,**peer,
                'authenticated':False,'execution_authorized':False,'science_accepted':False}

    def record_collector_arm(self, *, fold_idx, armed_ns, run_deadline_ns):
        if type(fold_idx) is not int or type(armed_ns) is not int or type(run_deadline_ns) is not int:
            raise PermissionError('invalid collector time or fold type')
        expected=self._expected.get(fold_idx)
        if expected is None:
            raise PermissionError('unknown fold')
        return self._journal.append(dict(event='COLLECTOR_ARMED',run_id=expected.run_id,fold_idx=fold_idx,
            boot_id=expected.boot_id,source_sha256=expected.source_sha256,armed_boottime_ns=armed_ns,
            fold_deadline_boottime_ns=min(armed_ns+60000000000,run_deadline_ns),run_deadline_boottime_ns=run_deadline_ns))

    def record_unit_observation(self, *, fold_idx, invocation_id, pid, pid_start_ticks, control_group):
        if type(fold_idx) is not int:
            raise PermissionError('invalid fold type')
        expected=self._expected.get(fold_idx)
        if expected is None or invocation_id!=expected.launch_id:
            raise PermissionError('unknown fold or launch identity')
        return self._journal.append(dict(event='UNIT_OBSERVED',run_id=expected.run_id,fold_idx=fold_idx,
            invocation_id=invocation_id,pid=pid,pid_start_ticks=pid_start_ticks,control_group=control_group))
