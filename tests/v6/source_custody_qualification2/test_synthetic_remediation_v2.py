"""Synthetic R2 qualification tests using frozen HR1 and R2 fixture expectations."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'scripts/successor_preparation/source_custody_qualification2'
REVIEWS = ROOT / 'backend/outputs/successor_preparation/successor_pre2/reviews'

def load(name,path):
    import sys
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod)
    return mod

custody=load('synthetic_custody_v2',SOURCE/'synthetic_custody_v2.py')
rows=load('synthetic_rows_v2',SOURCE/'synthetic_rows_v2.py')
old=json.loads((REVIEWS/'source_custody_qualification1_hr1/independent_row_semantic_vectors.json').read_text())
old_custody=json.loads((REVIEWS/'source_custody_qualification1_hr1/independent_custody_adversarial_cases.json').read_text())
fixture=json.loads((REVIEWS/'source_custody_qualification2/r2_new_adversarial_fixture_spec.json').read_text())

def context():return custody.SourceContext('synthetic:r2','v1','synthetic://fixture','epoch-1','raw-transfer-bytes')
def digest(data):return hashlib.sha256(data).hexdigest()
def ingest(store,body=b'abcd',attempt=1,expected_bytes=None,max_bytes=4,complete=True,expected_sha256=None):
    if expected_bytes is None:expected_bytes=len(body)
    return store.ingest(context(),[body],expected_bytes=expected_bytes,max_bytes=max_bytes,
                        expected_sha256=expected_sha256 or digest(body),attempt=attempt,complete=complete)

class FilesystemTests(unittest.TestCase):
    def test_success_reopen_and_content_address(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:
                receipt=ingest(store)
                self.assertEqual(receipt['disposition'],'NEW')
                self.assertEqual(store.get(context())['sha256'],digest(b'abcd'))
                self.assertEqual(store.get_attempt(context(),1)['state'],'COMPLETED')
                self.assertEqual((root/'blobs'/digest(b'abcd')).read_bytes(),b'abcd')
            with custody.SyntheticCustody(root) as store:self.assertEqual(store.get(context())['sha256'],digest(b'abcd'))

    def test_symlinked_blobs_and_tmp_rejected(self):
        for child in ('blobs','tmp'):
            with self.subTest(child=child), tempfile.TemporaryDirectory() as td:
                root=Path(td)/'root';outside=Path(td)/'outside';root.mkdir();outside.mkdir();(root/child).symlink_to(outside,target_is_directory=True)
                with self.assertRaises(OSError):custody.SyntheticCustody(root)
                self.assertFalse(list(outside.iterdir()))

    def test_nested_parent_symlink_and_dotdot_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);outside=base/'outside';outside.mkdir();(base/'link').symlink_to(outside,target_is_directory=True)
            with self.assertRaises(OSError):custody.SyntheticCustody(base/'link'/'root')
            (base/'nested').symlink_to(base/'link',target_is_directory=True)
            with self.assertRaises(OSError):custody.SyntheticCustody(base/'nested'/'root')
            with self.assertRaises(custody.CustodyError):custody.SyntheticCustody(base/'inside'/'..'/'root')
            self.assertFalse((outside/'root').exists())

    def test_final_blob_symlink_and_preexisting_conflict_rejected(self):
        for mode in ('symlink','conflict'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as td:
                root=Path(td)/'root';outside=Path(td)/'outside';outside.write_bytes(b'abcd')
                with custody.SyntheticCustody(root) as store:
                    target=root/'blobs'/digest(b'abcd')
                    if mode=='symlink':target.symlink_to(outside)
                    else:target.write_bytes(b'wxyz')
                    with self.assertRaises((OSError,custody.CustodyError)):ingest(store)
                    self.assertIsNone(store.get(context()))
                    self.assertEqual(store.get_attempt(context(),1)['state'],'FAILED')
                    self.assertFalse(list((root/'tmp').iterdir()))
                self.assertEqual(outside.read_bytes(),b'abcd')

    def test_final_blob_symlink_injected_at_link(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root';outside=Path(td)/'outside';outside.write_bytes(b'abcd')
            with custody.SyntheticCustody(root) as store:
                real_link=custody.os.link
                def race(src,dst,**kwargs):
                    if kwargs.get('dst_dir_fd')==store.blobs_fd:
                        os.symlink(outside,dst,dir_fd=store.blobs_fd)
                    return real_link(src,dst,**kwargs)
                with patch.object(custody.os,'link',side_effect=race):
                    with self.assertRaises(custody.CustodyError):ingest(store)
                self.assertIsNone(store.get(context()))
                self.assertFalse(list((root/'tmp').iterdir()))

    def test_final_link_failure_cleanup_and_attempt_record(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:
                real_link=custody.os.link
                def fail_blob_only(src,dst,**kwargs):
                    if kwargs.get('dst_dir_fd')==store.blobs_fd:
                        raise OSError('synthetic blob link error')
                    return real_link(src,dst,**kwargs)
                with patch.object(custody.os,'link',side_effect=fail_blob_only):
                    with self.assertRaises(OSError):ingest(store)
                self.assertIsNone(store.get(context()))
                self.assertFalse(list((root/'tmp').iterdir()))
                self.assertEqual(store.get_attempt(context(),1)['state'],'INTERRUPTED')

    def test_corrupt_retained_blob_reopen_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:ingest(store)
            (root/'blobs'/digest(b'abcd')).write_bytes(b'wxyz')
            with custody.SyntheticCustody(root) as store:
                with self.assertRaises(custody.CustodyError):store.get(context())

    def test_concurrent_instance_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root):
                with self.assertRaises(BlockingIOError):custody.SyntheticCustody(root)

class AttemptTests(unittest.TestCase):
    def test_temp_creation_failure_keeps_failed_attempt(self):
        with tempfile.TemporaryDirectory() as td:
            with custody.SyntheticCustody(Path(td)/'root') as store:
                real_open=custody.os.open
                def fail_tmp(path,flags,*args,**kwargs):
                    if kwargs.get('dir_fd')==store.tmp_fd and str(path).startswith('.stage-'):
                        raise OSError('synthetic temp creation failure')
                    return real_open(path,flags,*args,**kwargs)
                with patch.object(custody.os,'open',side_effect=fail_tmp):
                    with self.assertRaises(OSError):ingest(store)
                self.assertEqual(store.get_attempt(context(),1)['state'],'INTERRUPTED')
                self.assertIsNone(store.get(context()))

    def test_frozen_hr1_transfer_vectors(self):
        for case in old_custody['cases']:
            if 'chunks_hex' not in case:continue
            with self.subTest(case=case['id']),tempfile.TemporaryDirectory() as td:
                chunks=[bytes.fromhex(x) for x in case['chunks_hex']]
                expected_sha=case.get('expected_sha256',digest(b''.join(chunks)))
                with custody.SyntheticCustody(Path(td)/'root') as store:
                    call=lambda:store.ingest(context(),iter(chunks),expected_bytes=case['expected_bytes'],max_bytes=case['max_bytes'],expected_sha256=expected_sha,attempt=1,complete=case['complete'])
                    if case['expected']=='NEW':self.assertEqual(call()['disposition'],'NEW')
                    else:
                        with self.assertRaises(custody.CustodyError):call()

    def test_failed_attempt_then_retry_and_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:
                with self.assertRaises(custody.CustodyError):ingest(store,b'ab',expected_bytes=4,expected_sha256=digest(b'abcd'))
                self.assertEqual(store.get_attempt(context(),1)['state'],'FAILED')
                with self.assertRaises(custody.CustodyError):ingest(store,b'abcd',attempt=1)
                good=ingest(store,b'abcd',attempt=2)
                self.assertEqual(good['attempt'],2)
                self.assertEqual([x['state'] for x in store.list_attempts(context())],['FAILED','COMPLETED'])
            with custody.SyntheticCustody(root) as store:
                with self.assertRaises(custody.CustodyError):ingest(store,b'abcd',attempt=1)
                self.assertEqual(store.get_attempt(context(),1)['state'],'FAILED')

    def test_duplicate_complete_new_attempt_and_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            with custody.SyntheticCustody(Path(td)/'root') as store:
                ingest(store)
                duplicate=ingest(store,attempt=2)
                self.assertEqual(duplicate['disposition'],'DUPLICATE')
                self.assertEqual(duplicate['verified_attempt'],2)
                with self.assertRaises(custody.CustodyError):ingest(store,attempt=2)
                with self.assertRaises(custody.CustodyError):ingest(store,b'wxyz',attempt=2)
                with self.assertRaises(custody.CustodyError):ingest(store,b'wxyz',attempt=3)
                self.assertEqual(store.get_attempt(context(),3)['state'],'FAILED')
                self.assertEqual(store.get(context())['sha256'],digest(b'abcd'))

    def test_interruption_and_multiple_retries(self):
        with tempfile.TemporaryDirectory() as td:
            def broken():
                yield b'ab'
                raise OSError('synthetic interruption')
            with custody.SyntheticCustody(Path(td)/'root') as store:
                with self.assertRaises(OSError):store.ingest(context(),broken(),expected_bytes=4,max_bytes=4,expected_sha256=digest(b'abcd'),attempt=1)
                with self.assertRaises(custody.CustodyError):ingest(store,b'ab',expected_bytes=4,expected_sha256=digest(b'abcd'),attempt=2)
                ing=ingest(store,attempt=3)
                self.assertEqual(ing['attempt'],3)
                self.assertEqual([x['state'] for x in store.list_attempts(context())],['INTERRUPTED','FAILED','COMPLETED'])

    def test_reserved_attempt_survives_restart(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:
                name=store._attempt_name(context(),1)
                custody._atomic_json(store.attempts_fd,name,{'state':'RESERVED','attempt':1,'context_key':context().key()},exclusive=True)
            with custody.SyntheticCustody(root) as store:
                self.assertEqual(store.get_attempt(context(),1)['state'],'RESERVED')
                with self.assertRaises(custody.CustodyError):ingest(store)

    def test_reservation_failure_does_not_read_stream(self):
        with tempfile.TemporaryDirectory() as td:
            seen=[]
            def source():
                seen.append(1);yield b'abcd'
            with custody.SyntheticCustody(Path(td)/'root') as store:
                with patch.object(custody,'_write_all',side_effect=OSError('synthetic journal write failure')):
                    with self.assertRaises(OSError):store.ingest(context(),source(),expected_bytes=4,max_bytes=4,expected_sha256=digest(b'abcd'),attempt=1)
                self.assertEqual(seen,[])
                self.assertIsNone(store.get(context()))
                self.assertIsNone(store.get_attempt(context(),1))
                self.assertFalse(any(x.startswith('.record-') for x in os.listdir(store.attempts_fd)))

    def test_crash_orphan_stage_cleanup_without_attempt_loss(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'
            with custody.SyntheticCustody(root) as store:
                name=store._attempt_name(context(),1)
                custody._atomic_json(store.attempts_fd,name,{'state':'RESERVED','attempt':1,'context_key':context().key()},exclusive=True)
                (root/'tmp'/'.stage-crash').write_bytes(b'partial')
                (root/'attempts'/'.record-crash').write_bytes(b'partial')
            with custody.SyntheticCustody(root) as store:
                self.assertEqual(store.get_attempt(context(),1)['state'],'RESERVED')
                self.assertFalse((root/'tmp'/'.stage-crash').exists())
                self.assertFalse((root/'attempts'/'.record-crash').exists())

    def test_byte_lengths_hashes_empty_and_reopen(self):
        for body,expected,max_bytes,complete,hash_override,success in [
            (b'',0,0,True,None,True),(b'abcd',4,4,True,None,True),
            (b'abc',4,4,True,digest(b'abcd'),False),(b'abcde',5,4,True,None,False),
            (b'abcde',4,5,True,None,False),(b'abcd',4,4,False,None,False),
            (b'abcd',4,4,True,'0'*64,False)]:
            with self.subTest(body=body,expected=expected,max_bytes=max_bytes,complete=complete,hash_override=hash_override),tempfile.TemporaryDirectory() as td:
                with custody.SyntheticCustody(Path(td)/'root') as store:
                    if success:self.assertEqual(ingest(store,body,expected_bytes=expected,max_bytes=max_bytes,complete=complete,expected_sha256=hash_override)['disposition'],'NEW')
                    else:
                        with self.assertRaises(custody.CustodyError):ingest(store,body,expected_bytes=expected,max_bytes=max_bytes,complete=complete,expected_sha256=hash_override)

class RowTests(unittest.TestCase):
    def test_frozen_hr1_row_oracle_all_cases(self):
        runner=load('frozen_hr1_row_oracle',REVIEWS/'source_custody_qualification1_hr1_resume1/independent_hr1_verify.py')
        runner.rows=rows
        cases=runner.row_checks()
        self.assertEqual(len(cases),20)
        self.assertEqual([x['id'] for x in cases if not x['pass']],[])

    def permutation(self):
        p=old['source_order_permutation']
        return ([rows.Column(**x) for x in p['columns_first']],[rows.Cell(**x) for x in p['cells_first']],
                [rows.Column(**x) for x in p['columns_second']],[rows.Cell(**x) for x in p['cells_second']])

    def test_fourth_hr1_failure_and_schema_permutation(self):
        a,ac,b,bc=self.permutation()
        self.assertEqual(rows.schema_context(a),rows.schema_context(b))
        self.assertEqual(rows.source_to_canonical_mapping(a),[1,0])
        self.assertEqual(rows.source_to_canonical_mapping(b),[0,1])
        first=hashlib.sha256(rows.row_bytes(a,ac)).hexdigest()
        self.assertEqual(first,old['source_order_permutation']['expected_row_sha256'])
        self.assertEqual(first,hashlib.sha256(rows.row_bytes(b,bc)).hexdigest())
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'rows.db';store=rows.SyntheticRowStore(path)
            store.add('synthetic:r2',a,ac);store.add('synthetic:r2',b,bc);store.commit();store.close()
            store=rows.SyntheticRowStore(path);snapshot=store.snapshot();store.close()
            self.assertEqual(len(snapshot),1)
            self.assertEqual(snapshot[0][-1],2)

    def test_duplicate_occurrence_nfc_and_distinct_schema(self):
        dup=[rows.Column(0,'e\u0301','string',0),rows.Column(1,'é','string',1)]
        normalized=[rows.Column(0,'é','string',0),rows.Column(1,'é','string',1)]
        self.assertEqual(rows.schema_context(dup),rows.schema_context(normalized))
        self.assertEqual(rows.row_bytes(dup,[rows.Cell('x'),rows.Cell('y')]),rows.row_bytes(normalized,[rows.Cell('x'),rows.Cell('y')]))
        with self.assertRaises(ValueError):rows.canonical_columns([rows.Column(0,'a','string',0),rows.Column(1,'a','string',0)])
        self.assertNotEqual(rows.schema_context([rows.Column(0,'a','string',0)]),rows.schema_context([rows.Column(0,'b','string',0)]))
        self.assertNotEqual(rows.schema_context([rows.Column(0,'a','string',0)]),rows.schema_context([rows.Column(0,'a','numeric',0)]))

    def test_missing_literal_numeric_precision_and_rollback(self):
        col=[rows.Column(0,'x','string',0)]
        values=[rows.row_bytes(col,[rows.Cell(v,m)]) for v,m in [(None,True),('?',False),('',False),(' ',False),('\u00a0',False)]]
        self.assertEqual(len(set(values)),5)
        self.assertEqual(len({rows.normalize_numeric(x) for x in old['numeric_equal']}),1)
        self.assertEqual(len({rows.normalize_numeric(x) for x in old['numeric_distinct']}),4)
        for token in old['numeric_invalid']:
            with self.subTest(token=token),self.assertRaises(ValueError):rows.normalize_numeric(token)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'rows.db';store=rows.SyntheticRowStore(path)
            store.add('synthetic:r2',col,[rows.Cell('x')]);store.commit()
            store.add('synthetic:r2',col,[rows.Cell('y')]);store.close()
            store=rows.SyntheticRowStore(path);self.assertEqual(len(store.snapshot()),1);store.close()

if __name__=='__main__':unittest.main()
