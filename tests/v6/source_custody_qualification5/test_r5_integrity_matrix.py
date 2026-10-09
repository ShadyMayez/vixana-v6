"""Frozen R5 synthetic producer matrix; no network or real source bytes."""
from __future__ import annotations
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC_PATH = ROOT / 'backend/outputs/successor_preparation/successor_pre2/reviews/source_custody_qualification5/r5_synthetic_fixture_spec.json'
SPEC = json.loads(SPEC_PATH.read_text())
SOURCE = ROOT / 'scripts/successor_preparation/source_custody_qualification5/synthetic_custody_v5.py'
_loader = importlib.util.spec_from_file_location('r5_matrix_target', SOURCE)
m = importlib.util.module_from_spec(_loader)
sys.modules[_loader.name] = m
_loader.loader.exec_module(m)
BODY = bytes.fromhex(SPEC['body_hex'])
ALT = bytes.fromhex(SPEC['alternative_body_hex'])


def ctx():
    return m.SourceContext(**SPEC['synthetic_context'])


def ingest(store, attempt=1, body=BODY):
    return store.ingest(ctx(), [body], expected_bytes=len(body), max_bytes=len(body),
                        expected_sha256=hashlib.sha256(body).hexdigest(), attempt=attempt)


def receipt_path(root):
    return root / 'receipts' / (ctx().key() + '.json')


def attempt_path(root, attempt=1):
    return root / 'attempts' / (ctx().key() + f'-{attempt}.json')


def quarantine_path(root, attempt=1):
    return root / 'quarantine' / (ctx().key() + f'-{attempt}.json')


def change(path, field, value=None, remove=False):
    record = json.loads(path.read_text())
    if remove:
        del record[field]
    else:
        record[field] = value
    with path.open('w') as stream:
        json.dump(record, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def assert_public_rejects(store, attempt=1):
    for call in (lambda: store.get(ctx()),
                 lambda: store.get_attempt(ctx(), attempt),
                 lambda: store.list_attempts(ctx())):
        with pytest.raises(m.CustodyError):
            call()


def fault(root, monkeypatch, *, duplicate=False, boundary='directory', persistent=False):
    with m.SyntheticCustody(root) as store:
        if duplicate:
            ingest(store, 1)
        original = os.fsync
        dirs = 0
        primary = False
        secondary = False
        quarantine_confirmed = False
        timeline = []
        def sync(fd):
            nonlocal dirs, primary, secondary, quarantine_confirmed
            path = os.readlink(f'/proc/self/fd/{fd}')
            if fd == store.attempts_fd:
                dirs += 1
                timeline.append(f'attempt_dir_{dirs}')
            if fd == store.receipts_fd:
                timeline.append('receipt_dir')
            match = ((boundary == 'receipt' and fd == store.receipts_fd) or
                     (boundary == 'file' and '/attempts/.record-' in path and dirs == 2) or
                     (boundary == 'directory' and fd == store.attempts_fd and dirs == 3))
            if match and not primary:
                primary = True
                timeline.append('primary_failure')
                raise OSError('R5 synthetic primary persistence failure')
            if persistent and fd == store.quarantine_fd:
                secondary = True
                timeline.append('secondary_failure')
                raise OSError('R5 synthetic quarantine persistence failure')
            result = original(fd)
            if fd == store.quarantine_fd:
                quarantine_confirmed = True
                timeline.append('quarantine_sync_returned')
            return result
        with monkeypatch.context() as mp:
            mp.setattr(m.os, 'fsync', sync)
            with pytest.raises(OSError):
                ingest(store, 2 if duplicate else 1)
        assert primary
        if persistent:
            assert secondary and store.unsafe
            for read in (lambda: store.get(ctx()),lambda: store.get_attempt(ctx(),2 if duplicate else 1),
                         lambda: store.list_attempts(ctx()),lambda: ingest(store,3)):
                with pytest.raises(m.CustodyError):
                    read()
            return {'primary':primary,'secondary':secondary,'unsafe':store.unsafe,'timeline':timeline}
        assert quarantine_confirmed
        failed = 2 if duplicate else 1
        assert store.get_attempt(ctx(),failed)['state'] == 'QUARANTINED'
        with pytest.raises(m.CustodyError):
            ingest(store,failed)
        if duplicate:
            assert store.get(ctx())['attempt'] == 1
            assert store.get_attempt(ctx(),1)['scientific_commit_validated']
        result = {'primary':primary,'quarantine_confirmed':quarantine_confirmed,'timeline':timeline,
                  'failed':failed,'duplicate':duplicate}
    with m.SyntheticCustody(root) as reopened:
        assert reopened.get_attempt(ctx(),failed)['state']=='QUARANTINED'
        if duplicate:
            assert reopened.get(ctx())['attempt']==1
        else:
            with pytest.raises(m.CustodyError):
                reopened.get(ctx())
        result['reopened_state']=reopened.get_attempt(ctx(),failed)['state']
    return result


def check_authority(case_id, root):
    with m.SyntheticCustody(root) as store:
        ingest(store)
        assert store.get(ctx())['authority']=='SYNTHETIC_ONLY_NONHISTORICAL'
    if case_id in ('AUTH-01','AUTH-09'):
        with m.SyntheticCustody(root) as reopened:
            assert reopened.get(ctx())['authority']=='SYNTHETIC_ONLY_NONHISTORICAL'
        return
    if case_id == 'AUTH-07':
        receipt_path(root).write_text('{broken')
        # Startup itself reads the malformed receipt and must reject the root.
        with pytest.raises(json.JSONDecodeError):
            m.SyntheticCustody(root)
        return
    if case_id == 'AUTH-02' or case_id == 'AUTH-10':
        change(receipt_path(root),'authority','HISTORICAL_AUTHORITATIVE')
    elif case_id == 'AUTH-03':
        change(receipt_path(root),'authority',remove=True)
    elif case_id == 'AUTH-04':
        change(receipt_path(root),'authority','UNKNOWN')
    elif case_id == 'AUTH-05':
        change(receipt_path(root),'authority',7)
    elif case_id == 'AUTH-06':
        for variant in ('synthetic_only_nonhistorical',' SYNTHETIC_ONLY_NONHISTORICAL',
                        'SYNTHETIC_ONLY_NONHISTORICAL ','SYNTHETIC_ONLY_NONHISTORICAＬ'):
            change(receipt_path(root),'authority',variant)
            with m.SyntheticCustody(root) as reopened:
                assert_public_rejects(reopened)
        return
    elif case_id == 'AUTH-08':
        change(receipt_path(root),'authority','HISTORICAL_AUTHORITATIVE')
    else:
        raise AssertionError(case_id)
    with m.SyntheticCustody(root) as reopened:
        assert_public_rejects(reopened)
        if case_id == 'AUTH-10':
            assert json.loads(receipt_path(root).read_text())['authority']=='HISTORICAL_AUTHORITATIVE'
            assert reopened._read_attempt_raw(ctx(),1)['state']=='COMMITTED'


def check_owner(case_id, root, monkeypatch):
    if case_id in ('OWN-10','OWN-13','OWN-14'):
        fault(root,monkeypatch,duplicate=True)
        with m.SyntheticCustody(root) as store:
            assert store.get(ctx())['attempt']==1
            assert store.get_attempt(ctx(),2)['state']=='QUARANTINED'
            if case_id == 'OWN-13':
                assert ingest(store,3)['disposition']=='DUPLICATE'
                assert store.get(ctx())['attempt']==1
        return
    with m.SyntheticCustody(root) as store:
        ingest(store)
        if case_id == 'OWN-09':
            assert ingest(store,2)['disposition']=='DUPLICATE'
            assert store.get(ctx())['attempt']==1
            assert store.get_attempt(ctx(),2)['receipt_disposition']=='DUPLICATE'
            return
        if case_id == 'OWN-01':
            assert store.get(ctx())['attempt']==1
            assert store.get_attempt(ctx(),1)['receipt_disposition']=='NEW'
            return
    if case_id == 'OWN-02':
        change(attempt_path(root),'receipt_disposition','DUPLICATE')
    elif case_id == 'OWN-03':
        attempt_path(root).unlink()
    elif case_id == 'OWN-04':
        change(receipt_path(root),'attempt',2)
    elif case_id == 'OWN-05':
        change(receipt_path(root),'context_key','0'*64)
    elif case_id == 'OWN-06':
        change(attempt_path(root),'sha256','0'*64)
    elif case_id == 'OWN-07':
        change(attempt_path(root),'receipt_disposition','UNKNOWN')
    elif case_id == 'OWN-08':
        change(attempt_path(root),'max_bytes',0)
    elif case_id == 'OWN-11':
        quarantine_path(root).write_text(json.dumps({'schema_version':'synthetic-quarantine/3',
            'context_key':ctx().key(),'attempt':1,'reason':'R5 synthetic owner quarantine','state':'QUARANTINED'}))
    elif case_id == 'OWN-12':
        change(attempt_path(root),'receipt_disposition','DUPLICATE')
    else:
        raise AssertionError(case_id)
    with m.SyntheticCustody(root) as reopened:
        if case_id == 'OWN-11':
            with pytest.raises(m.CustodyError):
                reopened.get(ctx())
            assert reopened.get_attempt(ctx(),1)['state']=='QUARANTINED'
        elif case_id == 'OWN-03':
            with pytest.raises(m.CustodyError):
                reopened.get(ctx())
            assert reopened.get_attempt(ctx(),1) is None
        else:
            assert_public_rejects(reopened)


def check_api(case_id, root, monkeypatch):
    if case_id == 'API-01':
        with m.SyntheticCustody(root) as store:
            ingest(store)
            assert store.get(ctx())['attempt']==1
            assert store.get_attempt(ctx(),1)['scientific_commit_validated']
            assert store.list_attempts(ctx())[0]['scientific_commit_validated']
        return
    if case_id in ('API-02','API-03','API-07'):
        with m.SyntheticCustody(root) as store: ingest(store)
        change(receipt_path(root),'authority','HISTORICAL_AUTHORITATIVE') if case_id=='API-02' else change(attempt_path(root),'receipt_disposition','DUPLICATE')
        with m.SyntheticCustody(root) as store: assert_public_rejects(store)
        return
    if case_id == 'API-04':
        fault(root,monkeypatch,persistent=True)
        return
    if case_id in ('API-05','API-09'):
        fault(root,monkeypatch,duplicate=True)
        return
    if case_id == 'API-06':
        with m.SyntheticCustody(root) as store:
            ingest(store)
            original=os.fsync;dirs=0;observed=[]
            def sync(fd):
                nonlocal dirs
                if fd==store.attempts_fd:
                    dirs+=1
                    if dirs==2:
                        assert store.get_attempt(ctx(),2)['state']=='COMMIT_PENDING'
                        observed.append(True)
                return original(fd)
            with monkeypatch.context() as mp:
                mp.setattr(m.os,'fsync',sync)
                ingest(store,2)
            assert observed==[True]
        return
    if case_id == 'API-08':
        with m.SyntheticCustody(root) as store:
            ingest(store)
            raw=store._read_attempt_raw(ctx(),1)
            assert raw['state']=='COMMITTED' and 'scientific_commit_validated' not in raw
            assert 'never a scientific commit verdict' in m.SyntheticCustody._read_attempt_raw.__doc__
        return
    if case_id == 'API-10':
        with m.SyntheticCustody(root):
            code='import importlib.util,sys\nfrom pathlib import Path\ns=importlib.util.spec_from_file_location("r5_reader",sys.argv[1]);m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)\ntry:m.SyntheticCustody(Path(sys.argv[2]));print("OPENED")\nexcept BlockingIOError:print("BLOCKED")'
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}
            child=subprocess.run([sys.executable,'-c',code,str(SOURCE),str(root)],capture_output=True,text=True,env=env,timeout=10)
            assert child.returncode==0 and child.stdout.strip()=='BLOCKED'
        return
    raise AssertionError(case_id)


def check_persist(case_id, root, monkeypatch):
    if case_id in ('PERSIST-01','PERSIST-08'):
        with m.SyntheticCustody(root) as store:
            assert ingest(store)['disposition']=='NEW'
            if case_id=='PERSIST-08': assert ingest(store,2)['disposition']=='DUPLICATE'
        return
    if case_id in ('PERSIST-02','PERSIST-03','PERSIST-04','PERSIST-05','PERSIST-13'):
        boundary={'PERSIST-02':'receipt','PERSIST-03':'file','PERSIST-04':'directory','PERSIST-05':'directory','PERSIST-13':'directory'}[case_id]
        fault(root,monkeypatch,boundary=boundary)
        return
    if case_id in ('PERSIST-06','PERSIST-07'):
        fault(root,monkeypatch,persistent=True)
        return
    if case_id in ('PERSIST-09','PERSIST-11','PERSIST-12'):
        fault(root,monkeypatch,duplicate=True)
        return
    if case_id == 'PERSIST-10':
        check_api('API-06',root,monkeypatch)
        return
    raise AssertionError(case_id)


@pytest.mark.parametrize('case_id', list(SPEC['expected']), ids=list(SPEC['expected']))
def test_frozen_r5_producer_matrix(case_id,tmp_path,monkeypatch):
    root=tmp_path/'root'
    group=case_id.split('-')[0]
    if group=='AUTH': check_authority(case_id,root)
    elif group=='OWN': check_owner(case_id,root,monkeypatch)
    elif group=='API': check_api(case_id,root,monkeypatch)
    elif group=='PERSIST': check_persist(case_id,root,monkeypatch)
    else: raise AssertionError(case_id)
