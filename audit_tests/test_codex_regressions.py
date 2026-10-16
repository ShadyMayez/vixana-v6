"""Synthetic, non-fitting reproductions; no authority issuance or subprocesses."""
import dataclasses
import json
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend.automl.v6 import modeling_worker_child as child
from backend.automl.v6 import cgroup_executor as executor
from backend.automl.v6 import modeling_search, preprocessing_search
from backend.automl.v6.bounded_improvement_controller import SearchBudget, RealTrialAuthorityAdapter
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.empirical_evidence import FoldFitEvidenceRecord, IndependentNumericalReplayVerifier
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.trial_authority import AUTHORIZED_STEP_ID, AUTHORIZED_SCOPES


def record(**changes):
    values = dict(experiment_id='test', step_id='test', fixture_id='test', candidate_id='c', candidate_digest='a'*64,
      learner_id='ridge', fold_idx=0, request_id='r', worker_request_digest='b'*64, token_id='mock',
      train_row_ids=('train',), val_row_ids=('a','b'), train_row_ids_hash='unused', val_row_ids_hash='unused',
      train_features_sha256='unused',train_targets_sha256='unused',eval_features_sha256='unused',eval_targets_sha256='unused',
      fitted_preprocessing_state_digest='unused',worker_receipt={},artifact_path='unused',artifact_sha256='unused',
      worker_predictions=(0.,1.),held_out_targets=(0.,1.),task_type=TaskType.REGRESSION.value,metric_name='rmse',
      worker_fold_metric=0.,independent_recomputed_metric=0.,metric_discrepancy=0.,status='COMPLETED')
    values.update(changes)
    return FoldFitEvidenceRecord(**values)


def replay(records=None, **changes):
    args=dict(records=records or [record()],claimed_primary_oof_metric=0.,claimed_fold_std=0.,dev_row_ids=['a','b'],dev_targets=[0.,1.])
    args.update(changes)
    return IndependentNumericalReplayVerifier.verify_candidate_reconstruction(**args)


def test_replay_valid():
    assert replay().verified

@pytest.mark.parametrize('changes', [dict(dev_targets=[1.,0.]),dict(dev_targets=[]),dict(claimed_primary_oof_metric=float('nan')),dict(claimed_fold_std=float('nan')),dict(tolerance=float('nan')),dict(tolerance=-1.)])
def test_replay_rejects_false_claims(changes):
    with pytest.raises((ValueError,ScientificIntegrityError)):
        replay(**changes)

@pytest.mark.parametrize('changes', [dict(worker_fold_metric=float('nan')),dict(independent_recomputed_metric=float('nan')),dict(metric_discrepancy=float('nan')),dict(train_row_ids=('a',)),dict(val_row_ids=('a','b','extra')),dict(schema_version='unknown')])
def test_replay_rejects_bad_fold(changes):
    with pytest.raises((ValueError,ScientificIntegrityError)):
        replay([record(**changes)])


def test_replay_rejects_mixed_candidate():
    with pytest.raises(ScientificIntegrityError):
        replay([record(val_row_ids=('a',),worker_predictions=(0.,),held_out_targets=(0.,)),record(candidate_digest='c'*64,fold_idx=1,val_row_ids=('b',),worker_predictions=(1.,),held_out_targets=(1.,))])

@pytest.mark.parametrize('module',[modeling_search,preprocessing_search])
@pytest.mark.parametrize('preds',[[[-1.,2.],[2.,-1.]],[[.2,.2],[.3,.3]],[[float('inf'),0.],[0.,1.]]])
def test_invalid_probabilities_rejected(module,preds):
    with pytest.raises(ValueError):
        module.compute_metric_score(TaskType.BINARY,'log_loss',['cat','dog'],preds,class_order=['cat','dog'])

@pytest.mark.parametrize('metric',['accuracy','balanced_accuracy'])
def test_model_metric_non_numeric_classes(metric):
    assert modeling_search.compute_metric_score(TaskType.BINARY,metric,['cat','dog'],[[1.,0.],[0.,1.]]) == 1.


def request_file(tmp_path):
    req=dict(candidate_digest='c'*64,proposal_digest='p'*64,fold_idx=0,non_fitting_sentinel=True,
      learner_id='ridge',task_type='REGRESSION',hyperparameters={},seed=1,output_artifact_path=str(tmp_path/'model'),
      train_features_path=str(tmp_path/'X.npy'),train_targets_path=str(tmp_path/'y.npy'),eval_row_ids=['a','b'])
    req['worker_request_digest']=canonical_digest(req)
    # Deliberately invalid mock token: never issued, consumed, or usable by real authority.
    req['authorization_token']=dict(token_id='mock-invalid',scope=next(iter(AUTHORIZED_SCOPES)),step_id=AUTHORIZED_STEP_ID,
      candidate_digest=req['candidate_digest'],worker_request_digest=req['worker_request_digest'],expires_at=time.time()+60,signature='forged')
    p=tmp_path/'request.json';p.write_text(json.dumps(req));return p,req


def test_worker_rejects_unverifiable_grant(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    p,req=request_file(tmp_path)
    np.save(tmp_path/'X.npy',np.zeros((2,1)));np.save(tmp_path/'y.npy',np.zeros(2))
    from backend.automl.v6.bounded_improvement_controller import APPROVED_SUPERVISOR_ORIGINS
    grant=dict(grant_id='mock',token_id='mock-invalid',worker_request_digest=req['worker_request_digest'],candidate_digest=req['candidate_digest'],fold_idx=0,
      supervisor_origin=next(iter(APPROVED_SUPERVISOR_ORIGINS)),unit_name='mock',issued_at=time.time(),expires_at=time.time()+60,signature='forged')
    monkeypatch.setenv('VIXANA_SUPERVISOR_LAUNCH_HANDLE','mock')
    monkeypatch.setenv('VIXANA_SUPERVISOR_LAUNCH_GRANT',json.dumps(grant))
    monkeypatch.delenv('VIXANA_TRIAL_AUTHORITY_KEY_HEX',raising=False)
    with pytest.raises(child.DirectStandaloneFitProhibitedError):
        child.execute_worker_from_file(p)


def test_executor_rejects_duck_authority(tmp_path,monkeypatch):
    p,req=request_file(tmp_path)
    fake=SimpleNamespace(is_test_authority=True,is_valid_supervisor_channel=lambda c:True,verify_token=lambda t:True,is_token_consumed=lambda t:True)
    monkeypatch.setattr(executor,'check_host_safety_invariants',lambda **kw:pytest.fail('duck authority reached host preflight'))
    with pytest.raises(PermissionError):
        executor.execute_native_worker_in_cgroup(unit_name='mock',request_path=p,response_path=tmp_path/'out',repo_root=tmp_path,
          authority_adapter=fake,supervisor_channel=SimpleNamespace(supervisor_origin='mock'),popen_factory=lambda *a,**k:None)


def test_budget_rejection_is_atomic():
    b=SearchBudget(fit_budget_max=3);b.reserve_fits(2);before=b.snapshot()
    with pytest.raises(ScientificIntegrityError):b.reconcile_candidate_attempt(2,[])
    assert b.snapshot()==before

@pytest.mark.parametrize('outcome',[{'status':'COMPLETED','is_launched':False},{'status':'UNLAUNCHED','is_launched':True},{'status':'COMPLETED','is_launched':'false'}])
def test_budget_rejects_inconsistent_outcomes(outcome):
    b=SearchBudget(fit_budget_max=3);b.reserve_fits(1);before=b.snapshot()
    with pytest.raises(ScientificIntegrityError):b.reconcile_candidate_attempt(1,[outcome])
    assert b.snapshot()==before


def test_budget_known_launch_unknown_completion():
    b=SearchBudget(fit_budget_max=3);b.reserve_fits(1)
    b.reconcile_candidate_attempt(1,[{'status':'UNKNOWN','is_launched':True}])
    assert b.attempted_physical_fits_count==b.launch_outcome_unknown_fits_count==b.verified_launched_fits_count==1


def test_journal_rejects_corrupt_tail(tmp_path):
    p=tmp_path/'journal';p.write_text('{"event":')
    with pytest.raises(ScientificIntegrityError):
        RealTrialAuthorityAdapter(SimpleNamespace(is_test_authority=True),journal_path=p)

@pytest.mark.parametrize('policy',['TYPO','grouped','unknown'])
def test_unknown_split_policy_fails_closed(policy):
    with pytest.raises(ValueError):
        preprocessing_search.generate_development_folds(['a','b','c','d'],num_folds=2,task_type=TaskType.REGRESSION,split_policy=policy)


def sentinel_with_test_keys(tmp_path,monkeypatch):
    """Ephemeral mock authority only; never issue/consume a production token."""
    import hmac,hashlib
    from backend.automl.v6.bounded_improvement_controller import SimulatedTrialAuthorityAdapter
    from backend.automl.v6.trial_authority import TrialExecutionToken
    p,req=request_file(tmp_path)
    mock=SimulatedTrialAuthorityAdapter(supervisor_master_key='test-grant-key')
    now=time.time()
    token=TrialExecutionToken(token_id='mock-only',trial_id='test',step_id=AUTHORIZED_STEP_ID,scope=next(iter(AUTHORIZED_SCOPES)),
        fixture_id='test-only',content_commitment='a'*64,split_digest='b'*64,candidate_digest=req['candidate_digest'],
        authorized_learner_id='ridge',environment_digest='test-only',max_worker_memory_bytes=1,aggregate_memory_ceiling_bytes=2,
        deadline_seconds=1.,max_fits=1,issued_at=now,expires_at=now+60,signature='',worker_request_digest=req['worker_request_digest'])
    token=dataclasses.replace(token,signature=hmac.new(mock._secret,token.compute_signing_payload(),hashlib.sha256).hexdigest())
    req['authorization_token']=token.to_dict();p.write_text(json.dumps(req))
    channel=mock.create_supervisor_channel('vixana.v6.cgroup-executor', master_key='test-grant-key')
    grant=mock.mint_launch_grant(channel,token_id=token.token_id,worker_request_digest=req['worker_request_digest'],candidate_digest=req['candidate_digest'],fold_idx=0,unit_name='test-only')
    env=executor._worker_verification_environment(mock,grant)
    assert env['VIXANA_TRIAL_AUTHORITY_KEY_HEX']!=env['VIXANA_SUPERVISOR_GRANT_KEY_HEX']
    for k,v in env.items():monkeypatch.setenv(k,v)
    monkeypatch.setenv('VIXANA_SUPERVISOR_LAUNCH_HANDLE','mock-only')
    monkeypatch.setenv('VIXANA_SUPERVISOR_LAUNCH_GRANT',json.dumps(grant.to_dict()))
    np.save(tmp_path/'X.npy',np.zeros((2,1)));np.save(tmp_path/'y.npy',np.zeros(2))
    return p,req


def test_positive_child_sentinel_with_distinct_mock_keys(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    p,_=sentinel_with_test_keys(tmp_path,monkeypatch)
    result=child.execute_worker_from_file(p)
    assert result['outcome']=='SENTINEL_NON_FITTING_AUTHORIZATION_VERIFIED'
    assert result['model_fitted'] is result['model_constructed'] is False
    assert not (tmp_path/'model').exists()

@pytest.mark.parametrize('mutation',['signature','scope','expired','grant-key','token-key','grant-schema','missing-grant'])
def test_child_sentinel_rejects_tampering(tmp_path,monkeypatch,mutation):
    monkeypatch.chdir(tmp_path);p,req=sentinel_with_test_keys(tmp_path,monkeypatch)
    if mutation=='signature':req['authorization_token']['signature']='forged'
    if mutation=='scope':req['authorization_token']['scope']='wrong'
    if mutation=='expired':req['authorization_token']['expires_at']=0.
    if mutation=='grant-key':monkeypatch.delenv('VIXANA_SUPERVISOR_GRANT_KEY_HEX')
    if mutation=='token-key':monkeypatch.delenv('VIXANA_TRIAL_AUTHORITY_KEY_HEX')
    if mutation=='grant-schema':
        import os
        grant=json.loads(os.environ['VIXANA_SUPERVISOR_LAUNCH_GRANT']);grant['schema_version']='unknown'
        monkeypatch.setenv('VIXANA_SUPERVISOR_LAUNCH_GRANT',json.dumps(grant))
    if mutation=='missing-grant':monkeypatch.delenv('VIXANA_SUPERVISOR_LAUNCH_GRANT')
    p.write_text(json.dumps(req))
    with pytest.raises(ScientificIntegrityError):child.execute_worker_from_file(p)
    assert not (tmp_path/'scored_predictions.json').exists()


@pytest.mark.parametrize('limits',[{'deadline_seconds':float('nan')},{'deadline_seconds':0.},{'memory_max_bytes':True},{'memory_max_bytes':-1},{'aggregate_ceiling_bytes':0},{'tasks_max':17},{'tasks_max':True},{'thread_limit':2},{'cpu_quota':'200%'},{'cpu_quota':'nan%'}])
def test_executor_rejects_invalid_resources_before_request_io(tmp_path,limits):
    with pytest.raises(PermissionError,match='resource'):
        executor.execute_native_worker_in_cgroup(unit_name='test',request_path=tmp_path/'absent',response_path=tmp_path/'out',repo_root=tmp_path,**limits)

@pytest.mark.parametrize('module',[modeling_search,preprocessing_search])
def test_regression_rejects_extra_output_columns(module):
    with pytest.raises(ValueError):module.compute_metric_score(TaskType.REGRESSION,'rmse',[0.,1.],[[0.,100.],[1.,100.]])


def test_journal_valid_launch_replay_and_corruption(tmp_path):
    from backend.automl.v6.bounded_improvement_controller import TrustedSupervisorLaunchRecord
    rec=TrustedSupervisorLaunchRecord(execution_id='mock-exec',supervisor_origin='vixana.v6.cgroup-executor',token_id='mock-token',candidate_digest='c'*64,
        fold_idx=0,worker_request_digest='r'*64,binding_digest='b'*64,unit_name='mock.scope',launched_at_utc=time.time())
    p=tmp_path/'journal';entry={'event':'SUPERVISOR_LAUNCH','record':rec.to_dict()};p.write_text(json.dumps(entry)+'\n')
    a=RealTrialAuthorityAdapter(SimpleNamespace(is_test_authority=True),journal_path=p)
    assert a.reconcile_lifecycle_recovery()['unknown_count']==1
    entry['record']['candidate_digest']='d'*64;p.write_text(json.dumps(entry)+'\n')
    with pytest.raises(ScientificIntegrityError):RealTrialAuthorityAdapter(SimpleNamespace(is_test_authority=True),journal_path=p)


def test_sentinel_cannot_be_promoted_to_empirical_receipt(tmp_path,monkeypatch):
    from backend.automl.v6.bounded_improvement_controller import require_physical_fit_receipt
    monkeypatch.chdir(tmp_path);p,req=sentinel_with_test_keys(tmp_path,monkeypatch)
    result=child.execute_worker_from_file(p)
    assert executor._worker_execution_kind(req,result)=='NON_FITTING_SENTINEL'
    with pytest.raises(ScientificIntegrityError):require_physical_fit_receipt(result['worker_receipt'])
    with pytest.raises(RuntimeError):executor._worker_execution_kind({},result)

@pytest.mark.parametrize('fields',[{}, {'execution_kind':'PHYSICAL_FIT'}, {'execution_kind':'PHYSICAL_FIT','model_fitted':1}, {'execution_kind':'NON_FITTING_SENTINEL','model_fitted':False}])
def test_receipt_requires_explicit_fitting_evidence(fields):
    from backend.automl.v6.bounded_improvement_controller import require_physical_fit_receipt, WORKER_RECEIPT_SCHEMA_VERSION
    with pytest.raises(ScientificIntegrityError):require_physical_fit_receipt({'schema_version':WORKER_RECEIPT_SCHEMA_VERSION,**fields})


def test_journal_rejects_duplicate_launch_and_retains_previous_state(tmp_path):
    from backend.automl.v6.bounded_improvement_controller import TrustedSupervisorLaunchRecord
    rec=TrustedSupervisorLaunchRecord(execution_id='e',supervisor_origin='vixana.v6.cgroup-executor',token_id='t',candidate_digest='a'*64,
        fold_idx=0,worker_request_digest='b'*64,binding_digest='c'*64,unit_name='mock',launched_at_utc=1.)
    line=json.dumps({'event':'SUPERVISOR_LAUNCH','record':rec.to_dict()})+'\n';p=tmp_path/'journal';p.write_text(line)
    a=RealTrialAuthorityAdapter(SimpleNamespace(is_test_authority=True),journal_path=p)
    assert a.reconcile_lifecycle_recovery()['launched_count']==1
    before=dict(a._supervisor_launch_journal)
    p.write_text(line+line)
    with pytest.raises(ScientificIntegrityError):a.reconcile_lifecycle_recovery()
    assert a._supervisor_launch_journal==before


def test_direct_grant_contract_with_mock_key_only():
    # Unbound methods on a mock object: no authentic authority instance or token issuance.
    from backend.automl.v6.trial_authority import SyntheticTrialAuthority
    mock=SimpleNamespace(_secret=b'isolated-test-key-not-production')
    grant=SyntheticTrialAuthority.mint_launch_grant(mock,channel=SimpleNamespace(supervisor_origin='vixana.v6.cgroup-executor'),
        token_id='mock-only',worker_request_digest='r'*64,candidate_digest='c'*64,fold_idx=0,unit_name='mock')
    assert SyntheticTrialAuthority.verify_launch_grant(mock,grant.to_dict()) is True
    corrupted=grant.to_dict();corrupted['signature']='forged'
    assert SyntheticTrialAuthority.verify_launch_grant(mock,corrupted) is False


def test_empirical_callback_scores_cannot_fabricate_launches():
    """Evaluate the real fallback predicate without invoking any evaluator or authority."""
    import ast
    p=Path(__file__).parents[1]/'backend/automl/v6/bounded_improvement_controller.py'
    tree=ast.parse(p.read_text())
    branch=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and n.body and isinstance(n.body[0],ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='fold_outcomes' for t in n.body[0].targets)
        and isinstance(n.body[0].value,ast.ListComp))
    code=compile(ast.Expression(branch.test),str(p),'eval')
    inputs={'fold_outcomes':[],'record':SimpleNamespace(fold_scores=(1,1,1))}
    assert not eval(code,{'len':len},{**inputs,'self':SimpleNamespace(execution_mode='SYNTHETIC_EMPIRICAL_FITTED',num_folds=3)})
    assert eval(code,{'len':len},{**inputs,'self':SimpleNamespace(execution_mode='SIMULATED_NON_FITTING',num_folds=3)})
