"""Offline immutable-byte reservation transcript, adapted from REC-2282.

No disk, locks, authority, IPC peer lookup, or launch. A caller-owned tail/count
anchor detects truncation; a self-computed hash chain alone authenticates nothing.
Ordering is reserve -> arm -> observe -> terminal control. Spent slots never reset.
"""
from __future__ import annotations
import hashlib
from .stage2_protocol import hex_value, encode_ipc_message, parse_one_ipc_message
from .stage2_broker_plan import fixed_unit_name

ZERO = '0'*64
MAX_JOURNAL_BYTES = 4194304
BASE = {'event','run_id','fold_idx','previous_sha256'}
FIELDS = {
 'PARK_RESERVED': {'nonce','token_id','worker_request_sha256','park_envelope_sha256','ordinal'},
 'COLLECTOR_ARMED': {'boot_id','source_sha256','armed_boottime_ns','fold_deadline_boottime_ns','run_deadline_boottime_ns'},
 'UNIT_OBSERVED': {'invocation_id','pid','pid_start_ticks','control_group'},
 'CANCEL_REQUESTED': {'nonce','token_id','park_request_sha256','invocation_id','control_group'},
 'INGEST_RESERVED': {'nonce','token_id','park_request_sha256','invocation_id','control_group','terminal_evidence_sha256','collector_evidence_sha256'},
}


def _positive(value):
    return type(value) is int and value > 0


def validate_transcript(raw: bytes, *, expected_tail: str, expected_count: int):
    if (type(raw) is not bytes or len(raw)>MAX_JOURNAL_BYTES or (raw and not raw.endswith(b'\n'))
            or not hex_value(expected_tail,64) or type(expected_count) is not int or expected_count<0):
        raise PermissionError('invalid journal or anchor')
    events=[]; tail=ZERO; parks={}; arms={}; units={}; nonces=set(); tokens=set(); terminal=set(); first=None
    for line in raw.splitlines(keepends=True):
        event=parse_one_ipc_message(line)
        kind=event.get('event')
        if type(kind) is not str or kind not in FIELDS or set(event) != BASE | FIELDS[kind] or event['previous_sha256']!=tail:
            raise PermissionError('journal shape or chain mismatch')
        fixed_unit_name(event['run_id'],event['fold_idx'])
        key=(event['run_id'],event['fold_idx'])
        if 'nonce' in event:
            if not hex_value(event['nonce'],32) or event['nonce'] in nonces:
                raise PermissionError('nonce replay')
            nonces.add(event['nonce'])
        if kind=='PARK_RESERVED':
            if (len(parks)>=3 or key in parks or (parks and event['run_id']!=next(iter(parks))[0])
                    or type(event['token_id']) is not str
                    or event['token_id'] in tokens or not event['token_id'].startswith('tok_')
                    or not hex_value(event['token_id'][4:],32)
                    or type(event['ordinal']) is not int or event['ordinal']!=len(parks)+1
                    or not all(hex_value(event[k],64) for k in ('worker_request_sha256','park_envelope_sha256'))):
                raise PermissionError('reservation replay or malformed identity')
            parks[key]=event;tokens.add(event['token_id'])
        else:
            if key not in parks or key in terminal:
                raise PermissionError('missing park or terminal slot')
            if kind=='COLLECTOR_ARMED':
                if (key in arms or not hex_value(event['boot_id'],32) or not hex_value(event['source_sha256'],64)
                        or not all(_positive(event[k]) for k in ('armed_boottime_ns','fold_deadline_boottime_ns','run_deadline_boottime_ns'))
                        or event['armed_boottime_ns']>=event['run_deadline_boottime_ns']
                        or event['fold_deadline_boottime_ns']!=min(event['armed_boottime_ns']+60000000000,event['run_deadline_boottime_ns'])):
                    raise PermissionError('invalid collector arm')
                if first is None:
                    first=event
                    if first['run_deadline_boottime_ns']!=first['armed_boottime_ns']+210000000000:
                        raise PermissionError('invalid whole-run deadline')
                if (any(event[k]!=first[k] for k in ('run_id','boot_id','source_sha256','run_deadline_boottime_ns'))
                        or event['armed_boottime_ns'] < max([first['armed_boottime_ns'], *[a['armed_boottime_ns'] for a in arms.values()]])):
                    raise PermissionError('whole-run collector identity changed')
                arms[key]=event
            elif kind=='UNIT_OBSERVED':
                if (key not in arms or key in units or not hex_value(event['invocation_id'],32)
                        or event['invocation_id']=='0'*32 or not _positive(event['pid']) or not _positive(event['pid_start_ticks'])
                        or any(event['invocation_id']==u['invocation_id'] or (event['pid'],event['pid_start_ticks'])==(u['pid'],u['pid_start_ticks']) for u in units.values())
                        or event['control_group']!='/vixana-stage2.slice/'+fixed_unit_name(*key)):
                    raise PermissionError('invalid unit observation')
                units[key]=event
            else:
                park=parks[key]
                if (event['token_id']!=park['token_id'] or event['park_request_sha256']!=park['worker_request_sha256']
                        or not hex_value(event['invocation_id'],32)
                        or event['control_group']!='/vixana-stage2.slice/'+fixed_unit_name(*key)):
                    raise PermissionError('control does not match reservation')
                if key in units:
                    if event['invocation_id']!=units[key]['invocation_id']:
                        raise PermissionError('invocation substitution')
                elif kind!='CANCEL_REQUESTED' or event['invocation_id']!='0'*32:
                    raise PermissionError('unobserved control identity')
                if kind=='INGEST_RESERVED' and not all(hex_value(event[k],64) for k in ('terminal_evidence_sha256','collector_evidence_sha256')):
                    raise PermissionError('missing terminal evidence identities')
                terminal.add(key)
        encoded=encode_ipc_message(event)
        if encoded!=line:
            raise PermissionError('noncanonical journal record')
        tail=hashlib.sha256(encoded[:-1]).hexdigest();events.append(event)
    if tail!=expected_tail or len(events)!=expected_count:
        raise PermissionError('journal differs from independent anchor')
    return dict(events=events,tail=tail,count=len(events),reserved_attempts=len(parks),
                no_retry=True,execution_authorized=False,authenticated=False)


class OfflineJournal:
    """Immutable snapshots and atomic local updates; not a durable live journal."""
    def __init__(self):
        self._raw=b'';self._tail=ZERO;self._count=0

    @classmethod
    def restore(cls, raw: bytes, *, expected_tail: str, expected_count: int):
        validate_transcript(raw,expected_tail=expected_tail,expected_count=expected_count)
        result=cls();result._raw=raw;result._tail=expected_tail;result._count=expected_count
        return result

    def snapshot(self):
        return self._raw,self._tail,self._count

    def recover(self):
        return validate_transcript(self._raw,expected_tail=self._tail,expected_count=self._count)

    def append(self, event):
        if type(event) is not dict or 'previous_sha256' in event:
            raise PermissionError('event or caller chain field invalid')
        value={**event,'previous_sha256':self._tail}
        encoded=encode_ipc_message(value)
        tail=hashlib.sha256(encoded[:-1]).hexdigest()
        raw=self._raw+encoded
        result=validate_transcript(raw,expected_tail=tail,expected_count=self._count+1)
        # Validate everything before publishing any state; refused updates leave
        # the previous immutable byte snapshot untouched.
        self._raw,self._tail,self._count=raw,tail,self._count+1
        return result['events'][-1]
