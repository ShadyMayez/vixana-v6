"""Reproducible Phase-1 remediation evidence and pre-fit compatibility matrix."""
from __future__ import annotations

from collections import Counter,defaultdict
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE1,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_compatibility import (constraints,supervised_applicability,
    supervised_feature_view,unsupervised_applicability)


def put(name,doc):
    (PHASE1/name).write_bytes(encoded(doc))


def build():
    verify_phase0()
    archive=PHASE1/'remediation_archive'
    sup_manifest=read(PHASE1/'supervised/PHASE1_PILOT_FAMILY_MANIFEST.json')
    by_id={f['dataset_id']:f for f in sup_manifest['families']}
    all_sup={c['candidate_id']:c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
    plan=read(PHASE1/'supervised/PHASE1_SUPERVISED_EXECUTION_PLAN.json')
    failures=[];breakdown=defaultdict(Counter)
    for path in sorted((archive/'schema_failures').glob('*/*.json')):
        receipt=read(path);family=by_id[receipt['dataset_id']];candidate=all_sup[receipt['candidate_id']]
        field='feature_2' if family['dataset_id']=='openml:46918' else 'feature_8'
        if receipt['status']!='FAILED' or 'CATEGORICAL_IMPUTE_MISSING_TOKEN' not in receipt['reason'] or f"column '{field}' has inferred type TEXT" not in receipt['reason']:
            raise ValueError('Unexplained schema failure:'+str(path))
        row={'dataset_id':family['dataset_id'],'task_type':family['task_type'],
             'candidate_id':candidate['candidate_id'],'learner':candidate['learner_id'],
             'preprocessing':candidate['preprocessing_program_id'],
             'hyperparameters':candidate['hyperparameters'],
             'compiler_validator_stage':'PREPROCESSING_STATIC_VALIDATION',
             'schema_field':field,'compatibility_issue':'Declared categorical value inferred TEXT because repeated category labels contain long phrases',
             'classification':'BUG','bug_location':'Phase-1 supervised feature-view/schema propagation',
             'original_receipt_sha256':digest(path.read_bytes())}
        failures.append(row)
        breakdown[family['dataset_id']][candidate['learner_id']]+=1
    if len(failures)!=214:raise ValueError('Original failure count drift')
    put('PHASE1_SCHEMA_FAILURE_AUDIT.json',{'schema_version':'1.0','original_count':214,
        'classification_counts':{'BUG':214,'EXPECTED_INCOMPATIBILITY':0,'INVALID_GENERATED_CONFIG':0,
            'DATASET_SCHEMA_ISSUE':0,'OTHER':0},'failure_rows':failures,
        'by_dataset_learner':{k:dict(v) for k,v in sorted(breakdown.items())},
        'resolution':'Phase-1-only reversible short categorical tokens preserve exact category identity; Vixana compiler and type-inference legality unchanged.'})
    reviews=[]
    for dataset_id in ('openml:46918','openml:46960'):
        family=by_id[dataset_id];raw=read(ROOT/family['local_data_path']);view,audit=supervised_feature_view(raw,dataset_id)
        reviews.append({'dataset_id':dataset_id,'actual_task_type':family['task_type'],
          'original_user_description':'binary','task_inference_bug':False,'target_type_inference_bug':False,
          'unsupported_dataset_structure':False,'dataset_genuinely_unsuitable':False,
          'issue':'Categorical feature text inference ambiguity in Phase-1 materialization',
          'feature_view':audit,'targets_unchanged':view['targets']==raw['targets'],
          'resolution':'RERUN_AFFECTED_CELLS'})
    put('PHASE1_BINARY_FAMILY_REVIEW.json',{'schema_version':'1.0','original_rejected_families':2,
        'correction':'One affected family is BINARY and one is MULTICLASS in the authoritative Phase-1 manifest.',
        'families':reviews,'replaced':0})

    matrix=[];counts=Counter()
    def append(task,family,candidate,decision,reason):
        matrix.append({'task_class':task,'dataset_id':family['dataset_id'],
            'family_id':family['alias_cluster_id'],'candidate_id':candidate['candidate_id'],
            'decision':decision,'reason':reason})
        counts[(task,decision)]+=1
    for family in sup_manifest['families']:
        raw=read(ROOT/family['local_data_path']);view,_=supervised_feature_view(raw,family['dataset_id'])
        for cid in plan['selected_candidate_ids']:
            cand=all_sup[cid]
            if family['task_type'] not in cand['applicable_tasks']:continue
            decision,reason=supervised_applicability(family,cand,view,feature_view_applied=True)
            append('supervised',family,cand,decision,reason)
    registries={'supervised':{'candidate_registry_sha256':digest((PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json').read_bytes()),
        'candidates':{c['candidate_id']:constraints('supervised',c) for c in all_sup.values() if c['candidate_id'] in plan['selected_candidate_ids']}}}
    dr_old=Counter();dr_new=Counter();dr_rerun=[]
    for task in ('clustering','anomaly_detection','dimensionality_reduction'):
        directory=PHASE1/'unsupervised'/task
        manifest_path=directory/('PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json' if task=='anomaly_detection' else 'PHASE1_PILOT_FAMILY_MANIFEST.json')
        manifest=read(manifest_path);registry=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
        registries[task]={'candidate_registry_sha256':digest((directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json').read_bytes()),
            'candidates':{c['candidate_id']:constraints(task,c) for c in registry['candidates']}}
        for family in manifest['families']:
            cv_path=directory/'cv'/f"{family['dataset_id'].replace(':','_')}.json"
            if cv_path.exists():profile=read(cv_path)
            else:
                from modeling_dataset_phase1_unsupervised_run import load_feature_only
                x,_,num,cat=load_feature_only(family)
                profile={'rows':len(x),'numeric_columns':list(num),'categorical_columns':list(cat)}
            for candidate in registry['candidates']:
                decision,reason=unsupervised_applicability(task,family,candidate,profile)
                append(task,family,candidate,decision,reason)
                if task=='dimensionality_reduction':
                    path=archive/'dim_reduction_old_not_applicable'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
                    if path.exists():
                        dr_old['NOT_APPLICABLE']+=1;dr_new[(decision,reason)]+=1
                        if decision=='APPLICABLE':dr_rerun.append({'dataset_id':family['dataset_id'],'candidate_id':candidate['candidate_id']})
    adaptive=PHASE1/'unsupervised/clustering/unknown_k_adaptive'
    adaptive_registry=read(adaptive/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
    clustering_families=read(PHASE1/'unsupervised/clustering/PHASE1_PILOT_FAMILY_MANIFEST.json')['families']
    registries['clustering_adaptive']={'candidate_registry_sha256':digest((adaptive/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json').read_bytes()),
        'candidates':{c['candidate_id']:constraints('clustering',c) for c in adaptive_registry['candidates']}}
    for family in clustering_families:
        cv=read(PHASE1/'unsupervised/clustering/cv'/f"{family['dataset_id'].replace(':','_')}.json")
        for candidate in adaptive_registry['candidates']:
            decision,reason=unsupervised_applicability('clustering',family,candidate,cv)
            append('clustering_adaptive',family,candidate,decision,reason)
    if dr_old['NOT_APPLICABLE']!=616 or len(dr_rerun)!=35:raise ValueError('DR audit count drift')
    put('PHASE1_DIM_REDUCTION_APPLICABILITY_AUDIT.json',{'schema_version':'1.0',
      'original_not_applicable_worker_executions':616,'actually_applicable_and_rerun':len(dr_rerun),
      'genuinely_not_applicable_and_prefiltered':581,
      'reason_counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(dr_new.items())},
      'rerun_cells':dr_rerun,'rule':'n_components <= min(numeric features, minimum training rows), except TruncatedSVD arpack requires strict less-than; IncrementalPCA also requires n_components <= batch_size.'})
    put('PHASE1_CANDIDATE_APPLICABILITY_MATRIX.json',{'schema_version':'1.0',
       'phase0_seal_sha256':digest((PHASE1.parent/'phase0/PHASE0_SEAL_MANIFEST.json').read_bytes()),
       'candidate_constraints':registries,'cell_counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(counts.items())},
       'cells':matrix,'decision_stage':'BEFORE_FIT',
       'versioning':'Changing a constraint or cell requires new artifact version and human review after Phase-1 seal.'})
    print(json.dumps({'schema_failures':len(failures),'matrix_cells':len(matrix),'cell_counts':dict((f'{k[0]}:{k[1]}',v) for k,v in counts.items()),'dr_rerun':len(dr_rerun)},sort_keys=True))


if __name__=='__main__':build()
