"""Offline immutable-byte reservation transcript, adapted from REC-2282.

The in-memory form has no disk or locks; the disposable durable fixture adds both
without authority, IPC peer lookup or launch. A hash chain alone authenticates
nothing. Ordering is reserve -> arm -> observe -> terminal control.
"""
from __future__ import annotations
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
from contextlib import contextmanager
from .stage2_protocol import (
    hex_value, encode_ipc_message, parse_canonical_ipc_message, parse_one_ipc_message,
)
from .stage2_broker_plan import FrozenBrokerPolicy, fixed_unit_name

ZERO = '0'*64
MAX_JOURNAL_BYTES = 4194304
BASE = {'event','run_id','fold_idx','previous_sha256'}
FIELDS = {
 'PARK_RESERVED': {'nonce','token_id','worker_request_sha256','park_envelope_sha256','ordinal'},
 'LAUNCH_OBSERVED': {'token_id','park_request_sha256','dispatch_sha256','dispatch_id','authenticated_peer_sha256'},
 'LAUNCH_FAILED': {'token_id','park_request_sha256','dispatch_sha256','dispatch_id','authenticated_peer_sha256','failure_code'},
 'COLLECTOR_ARMED': {'boot_id','source_sha256','armed_boottime_ns','fold_deadline_boottime_ns','run_deadline_boottime_ns'},
 'UNIT_OBSERVED': {'invocation_id','pid','pid_start_ticks','control_group'},
 'CANCEL_REQUESTED': {'nonce','token_id','park_request_sha256','invocation_id','control_group'},
 'INGEST_RESERVED': {'nonce','token_id','park_request_sha256','invocation_id','control_group','terminal_evidence_sha256','collector_evidence_sha256'},
 'TERMINAL_RECORDED': {'token_id','park_request_sha256','invocation_id','control_group',
                       'terminal_evidence_sha256','resource_evidence_sha256','outcome'},
}

TERMINAL_OUTCOMES = {
 'AGGREGATE_OOM_NO_RETRY', 'WORKER_OOM_NO_RETRY',
 'UNCERTAIN_INCOMPLETE_NO_RETRY', 'FAILED_OR_CONFLICTED_NO_RETRY',
 'CANCELLED_REPORTED_NO_RETRY', 'DEADLINE_EXCEEDED_NO_RETRY',
}


def _positive(value):
    return type(value) is int and value > 0


def validate_transcript(raw: bytes, *, expected_tail: str, expected_count: int,
                        require_launch_observed: bool = False):
    if (type(raw) is not bytes or len(raw)>MAX_JOURNAL_BYTES or (raw and not raw.endswith(b'\n'))
            or not hex_value(expected_tail,64) or type(expected_count) is not int or expected_count<0):
        raise PermissionError('invalid journal or anchor')
    if type(require_launch_observed) is not bool:
        raise PermissionError('invalid lifecycle validation mode')
    events=[]; tail=ZERO; parks={}; launches={}; arms={}; units={}; nonces=set(); tokens=set(); terminal=set(); cancellations=set(); first=None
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
            if kind in ('LAUNCH_OBSERVED','LAUNCH_FAILED'):
                park=parks[key]
                if (key in launches or event['token_id']!=park['token_id']
                        or event['park_request_sha256']!=park['worker_request_sha256']
                        or not all(hex_value(event[name],64) for name in
                                   ('dispatch_sha256','authenticated_peer_sha256'))
                        or not hex_value(event['dispatch_id'],32)):
                    raise PermissionError('launch transition identity mismatch')
                if kind=='LAUNCH_OBSERVED':
                    if event['dispatch_id']=='0'*32:
                        raise PermissionError('observed launch lacks dispatch identity')
                else:
                    if (event['dispatch_id']!='0'*32 or type(event['failure_code']) is not str
                            or re.fullmatch('[A-Z][A-Z0-9_]{0,63}',event['failure_code']) is None):
                        raise PermissionError('invalid launch failure terminal')
                    terminal.add(key)
                launches[key]=kind
            elif kind=='COLLECTOR_ARMED':
                if (key in arms or key in cancellations
                        or (require_launch_observed and launches.get(key) != 'LAUNCH_OBSERVED')
                        or not hex_value(event['boot_id'],32) or not hex_value(event['source_sha256'],64)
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
                if (key not in arms or key in units or key in cancellations
                        or not hex_value(event['invocation_id'],32)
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
                if kind=='CANCEL_REQUESTED':
                    if key in cancellations:
                        raise PermissionError('duplicate cancellation request')
                    cancellations.add(key)
                elif kind=='INGEST_RESERVED':
                    if not all(hex_value(event[k],64) for k in ('terminal_evidence_sha256','collector_evidence_sha256')):
                        raise PermissionError('missing terminal evidence identities')
                    terminal.add(key)
                else:
                    if (event['outcome'] not in TERMINAL_OUTCOMES
                            or not all(hex_value(event[k],64) for k in
                                       ('terminal_evidence_sha256','resource_evidence_sha256'))
                            or (event['outcome']=='CANCELLED_REPORTED_NO_RETRY') != (key in cancellations)):
                        raise PermissionError('invalid terminal/resource custody record')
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
    def __init__(self, *, require_launch_observed: bool = False):
        if type(require_launch_observed) is not bool:
            raise TypeError('lifecycle validation mode must be bool')
        self._raw=b'';self._tail=ZERO;self._count=0
        self._require_launch_observed=require_launch_observed

    @classmethod
    def restore(cls, raw: bytes, *, expected_tail: str, expected_count: int,
                require_launch_observed: bool = False):
        validate_transcript(raw,expected_tail=expected_tail,expected_count=expected_count,
                            require_launch_observed=require_launch_observed)
        result=cls(require_launch_observed=require_launch_observed)
        result._raw=raw;result._tail=expected_tail;result._count=expected_count
        return result

    def snapshot(self):
        return self._raw,self._tail,self._count

    def recover(self):
        return validate_transcript(self._raw,expected_tail=self._tail,expected_count=self._count,
                                   require_launch_observed=self._require_launch_observed)

    def append(self, event):
        if type(event) is not dict or 'previous_sha256' in event:
            raise PermissionError('event or caller chain field invalid')
        value={**event,'previous_sha256':self._tail}
        encoded=encode_ipc_message(value)
        tail=hashlib.sha256(encoded[:-1]).hexdigest()
        raw=self._raw+encoded
        result=validate_transcript(raw,expected_tail=tail,expected_count=self._count+1,
                                   require_launch_observed=self._require_launch_observed)
        # Validate everything before publishing any state; refused updates leave
        # the previous immutable byte snapshot untouched.
        self._raw,self._tail,self._count=raw,tail,self._count+1
        return result['events'][-1]


class DurableJournal:
    """Disposable file-backed transcript with fsync and recoverable commit anchor.

    This establishes storage ordering in synthetic tests. It is not a protected
    broker journal and provides no peer, kernel or operator authenticity.
    """
    JOURNAL = 'journal.jsonl'
    ANCHOR = 'anchor.json'

    def __init__(self, root: Path):
        self.root = Path(root)
        if self.root.is_symlink():
            raise PermissionError('durable journal root cannot be a symlink')
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.root.is_dir():
            raise PermissionError('durable journal root must be a directory')
        self.journal_path = self.root / self.JOURNAL
        self.anchor_path = self.root / self.ANCHOR
        self.lock_path = self.root / '.journal.lock'
        lock_flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
        lock_fd = os.open(self.lock_path, lock_flags, 0o600)
        os.close(lock_fd)
        if self.journal_path.exists() != self.anchor_path.exists():
            raise PermissionError('partial durable journal initialization')
        if not self.journal_path.exists():
            self._atomic_replace(self.journal_path, b'')
            self._write_anchor(b'', ZERO, 0)
        self._journal = self._restore()

    @contextmanager
    def _locked(self):
        fd = os.open(self.lock_path, os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0))
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PermissionError('durable journal lock must be regular')
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _read_regular(self, path: Path) -> bytes:
        if path.is_symlink():
            raise PermissionError('durable journal file cannot be a symlink')
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(path, flags)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PermissionError('durable journal path must be regular')
            data = bytearray()
            while True:
                block = os.read(fd, 65536)
                if not block:
                    return bytes(data)
                data.extend(block)
                if len(data) > MAX_JOURNAL_BYTES:
                    raise PermissionError('durable journal exceeds bound')
        finally:
            os.close(fd)

    def _atomic_replace(self, path: Path, raw: bytes) -> None:
        temp = self.root / ('.' + path.name + '.' + secrets.token_hex(8))
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(temp, flags, 0o600)
        try:
            view = memoryview(raw)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, path)
        directory = os.open(self.root, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def _anchor_bytes(self, raw: bytes, tail: str, count: int) -> bytes:
        value = {'schema': 'vixana.stage2.synthetic-durable-anchor/1', 'tail': tail,
                 'count': count, 'journal_sha256': hashlib.sha256(raw).hexdigest(),
                 'synthetic_only': True}
        return json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n'

    def _write_anchor(self, raw: bytes, tail: str, count: int) -> None:
        self._atomic_replace(self.anchor_path, self._anchor_bytes(raw, tail, count))

    def _parse_anchor(self) -> dict:
        try:
            value = json.loads(self._read_regular(self.anchor_path))
        except (ValueError, UnicodeError) as exc:
            raise PermissionError('invalid durable journal anchor') from exc
        if (type(value) is not dict or set(value) != {'schema', 'tail', 'count', 'journal_sha256', 'synthetic_only'}
                or value['schema'] != 'vixana.stage2.synthetic-durable-anchor/1'
                or value['synthetic_only'] is not True or not hex_value(value['tail'], 64)
                or not hex_value(value['journal_sha256'], 64)
                or type(value['count']) is not int or value['count'] < 0):
            raise PermissionError('invalid durable journal anchor')
        return value

    @staticmethod
    def _derived_tail(raw: bytes) -> tuple[str, int]:
        lines = raw.splitlines(keepends=True)
        tail = ZERO if not lines else hashlib.sha256(lines[-1][:-1]).hexdigest()
        validate_transcript(raw, expected_tail=tail, expected_count=len(lines))
        return tail, len(lines)

    def _restore(self) -> OfflineJournal:
        raw = self._read_regular(self.journal_path)
        anchor = self._parse_anchor()
        if hashlib.sha256(raw).hexdigest() == anchor['journal_sha256']:
            return OfflineJournal.restore(raw, expected_tail=anchor['tail'], expected_count=anchor['count'])
        tail, count = self._derived_tail(raw)
        if count != anchor['count'] + 1:
            raise PermissionError('unanchored durable journal divergence')
        prefix = b''.join(raw.splitlines(keepends=True)[:-1])
        if hashlib.sha256(prefix).hexdigest() != anchor['journal_sha256']:
            raise PermissionError('anchored durable journal prefix changed')
        validate_transcript(prefix, expected_tail=anchor['tail'], expected_count=anchor['count'])
        self._write_anchor(raw, tail, count)
        return OfflineJournal.restore(raw, expected_tail=tail, expected_count=count)

    def snapshot(self):
        return self._journal.snapshot()

    def recover(self):
        # Re-read disk so external truncation/tampering cannot hide behind memory.
        with self._locked():
            self._journal = self._restore()
            return self._journal.recover()

    def append(self, event, *, _fault_after_journal=False):
        with self._locked():
            self._journal = self._restore()
            raw, tail, count = self._journal.snapshot()
            candidate = OfflineJournal.restore(raw, expected_tail=tail, expected_count=count)
            recorded = candidate.append(event)
            new_raw, new_tail, new_count = candidate.snapshot()
            self._atomic_replace(self.journal_path, new_raw)
            if _fault_after_journal:
                raise RuntimeError('synthetic injected crash after journal fsync')
            self._write_anchor(new_raw, new_tail, new_count)
            self._journal = candidate
            return recorded


class ProtectedBrokerJournal:
    """Inactive production-capable custody with disposable-test construction.

    The production constructor accepts only the frozen policy journal path and
    requires a root-owned 0700 parent. Tests must use ``for_disposable_test``;
    that mode is explicitly recorded in every independent commit anchor.
    """
    JOURNAL = 'broker.jsonl'
    ANCHOR = 'broker.commit.json'
    PENDING = 'broker.commit.pending'
    LOCK = '.broker.lock'
    ANCHOR_SCHEMA = 'vixana.stage2.protected-broker-anchor/1'

    def __init__(self, policy: FrozenBrokerPolicy, *, _disposable_root=None,
                 _fault_injector=None):
        if type(policy) is not FrozenBrokerPolicy:
            raise TypeError('frozen broker policy required')
        policy.validate()
        self.policy = policy
        self.production_path = _disposable_root is None
        self.root = policy.broker_journal.parent if self.production_path else Path(_disposable_root)
        self.journal_path = self.root / self.JOURNAL
        self.anchor_path = self.root / self.ANCHOR
        self.lock_path = self.root / self.LOCK
        self._expected_uid = 0 if self.production_path else os.geteuid()
        self._expected_gid = 0 if self.production_path else os.getegid()
        self._fault_injector = _fault_injector
        self._faults_enabled = False
        self._thread_lock = threading.RLock()
        if self.production_path:
            if os.geteuid() != 0 or self.journal_path != policy.broker_journal:
                raise PermissionError('protected broker journal requires fixed root service path')
            self._dir_fd = self._open_production_root(self.root)
        else:
            self._dir_fd = self._open_disposable_root(self.root)
        self._lock_fd = -1
        try:
            self._validate_directory()
            self._lock_fd = self._open_or_create_lock()
            try:
                fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise PermissionError('protected broker journal already has a writer') from exc
            journal_exists = self._exists(self.JOURNAL)
            anchor_exists = self._exists(self.ANCHOR)
            if journal_exists != anchor_exists:
                raise PermissionError('partial protected journal initialization')
            if not journal_exists:
                if self._exists(self.PENDING):
                    raise PermissionError('orphan protected journal commit')
                self._create_regular(self.JOURNAL, b'')
                self._write_anchor(b'', ZERO, 0)
            self._journal = self._restore()
            self._faults_enabled = True
        except BaseException:
            self.close()
            raise

    @classmethod
    def for_disposable_test(cls, policy: FrozenBrokerPolicy, root: Path, *, fault_injector=None):
        """Construct protected semantics under an explicit non-production root."""
        return cls(policy, _disposable_root=Path(root), _fault_injector=fault_injector)

    @staticmethod
    def _open_production_root(path: Path) -> int:
        if not path.is_absolute() or '..' in path.parts:
            raise PermissionError('protected broker root must be absolute')
        fd = os.open('/', os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            for part in path.parts[1:]:
                next_fd = os.open(part, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) |
                                  getattr(os, 'O_NOFOLLOW', 0), dir_fd=fd)
                info = os.fstat(next_fd)
                if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                        or stat.S_IMODE(info.st_mode) & 0o022):
                    os.close(next_fd)
                    raise PermissionError('unsafe protected broker directory component')
                os.close(fd)
                fd = next_fd
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _open_disposable_root(path: Path) -> int:
        if not path.is_absolute() or '..' in path.parts or path.is_symlink():
            raise PermissionError('disposable broker root must be absolute and unsymlinked')
        fd = os.open('/', os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            for part in path.parts[1:]:
                next_fd = os.open(part, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) |
                                  getattr(os, 'O_NOFOLLOW', 0), dir_fd=fd)
                if not stat.S_ISDIR(os.fstat(next_fd).st_mode):
                    os.close(next_fd)
                    raise PermissionError('disposable broker path component is not a directory')
                os.close(fd)
                fd = next_fd
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _validate_directory(self) -> None:
        info = os.fstat(self._dir_fd)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != self._expected_uid
                or info.st_gid != self._expected_gid or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError('protected broker directory ownership or mode invalid')

    def _fault(self, phase: str) -> None:
        if self._faults_enabled and self._fault_injector is not None:
            self._fault_injector(phase)

    def _exists(self, name: str) -> bool:
        try:
            os.stat(name, dir_fd=self._dir_fd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False

    def _validate_regular_fd(self, fd: int, *, label: str) -> None:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != self._expected_uid
                or info.st_gid != self._expected_gid or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_nlink != 1):
            raise PermissionError(label + ' ownership, mode, type or link count invalid')

    def _open_or_create_lock(self) -> int:
        fd = os.open(self.LOCK, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0),
                     0o600, dir_fd=self._dir_fd)
        try:
            self._validate_regular_fd(fd, label='protected broker lock')
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _write_all(fd: int, raw: bytes) -> None:
        view = memoryview(raw)
        while view:
            written = os.write(fd, view)
            if written <= 0:
                raise OSError('zero-progress protected journal write')
            view = view[written:]

    def _create_regular(self, name: str, raw: bytes) -> None:
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                     getattr(os, 'O_NOFOLLOW', 0), 0o600, dir_fd=self._dir_fd)
        try:
            self._validate_regular_fd(fd, label='new protected broker file')
            self._write_all(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(self._dir_fd)

    def _read_regular(self, name: str, *, limit: int = MAX_JOURNAL_BYTES) -> bytes:
        fd = os.open(name, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=self._dir_fd)
        try:
            self._validate_regular_fd(fd, label='protected broker file')
            result = bytearray()
            while True:
                block = os.read(fd, 65536)
                if not block:
                    return bytes(result)
                result.extend(block)
                if len(result) > limit:
                    raise PermissionError('protected broker file exceeds bound')
        finally:
            os.close(fd)

    def _policy_sha256(self) -> str:
        value = {
            'supervisor_uid': self.policy.supervisor_uid,
            'supervisor_gid': self.policy.supervisor_gid,
            'worker_uid': self.policy.worker_uid,
            'worker_gid': self.policy.worker_gid,
            'owner_uid': self.policy.owner_uid,
            'supervisor_public_key_hex': self.policy.supervisor_public_key_hex,
            'source_manifest_sha256': self.policy.source_manifest_sha256,
            'dependency_lock_sha256': self.policy.dependency_lock_sha256,
            'deployed_python_sha256': self.policy.deployed_python_sha256,
            'activation_digest': self.policy.activation_digest,
            'fold_plan_digests': self.policy.fold_plan_digests,
            'deployed_source_root': str(self.policy.deployed_source_root),
            'deployed_python': str(self.policy.deployed_python),
            'protected_run_parent': str(self.policy.protected_run_parent),
            'supervisor_inbox': str(self.policy.supervisor_inbox),
            'broker_journal': str(self.policy.broker_journal),
            'enabled': self.policy.enabled,
        }
        return hashlib.sha256(encode_ipc_message(value)[:-1]).hexdigest()

    def _anchor_bytes(self, raw: bytes, tail: str, count: int) -> bytes:
        value = {
            'schema': self.ANCHOR_SCHEMA,
            'tail': tail,
            'count': count,
            'journal_sha256': hashlib.sha256(raw).hexdigest(),
            'policy_sha256': self._policy_sha256(),
            'protected_custody': True,
            'production_path': self.production_path,
        }
        return json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n'

    def _parse_anchor_bytes(self, raw: bytes) -> dict:
        try:
            value = parse_canonical_ipc_message(raw)
        except (PermissionError, ValueError, UnicodeError) as exc:
            raise PermissionError('invalid protected broker anchor') from exc
        fields = {'schema','tail','count','journal_sha256','policy_sha256',
                  'protected_custody','production_path'}
        if (type(value) is not dict or set(value) != fields
                or value['schema'] != self.ANCHOR_SCHEMA
                or value['protected_custody'] is not True
                or value['production_path'] is not self.production_path
                or not hex_value(value['tail'],64)
                or not hex_value(value['journal_sha256'],64)
                or value['policy_sha256'] != self._policy_sha256()
                or type(value['count']) is not int or value['count'] < 0):
            raise PermissionError('protected broker anchor identity mismatch')
        return value

    def _read_anchor(self, name: str = ANCHOR) -> dict:
        return self._parse_anchor_bytes(self._read_regular(name, limit=8192))

    def _write_anchor(self, raw: bytes, tail: str, count: int) -> None:
        if self._exists(self.PENDING):
            raise PermissionError('pending protected commit already exists')
        payload = self._anchor_bytes(raw, tail, count)
        self._fault('before_anchor_create')
        fd = os.open(self.PENDING, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                     getattr(os, 'O_NOFOLLOW', 0), 0o600, dir_fd=self._dir_fd)
        try:
            self._validate_regular_fd(fd, label='pending protected broker anchor')
            self._write_all(fd, payload)
            self._fault('after_anchor_write')
            os.fsync(fd)
            self._fault('after_anchor_fsync')
        finally:
            os.close(fd)
        os.replace(self.PENDING, self.ANCHOR, src_dir_fd=self._dir_fd, dst_dir_fd=self._dir_fd)
        self._fault('after_anchor_replace')
        os.fsync(self._dir_fd)
        self._fault('after_directory_fsync')

    def _derived_tail(self, raw: bytes) -> tuple[str, int]:
        lines = raw.splitlines(keepends=True)
        tail = ZERO if not lines else hashlib.sha256(lines[-1][:-1]).hexdigest()
        validate_transcript(raw, expected_tail=tail, expected_count=len(lines),
                            require_launch_observed=True)
        return tail, len(lines)

    def _anchor_matches(self, anchor: dict, raw: bytes, tail: str, count: int) -> bool:
        return (anchor['tail'] == tail and anchor['count'] == count
                and anchor['journal_sha256'] == hashlib.sha256(raw).hexdigest())

    def _restore(self) -> OfflineJournal:
        raw = self._read_regular(self.JOURNAL)
        anchor = self._read_anchor()
        tail, count = self._derived_tail(raw)
        if self._exists(self.PENDING):
            pending = self._read_anchor(self.PENDING)
            if (not self._anchor_matches(pending, raw, tail, count)
                    or pending['count'] != anchor['count'] + 1):
                raise PermissionError('ambiguous pending protected broker commit')
            prefix = b''.join(raw.splitlines(keepends=True)[:-1])
            if not self._anchor_matches(anchor, prefix, anchor['tail'], anchor['count']):
                raise PermissionError('pending commit has changed anchored prefix')
            validate_transcript(prefix, expected_tail=anchor['tail'], expected_count=anchor['count'],
                                require_launch_observed=True)
            os.replace(self.PENDING, self.ANCHOR, src_dir_fd=self._dir_fd,
                       dst_dir_fd=self._dir_fd)
            os.fsync(self._dir_fd)
            anchor = pending
        if self._anchor_matches(anchor, raw, tail, count):
            return OfflineJournal.restore(raw, expected_tail=tail, expected_count=count,
                                          require_launch_observed=True)
        if count != anchor['count'] + 1:
            raise PermissionError('uncommitted protected journal divergence')
        prefix = b''.join(raw.splitlines(keepends=True)[:-1])
        if not self._anchor_matches(anchor, prefix, anchor['tail'], anchor['count']):
            raise PermissionError('protected journal anchored prefix changed')
        validate_transcript(prefix, expected_tail=anchor['tail'], expected_count=anchor['count'],
                            require_launch_observed=True)
        self._write_anchor(raw, tail, count)
        return OfflineJournal.restore(raw, expected_tail=tail, expected_count=count,
                                      require_launch_observed=True)

    def append(self, event):
        with self._thread_lock:
            self._journal = self._restore()
            raw, tail, count = self._journal.snapshot()
            candidate = OfflineJournal.restore(raw, expected_tail=tail, expected_count=count,
                                               require_launch_observed=True)
            recorded = candidate.append(event)
            new_raw, new_tail, new_count = candidate.snapshot()
            delta = new_raw[len(raw):]
            self._fault('before_journal_write')
            fd = os.open(self.JOURNAL, os.O_APPEND | os.O_WRONLY |
                         getattr(os, 'O_NOFOLLOW', 0), dir_fd=self._dir_fd)
            try:
                self._validate_regular_fd(fd, label='protected broker journal')
                self._write_all(fd, delta)
                self._fault('after_journal_write')
                os.fsync(fd)
                self._fault('after_journal_fsync')
            finally:
                os.close(fd)
            self._write_anchor(new_raw, new_tail, new_count)
            self._journal = candidate
            return recorded

    def recover(self):
        with self._thread_lock:
            self._journal = self._restore()
            result = self._journal.recover()
            raw, tail, count = self._journal.snapshot()
            return {**result, 'committed': True, 'journal_sha256': hashlib.sha256(raw).hexdigest(),
                    'policy_sha256': self._policy_sha256(), 'production_path': self.production_path,
                    'tail': tail, 'count': count}

    def verify_committed(self, *, expected_tail: str, expected_count: int):
        state = self.recover()
        if state['tail'] != expected_tail or state['count'] != expected_count:
            raise PermissionError('protected journal commit verification mismatch')
        return state

    def snapshot(self):
        with self._thread_lock:
            return self._journal.snapshot()

    def close(self):
        lock_fd = getattr(self, '_lock_fd', -1)
        if lock_fd >= 0:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
                self._lock_fd = -1
        dir_fd = getattr(self, '_dir_fd', -1)
        if dir_fd >= 0:
            os.close(dir_fd)
            self._dir_fd = -1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
