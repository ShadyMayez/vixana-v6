"""Synthetic intake-to-vector-validation path against unchanged R29 contracts.

UID observations are simulated by the custody fixture. Byte copying and the
accepted prediction validator run for real; no worker or scientific acceptance.
"""
import json
import subprocess
import sys
import unittest
from . import test_r30_artifact_custody as custody_fixtures
from backend.automl.v6.prediction_contracts import (
    align_encoded_probabilities, encode_targets, prediction_vectors, verify_prediction_payload,
)


class ArtifactSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.custody=custody_fixtures.ArtifactCustodyTests('test_copies_and_independently_hashes_bounded_bytes')
        self.custody.setUp();self.addCleanup(self.custody.doCleanups)

    def transfer(self,payload):
        self.custody.path.write_text(json.dumps(payload))
        receipt=self.custody.ingest()
        self.assertEqual(receipt['status'],'COPIED_UNVERIFIED_SCIENCE')
        return json.loads((self.custody.dest/self.custody.name).read_bytes())

    def test_declared_class_order_survives_artifact_transfer(self):
        labels=('positive','negative');probabilities=((0.8,0.2),(0.1,0.9))
        predictions,vectors=prediction_vectors(probabilities,labels)
        self.assertEqual(predictions,labels)
        payload=self.transfer(dict(class_order=labels,y_pred=predictions,y_proba=vectors))
        self.assertIsNone(verify_prediction_payload(payload,y_pred=predictions,y_proba=vectors,labels=labels))
        self.assertEqual(encode_targets(['negative','positive'],labels).tolist(),[1,0])

    def test_estimator_probability_columns_reordered_before_custody(self):
        labels=('positive','negative')
        aligned=align_encoded_probabilities([[0.2,0.8],[0.9,0.1]],[1,0],labels)
        predictions,vectors=prediction_vectors(aligned,labels)
        payload=self.transfer(dict(class_order=labels,y_pred=predictions,y_proba=vectors))
        verify_prediction_payload(payload,y_pred=predictions,y_proba=vectors,labels=labels)
        self.assertEqual(predictions,labels)

    def test_valid_file_hash_does_not_make_wrong_class_order_valid(self):
        payload=self.transfer(dict(class_order=['negative','positive'],y_pred=['positive'],y_proba=[[0.8,0.2]]))
        with self.assertRaises(ValueError):
            verify_prediction_payload(payload,y_pred=['positive'],y_proba=[[0.8,0.2]],labels=['positive','negative'])

    def test_valid_file_hash_does_not_authenticate_worker_probability_claim(self):
        payload=self.transfer(dict(class_order=['a','b'],y_pred=['a'],y_proba=[[0.6,0.4]]))
        with self.assertRaises(ValueError):
            verify_prediction_payload(payload,y_pred=['a'],y_proba=[[0.9,0.1]],labels=['a','b'])

    def test_regression_roundtrip_and_class_probability_refusal(self):
        payload=self.transfer(dict(class_order=[],y_pred=[1.,2.],y_proba=None))
        verify_prediction_payload(payload,y_pred=[1.,2.],y_proba=None,labels=None)
        with self.assertRaises(ValueError):
            verify_prediction_payload(payload,y_pred=[1.,2.],y_proba=[[1.],[1.]],labels=None)

    def test_invalid_probability_and_class_covers_refused(self):
        for values in ([[1.1,-0.1]],[[0.3,0.3]],[[float('nan'),0.5]],[[1.0]]):
            with self.subTest(values=values),self.assertRaises(ValueError):prediction_vectors(values,['a','b'])
        for classes in ([0,0],[1,2],[0.0,1.0]):
            with self.subTest(classes=classes),self.assertRaises(ValueError):align_encoded_probabilities([[0.5,0.5]],classes,['a','b'])

    def test_prediction_module_import_allowlist_in_fresh_process(self):
        code='''
import importlib.abc,sys
allowed={'backend.automl.v6',*['backend.automl.v6.'+x for x in
('authorization','canonical','contracts','lineage','metric_registry','policies','prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('unqualified engine import '+fullname)
sys.meta_path.insert(0,Guard())
from backend.automl.v6.prediction_contracts import prediction_vectors
if prediction_vectors([[0.7,0.3]],['a','b'])[0] != ('a',):raise RuntimeError('vector result')
if {x for x in sys.modules if x.startswith('backend.automl.v6')}!=allowed:raise RuntimeError('module inventory')
'''
        result=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
