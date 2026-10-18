#!/usr/bin/env python3
"""Static R24 fixture oracle. Never imports any VIXANA module."""
import hashlib
import json
try:
 import rfc8785
except ImportError:
 rfc8785=None

COMMIT='185f2add38055e91b4c76854456d249ce28a5e58'
SOURCES={
 'canonical.py':'b6577800894e1188f888b2f4af2cfde8e0584ae55689f2df6b394a8703d72325',
 'contracts.py':'e71e3c550e4fc7632c5207bb00bb401acbb0fe9a277cde97050305e3c0884920',
 'policies.py':'9475a0713d12f0522d11987caea140b952e25a8873068530d6249109080ba0d9',
 'authorization.py':'934e3d61fb1806fe1b343cacab23af10fbef4bda752957d73dae6a572fe3855d',
}
def require(ok,msg):
 if not ok:raise ValueError(msg)
def canonical_simple(v):
 raw=json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
 if rfc8785 is not None:require(raw==rfc8785.dumps(v),'simple fixture differs from RFC 8785')
 return raw
def digest(v):return hashlib.sha256(canonical_simple(v)).hexdigest()
def source_check(source_bytes):
 """Explicit historical source verification; never reads a checkout implicitly."""
 require(set(source_bytes) == set(SOURCES), 'historical source inventory mismatch')
 for name, expected in SOURCES.items():
  require(hashlib.sha256(source_bytes[name]).hexdigest() == expected, 'historical source changed: '+name)
 return len(SOURCES)
def fixture():
 metric={'metric_id':'accuracy','direction':'MAXIMIZE','objective_id':'r24_synthetic_binary_accuracy',
         'reporting_name':'Accuracy','schema_version':'vixana.v6.contract/1.0'}
 task={'task_id':'r24_synthetic_binary','task_type':'BINARY','target_column':'synthetic_target',
       'metric':metric,'class_labels':['negative','positive'],'split_semantics':'IID',
       'schema_version':'vixana.v6.contract/1.0'}
 split={'strategy':'IID','search_fraction':0.64,'promotion_fraction':0.16,
        'terminal_fraction':0.20,'seed':42,'group_column':None,'time_column':None,
        'embargo_rows':0,'policy_version':'1.0.0'}
 split_content={'policy_type':'split','schema_version':'vixana.v6.policy/1.0','content':split}
 split_digest=digest(split_content)
 scope=digest(task)
 auth={'authorization_id':'auth_v6_r24_synthetic','declared_run_id':'r24_synthetic_run',
       'issuer':'vixana-v6-implementation','scope_digest':scope,
       'allowed_workloads':['SCRIPTED_TEST'],'user_authorized':False,
       'evidence_ref':'implementation-authorization-only',
       'schema_version':'vixana.v6.execution-authorization/1.0'}
 auth_digest=digest(auth)
 decision={'authorization_digest':auth_digest,'run_id':'r24_synthetic_run',
           'workload':'SCRIPTED_TEST','allowed':True,'reason_code':'AUTHORIZED'}
 decision_id='decision_'+digest(decision)[:20]
 canonical_simple(task)
 return {'schema':'vixana.r24.static-cross-module-fixture/1',
         'qualification':'REFERENCE_EXPECTATION_ONLY__NO_VIXANA_IMPORT',
         'source_identity_status':'PINS_RECORDED_NOT_VERIFIED_BY_FIXTURE',
         'accepted_commit':COMMIT,'accepted_module_hashes':SOURCES,
         'metric_fields':metric,'metric_digest_expected':digest(metric),
         'task_fields':task,'task_digest_expected':scope,
         'split_policy_fields':split,'split_policy_identity_expected':f'split:1.0.0:{split_digest}',
         'implementation_authorization_fields':auth,'authorization_digest_expected':auth_digest,
         'scripted_decision_expected':{'decision_id':decision_id,'authorization_digest':auth_digest,
                                       'workload':'SCRIPTED_TEST','allowed':True,'reason_code':'AUTHORIZED'},
         'negative_cases_expected':[
             {'case':'mismatched_run','operation':'ExecutionGuard.require(SCRIPTED_TEST, run_id=r24_other_run)','result':'AuthorizationRefused'},
             {'case':'mismatched_scope','operation':'ExecutionGuard.require(SCRIPTED_TEST, scope_digest=0*64)','result':'AuthorizationRefused'},
             {'case':'real_fit','operation':'ExecutionGuard.require(REAL_FIT)','result':'AuthorizationRefused'},
             {'case':'invalid_workload_enum','operation':'WorkloadKind(INVALID)','result':'ValueError'},
             {'case':'empty_metric_id','operation':'MetricSpec(metric_id="")','result':'ValueError'},
             {'case':'duplicate_class_labels','operation':'TaskSpec(class_labels=(negative,negative))','result':'ValueError'},
             {'case':'bad_split_fractions','operation':'SplitPolicy(search_fraction=0.5)','result':'ValueError'}],
         'replay_invariant':'identical fixture bytes yield identical metric/task/policy/auth/decision identities',
         'actual_vixana_modules_imported':0,'fit_or_token_actions':0}
if __name__=='__main__':print(json.dumps(fixture(),indent=2,sort_keys=True))
