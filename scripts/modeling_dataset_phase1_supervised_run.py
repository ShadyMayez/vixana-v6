"""Checkpointed supervised Phase-1 pilot with complete Vixana OOF receipts."""
from __future__ import annotations

from collections import Counter
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["VIXANA_MODELING_LLM_ENABLED"] = "0"

import psutil
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.corpus_evaluation_5_10 import make_survivors
from backend.automl.v6.modeling_search import ModelCandidate, ModelingSearchBudget, ModelingSearchEngine
from backend.automl.v6.preprocessing_search import DevelopmentOOFFold, generate_development_folds
from modeling_dataset_phase1 import PHASE1, SEED, digest, encoded, read, verify_phase0
from modeling_dataset_phase1_compatibility import supervised_feature_view,supervised_applicability

OUT = PHASE1 / "supervised"
TARGETS = {"catboost": 28, "hist_gradient_boosting": 28,
           "extra_trees": 24, "logistic_regression": 20, "ridge_regression": 12}
TIMEOUT_SEC = 150
MEMORY_LIMIT = 2200 * 1024**2


def write_once(path: Path, doc):
    raw = encoded(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != raw:
        raise ValueError("Frozen Phase-1 plan drift: " + str(path))
    if not path.exists():
        path.write_bytes(raw)


def normalized(candidate, space):
    result=[]
    for param in space.parameters:
        value=candidate['hyperparameters'][param.name]
        if hasattr(param,'allowed_values'):
            options=list(param.allowed_values)
            result.append(options.index(value)/max(1,len(options)-1))
        else:
            lo,hi=param.min_val,param.max_val
            if getattr(param,'log_scale',False):
                result.append((math.log(value)-math.log(lo))/(math.log(hi)-math.log(lo)))
            else:
                result.append((value-lo)/(hi-lo))
    return tuple(result)


def select_candidates():
    from backend.automl.v6.modeling_registry import build_default_learner_registry
    pool=read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']
    registry=build_default_learner_registry()
    chosen=[]
    for learner,quota in TARGETS.items():
        candidates=[c for c in pool if c['learner_id']==learner and not c['origin'].startswith('PREPROCESSING_CONTROL')]
        if learner=='catboost':
            # The fully high CatBoost setting timed out on the multiclass smoke.
            candidates=[c for c in candidates if not (c['hyperparameters']['iterations']>=200 and c['hyperparameters']['depth']>=7)]
        space=registry.get_hyperparameter_space(learner)
        vectors={c['candidate_id']:normalized(c,space) for c in candidates}
        preseed=[c for c in candidates if c['origin'] in {'DEFAULT','BOUNDARY_LOW','BOUNDARY_HIGH','HAND_STRONG'}]
        selected=[]
        for c in preseed:
            if c['candidate_id'] not in {z['candidate_id'] for z in selected}:
                selected.append(c)
        while len(selected)<quota:
            remaining=[c for c in candidates if c['candidate_id'] not in {z['candidate_id'] for z in selected}]
            if not remaining:raise ValueError('Candidate selection exhausted')
            def distance(c):
                vector=vectors[c['candidate_id']]
                return min(sum((a-b)**2 for a,b in zip(vector,vectors[s['candidate_id']]))
                           for s in selected)
            selected.append(max(remaining,key=lambda c:(distance(c),-candidates.index(c))))
        chosen.extend(selected)
    controls=[c for c in pool if c['origin'].startswith('PREPROCESSING_CONTROL')]
    # Cover each legal learner/preprocessing pair before adding an extra robust
    # CatBoost control. No outcome results influence this selection.
    groups={}
    for c in controls:
        groups.setdefault((c['learner_id'],c['preprocessing_program_id']),[]).append(c)
    for pair in sorted(groups):
        chosen.append(groups[pair][0])
    extra=next(c for c in groups[('catboost','surv_robust_ordinal')][1:])
    chosen.append(extra)
    if len(chosen)!=120 or len({c['candidate_id'] for c in chosen})!=120:
        raise ValueError('Reduced design count or uniqueness failed')
    return chosen


def build_plan():
    verify_phase0()
    char=read(OUT/'PHASE1_SUPERVISED_COST_CHARACTERIZATION.json')
    if char['result_count']!=36 or char['timeouts']!=1:
        raise ValueError('Cost evidence changed; review before design')
    pilot=read(PHASE1/'PHASE1_PILOT_FAMILY_MANIFEST.json')
    candidates=select_candidates()
    source_registry=PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json'
    plan={'schema_version':'1.0','phase0_seal_sha256':char['phase0_seal_sha256'],
          'pilot_manifest_sha256':digest((PHASE1/'PHASE1_PILOT_FAMILY_MANIFEST.json').read_bytes()),
          'original_250_registry_sha256':digest(source_registry.read_bytes()),
          'cost_characterization_sha256':digest((OUT/'PHASE1_SUPERVISED_COST_CHARACTERIZATION.json').read_bytes()),
          'selected_candidate_ids':[c['candidate_id'] for c in candidates],
          'selection_rule':'Deterministic maximin coverage of normalized bounded Vixana parameters; default, boundary and hand designs seeded. CatBoost depth>=7 and iterations>=200 excluded after multiclass timeout. Eight explicit preprocessing controls cover seven legal learner/program pairs.',
          'count':120,'base_counts':dict(sorted(Counter(c['learner_id'] for c in candidates if not c['origin'].startswith('PREPROCESSING_CONTROL')).items())),
          'preprocessing_controls':8,'seed':SEED,'folds':5,'row_policy':'Use exact local development materialization; already capped to at most 2000 rows for large source records.',
          'worker_count':1,'threads_per_worker':1,'candidate_wall_timeout_seconds':TIMEOUT_SEC,
          'process_tree_rss_limit_bytes':MEMORY_LIMIT,'minimum_available_ram_bytes':1024**3,
          'minimum_free_disk_bytes':40*1024**3,
          'stop_if_projected_remaining_wall_seconds_exceeds':24*3600,
          'no_gpu':True,'no_llm':True,'status':'PROPOSED_EXECUTION_PLAN_NOT_FROZEN_UNIVERSE'}
    write_once(OUT/'PHASE1_SUPERVISED_EXECUTION_PLAN.json',plan)
    write_once(OUT/'PHASE1_PILOT_FAMILY_MANIFEST.json',pilot)
    return plan


def fold_manifest(family, payload):
    ids=[f'r{i}' for i in range(len(payload['targets']))]
    task=TaskType(family['task_type'])
    folds=generate_development_folds(ids,num_folds=5,seed=SEED,task_type=task,targets=payload['targets'])
    doc={'dataset_id':family['dataset_id'],'alias_cluster_id':family['alias_cluster_id'],
         'local_data_sha256':family['local_data_sha256'],'seed':SEED,'row_count':len(ids),
         'folds':[f.to_dict() for f in folds]}
    doc['fold_manifest_sha256']=digest(encoded(doc))
    write_once(OUT/'cv'/f"{family['dataset_id'].replace(':','_')}.json",doc)
    return folds,doc


def child_evaluate(payload, family, fold_doc, candidate, result_tmp: Path,view_doc=None):
    try:
        task=TaskType(family['task_type'])
        metric='rmse' if task is TaskType.REGRESSION else 'roc_auc' if task is TaskType.BINARY else 'log_loss'
        classes=() if task is TaskType.REGRESSION else tuple(sorted(map(str,set(payload['targets']))))
        task_spec=TaskSpec(task_id=family['dataset_id'],task_type=task,target_column='target',
                           class_labels=classes,metric=MetricSpec(metric_id=metric,
                           direction=MetricDirection.MAXIMIZE if metric=='roc_auc' else MetricDirection.MINIMIZE,
                           objective_id=metric,reporting_name=metric))
        folds=tuple(DevelopmentOOFFold(**f) for f in fold_doc['folds'])
        survivors=make_survivors(payload)
        by_name={s.candidate_id:s for s in survivors}
        if candidate['preprocessing_program_id'] not in by_name:
            outcome={'status':'NOT_APPLICABLE','reason':'Native categorical recipe unavailable without categorical columns'}
        else:
            survivor=by_name[candidate['preprocessing_program_id']]
            proposal=ModelCandidate(candidate_id=candidate['candidate_id'],learner_id=candidate['learner_id'],
                                    task_type=task,hyperparameters=candidate['hyperparameters'],
                                    preprocessing_recipe_digest=survivor.program_digest,seed=SEED,
                                    search_origin='phase1_supervised_reduced_cost_evidence')
            ids=[f'r{i}' for i in range(len(payload['targets']))]
            started=time.monotonic()
            response=ModelingSearchEngine.search(
                outer_train_data=payload['data'],outer_train_row_ids=ids,
                outer_train_targets=payload['targets'],task_spec=task_spec,
                preprocessing_survivors=[survivor],dataset_fingerprint=(
                    canonical_digest([family['local_data_sha256'],view_doc['feature_view_sha256']])
                    if view_doc else family['local_data_sha256']),
                outer_train_fingerprint=canonical_digest([ids,payload['data'],payload['targets']]),
                inner_folds=folds,custom_candidates=[proposal],
                budget=ModelingSearchBudget(max_candidates=1,max_fits=5,max_failed_candidates=1,
                    memory_limit_bytes=MEMORY_LIMIT,per_fit_timeout_sec=TIMEOUT_SEC,thread_limit=1),
                resource_policy={'memory_limit_bytes':MEMORY_LIMIT,'thread_limit':1},
                isolate_worker=False,seed=SEED,
                work_dir=OUT/'work'/family['dataset_id'].replace(':','_')/candidate['candidate_id'])
            evaluation=response.all_evaluations[0].to_dict()
            outcome={'status':evaluation['status'],'reason':evaluation['failure_reason'],
                     'elapsed_seconds':round(time.monotonic()-started,3),
                     'evaluation':evaluation,'metric':metric,
                     'preprocessing_digest':survivor.program_digest}
        record={'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                'candidate_id':candidate['candidate_id'],'candidate_registry_validated':candidate['validated'],
                'source_data_sha256':family['local_data_sha256'],
                'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],'seed':SEED,
                'feature_view_sha256':view_doc['feature_view_sha256'] if view_doc else None,
                'feature_view_policy':view_doc['policy'] if view_doc else None,
                'software_backend':'Vixana V6 ModelingSearchEngine CPU',**outcome}
        result_tmp.write_bytes(encoded(record))
    except BaseException as exc:
        result_tmp.write_bytes(encoded({'family_id':family['alias_cluster_id'],
            'dataset_id':family['dataset_id'],'candidate_id':candidate['candidate_id'],
            'source_data_sha256':family['local_data_sha256'],
            'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],'status':'FAILED',
            'reason':f'{type(exc).__name__}: {str(exc)[:400]}'}))


def terminate_tree(pid):
    try:
        parent=psutil.Process(pid)
        descendants=parent.children(recursive=True)
        for process in descendants+[parent]:
            process.terminate()
        _,alive=psutil.wait_procs(descendants+[parent],timeout=3)
        for process in alive:process.kill()
    except psutil.Error:
        pass


def run(shard_index=0,shard_count=1,include_family_indices=None,
        candidate_shard_index=0,candidate_shard_count=1):
    if shard_count<1 or not 0<=shard_index<shard_count:
        raise ValueError('Invalid supervised family shard')
    if include_family_indices is not None:
        include_family_indices=frozenset(include_family_indices)
        if not include_family_indices or any(index<0 or index%shard_count!=shard_index for index in include_family_indices):
            raise ValueError('Family filter must be a nonempty subset of its shard')
    if candidate_shard_count<1 or not 0<=candidate_shard_index<candidate_shard_count:
        raise ValueError('Invalid candidate shard')
    verify_phase0()
    plan=read(OUT/'PHASE1_SUPERVISED_EXECUTION_PLAN.json')
    if plan['count']!=120 or plan['phase0_seal_sha256']!=digest((PHASE1.parent/'phase0/PHASE0_SEAL_MANIFEST.json').read_bytes()):
        raise ValueError('Execution plan authority drift')
    pilot=read(OUT/'PHASE1_PILOT_FAMILY_MANIFEST.json')
    full={c['candidate_id']:c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
    if digest((PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json').read_bytes())!=plan['original_250_registry_sha256']:
        raise ValueError('Candidate registry changed')
    candidates=[full[id] for id in plan['selected_candidate_ids']]
    if [c['candidate_id'] for c in select_candidates()]!=plan['selected_candidate_ids']:
        raise ValueError('Deterministic selection drift')
    start=time.monotonic();processed=0;complete=0;failed=0;timeout=0;total=0.0
    for family_index,family in enumerate(pilot['families']):
        if family_index%shard_count!=shard_index:continue
        if include_family_indices is not None and family_index not in include_family_indices:continue
        if not any(family['task_type'] in c['applicable_tasks'] for c in candidates):continue
        path=ROOT/family['local_data_path']
        if digest(path.read_bytes())!=family['local_data_sha256']:
            raise ValueError('Development payload changed:'+family['dataset_id'])
        raw_payload=read(path)
        folds,fold_doc=fold_manifest(family,raw_payload)
        payload,view_doc=supervised_feature_view(raw_payload,family['dataset_id'])
        applicable=[c for c in candidates if family['task_type'] in c['applicable_tasks']]
        for candidate_position,cand in enumerate(applicable):
            if candidate_position%candidate_shard_count!=candidate_shard_index:continue
            if psutil.virtual_memory().available<plan['minimum_available_ram_bytes']:
                raise RuntimeError('RAM_STABILITY_STOP')
            if psutil.disk_usage(str(OUT)).free<plan['minimum_free_disk_bytes']:
                raise RuntimeError('DISK_STABILITY_STOP')
            target=OUT/'results'/family['dataset_id'].replace(':','_')/(cand['candidate_id']+'.json')
            if target.exists():
                old=read(target)
                if old.get('source_data_sha256')!=family['local_data_sha256'] or old.get('fold_manifest_sha256')!=fold_doc['fold_manifest_sha256']:
                    raise ValueError('Prior result identity drift:'+str(target))
                continue
            target.parent.mkdir(parents=True,exist_ok=True)
            decision,reason=supervised_applicability(family,cand,payload,feature_view_applied=True)
            if decision!='APPLICABLE':
                target.write_bytes(encoded({'family_id':family['alias_cluster_id'],
                    'dataset_id':family['dataset_id'],'candidate_id':cand['candidate_id'],
                    'source_data_sha256':family['local_data_sha256'],
                    'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],
                    'feature_view_sha256':view_doc['feature_view_sha256'] if view_doc else None,
                    'status':'NOT_APPLICABLE','reason':reason,'preflight_only':True,
                    'elapsed_seconds':0,'peak_process_tree_rss_bytes':0}))
                continue
            temp=target.with_suffix('.tmp')
            if temp.exists():temp.unlink()
            ctx=mp.get_context('fork')
            proc=ctx.Process(target=child_evaluate,args=(payload,family,fold_doc,cand,temp,view_doc))
            proc.start();began=time.monotonic();peak=0;stop=None
            while proc.is_alive():
                try:
                    family_procs=[psutil.Process(proc.pid)]+psutil.Process(proc.pid).children(recursive=True)
                    rss=sum(p.memory_info().rss for p in family_procs if p.is_running())
                    peak=max(peak,rss)
                    if rss>MEMORY_LIMIT:
                        stop='MEMORY_LIMIT';break
                except psutil.Error:
                    pass
                if time.monotonic()-began>TIMEOUT_SEC:
                    stop='TIMEOUT';break
                proc.join(0.1)
            if stop:
                terminate_tree(proc.pid);proc.join(timeout=2)
                row={'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                     'candidate_id':cand['candidate_id'],'source_data_sha256':family['local_data_sha256'],
                     'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],
                     'status':stop,'reason':f'Phase-1 external candidate {stop.lower()} guard',
                     'elapsed_seconds':round(time.monotonic()-began,3)}
                target.write_bytes(encoded(row))
            elif temp.exists():
                temp.replace(target)
            else:
                target.write_bytes(encoded({'family_id':family['alias_cluster_id'],
                    'dataset_id':family['dataset_id'],'candidate_id':cand['candidate_id'],
                    'source_data_sha256':family['local_data_sha256'],
                    'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],
                    'status':'FAILED','reason':f'Worker exit {proc.exitcode} without receipt'}))
            row=read(target);row['peak_process_tree_rss_bytes']=peak
            target.write_bytes(encoded(row))
            processed+=1;complete+=row['status']=='COMPLETED';failed+=row['status'] in {'FAILED','FIT_FAILED','COMPILER_REJECTED','RESOURCE_REJECTED','MEMORY_LIMIT'};timeout+=row['status']=='TIMEOUT'
            total+=row.get('elapsed_seconds',time.monotonic()-began)
            if processed%20==0:
                status={'processed_new':processed,'completed_new':complete,'failed_new':failed,
                        'timeout_new':timeout,'elapsed_wall_seconds':round(time.monotonic()-start),
                        'last_dataset_id':family['dataset_id'],'last_candidate_id':cand['candidate_id'],
                        'remaining_after_new_approx':max(0,120*30-processed),
                        'phase0_seal_sha256':plan['phase0_seal_sha256']}
                suffix='' if include_family_indices is None else '_families_'+ '_'.join(str(i) for i in sorted(include_family_indices))
                if candidate_shard_count>1:suffix+=f'_candidates_{candidate_shard_index}_of_{candidate_shard_count}'
                (OUT/('status.json' if shard_count==1 else f'status_shard_{shard_index}_of_{shard_count}{suffix}.json')).write_bytes(encoded(status))
                print(json.dumps(status,sort_keys=True),flush=True)
                # Hard stop only for a clearly excessive observed wall estimate,
                # not the retired eight-core-hour threshold.
                if processed>=100 and total/processed*max(0,120*30-processed)>plan['stop_if_projected_remaining_wall_seconds_exceeds']:
                    raise RuntimeError('PROJECTED_WALL_TIME_EXCESSIVE_STOP')
    print(json.dumps({'status':'EXECUTION_COMPLETE','processed_new':processed,'completed_new':complete,
                      'failed_new':failed,'timeout_new':timeout,'wall_seconds':round(time.monotonic()-start)}),flush=True)


if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else ''
    if action=='plan':print(json.dumps(build_plan(),sort_keys=True))
    elif action=='run':
        if len(sys.argv)==2:run()
        elif len(sys.argv)==4:run(int(sys.argv[2]),int(sys.argv[3]))
        elif len(sys.argv)==5:run(int(sys.argv[2]),int(sys.argv[3]),[int(i) for i in sys.argv[4].split(',')])
        elif len(sys.argv)==7:run(int(sys.argv[2]),int(sys.argv[3]),
                                  [int(i) for i in sys.argv[4].split(',')],int(sys.argv[5]),int(sys.argv[6]))
        else:raise SystemExit('Usage: modeling_dataset_phase1_supervised_run.py run [shard_index shard_count [family_indices [candidate_shard_index candidate_shard_count]]]')
    else:raise SystemExit('Usage: modeling_dataset_phase1_supervised_run.py plan|run [shard_index shard_count]')
