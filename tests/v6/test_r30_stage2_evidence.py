"""Synthetic completeness and source-independent prediction validation."""
import copy
from dataclasses import replace
import hashlib
import json
import subprocess
import sys
import unittest

from tools.release_engineering.stage2_evidence import EvidenceRefused, FoldExpectation, verify_fold_evidence


def synthetic_bundle(fold=0):
    payload = {'class_order': ['positive', 'negative'], 'y_pred': ['positive', 'negative'],
               'y_proba': [[0.8, 0.2], [0.1, 0.9]]}
    raw = json.dumps(payload).encode()
    expected = FoldExpectation('a'*32, 'candidate-1', fold, 'classification',
                               '1'*64, '2'*64, '3'*64, '4'*64, hashlib.sha256(raw).hexdigest(),
                               'b'*32, 'c'*32, ('positive','negative'), ('positive','negative'),
                               ((0.8,0.2),(0.1,0.9)))
    name = f'fold_{fold}_predictions.json'
    records = [dict(expected.binding(), kind='request', status='REQUEST_BOUND'),
               dict(expected.binding(), kind='terminal', status='TERMINAL_CAPTURED', exit_code=0,
                    worker_oom=0, aggregate_oom=0, descendants=0, armed_ns=10, observed_ns=20, deadline_ns=60_000_000_010),
               dict(expected.binding(), kind='response', status='COMPLETED', artifact_name=name,
                    artifact_sha256=expected.predictions_sha256)]
    return dict(expected=expected, records=records, artifacts={name: raw}, custody_receipts=[
        dict(name=name, sha256=expected.predictions_sha256, bytes=len(raw), status='COPIED_UNVERIFIED_SCIENCE')])


def replace_payload(bundle, raw):
    digest = hashlib.sha256(raw).hexdigest()
    bundle['expected'] = replace(bundle['expected'], predictions_sha256=digest)
    name = next(iter(bundle['artifacts']))
    bundle['artifacts'][name] = raw
    bundle['records'][2]['artifact_sha256'] = digest
    bundle['custody_receipts'][0].update(sha256=digest, bytes=len(raw))


class Stage2EvidenceTests(unittest.TestCase):
    def test_complete_bundle_is_only_unauthenticated_consistency(self):
        for fold in range(3):
            with self.subTest(fold=fold):
                result = verify_fold_evidence(**synthetic_bundle(fold))
                self.assertEqual(result['status'], 'OFFLINE_CONSISTENT_UNAUTHENTICATED')
                self.assertFalse(result['authenticated'])
                self.assertFalse(result['execution_authorized'])
                self.assertFalse(result['science_accepted'])

    def test_missing_duplicate_unknown_and_extra_records(self):
        for mode in ('missing','duplicate','unknown','extra'):
            b = synthetic_bundle()
            if mode == 'missing': b['records'].pop()
            if mode == 'duplicate': b['records'][2] = copy.deepcopy(b['records'][0])
            if mode == 'unknown': b['records'][2]['kind'] = 'unknown'
            if mode == 'extra': b['records'][0]['surprise'] = True
            with self.subTest(mode=mode), self.assertRaises(EvidenceRefused): verify_fold_evidence(**b)

    def test_every_record_binds_every_identity(self):
        for index in range(3):
            for field,value in synthetic_bundle()['expected'].binding().items():
                b = synthetic_bundle()
                b['records'][index][field] = 1 if type(value) is int else 'other'
                with self.subTest(index=index,field=field), self.assertRaises(EvidenceRefused): verify_fold_evidence(**b)

    def test_boolean_fold_not_equal_to_integer_zero(self):
        b=synthetic_bundle(); b['records'][0]['fold_idx']=False
        with self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_unknown_failed_or_contradictory_status(self):
        for index in range(3):
            for status in ('UNKNOWN','FAILED','',None):
                b=synthetic_bundle();b['records'][index]['status']=status
                with self.subTest(index=index,status=status),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_terminal_counter_and_time_conflicts(self):
        changes = [(key,value) for key in ('exit_code','worker_oom','aggregate_oom','descendants')
                   for value in (1,True,-1,'0',None)]
        changes += [('armed_ns',0),('armed_ns',21),('observed_ns',60_000_000_011),('deadline_ns',60_000_000_011)]
        for key,value in changes:
            b=synthetic_bundle();b['records'][1][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_missing_counter_never_becomes_success(self):
        for key in ('worker_oom','aggregate_oom','descendants','observed_ns'):
            b=synthetic_bundle();del b['records'][1][key]
            with self.subTest(key=key),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_artifact_inventory_digest_and_response_binding(self):
        for mode in ('missing','extra','changed','wrong-name','wrong-digest','mutable'):
            b=synthetic_bundle();name=next(iter(b['artifacts']))
            if mode=='missing':b['artifacts'].clear()
            if mode=='extra':b['artifacts']['fold_1_predictions.json']=b'{}'
            if mode=='changed':b['artifacts'][name]+=b' '
            if mode=='wrong-name':b['records'][2]['artifact_name']='fold_1_predictions.json'
            if mode=='wrong-digest':b['records'][2]['artifact_sha256']='0'*64
            if mode=='mutable':b['artifacts'][name]=bytearray(b['artifacts'][name])
            with self.subTest(mode=mode),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_receipt_completeness_and_substitution(self):
        for field,value in [('name','fold_1_predictions.json'),('sha256','0'*64),('bytes',True),('status','ACCEPTED')]:
            b=synthetic_bundle();b['custody_receipts'][0][field]=value
            with self.subTest(field=field),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)
        for count in (0,2):
            b=synthetic_bundle();b['custody_receipts']*=count
            with self.subTest(count=count),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)
        b=synthetic_bundle();del b['custody_receipts'][0]['bytes']
        with self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_self_consistent_hashes_do_not_prove_scientific_semantics(self):
        for changes in ({'class_order':['negative','positive']},{'y_pred':['negative','positive']},
                        {'y_proba':[[0.7,0.3],[0.1,0.9]]},{'y_proba':[[True,False],[0.1,0.9]]},
                        {'y_proba':[[1.1,-0.1],[0.1,0.9]]},{'y_proba':None}):
            b=synthetic_bundle();payload=json.loads(next(iter(b['artifacts'].values())));payload.update(changes)
            replace_payload(b,json.dumps(payload).encode())
            with self.subTest(changes=changes),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_duplicate_nonfinite_unknown_and_malformed_json(self):
        for raw in (b'{"y_pred":[],"y_pred":[]}',b'{"y_pred":[NaN]}', b'[]', b'null', b'\xff', '{}'.encode('utf-16'), '{}'.encode('utf-32'),
                    b'{"class_order":[],"y_pred":[],"y_proba":null,"extra":1}'):
            b=synthetic_bundle();replace_payload(b,raw)
            with self.subTest(raw=raw),self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_invalid_expectations_refused(self):
        for change in ({'fold_idx':True},{'candidate_id':'../escape'},{'labels':['positive','negative']},
                       {'run_id':'0'*32},{'launch_id':'0'*32},{'boot_id':'0'*32},{'task':'unknown'},{'source_sha256':'not-a-hash'},{'y_pred':()},
                       {'y_proba':((True,False),(0.1,0.9))},
                       {'y_proba':(('0.8','0.2'),(0.1,0.9))},
                       {'y_pred':('negative','positive')},{'y_proba':((float('nan'),0.2),(0.1,0.9))}):
            with self.subTest(change=change),self.assertRaises(EvidenceRefused):replace(synthetic_bundle()['expected'],**change)

    def test_regression_semantics(self):
        b=synthetic_bundle()
        b['expected']=replace(b['expected'],task='regression',labels=(),y_pred=(1.,2.),y_proba=None)
        for row in b['records']:row['task']='regression'
        replace_payload(b,json.dumps({'class_order':[],'y_pred':[1.,2.],'y_proba':None}).encode())
        self.assertEqual(verify_fold_evidence(**b)['rows'],2)
        replace_payload(b,json.dumps({'class_order':[],'y_pred':[True,2.],'y_proba':None}).encode())
        with self.assertRaises(EvidenceRefused):verify_fold_evidence(**b)

    def test_real_disposable_custody_receipt_connects_to_validation(self):
        from .test_r30_artifact_custody import ArtifactCustodyTests
        fixture=ArtifactCustodyTests('test_copies_and_independently_hashes_bounded_bytes')
        fixture.setUp();self.addCleanup(fixture.doCleanups)
        b=synthetic_bundle();fixture.path.write_bytes(next(iter(b['artifacts'].values())))
        b['custody_receipts']=[fixture.ingest()]
        b['artifacts']={fixture.name:(fixture.dest/fixture.name).read_bytes()}
        self.assertEqual(verify_fold_evidence(**b)['rows'],2)

    def test_fresh_process_inert_import_guard(self):
        code='''
import importlib.abc,sys
allowed={'backend.automl.v6',*['backend.automl.v6.'+x for x in
('authorization','canonical','contracts','lineage','metric_registry','policies','prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('unqualified engine import '+fullname)
sys.meta_path.insert(0,Guard())
from tools.release_engineering.stage2_evidence import verify_fold_evidence
from tests.v6.test_r30_stage2_evidence import synthetic_bundle
result=verify_fold_evidence(**synthetic_bundle())
if result['authenticated']:raise RuntimeError('authentication claim')
if {x for x in sys.modules if x.startswith('backend.automl.v6')} != allowed:raise RuntimeError('inventory')
'''
        result=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
