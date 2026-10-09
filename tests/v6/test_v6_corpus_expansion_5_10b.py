"""Production expansion gates: novelty, custody, empty targets and actual OOF tampering."""
from copy import deepcopy
import json
import pytest
from backend.automl.v6.corpus_acquisition_5_10b import row_signatures,unsupported_source,family
from backend.automl.v6.corpus_evaluation_5_10b import configurations,expanded_pool
from backend.automl.v6.corpus_evaluation_5_10 import make_survivors
from backend.automl.v6.corpus_render_5_10b import empirical_selection
from backend.automl.v6.modeling_corpus_preflight import token_census
from backend.automl.v6.modeling_evaluation_evidence import validate_response
from tests.v6.test_v6_corpus_construction_5_10 import real_receipt
from backend.automl.v6.corpus_verify_5_10 import verify_receipt


@pytest.mark.parametrize('learner',['logistic_regression','ridge_regression','catboost','extra_trees','hist_gradient_boosting'])
def test_design_has_64_substantive_validator_accepted_configurations(learner):
    configs=configurations(learner)
    assert len(configs)==len({json.dumps(p,sort_keys=True) for p in configs})==64
    for params in configs:
        proposal={'proposal_id':'test','learner_id':learner,'preprocessing_program_id':'s','hyperparameters':params,'deterministic_seed':510,'round_number':1,'rationale':'test'}
        result=validate_response(json.dumps(proposal),task_type='REGRESSION' if learner=='ridge_regression' else 'BINARY',survivor_ids=['s'])
        assert result['accepted'],result


def test_source_dedup_ignores_row_column_order_and_names():
    a={'data':{'x':[1,2,3],'y':['a','b','c']}}
    b={'data':{'renamed':['c','a','b'],'other':[3,1,2]}}
    assert row_signatures(a)==row_signatures(b)


@pytest.mark.parametrize('description',[
 {'name':'test_dataset_5000','description':'test'},
 {'name':'wa_churn','description':"Survival dataset 'wa_churn' used in a benchmark."},
 {'name':'normal_name','description':'This is a synthetic dataset.'},
])
def test_unsupported_task_semantics_are_quarantined(description):
    assert unsupported_source(description)


def test_effectively_identical_categorical_recipes_not_counted_twice():
    p={'task_type':'BINARY','numeric_columns':[],'categorical_columns':['c']}
    candidates=expanded_pool(p,make_survivors(p),'1',8)
    assert len(candidates)==48 # four ordinal + two native learner cells


def test_heldout_values_cannot_affect_training_target_selection():
    def row(i,split,score):
        return {'example_id':str(i),'split':split,'dataset_family':'family_'+split,'target':json.dumps({'learner_id':'catboost','preprocessing_program_id':'s'}),
          'provenance':{'measured_metric':'roc_auc','measured_score':score,'configuration_sha256':str(i),'source_run_id':str(i)}}
    train=[row(i,'train',i/10) for i in range(8)];held=[row(10,'held_out',.2),row(11,'held_out',.9)]
    chosen,_=empirical_selection(deepcopy(train+held));changed=deepcopy(held)
    for r in changed:r['provenance']['measured_score']=-999
    other,_=empirical_selection(deepcopy(train)+changed)
    assert [r['example_id'] for r in chosen]==[r['example_id'] for r in other]
    assert {r['example_id'] for r in chosen if r['split']=='held_out'}=={'10','11'}


def test_empty_assistant_tokenization_cannot_enter_final_corpus():
    class EmptyAssistant:
        def apply_chat_template(self,*a,**kw):return [1,2]
    record={'example_id':'a','split':'train','prompt':'input','target':'{}'}
    with pytest.raises(ValueError,match='nonempty assistant'):token_census([record],tokenizer=EmptyAssistant())


def test_oof_content_tamper_rejected_even_when_stored_digest_unchanged(real_receipt):
    receipt,descriptor,payload=real_receipt
    broken=deepcopy(receipt)
    broken['all_evaluations'][0]['oof_artifact']['predictions'][0][0]+=.01
    with pytest.raises(ValueError,match='Complete-OOF contents'):verify_receipt(broken,descriptor,payload)


def test_affine_rescaled_source_is_detected_as_near_duplicate():
    from backend.automl.v6.corpus_acquisition_5_10b import normalized_row_signatures
    a={'data':{'x':[1.,2.,4.,8.]},'numeric_columns':['x']}
    b={'data':{'renamed':[90.,20.,30.,50.]},'numeric_columns':['renamed']}
    assert normalized_row_signatures(a)==normalized_row_signatures(b)


def test_pilot_automobile_alias_survives_prefix_normalization():
    assert family('dataset-autoHorse_fixed')==family('autoMpg')


def test_malformed_source_description_cannot_crash_license_resolution():
    from backend.automl.v6.corpus_source_rights_5_10b import linked_id
    assert linked_id({'description':['ambiguous','metadata']},{}) is None


def test_uci_rights_require_one_explicit_upstream_identity():
    from backend.automl.v6.corpus_source_rights_5_10b import linked_id
    assert linked_id({'description':'See https://archive.ics.uci.edu/dataset/2/adult'}, {})==2
    assert linked_id({'description':'https://archive.ics.uci.edu/dataset/2/adult https://archive.ics.uci.edu/dataset/9/auto-mpg'}, {}) is None
    assert linked_id({'name':'adult','description':'Unlinked dataset'}, {'adult':2}) is None


def test_source_backed_classification_does_not_become_numeric_regression(tmp_path):
    import pandas as pd
    from backend.automl.v6.corpus_acquisition_5_10 import acquire_one,write_json
    (tmp_path/'raw').mkdir();(tmp_path/'acquisition').mkdir()
    pd.DataFrame({'x':range(100),'label':[i%5 for i in range(100)]}).to_parquet(tmp_path/'raw/42.parquet')
    description={'id':42,'name':'fixture','default_target_attribute':'label','parquet_url':'https://data.openml.org/fixture','licence':'CC BY 4.0'}
    write_json(tmp_path/'acquisition/metadata_42.json',{'data_set_description':description})
    row=acquire_one(tmp_path,description,{'quality':[{'name':'NumberOfClasses','value':'0'}]},classification=True)
    assert row['task_type']=='MULTICLASS'
    assert json.loads((tmp_path/'datasets/42.json').read_text())['targets'][1]=='1'


def test_related_spect_and_statlog_cohorts_share_family():
    assert family('SPECTF Heart')==family('SPECT Heart')
    assert family('Statlog Heart')==family('Heart Disease')


def test_dataset_deadline_quarantines_source_without_discarding_other_work(tmp_path,monkeypatch):
    import subprocess
    from backend.automl.v6 import corpus_evaluation_5_10b as runner
    (tmp_path/'evaluation_plan.json').write_text(json.dumps({'datasets':{'123':{}},'workers':1,'dataset_timeout_seconds':1}))
    def timeout(*args,**kwargs):raise subprocess.TimeoutExpired(args[0],1)
    monkeypatch.setattr(runner.subprocess,'run',timeout)
    runner.launch(tmp_path)
    results=json.loads((tmp_path/'execution_results.json').read_text())
    assert results[0]['exit_code']=='TIMEOUT'
    assert not (tmp_path/'evaluations/123.json').exists()


def test_linear_design_covers_solver_and_iteration_bounds_without_copies():
    configs=configurations('logistic_regression')
    assert {p['solver'] for p in configs}=={'lbfgs','saga'}
    assert min(p['max_iter'] for p in configs)==50 and max(p['max_iter'] for p in configs)==1000
    assert len({p['C'] for p in configs})==64
    ridge=configurations('ridge_regression')
    assert {p['solver'] for p in ridge}=={'auto','saga'}
    assert len({p['alpha'] for p in ridge})==64


def test_prediction_novelty_ignores_numerical_jitter_but_keeps_changed_functions():
    from backend.automl.v6.corpus_render_5_10b import prediction_signature
    assert prediction_signature([[.2,.8]])==prediction_signature([[.2+1e-14,.8-1e-14]])
    assert prediction_signature([[.2,.8]])!=prediction_signature([[.3,.7]])
