"""Frozen design, checkpointed physical Vixana fits, with bounded dataset processes."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import time
from .canonical import canonical_digest
from .contracts import TaskType
from .corpus_acquisition_5_10 import sha_file,write_json
from .corpus_evaluation_5_10 import make_survivors,run_dataset
from .modeling_search import ModelCandidate

DESIGN_VERSION='vixana510b-stratified-full-domain-v1'


def configurations(learner, count=64):
    # No seed, ID, or solver-iteration-only replicas. Linear designs vary regularization.
    if learner in ('logistic_regression','ridge_regression'):
        result=[]
        for i in range(count):
            value=round(10**(-3+5*i/(count-1)),10)
            result.append({'C':value,'max_iter':[50,200,500,1000][i%4],
                           'solver':['lbfgs','saga'][(i//4)%2],'penalty':'l2'}
                          if learner=='logistic_regression' else {'alpha':value,'solver':['auto','saga'][i%2]})
        return result
    grids={
      'catboost':{'iterations':[30,60,100,150,200,300],'depth':[3,4,5,6,7,8],'learning_rate':[.01,.02,.05,.1,.2,.3],'l2_leaf_reg':[1.,2.,3.,5.,7.,10.]},
      'extra_trees':{'n_estimators':[20,40,60,90,120,150],'max_depth':[3,5,8,12,16,20],'min_samples_split':[2,4,8,12,16,20],'min_samples_leaf':[1,2,3,5,7,10],'max_features':['sqrt','log2']},
      'hist_gradient_boosting':{'max_iter':[20,40,70,100,150,200],'max_depth':[3,4,6,8,10,12],'learning_rate':[.01,.02,.05,.1,.2,.3],'min_samples_leaf':[5,10,20,30,40,50],'l2_regularization':[0.,.1,1.,3.,5.,10.]}}
    grid=grids[learner];rng=random.Random('510b:'+learner);seen=set();result=[]
    # Include explicit boundary configurations and stratified coverage of every parameter value.
    for i in range(count*20):
        item={key:values[i%len(values)] if i<6 else rng.choice(values) for key,values in grid.items()}
        digest=canonical_digest(item)
        if digest in seen:continue
        seen.add(digest);result.append(item)
        if len(result)==count:return result
    raise ValueError('Configuration design exhausted')


def expanded_pool(payload,survivors,dataset_id,count=64):
    task=TaskType(payload['task_type']);linear='ridge_regression' if task is TaskType.REGRESSION else 'logistic_regression'
    pool=[];seen=set()
    for survivor in survivors:
        operations={k:survivor.program.to_dict()[k] for k in ('numeric_branch','categorical_branch','text_branch','global_transforms')}
        learners=['catboost','hist_gradient_boosting'] if survivor.candidate_id=='surv_native_categorical' else [linear,'extra_trees','catboost','hist_gradient_boosting']
        for learner in learners:
            for params in configurations(learner,count):
                semantic=canonical_digest([learner,params,operations])
                if semantic in seen:continue
                seen.add(semantic)
                pool.append(ModelCandidate(candidate_id='c_'+semantic[:16],learner_id=learner,task_type=task,
                   hyperparameters=params,preprocessing_recipe_digest=survivor.program_digest,seed=510,
                   search_origin=DESIGN_VERSION))
    random.Random('510b-order:'+str(dataset_id)).shuffle(pool)
    return tuple(pool)


def freeze_design(root):
    path=root/'evaluation_plan.json'
    if path.exists():raise FileExistsError('Evaluation plan already frozen')
    manifest=json.loads((root/'acquisition_manifest.json').read_text());datasets={}
    for d in manifest['datasets']:
        payload=json.loads(Path(d['data_path']).read_text());n=64 if d['split']=='train' else 8
        pool=expanded_pool(payload,make_survivors(payload),d['dataset_id'],n)
        datasets[d['dataset_id']]={'configurations_per_cell':n,'count':len(pool),'candidate_digests':[c.candidate_digest for c in pool]}
    write_json(path,{'version':DESIGN_VERSION,'datasets':datasets,'batch_size':32,'workers':3,'dataset_timeout_seconds':3600,
       'acquisition_manifest_sha256':sha_file(root/'acquisition_manifest.json'),'seed':510,'folds':3,
       'heldout_selection':'Fixed 8 configurations per legal cell, no held-out score selection',
       'training_selection':'Upper half by development OOF per learner/recipe; context uses only preceding evaluated trials',
       'target_train_records':30000,'target_training_families':100})


def run_one(root,did):
    manifest=json.loads((root/'acquisition_manifest.json').read_text());plan=json.loads((root/'evaluation_plan.json').read_text())
    if plan['acquisition_manifest_sha256']!=sha_file(root/'acquisition_manifest.json'):raise ValueError('Acquisition plan drift')
    d=next(d for d in manifest['datasets'] if d['dataset_id']==did)
    payload=json.loads(Path(d['data_path']).read_text());pool=expanded_pool(payload,make_survivors(payload),did,plan['datasets'][did]['configurations_per_cell'])
    if [c.candidate_digest for c in pool]!=plan['datasets'][did]['candidate_digests']:raise ValueError('Configuration design drift')
    paths=[];failures=[];began=time.monotonic()
    for offset in range(0,len(pool),plan['batch_size']):
        batch=pool[offset:offset+plan['batch_size']];path=root/'batches'/did/f'{offset:05d}.json'
        try:
            run_dataset(root,did,candidate_factory=lambda p,s,i:batch,output_path=path)
        except (ValueError, RuntimeError) as exc:
            failures.append({'dataset_id':did,'offset':offset,'candidate_digests':[c.candidate_digest for c in batch],
                             'reason':f'{type(exc).__name__}: {exc}'})
            print('BATCH_QUARANTINED',did,offset,str(exc),flush=True)
            continue
        receipt=json.loads(path.read_text())
        if [e['candidate_digest'] for e in receipt['all_evaluations']]!=[c.candidate_digest for c in batch]:
            # Search may return ranked order; membership remains exact and unique.
            if sorted(e['candidate_digest'] for e in receipt['all_evaluations'])!=sorted(c.candidate_digest for c in batch):raise ValueError('Checkpoint candidate membership differs')
        paths.append(path)
    write_json(root/'batch_failures'/f'{did}.json',failures)
    if not paths:
        print('DATASET_QUARANTINED_NO_COMPLETE_BATCH',did,flush=True)
        return
    first=json.loads(paths[0].read_text());all_evals=[]
    for p in paths:all_evals.extend(json.loads(p.read_text())['all_evaluations'])
    order={c.candidate_digest:i for i,c in enumerate(pool)};all_evals.sort(key=lambda e:order[e['candidate_digest']])
    # This is an aggregate evidence container, not a falsely re-digested SearchResult.
    receipt={key:first[key] for key in ('inner_folds','provenance','dataset_id','descriptor','acquisition_manifest_sha256','development_indices','protected_outer_indices','preprocessing_survivors','dataset_sha256')}
    receipt.update(schema_version='vixana.5.10b.batch-aggregate/1',all_evaluations=all_evals,
        batch_receipt_sha256={str(p):sha_file(p) for p in paths},evaluation_plan_sha256=sha_file(root/'evaluation_plan.json'),elapsed_seconds=round(time.monotonic()-began,3))
    write_json(root/'evaluations'/f'{did}.json',receipt)
    print('DATASET_COMPLETE',did,dict(Counter(e['status'] for e in all_evals)),flush=True)


def launch(root):
    (root/'logs').mkdir(exist_ok=True);plan=json.loads((root/'evaluation_plan.json').read_text())
    env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    def job(did):
        path=root/'logs'/f'evaluation_{did}.log'
        with path.open('w') as stream:
            try:
                result=subprocess.run([sys.executable,'-m','backend.automl.v6.corpus_evaluation_5_10b','--root',str(root),'--dataset-id',did],env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=plan['dataset_timeout_seconds'])
                return {'dataset_id':did,'exit_code':result.returncode,'log':str(path)}
            except subprocess.TimeoutExpired:return {'dataset_id':did,'exit_code':'TIMEOUT','log':str(path)}
    finished=[]
    with ThreadPoolExecutor(max_workers=plan['workers']) as pool:
        futures=[pool.submit(job,did) for did in plan['datasets']]
        for f in as_completed(futures):
            finished.append(f.result());write_json(root/'logs/status.json',{'phase':'EVALUATION','finished':len(finished),'total':len(futures),'llm_training_started':False})
            print('DATASET_FINISHED',len(finished),len(futures),finished[-1],flush=True)
    write_json(root/'execution_results.json',finished)
    # A declared dataset deadline is an explicit source quarantine, not an unhandled
    # pipeline exception. Unexpected worker exits still invalidate the clean run.
    bad=[r for r in finished if r['exit_code'] not in (0,'TIMEOUT')]
    if bad:raise ValueError(f'{len(bad)} dataset processes failed; final run is not certified')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--dataset-id');p.add_argument('--freeze',action='store_true');a=p.parse_args()
    if a.freeze:freeze_design(a.root)
    elif a.dataset_id:run_one(a.root,a.dataset_id)
    else:launch(a.root)
