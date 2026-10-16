"""Synthetic host control path reusing Stage 1's exclusive, crash-durable WAL.

No issuer keys or synthetic credential can enable real operation. Runtime OS
principal separation and authenticated future owner decisions are unqualified;
therefore the real entry point is unconditionally disabled.
"""
import os
from pathlib import Path
import re
import time
import threading
import stat
from .contracts import BINDINGS, PROTOCOL, canonical, digest, require, wire, sha
from ..stage1_operational.wal import DurableWAL, RECORD_TYPE_SEAL

SCOPE = 'SYNTHETIC_B2_QUALIFICATION'


def request(source, derived, candidate, implementation, environment):
    from .contracts import population, SETTINGS
    require(candidate in population(), 'CANDIDATE')
    for value in (source, derived, implementation, environment):
        require(type(value) is str and re.fullmatch('[0-9a-f]{64}', value), 'DIGEST')
    return dict(protocol=PROTOCOL, bindings=BINDINGS.copy(), scope=SCOPE, source=source,
        derived=derived, candidate=candidate, configuration=population()[candidate],
        settings=SETTINGS.copy(), implementation=implementation, environment=environment,
        resources=dict(memory_bytes=67108864, swap_bytes=0, tasks=16, cpu_percent=100,
                       deadline_seconds=5, model_bytes=65536))


def validate_request(body):
    require(type(body) is dict, 'REQUEST_TYPE')
    try:
        expected = request(body['source'], body['derived'], body['candidate'],
                           body['implementation'], body['environment'])
    except (KeyError, TypeError) as exc:
        raise ValueError('REQUEST_FIELDS') from exc
    require(canonical(body) == canonical(expected), 'REQUEST_BINDING')


class SyntheticHost:
    def __init__(self, owner_dir, worker_dir, decision_digest):
        owner, worker = Path(owner_dir), Path(worker_dir)
        require(owner.is_dir() and worker.is_dir() and not owner.is_symlink() and not worker.is_symlink(), 'HOST_DIRECTORIES')
        owner, worker = owner.resolve(), worker.resolve()
        require(owner != worker and owner not in worker.parents and worker not in owner.parents, 'WORKER_WRITE_BOUNDARY')
        require(re.fullmatch('[0-9a-f]{64}', decision_digest), 'PINNED_DECISION_REQUIRED')
        self._mutex = threading.RLock()
        self.owner = owner
        self.decision_digest = decision_digest
        self.wal = DurableWAL(str(owner / 'ledger'))

    def _events(self):
        return [wire(r.payload) for r in self.wal.records]

    def cancel(self, decision_id):
        require(type(decision_id) is str and re.fullmatch('[A-Za-z0-9_-]{1,64}', decision_id), 'DECISION_ID')
        with self._mutex:
            self.wal.append(RECORD_TYPE_SEAL, canonical(dict(event='cancel', id=decision_id)))

    def claim(self, body, now=None):
        with self._mutex:
            return self._claim(body, now)

    def _claim(self, body, now):
        validate_request(body)
        # Host-side pin comes from the fixture controller, never child input.
        fd = os.open(self.owner / 'decision.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            require(stat.S_ISREG(os.fstat(fd).st_mode) and os.fstat(fd).st_nlink == 1, 'AUTHORITY_REGULAR_FILE')
            raw = stream.read(65537)
        require(sha(raw) == self.decision_digest, 'ALTERED_AUTHORITY')
        decision = wire(raw)
        require(set(decision) == {'id', 'scope', 'decision', 'request', 'issued', 'expires'}, 'AUTHORITY_SCHEMA')
        require(decision['scope'] == SCOPE and decision['decision'] == 'SYNTHETIC_TEST_PERMISSION', 'NO_OWNER_AUTHORITY')
        require(type(decision['id']) is str and re.fullmatch('[A-Za-z0-9_-]{1,64}', decision['id']), 'DECISION_ID')
        require(type(decision['issued']) is int and type(decision['expires']) is int, 'AUTHORITY_TIME')
        now = time.time() if now is None else now
        require(decision['issued'] <= now < decision['expires'] and decision['expires']-decision['issued'] <= 3600, 'STALE_AUTHORITY')
        require(decision['request'] == digest(body), 'AUTHORITY_REQUEST')
        require(not any(e['id'] == decision['id'] for e in self._events()), 'CANCELLED_OR_REPLAYED')
        from .evaluation_reference import verify_synthetic_decision
        verify_synthetic_decision(raw, self.decision_digest, body, self._events(), now)
        event = dict(event='claim', id=decision['id'], request=digest(body), decision=self.decision_digest)
        record = self.wal.append(RECORD_TYPE_SEAL, canonical(event))
        return dict(event, wal_hash=record.record_hash.hex(), scope=SCOPE)

    def close(self):
        self.wal.close()


def authorize_real_execution(*args, **kwargs):
    raise PermissionError('REAL_PATH_B_EXECUTION_DISABLED: future owner decisions and OS custody not qualified')
