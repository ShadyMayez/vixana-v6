"""Bounded corpus construction regressions; small real fits explicitly test receipt integrity."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from backend.automl.v6 import corpus_evaluation_5_10 as evaluation
from backend.automl.v6.corpus_acquisition_5_10 import family_key, sha_file, write_json
from backend.automl.v6.corpus_verify_5_10 import verify_receipt, semantic_key
from backend.automl.v6.corpus_render_5_10 import balanced_select, make_correction
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.contracts import TaskType


@pytest.mark.parametrize('left,right',[
 ('MiniBooNE_seed_1_nrows_2000_nclasses_10_ncols_100_stratify_True','MiniBooNE_seed_4_nrows_2000_nclasses_10_ncols_100_stratify_True'),
 ('Another-Dataset-on-used-Fiat-500-(1538-rows)','Another-Dataset-on-used-Fiat-500'),
 ('QSAR_fish_toxycity','QSAR_fish_toxicity'),
 ('student_performance_por','1StudentPerfromance'),
])
def test_known_aliases_cannot_cross_family_splits(left,right):
    assert family_key(left)==family_key(right)


def test_survivor_names_bind_actual_operations_and_no_fake_probe_metrics():
    payload={'numeric_columns':['x'],'categorical_columns':['c']}
    survivors=evaluation.make_survivors(payload)
    assert len(survivors)==3
    for survivor in survivors:
        assert survivor.program_digest==survivor.program.digest
        assert survivor.best_metric_value is None and not survivor.best_probe_id
    assert 'NUMERIC_STANDARD_SCALE' in [x.operator_id for x in survivors[0].program.numeric_branch]
    assert 'NUMERIC_ROBUST_SCALE' in [x.operator_id for x in survivors[1].program.numeric_branch]


@pytest.fixture(scope='module')
def real_receipt(tmp_path_factory):
    root=tmp_path_factory.mktemp('real_oof')
    payload={'data':{'x':[float(i) for i in range(36)],'z':[float(i%5) for i in range(36)]},
             'targets':['a' if i%2 else 'b' for i in range(36)],'task_type':'BINARY',
             'numeric_columns':['x','z'],'categorical_columns':[]}
    path=root/'data.json';write_json(path,payload)
    descriptor={'dataset_id':'999','data_path':str(path),'dataset_sha256':sha_file(path),'split':'train','family':'test_only'}
    write_json(root/'acquisition_manifest.json',{'datasets':[descriptor]})
    original=evaluation.candidate_pool
    try:
        evaluation.candidate_pool=lambda payload,survivors,did:(ModelCandidate(
            candidate_id='only',learner_id='extra_trees',task_type=TaskType.BINARY,
            hyperparameters={'n_estimators':20,'max_depth':3},
            preprocessing_recipe_digest=survivors[0].program_digest,seed=510),)
        evaluation.run_dataset(root,'999')
    finally:
        evaluation.candidate_pool=original
    return json.loads((root/'evaluations/999.json').read_text()),descriptor,payload


def test_independent_verifier_accepts_real_json_roundtrip_receipt(real_receipt):
    receipt,descriptor,payload=real_receipt
    verified,statuses=verify_receipt(receipt,descriptor,payload)
    assert len(verified)==1 and statuses=={'COMPLETED':1}


@pytest.mark.parametrize('mutation,message',[
 ('row','Prediction row identity'),('preprocessing','Fold-local preprocessing'),('score','OOF metric mismatch'),
])
def test_independent_verifier_rejects_tampered_empirical_evidence(real_receipt,mutation,message):
    receipt,descriptor,payload=real_receipt
    broken=deepcopy(receipt);record=broken['all_evaluations'][0]
    if mutation=='row':record['fold_results'][0]['prediction_row_ids'][0]='outside_development'
    elif mutation=='preprocessing':record['fold_results'][0]['fitted_preprocessing_pipeline_digest']='0'*64
    else:record['primary_oof_metric']+=.1
    with pytest.raises(ValueError,match=message):verify_receipt(broken,descriptor,payload)


def test_heldout_never_enters_balancing_or_corrections():
    with pytest.raises(ValueError,match='balancing'):balanced_select([{'split':'held_out'}],1)
    with pytest.raises(ValueError,match='Only training'):make_correction({'split':'held_out'},0)


def test_semantic_dedup_ignores_labels_for_identical_executable_programs():
    payload={'numeric_columns':[],'categorical_columns':['c']}
    survivors=evaluation.make_survivors(payload)
    record={'dataset_family':'source','task_type':'BINARY','target':json.dumps({
        'learner_id':'logistic_regression','hyperparameters':{'C':1.0}})}
    assert semantic_key(record,{'preprocessing_program':survivors[0].program.to_dict()})==semantic_key(
        record,{'preprocessing_program':survivors[1].program.to_dict()})
