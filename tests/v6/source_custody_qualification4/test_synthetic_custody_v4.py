"""Synthetic-only R3 producer tests; no network or real dataset access."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest


SOURCE = Path(__file__).resolve().parents[3] / 'scripts/successor_preparation/source_custody_qualification4/synthetic_custody_v4.py'
spec = importlib.util.spec_from_file_location('synthetic_custody_v4_test', SOURCE)
custody = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = custody
spec.loader.exec_module(custody)


def context():
    return custody.SourceContext('synthetic:r3', 'v1', 'synthetic://r3', 'epoch-1', 'raw-transfer-bytes')


def ingest(store, attempt=1):
    return store.ingest(context(), [b'abcd'], expected_bytes=4, max_bytes=4,
                        expected_sha256=hashlib.sha256(b'abcd').hexdigest(), attempt=attempt)


def rejected(store):
    try:
        return store.get(context()) is None
    except custody.CustodyError:
        return True


def test_success_commit_and_reopen(tmp_path):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        assert ingest(store)['disposition'] == 'NEW'
        assert store.get_attempt(context(), 1)['state'] == 'COMMITTED'
        assert store.get(context())['attempt'] == 1
    with custody.SyntheticCustody(root) as store:
        assert store.get(context())['attempt'] == 1
        assert ingest(store, 2)['disposition'] == 'DUPLICATE'


@pytest.mark.parametrize('target', ['receipt_directory', 'final_journal_file', 'final_journal_directory'])
def test_transient_failure_quarantines_and_reopen_rejects(tmp_path, monkeypatch, target):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        journal_dirs = 0
        triggered = False
        def inject(fd):
            nonlocal journal_dirs, triggered
            if fd == store.attempts_fd:
                journal_dirs += 1
            should_fail = (
                (target == 'receipt_directory' and fd == store.receipts_fd) or
                (target == 'final_journal_directory' and fd == store.attempts_fd and journal_dirs == 3) or
                (target == 'final_journal_file' and fd not in
                 (store.root_fd, store.blobs_fd, store.tmp_fd, store.attempts_fd,
                  store.receipts_fd, store.quarantine_fd) and
                 journal_dirs == 2 and (root / 'receipts' / (context().key() + '.json')).exists())
            )
            if should_fail and not triggered:
                triggered = True
                raise OSError('synthetic transient persistence failure')
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', inject)
            with pytest.raises(OSError):
                ingest(store)
        assert triggered
        assert rejected(store)
        assert store.get_attempt(context(), 1)['state'] != 'COMPLETED'
        assert (root / 'quarantine' / (context().key() + '-1.json')).exists()
        with pytest.raises(custody.CustodyError):
            ingest(store)
    with custody.SyntheticCustody(root) as reopened:
        assert rejected(reopened)
        assert ingest(reopened, 2)['disposition'] == 'NEW'
        assert reopened.get(context())['attempt'] == 2


def test_two_sync_failures_fail_stop(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        journal_dirs = 0
        def inject(fd):
            nonlocal journal_dirs
            if fd == store.attempts_fd:
                journal_dirs += 1
            if (fd == store.attempts_fd and journal_dirs == 3) or fd == store.quarantine_fd:
                raise OSError('persistent synthetic storage failure')
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', inject)
            with pytest.raises(OSError):
                ingest(store)
        assert store.unsafe
        with pytest.raises(custody.CustodyError, match='fail-stopped'):
            store.get(context())
        with pytest.raises(custody.CustodyError, match='fail-stopped'):
            ingest(store, 2)
    # Restart after unresolved persistence failure is deliberately not claimed safe.


def test_reader_is_blocked_during_final_sync(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        journal_dirs = 0
        observed = []
        def inspect(fd):
            nonlocal journal_dirs
            if fd == store.attempts_fd:
                journal_dirs += 1
                if journal_dirs == 3:
                    with pytest.raises(custody.CustodyError):
                        store.get(context())
                    with pytest.raises(BlockingIOError):
                        custody.SyntheticCustody(root)
                    observed.append(True)
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', inspect)
            ingest(store)
        assert observed == [True]


def test_corrupt_receipt_rejected_on_reopen(tmp_path):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store)
    path = root / 'receipts' / (context().key() + '.json')
    path.write_text('{}')
    with pytest.raises(custody.CustodyError):
        custody.SyntheticCustody(root)


@pytest.mark.parametrize('boundary', [
    'reservation_directory', 'body_file', 'blob_directory',
    'receipt_stage_file', 'receipt_publication', 'final_journal_publication',
])
def test_other_precommit_failures_are_not_admitted(tmp_path, monkeypatch, boundary):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original_fsync, original_link, original_replace = os.fsync, os.link, os.replace
        attempts_syncs = 0
        attempt_replaces = 0
        triggered = False
        def fsync(fd):
            nonlocal attempts_syncs, triggered
            path = os.readlink(f'/proc/self/fd/{fd}')
            if fd == store.attempts_fd:
                attempts_syncs += 1
            match = ((boundary == 'reservation_directory' and fd == store.attempts_fd and attempts_syncs == 1) or
                     (boundary == 'body_file' and '/tmp/.stage-' in path) or
                     (boundary == 'blob_directory' and fd == store.blobs_fd) or
                     (boundary == 'receipt_stage_file' and '/receipts/.record-' in path))
            if match and not triggered:
                triggered = True
                raise OSError('synthetic precommit failure')
            return original_fsync(fd)
        def link(src, dst, **kwargs):
            nonlocal triggered
            if boundary == 'receipt_publication' and kwargs.get('dst_dir_fd') == store.receipts_fd:
                triggered = True
                raise OSError('synthetic receipt publication failure')
            return original_link(src, dst, **kwargs)
        def replace(src, dst, **kwargs):
            nonlocal attempt_replaces, triggered
            if kwargs.get('dst_dir_fd') == store.attempts_fd:
                attempt_replaces += 1
                if boundary == 'final_journal_publication' and attempt_replaces == 2:
                    triggered = True
                    raise OSError('synthetic final journal publication failure')
            return original_replace(src, dst, **kwargs)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', fsync)
            patcher.setattr(custody.os, 'link', link)
            patcher.setattr(custody.os, 'replace', replace)
            with pytest.raises(OSError):
                ingest(store)
        assert triggered
        assert rejected(store)
        assert not store.unsafe
        with pytest.raises(custody.CustodyError):
            ingest(store)
    with custody.SyntheticCustody(root) as reopened:
        assert rejected(reopened)


def test_failed_quarantine_sync_is_indeterminate(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        def fail(fd):
            if fd in (store.receipts_fd, store.quarantine_fd):
                raise OSError('persistent synthetic failure')
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', fail)
            with pytest.raises(OSError):
                ingest(store)
        assert store.unsafe
        with pytest.raises(custody.CustodyError, match='fail-stopped'):
            store.get(context())


def test_failed_quarantine_publication_is_indeterminate(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original_fsync, original_link = os.fsync, os.link
        def fail_sync(fd):
            if fd == store.receipts_fd:
                raise OSError('receipt persistence failure')
            return original_fsync(fd)
        def fail_link(src, dst, **kwargs):
            if kwargs.get('dst_dir_fd') == store.quarantine_fd:
                raise OSError('quarantine publication failure')
            return original_link(src, dst, **kwargs)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', fail_sync)
            patcher.setattr(custody.os, 'link', fail_link)
            with pytest.raises(OSError):
                ingest(store)
        assert store.unsafe
        with pytest.raises(custody.CustodyError, match='fail-stopped'):
            store.get(context())


@pytest.mark.parametrize('mutation', ['reserved', 'failed', 'indeterminate', 'missing', 'digest_mismatch'])
def test_reader_requires_matching_committed_attempt(tmp_path, mutation):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store)
    attempt_path = root / 'attempts' / (context().key() + '-1.json')
    record = json.loads(attempt_path.read_text())
    if mutation == 'missing':
        attempt_path.unlink()
    else:
        if mutation == 'digest_mismatch':
            record['sha256'] = '0' * 64
        else:
            record['state'] = mutation.upper()
        attempt_path.write_text(json.dumps(record))
    with custody.SyntheticCustody(root) as reopened:
        with pytest.raises(custody.CustodyError):
            reopened.get(context())


def test_pending_receipt_is_not_visible_at_receipt_sync(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        observed = []
        def inspect(fd):
            if fd == store.receipts_fd:
                assert store.get_attempt(context(), 1)['state'] == 'COMMIT_PENDING'
                with pytest.raises(custody.CustodyError):
                    store.get(context())
                observed.append(True)
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', inspect)
            ingest(store)
        assert observed == [True]


def test_public_attempt_apis_fail_stop_but_raw_record_is_preserved(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        original = os.fsync
        attempt_dirs = 0
        def fail(fd):
            nonlocal attempt_dirs
            if fd == store.attempts_fd:
                attempt_dirs += 1
            if (fd == store.attempts_fd and attempt_dirs == 3) or fd == store.quarantine_fd:
                raise OSError('independent HR3 persistent commit and quarantine failure')
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', fail)
            with pytest.raises(OSError):
                ingest(store)
        assert store.unsafe
        assert store._read_attempt_raw(context(), 1)['state'] == 'COMMITTED'
        for read in (lambda: store.get(context()),
                     lambda: store.get_attempt(context(), 1),
                     lambda: store.list_attempts(context()),
                     lambda: ingest(store, 2)):
            with pytest.raises(custody.CustodyError, match='fail-stopped'):
                read()


@pytest.mark.parametrize('boundary', ['file', 'directory'])
def test_failed_duplicate_is_quarantined_without_harming_original(tmp_path, monkeypatch, boundary):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store, 1)
        original = os.fsync
        attempt_dirs = 0
        triggered = False
        def fail(fd):
            nonlocal attempt_dirs, triggered
            if fd == store.attempts_fd:
                attempt_dirs += 1
            path = os.readlink(f'/proc/self/fd/{fd}')
            match = ((boundary == 'directory' and fd == store.attempts_fd and attempt_dirs == 3) or
                     (boundary == 'file' and '/attempts/.record-' in path and attempt_dirs == 2))
            if match and not triggered:
                triggered = True
                raise OSError('duplicate final persistence failure')
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', fail)
            with pytest.raises(OSError):
                ingest(store, 2)
        assert triggered
        assert store._read_attempt_raw(context(), 2)['state'] in ('COMMIT_PENDING', 'COMMITTED')
        effective = store.get_attempt(context(), 2)
        assert effective['state'] == 'QUARANTINED'
        assert effective['scientific_commit_validated'] is False
        assert store.get_attempt(context(), 1)['scientific_commit_validated'] is True
        assert store.get(context())['attempt'] == 1
        assert [x['state'] for x in store.list_attempts(context())] == ['COMMITTED', 'QUARANTINED']
        with pytest.raises(custody.CustodyError):
            ingest(store, 2)
    with custody.SyntheticCustody(root) as reopened:
        assert reopened.get_attempt(context(), 2)['state'] == 'QUARANTINED'
        assert reopened.get_attempt(context(), 1)['scientific_commit_validated'] is True
        assert reopened.get(context())['attempt'] == 1
        assert ingest(reopened, 3)['disposition'] == 'DUPLICATE'
        assert reopened.get_attempt(context(), 3)['scientific_commit_validated'] is True


def test_duplicate_pending_and_public_finalization_gate(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store, 1)
        original = os.fsync
        attempt_dirs = 0
        pending_seen = finalizing_seen = False
        def inspect(fd):
            nonlocal attempt_dirs, pending_seen, finalizing_seen
            if fd == store.attempts_fd:
                attempt_dirs += 1
                if attempt_dirs == 2:
                    pending_seen = store.get_attempt(context(), 2)['state'] == 'COMMIT_PENDING'
                if attempt_dirs == 3:
                    assert store.finalizing
                    for read in (lambda: store.get(context()),
                                 lambda: store.get_attempt(context(), 2),
                                 lambda: store.list_attempts(context())):
                        with pytest.raises(custody.CustodyError):
                            read()
                    finalizing_seen = True
            return original(fd)
        with monkeypatch.context() as patcher:
            patcher.setattr(custody.os, 'fsync', inspect)
            assert ingest(store, 2)['disposition'] == 'DUPLICATE'
        assert pending_seen and finalizing_seen
        assert store.get_attempt(context(), 2)['scientific_commit_validated'] is True


def test_public_quarantine_and_identity_validation(tmp_path):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store, 1)
        assert store.get_attempt(context(), 2) is None
        assert store.get_attempt(context(), 1)['evidence_class'] == 'VERIFIED_EFFECTIVE_ATTEMPT'
    attempt_path = root / 'attempts' / (context().key() + '-1.json')
    raw = json.loads(attempt_path.read_text())
    raw['context_key'] = '0' * 64
    attempt_path.write_text(json.dumps(raw))
    with custody.SyntheticCustody(root) as store:
        with pytest.raises(custody.CustodyError):
            store.get_attempt(context(), 1)
        with pytest.raises(custody.CustodyError):
            store.list_attempts(context())


def test_quarantine_only_attempt_remains_visible_as_noncommitted(tmp_path):
    with custody.SyntheticCustody(tmp_path / 'root') as store:
        store._quarantine(context(), 7, 'synthetic reservation publication failure')
        effective = store.get_attempt(context(), 7)
        assert effective['state'] == 'QUARANTINED'
        assert effective['scientific_commit_validated'] is False
        assert [x['attempt'] for x in store.list_attempts(context())] == [7]
        with pytest.raises(custody.CustodyError):
            ingest(store, 7)


def test_invalid_quarantine_record_rejects_verified_access(tmp_path):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store)
    quarantine_path = root / 'quarantine' / (context().key() + '-1.json')
    quarantine_path.write_text(json.dumps({'context_key': context().key(), 'attempt': 1,
                                           'state': 'COMMITTED'}))
    with custody.SyntheticCustody(root) as store:
        with pytest.raises(custody.CustodyError):
            store.get_attempt(context(), 1)
        with pytest.raises(custody.CustodyError):
            store.list_attempts(context())
        with pytest.raises(custody.CustodyError):
            store.get(context())


def test_committed_attempt_intent_mismatch_is_not_verified(tmp_path):
    root = tmp_path / 'root'
    with custody.SyntheticCustody(root) as store:
        ingest(store)
    attempt_path = root / 'attempts' / (context().key() + '-1.json')
    raw = json.loads(attempt_path.read_text())
    raw['expected_bytes'] = 5
    attempt_path.write_text(json.dumps(raw))
    with custody.SyntheticCustody(root) as store:
        with pytest.raises(custody.CustodyError):
            store.get_attempt(context(), 1)
        with pytest.raises(custody.CustodyError):
            store.get(context())
