"""Pure production transport/verification functions; no estimator fit."""
import dataclasses
import numpy as np
import pytest
from backend.automl.v6.prediction_contracts import encode_targets, align_encoded_probabilities, prediction_vectors, verify_prediction_payload
from audit_tests.test_codex_regressions import record, replay

@pytest.mark.parametrize('labels', [('cat','dog'),('10','20'),('z','a','m')])
def test_native_class_transport_and_replay(labels):
    # Same transport functions called by coordinator, worker and controller runner.
    assert encode_targets(labels, labels).tolist() == list(range(len(labels)))
    permutation = list(reversed(range(len(labels))))
    raw = np.eye(len(labels))[:,permutation]
    probabilities = align_encoded_probabilities(raw, np.asarray(permutation), labels)
    predicted, proba = prediction_vectors(probabilities, labels)
    assert predicted == labels
    payload = dict(y_pred=list(predicted),y_proba=[list(row) for row in proba],class_order=list(labels))
    verify_prediction_payload(payload,y_pred=predicted,y_proba=proba,labels=labels)
    rows = tuple('r'+str(i) for i in range(len(labels)))
    evidence = record(val_row_ids=rows,worker_predictions=proba,held_out_targets=labels,
        class_order=labels,task_type='BINARY' if len(labels)==2 else 'MULTICLASS',metric_name='accuracy',
        worker_fold_metric=1.,independent_recomputed_metric=1.)
    assert replay([evidence],dev_row_ids=rows,dev_targets=labels,claimed_primary_oof_metric=1.).verified
    assert dataclasses.replace(evidence,class_order=tuple(reversed(labels))).evidence_digest != evidence.evidence_digest
    with pytest.raises(Exception):
        replay([dataclasses.replace(evidence,class_order=tuple(reversed(labels)))],dev_row_ids=rows,dev_targets=labels,claimed_primary_oof_metric=1.)

@pytest.mark.parametrize('classes', [[0], [0,0], [0,2], ['0','1'], [0.,1.]])
def test_worker_rejects_missing_duplicate_or_invalid_encoded_classes(classes):
    with pytest.raises(ValueError):align_encoded_probabilities([[.2,.8]],classes,('cat','dog'))

@pytest.mark.parametrize('labels,targets', [(('cat','cat'),['cat']), (('cat','dog'),['unknown']), ((float('nan'),'x'),['x'])])
def test_coordinator_rejects_invalid_class_transport(labels,targets):
    with pytest.raises(ValueError):encode_targets(targets,labels)

@pytest.mark.parametrize('change', [dict(class_order=['dog','cat']),dict(y_proba=[[1.,0.]]),dict(y_proba=[[1.,0.,0.],[0.,1.,0.]]),dict(y_proba=[[float('nan'),0.],[0.,1.]]),dict(y_pred=['dog','cat'])])
def test_controller_artifact_rejects_class_swaps_truncation_and_nonfinite(change):
    payload=dict(class_order=['cat','dog'],y_pred=['cat','dog'],y_proba=[[1.,0.],[0.,1.]])
    payload.update(change)
    with pytest.raises(ValueError):verify_prediction_payload(payload,y_pred=('cat','dog'),y_proba=((1.,0.),(0.,1.)),labels=('cat','dog'))


def test_regression_transport():
    labels,proba=prediction_vectors([1.,2.])
    verify_prediction_payload(dict(class_order=[],y_pred=[1.,2.],y_proba=None),y_pred=labels,y_proba=proba,labels=())
    with pytest.raises(ValueError):prediction_vectors([[1.],[2.]])
