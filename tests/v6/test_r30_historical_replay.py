"""Synthetic archive diagnostics; no historical module execution or authority."""
import copy
import hashlib
import json
import subprocess
import sys
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.recovery.historical_replay import (
    CURRENT_SCHEMA, LEGACY_SCHEMA, HistoricalEvidenceError,
    audit_historical_identity, recheck_archived_fold,
)


def fixture(schema=LEGACY_SCHEMA):
    r = dict(experiment_id='synthetic', step_id='r30', fixture_id='offline',
             candidate_id='candidate', candidate_digest='a'*64, learner_id='inert',
             fold_idx=0, request_id='request', worker_request_digest='b'*64,
             token_id='opaque-not-a-token', train_row_ids=['train'], val_row_ids=['a','b'],
             train_row_ids_hash=hashlib.sha256(json.dumps(['train'],sort_keys=True).encode()).hexdigest(),
             val_row_ids_hash=hashlib.sha256(json.dumps(['a','b'],sort_keys=True).encode()).hexdigest(),
             train_features_sha256='e'*64, train_targets_sha256='f'*64,
             eval_features_sha256='1'*64, eval_targets_sha256='2'*64,
             fitted_preprocessing_state_digest='3'*64, worker_receipt={},
             artifact_path='never-opened.json', artifact_sha256='4'*64,
             worker_predictions=[1.0,1.0], held_out_targets=[0.0,2.0],
             task_type='REGRESSION', metric_name='rmse', worker_fold_metric=1.0,
             independent_recomputed_metric=1.0, metric_discrepancy=0.0,
             status='COMPLETED', failure_reason=None, schema_version=schema)
    if schema == CURRENT_SCHEMA:
        r['class_order'] = []
    return seal(r)


def seal(r):
    # Independent documentary projection matching REC-0045; not authority signing.
    omitted = {'evidence_digest','train_row_ids','val_row_ids','worker_receipt',
               'artifact_path','metric_discrepancy','worker_predictions','held_out_targets'}
    projection = {k:v for k,v in r.items() if k not in omitted}
    for k in ('worker_predictions','held_out_targets'):
        projection[k+'_hash'] = hashlib.sha256(json.dumps(r[k]).encode()).hexdigest()
    r['evidence_digest'] = canonical_digest(projection)
    return r


def replay(r, **kwargs):
    options = dict(metric_direction='MINIMIZE',expected_validation_rows=['a','b'],
                   expected_targets=[0.0,2.0])
    options.update(kwargs)
    return recheck_archived_fold(r, **options)


class HistoricalReplayTests(unittest.TestCase):
    def test_fixed_legacy_identity_and_no_promotion(self):
        r=fixture()
        audit=audit_historical_identity(r)
        self.assertEqual(audit.historical_digest, 'a5f20e0d3c0412e41bc8743d629c83d832d8cb0965d01d78db499ae3889b7d7b')
        self.assertFalse(audit.authenticated)
        self.assertFalse(audit.current_admission)
        self.assertEqual(r,fixture())

    def test_both_explicit_schemas_replay_under_current_metric(self):
        for schema in (LEGACY_SCHEMA,CURRENT_SCHEMA):
            with self.subTest(schema=schema):
                result=replay(fixture(schema))
                self.assertEqual(result.recomputed_metric,1.0)
                self.assertTrue(result.within_tolerance)
                self.assertFalse(result.current_admission)
                self.assertEqual(result.metric_version,'vixana.v6.metric/2.0')

    def test_original_array_number_representation_is_preserved(self):
        a=fixture(); b=copy.deepcopy(a); b['worker_predictions']=[1,1];seal(b)
        self.assertNotEqual(a['evidence_digest'],b['evidence_digest'])
        self.assertEqual(replay(a).recomputed_metric,replay(b).recomputed_metric)

    def test_legacy_unbound_fields_are_explicit_and_full_payload_detects_change(self):
        a=fixture(); original=audit_historical_identity(a)
        replacements={'worker_receipt':{'forged':True}, 'artifact_path':'elsewhere',
                      'metric_discrepancy':99, 'train_row_ids':['different'],
                      'val_row_ids':['different','rows']}
        for field,value in replacements.items():
            with self.subTest(field=field):
                b=copy.deepcopy(a);b[field]=value;updated=audit_historical_identity(b)
                self.assertEqual(original.historical_digest,updated.historical_digest)
                self.assertNotEqual(original.complete_payload_digest,updated.complete_payload_digest)
                self.assertIn(field,updated.unbound_fields)

    def test_bound_field_tampering_is_refused(self):
        for field,value in [('candidate_id','other'),('worker_predictions',[0.0,0.0]),
                            ('held_out_targets',[1.0,2.0]),('schema_version',CURRENT_SCHEMA)]:
            with self.subTest(field=field):
                r=fixture();r[field]=value
                with self.assertRaises(HistoricalEvidenceError):audit_historical_identity(r)

    def test_missing_unknown_and_implicit_schema_refused(self):
        for mutate in (lambda r:r.pop('schema_version'),lambda r:r.update(extra=1),
                       lambda r:r.update(schema_version='unknown'),lambda r:r.pop('worker_receipt')):
            r=fixture();mutate(r)
            with self.assertRaises(HistoricalEvidenceError):audit_historical_identity(r)

    def test_nonfinite_or_nonjson_unbound_payload_refused(self):
        for value in (float('nan'),float('inf'),object(),{1:'bad'}):
            r=fixture();r['worker_receipt']={'x':value}
            with self.assertRaises(HistoricalEvidenceError):audit_historical_identity(r)

    def test_completed_status_and_failure_reason_consistency(self):
        for changes in ({'status':'FAILED'},{'failure_reason':'failure'},{'status':'CANCELLED'}):
            r=fixture();r.update(changes);seal(r)
            with self.assertRaises(HistoricalEvidenceError):replay(r)

    def test_rows_targets_overlap_duplicates_and_order_refused(self):
        for changes in ({'val_row_ids':['b','a']},{'val_row_ids':['a','a']},
                        {'train_row_ids':['a']},{'held_out_targets':[2.,0.]},
                        {'train_row_ids':[True]}):
            r=fixture();r.update(changes);seal(r)
            with self.assertRaises(HistoricalEvidenceError):replay(r)

    def test_wrong_claims_report_discrepancy_without_rewriting(self):
        r=fixture();r['worker_fold_metric']=0.25;seal(r);before=copy.deepcopy(r)
        result=replay(r)
        self.assertFalse(result.within_tolerance)
        self.assertEqual(result.worker_claim_discrepancy,0.75)
        self.assertEqual(result.stored_discrepancy_error,0.75)
        self.assertEqual(r,before)

    def test_negative_nonfinite_boolean_tolerance_refused(self):
        for value in (-1,True,float('inf'),float('nan')):
            with self.subTest(value=value),self.assertRaises(HistoricalEvidenceError):replay(fixture(),tolerance=value)

    def test_legacy_classes_require_explicit_external_binding(self):
        r=fixture();r.update(task_type='BINARY',metric_name='accuracy',
                            held_out_targets=[0,1],worker_predictions=[0,1]);seal(r)
        opts=dict(metric_direction='MAXIMIZE',expected_targets=[0,1])
        with self.assertRaises(HistoricalEvidenceError):replay(r,**opts)
        result=replay(r,historical_class_order=['0','1'],**opts)
        self.assertEqual(result.class_order_origin,'external_unqualified')
        self.assertTrue(result.within_tolerance)
        self.assertFalse(result.current_admission)

    def test_current_class_order_is_bound_and_substitution_refused(self):
        r=fixture(CURRENT_SCHEMA);r.update(task_type='BINARY',metric_name='accuracy',
                    held_out_targets=[0,1],worker_predictions=[0,1],class_order=['0','1']);seal(r)
        opts=dict(metric_direction='MAXIMIZE',expected_targets=[0,1])
        with self.assertRaises(HistoricalEvidenceError):replay(r,historical_class_order=['1','0'],**opts)
        r['class_order']=['1','0']
        with self.assertRaises(HistoricalEvidenceError):audit_historical_identity(r)

    def test_hash_valid_scientifically_invalid_probability_refused(self):
        r=fixture();r.update(task_type='BINARY',metric_name='log_loss',
                            held_out_targets=[0,1],worker_predictions=[-0.1,1.1]);seal(r)
        audit_historical_identity(r)
        with self.assertRaises(ValueError):replay(r,expected_targets=[0,1],historical_class_order=['0','1'])

    def test_metric_direction_mismatch_refused(self):
        with self.assertRaises(ValueError):replay(fixture(),metric_direction='MAXIMIZE')

    def test_self_consistent_digest_with_false_row_hash_is_rejected(self):
        for name in ('train_row_ids_hash','val_row_ids_hash'):
            r=fixture();r[name]='0'*64;seal(r)
            audit_historical_identity(r)
            with self.assertRaisesRegex(HistoricalEvidenceError,'hash mismatch'):replay(r)

    def test_tampered_unbound_rows_with_corresponding_external_rows_are_rejected(self):
        r=fixture();r['val_row_ids']=['substituted','rows']
        audit_historical_identity(r)
        with self.assertRaisesRegex(HistoricalEvidenceError,'hash mismatch'):
            replay(r,expected_validation_rows=['substituted','rows'])

    def test_target_primitive_types_cannot_be_substituted(self):
        for targets in ([False,2.0],[0,2.0],[0.0,2]):
            with self.subTest(targets=targets),self.assertRaisesRegex(HistoricalEvidenceError,'target mismatch'):
                replay(fixture(),expected_targets=targets)

    def test_malformed_identity_and_scalars_have_deliberate_error_type(self):
        for name,value in [('candidate_id',3),('request_id',[]),('fold_idx',True),
                           ('fold_idx',-1),('worker_receipt',[]),('status',{}),
                           ('failure_reason',True),('artifact_sha256','short'),
                           ('worker_fold_metric',True),('independent_recomputed_metric','1'),
                           ('metric_discrepancy',[]),('schema_version',[])]:
            r=fixture();r[name]=value
            with self.subTest(name=name,value=value),self.assertRaises(HistoricalEvidenceError):
                audit_historical_identity(r)

    def test_canonical_integer_overflow_and_unicode_have_deliberate_error_type(self):
        for value in (2**10000,'\ud800'):
            r=fixture();r['worker_receipt']={'bad':value}
            with self.subTest(kind=type(value).__name__),self.assertRaises(HistoricalEvidenceError):
                audit_historical_identity(r)

    def test_huge_numeric_scalars_have_deliberate_error_type(self):
        r=fixture();r['worker_fold_metric']=10**1000
        with self.assertRaises(HistoricalEvidenceError):audit_historical_identity(r)
        with self.assertRaises(HistoricalEvidenceError):replay(fixture(),tolerance=10**1000)

    def test_fresh_import_and_actual_replay_deny_all_protected_modules(self):
        code='''
import importlib.abc, sys
allowed={'backend.automl.v6', *['backend.automl.v6.'+n for n in
 ('authorization','canonical','contracts','lineage','metric_registry','policies','metric_contract')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('Unqualified import: '+fullname)
sys.meta_path.insert(0,Guard())
from tests.v6.test_r30_historical_replay import fixture,replay
if not replay(fixture()).within_tolerance: raise RuntimeError('Recheck failed')
if {n for n in sys.modules if n.startswith('backend.automl.v6')} != allowed:
 raise RuntimeError('Unexpected module inventory')
'''
        # Use a path-based test import: tests/ intentionally has no package marker.
        code=code.replace('from tests.v6.test_r30_historical_replay import fixture,replay',
                          "sys.path.insert(0,'tests/v6')\nfrom test_r30_historical_replay import fixture,replay")
        proc=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],
                            capture_output=True,text=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stderr)
