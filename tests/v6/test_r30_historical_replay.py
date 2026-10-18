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


from tools.recovery.historical_replay import recheck_archived_oof, OOF_IDENTITY_FIELDS


def oof_fixture(schema=CURRENT_SCHEMA, classification=False):
    records=[]
    rows=['a','b','c','d']
    targets=[0.0,2.0,4.0,6.0] if not classification else ['no','yes','no','yes']
    for idx in range(2):
        r=fixture(schema)
        r.update(fold_idx=idx,request_id='req'+str(idx),worker_request_digest=str(idx+1)*64,
                 token_id='opaque'+str(idx),train_row_ids=rows[2-2*idx:4-2*idx],
                 val_row_ids=rows[2*idx:2*idx+2],held_out_targets=targets[2*idx:2*idx+2],
                 worker_predictions=([1.0,1.0] if idx==0 else [6.0,8.0]),
                 worker_fold_metric=float(idx+1),independent_recomputed_metric=float(idx+1))
        if classification:
            r.update(task_type='BINARY',metric_name='accuracy',
                     worker_predictions=[[1.,0.],[0.,1.]],worker_fold_metric=1.,independent_recomputed_metric=1.)
            if schema==CURRENT_SCHEMA:r['class_order']=['no','yes']
        for name in ('train_row_ids','val_row_ids'):
            r[name+'_hash']=hashlib.sha256(json.dumps(r[name],sort_keys=True).encode()).hexdigest()
        records.append(seal(r))
    identity={key:records[0].get(key,[]) for key in OOF_IDENTITY_FIELDS}
    if classification:identity['class_order']=['no','yes']
    options=dict(development_rows=rows,development_targets=targets,expected_identity=identity,
                 expected_source_digest='5'*64,expected_dependency_digest='6'*64,
                 expected_split_digest='7'*64,metric_direction='MAXIMIZE' if classification else 'MINIMIZE',
                 claimed_oof_metric=1.0 if classification else (2.5**0.5),
                 claimed_fold_std=0.0 if classification else (0.5**0.5),fold_manifest=[])
    refresh_manifest(records,options)
    return records,options


def refresh_manifest(records,options):
    options['fold_manifest']=[dict(
        fold_idx=r['fold_idx'],complete_payload_digest=audit_historical_identity(r).complete_payload_digest,
        source_digest=options['expected_source_digest'],dependency_digest=options['expected_dependency_digest'],
        split_digest=options['expected_split_digest'],train_row_ids=list(r['train_row_ids']),
        val_row_ids=list(r['val_row_ids'])) for r in records]


class OutOfFoldReplayTests(unittest.TestCase):
    def test_actual_oof_arrays_not_mean_of_fold_scores(self):
        records,options=oof_fixture();before=copy.deepcopy((records,options))
        result=recheck_archived_oof(records,**options)
        self.assertAlmostEqual(result.recomputed_oof_metric,2.5**0.5)
        self.assertNotEqual(result.recomputed_oof_metric,1.5)
        self.assertEqual(result.folds_verified,2);self.assertEqual(result.rows_covered,4)
        self.assertEqual(result.fold_std_convention,'sample')
        self.assertTrue(result.within_tolerance)
        self.assertFalse(result.authenticated);self.assertFalse(result.current_admission)
        self.assertEqual(result.provenance_origin,'caller_supplied_unauthenticated_manifest')
        self.assertEqual((records,options),before)

    def test_delivery_order_does_not_change_diagnostic_receipt(self):
        records,options=oof_fixture();a=recheck_archived_oof(records,**options)
        options['fold_manifest'].reverse()
        self.assertEqual(a,recheck_archived_oof(records[::-1],**options))

    def test_population_dispersion_compatibility_is_explicit(self):
        records,options=oof_fixture();options['claimed_fold_std']=0.5
        result=recheck_archived_oof(records,**options)
        self.assertTrue(result.within_tolerance)
        self.assertEqual(result.fold_std_convention,'historical_population_compatibility')
        self.assertEqual(result.recomputed_fold_std,0.5)

    def test_legacy_replay_diagnostic_never_becomes_current_admission(self):
        records,options=oof_fixture(LEGACY_SCHEMA)
        result=recheck_archived_oof(records,**options)
        self.assertTrue(result.within_tolerance)
        self.assertFalse(result.current_admission)
        self.assertEqual(result.schema_version,LEGACY_SCHEMA)

    def test_missing_extra_duplicate_and_unexpected_fold_refused(self):
        for variant in ('missing','extra','duplicate','unexpected'):
            records,options=oof_fixture()
            if variant=='missing':records.pop()
            elif variant=='extra':records.append(copy.deepcopy(records[0]))
            elif variant=='duplicate':records[1]=copy.deepcopy(records[0])
            else:records[1]['fold_idx']=42;seal(records[1])
            with self.subTest(variant=variant),self.assertRaises(HistoricalEvidenceError):
                recheck_archived_oof(records,**options)

    def test_manifest_duplicate_missing_and_wrong_fields_refused(self):
        for variant in ('duplicate','missing','extra_field'):
            records,options=oof_fixture()
            if variant=='duplicate':options['fold_manifest'][1]=options['fold_manifest'][0]
            elif variant=='missing':options['fold_manifest'].pop()
            else:options['fold_manifest'][0]['extra']=True
            with self.subTest(variant=variant),self.assertRaises(HistoricalEvidenceError):
                recheck_archived_oof(records,**options)

    def test_cross_candidate_run_task_learner_schema_and_metric_refused(self):
        replacements={'candidate_id':'other','candidate_digest':'9'*64,'experiment_id':'other',
                      'step_id':'other','fixture_id':'other','learner_id':'other',
                      'task_type':'BINARY','metric_name':'mae'}
        for field,value in replacements.items():
            records,options=oof_fixture();records[1][field]=value;seal(records[1]);refresh_manifest(records,options)
            with self.subTest(field=field),self.assertRaisesRegex(HistoricalEvidenceError,'identity mismatch'):
                recheck_archived_oof(records,**options)
        records,options=oof_fixture();records[1]['schema_version']=LEGACY_SCHEMA
        records[1].pop('class_order');seal(records[1]);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'identity mismatch'):recheck_archived_oof(records,**options)

    def test_source_dependency_and_split_manifest_substitution_refused(self):
        for field in ('source_digest','dependency_digest','split_digest'):
            records,options=oof_fixture();options['fold_manifest'][1][field]='9'*64
            with self.subTest(field=field),self.assertRaisesRegex(HistoricalEvidenceError,'Cross-fold'):
                recheck_archived_oof(records,**options)

    def test_unbound_receipt_tampering_is_caught_by_complete_payload_pin(self):
        records,options=oof_fixture();records[0]['worker_receipt']['arbitrary']='tampered'
        audit_historical_identity(records[0])
        with self.assertRaisesRegex(HistoricalEvidenceError,'Complete payload'):
            recheck_archived_oof(records,**options)

    def test_duplicate_cross_fold_validation_rows_refused(self):
        records,options=oof_fixture();r=records[1]
        r.update(val_row_ids=['a','b'],train_row_ids=['c','d'],held_out_targets=[0.,2.])
        for name in ('train_row_ids','val_row_ids'):r[name+'_hash']=hashlib.sha256(json.dumps(r[name],sort_keys=True).encode()).hexdigest()
        seal(r);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'Duplicate OOF'):recheck_archived_oof(records,**options)

    def test_missing_development_coverage_refused(self):
        records,options=oof_fixture();options['development_rows'].append('uncovered');options['development_targets'].append(8.)
        with self.assertRaisesRegex(HistoricalEvidenceError,'Incomplete OOF'):recheck_archived_oof(records,**options)

    def test_external_training_or_validation_rows_refused(self):
        for field in ('train_row_ids','val_row_ids'):
            records,options=oof_fixture();r=records[0];r[field][0]='external'
            r[field+'_hash']=hashlib.sha256(json.dumps(r[field],sort_keys=True).encode()).hexdigest()
            seal(r);refresh_manifest(records,options)
            with self.subTest(field=field),self.assertRaisesRegex(HistoricalEvidenceError,'outside development'):
                recheck_archived_oof(records,**options)

    def test_split_order_targets_and_leakage_refused(self):
        records,options=oof_fixture();options['fold_manifest'][0]['val_row_ids'].reverse()
        with self.assertRaisesRegex(HistoricalEvidenceError,'expected split'):recheck_archived_oof(records,**options)
        records,options=oof_fixture();options['development_targets'][0]=False
        with self.assertRaisesRegex(HistoricalEvidenceError,'target mismatch'):recheck_archived_oof(records,**options)
        records,options=oof_fixture();r=records[0];r['train_row_ids']=['a']
        r['train_row_ids_hash']=hashlib.sha256(json.dumps(['a'],sort_keys=True).encode()).hexdigest()
        seal(r);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'leakage'):recheck_archived_oof(records,**options)

    def test_reused_request_worker_request_and_token_refused(self):
        for field in ('request_id','worker_request_digest','token_id'):
            records,options=oof_fixture();records[1][field]=records[0][field]
            seal(records[1]);refresh_manifest(records,options)
            with self.subTest(field=field),self.assertRaisesRegex(HistoricalEvidenceError,'reused execution'):
                recheck_archived_oof(records,**options)

    def test_wrong_numerical_claims_remain_explicit_unsuccessful_diagnostics(self):
        for field in ('claimed_oof_metric','claimed_fold_std'):
            records,options=oof_fixture();options[field]=100.
            with self.subTest(field=field):self.assertFalse(recheck_archived_oof(records,**options).within_tolerance)
        records,options=oof_fixture();records[0]['independent_recomputed_metric']=0.
        seal(records[0]);refresh_manifest(records,options)
        self.assertFalse(recheck_archived_oof(records,**options).within_tolerance)

    def test_classification_current_matrices_and_explicit_legacy_classes(self):
        for schema in (CURRENT_SCHEMA,LEGACY_SCHEMA):
            records,options=oof_fixture(schema,classification=True)
            with self.subTest(schema=schema):
                result=recheck_archived_oof(records,**options)
                self.assertTrue(result.within_tolerance)
                self.assertEqual(result.recomputed_oof_metric,1.)
                self.assertFalse(result.current_admission)

    def test_schema11_label_only_predictions_refused_even_for_accuracy(self):
        records,options=oof_fixture(classification=True)
        records[0]['worker_predictions']=[0,1];seal(records[0]);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'probability vectors'):
            recheck_archived_oof(records,**options)

    def test_class_order_substitution_and_hash_valid_invalid_probability_refused(self):
        records,options=oof_fixture(classification=True)
        records[1]['class_order'].reverse();seal(records[1]);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'identity mismatch'):recheck_archived_oof(records,**options)
        records,options=oof_fixture(classification=True)
        records[1]['worker_predictions']=[[1.2,-.2],[0.,1.]];seal(records[1]);refresh_manifest(records,options)
        with self.assertRaisesRegex(HistoricalEvidenceError,'probability vectors'):recheck_archived_oof(records,**options)

    def test_malformed_oof_contracts_and_scalar_claims_refused(self):
        for field,value in [('records',[]),('development_rows',['a','a']),('development_targets',None),
                            ('expected_identity',{}),('expected_source_digest',True),
                            ('claimed_oof_metric',True),('claimed_fold_std',-1),('tolerance',float('nan'))]:
            records,options=oof_fixture()
            if field=='records':records=value
            else:options[field]=value
            with self.subTest(field=field),self.assertRaises(HistoricalEvidenceError):
                recheck_archived_oof(records,**options)

    def test_terminal_failure_or_truncated_prediction_refused(self):
        for updates in ({'status':'FAILED','failure_reason':'terminal'}, {'worker_predictions':[1.]},
                        {'held_out_targets':[0.]}, {'worker_predictions':[None,None]}):
            records,options=oof_fixture();records[0].update(updates);seal(records[0]);refresh_manifest(records,options)
            with self.subTest(updates=updates),self.assertRaises(HistoricalEvidenceError):
                recheck_archived_oof(records,**options)

    def test_actual_oof_in_fresh_process_with_inert_import_allowlist(self):
        code='''
import importlib.abc,sys
allowed={'backend.automl.v6', *['backend.automl.v6.'+n for n in
 ('authorization','canonical','contracts','lineage','metric_registry','policies','metric_contract','prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('Unqualified import: '+fullname)
sys.meta_path.insert(0,Guard())
sys.path.insert(0,'tests/v6')
from test_r30_historical_replay import oof_fixture,recheck_archived_oof
records,options=oof_fixture(classification=True)
if not recheck_archived_oof(records,**options).within_tolerance:raise RuntimeError('OOF mismatch')
if {n for n in sys.modules if n.startswith('backend.automl.v6')}!=allowed:raise RuntimeError('Unexpected imports')
'''
        result=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],
                              capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
