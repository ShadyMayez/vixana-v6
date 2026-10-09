"""Feature-only internal k selection for clustering without requested k."""
from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
for name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[name]='1'
os.environ['CUDA_VISIBLE_DEVICES']=''
import numpy as np
import psutil
from sklearn.metrics import adjusted_mutual_info_score,adjusted_rand_score,normalized_mutual_info_score,silhouette_score
from modeling_dataset_phase1 import PHASE1,SEED,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_unsupervised_run import load_feature_only,preprocess,terminate_tree
from modeling_dataset_phase1_compatibility import unsupervised_applicability

ROOT_OUT=PHASE1/'unsupervised/clustering'
OUT=ROOT_OUT/'unknown_k_adaptive'
K_VALUES=(2,3,4,5,6,8,10)
TIMEOUT=180
MEMORY_LIMIT=2200*1024**2


def candidate_registry():
    designs={
      'KMeans':[{'init':'k-means++','n_init':10,'max_iter':300},
                {'init':'random','n_init':20,'max_iter':300},
                {'init':'k-means++','n_init':5,'max_iter':100}],
      'MiniBatchKMeans':[{'batch_size':64,'reassignment_ratio':.01},
                         {'batch_size':256,'reassignment_ratio':0.0},
                         {'batch_size':512,'reassignment_ratio':.05}],
      'GaussianMixture':[{'covariance_type':'diag','reg_covar':1e-6},
                         {'covariance_type':'diag','reg_covar':1e-3},
                         {'covariance_type':'full','reg_covar':1e-3}],
      'AgglomerativeClustering':[{'linkage':'ward'},{'linkage':'average'},{'linkage':'complete'}],
      'Birch':[{'threshold':.2},{'threshold':.5},{'threshold':1.0}],
    }
    candidates=[]
    for algorithm,rows in designs.items():
        for params in rows:
            candidates.append({'candidate_id':'uk_'+digest(encoded([algorithm,params,K_VALUES]))[:20],
                'algorithm':algorithm,'base_hyperparameters':params,
                'candidate_k_values':list(K_VALUES),
                'k_mode':'UNKNOWN_K_INTERNAL_FEATURE_SELECTION',
                'selection_metric':'bic' if algorithm=='GaussianMixture' else 'silhouette',
                'backend':'scikit-learn','seed':SEED})
    if len(candidates)!=15 or len({x['candidate_id'] for x in candidates})!=15:
        raise ValueError('Adaptive-k design count mismatch')
    return {'schema_version':'1.0','phase0_seal_sha256':read(ROOT_OUT/'PHASE1_PILOT_FAMILY_MANIFEST.json')['phase0_seal_sha256'],
            'candidates':candidates,'count':15,
            'rule':'Select k from a fixed bounded grid using only feature-based silhouette or Gaussian-mixture BIC. Evaluation labels are never passed to the worker.'}


def make_model(algorithm,params,k):
    from sklearn.cluster import KMeans,MiniBatchKMeans,AgglomerativeClustering,Birch
    from sklearn.mixture import GaussianMixture
    classes={x.__name__:x for x in (KMeans,MiniBatchKMeans,AgglomerativeClustering,Birch,GaussianMixture)}
    if algorithm not in classes:raise ValueError('Unregistered unknown-k algorithm')
    keywords=dict(params)
    keywords['n_components' if algorithm=='GaussianMixture' else 'n_clusters']=k
    if algorithm in ('KMeans','MiniBatchKMeans','GaussianMixture'):keywords['random_state']=SEED
    model=classes[algorithm](**keywords)
    for name,value in keywords.items():
        if model.get_params().get(name)!=value:raise ValueError('Parameter validation failed:'+name)
    return model


def worker(candidate,features,numeric,categorical,temp):
    """The worker accepts features and settings; it has no evaluation labels."""
    try:
        started=time.monotonic()
        matrix,_=preprocess(features,features,numeric,categorical)
        n=len(matrix)
        index=np.sort(np.random.default_rng(SEED).choice(n,min(n,1000),replace=False))
        trials=[];best=None
        for k in candidate['candidate_k_values']:
            if k>=n:continue
            try:
                model=make_model(candidate['algorithm'],candidate['base_hyperparameters'],k)
                if candidate['algorithm']=='GaussianMixture':
                    model.fit(matrix);assign=model.predict(matrix)
                    objective=-float(model.bic(matrix))
                else:
                    assign=model.fit_predict(matrix)
                    sampled=np.asarray(assign)[index]
                    if not 2<=len(set(sampled.tolist()))<len(index):
                        trials.append({'k':k,'status':'INTERNAL_SCORE_UNAVAILABLE'});continue
                    objective=float(silhouette_score(matrix[index],sampled))
                trials.append({'k':k,'status':'SCORED','internal_objective':objective})
                if best is None or objective>best[0]:best=(objective,k,assign)
            except (ValueError,TypeError) as exc:
                trials.append({'k':k,'status':'FIT_FAILED','reason':f'{type(exc).__name__}: {str(exc)[:150]}'})
        if best is None:raise ValueError('NO_INTERNAL_K_SCORE')
        output={'status':'COMPLETED','candidate_id':candidate['candidate_id'],
                'selected_k':best[1],'assignments':np.asarray(best[2]).astype(int).tolist(),
                'internal_objective':best[0],'internal_selection_trials':trials,
                'physical_fits_attempted':len(trials),
                'elapsed_seconds':round(time.monotonic()-started,3),
                'evaluation_labels_seen':False}
        temp.write_bytes(encoded(output))
    except BaseException as exc:
        temp.write_bytes(encoded({'status':'FAILED','candidate_id':candidate['candidate_id'],
            'reason':f'{type(exc).__name__}: {str(exc)[:300]}','evaluation_labels_seen':False}))


def run_one(family,candidate):
    x,y,numeric,categorical=load_feature_only(family)
    path=OUT/'results'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
    if path.exists():
        old=read(path)
        if old['data_sha256']!=family['data_sha256'] or old['family_id']!=family['alias_cluster_id']:
            raise ValueError('Adaptive-k receipt drift')
        return old
    path.parent.mkdir(parents=True,exist_ok=True)
    decision,reason=unsupervised_applicability('clustering',family,candidate,{
        'rows':len(x),'numeric_columns':list(numeric),'categorical_columns':list(categorical)})
    if decision!='APPLICABLE':
        receipt={'status':'NOT_APPLICABLE','reason':reason,
                 'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                 'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
                 'data_sha256':family['data_sha256'],
                 'feature_columns_sha256':digest(encoded(list(x.columns))),
                 'evaluation_labels_seen_by_worker':False,'selected_k':None,
                 'original_metric':None,'secondary_metrics':None,
                 'peak_process_tree_rss_bytes':0,'elapsed_seconds':0,
                 'physical_fits_attempted':0,'preflight_only':True,
                 'worker_output_sha256':None,'worker_output':None}
        path.write_bytes(encoded(receipt));return receipt
    temp=path.with_suffix('.tmp')
    if temp.exists():temp.unlink()
    proc=mp.get_context('fork').Process(target=worker,args=(candidate,x,numeric,categorical,temp))
    proc.start();started=time.monotonic();peak=0;forced=None
    while proc.is_alive():
        try:
            children=[psutil.Process(proc.pid)]+psutil.Process(proc.pid).children(recursive=True)
            peak=max(peak,sum(p.memory_info().rss for p in children if p.is_running()))
            if peak>MEMORY_LIMIT:forced='MEMORY_LIMIT';break
        except psutil.Error:pass
        if time.monotonic()-started>TIMEOUT:forced='TIMEOUT';break
        proc.join(.1)
    if forced:
        terminate_tree(proc.pid);proc.join(timeout=1)
        raw={'status':forced,'reason':'Phase-1 adaptive-k resource guard','evaluation_labels_seen':False}
    elif temp.exists():raw=read(temp);temp.unlink()
    else:raw={'status':'FAILED','reason':f'Worker exit {proc.exitcode} without receipt','evaluation_labels_seen':False}
    if raw['evaluation_labels_seen'] is not False:raise ValueError('Evaluation label leakage')
    score=None;secondary=None
    if raw['status']=='COMPLETED':
        assigned=np.asarray(raw['assignments'])
        if len(assigned)!=len(y):raise ValueError('Adaptive-k row mismatch')
        score=float(adjusted_mutual_info_score(y,assigned))
        secondary={'adjusted_rand':float(adjusted_rand_score(y,assigned)),
                   'normalized_mutual_info':float(normalized_mutual_info_score(y,assigned))}
    receipt={'status':raw['status'],'reason':raw.get('reason'),
             'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
             'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
             'data_sha256':family['data_sha256'],'feature_columns_sha256':digest(encoded(list(x.columns))),
             'evaluation_labels_seen_by_worker':False,'selected_k':raw.get('selected_k'),
             'original_metric':score,'secondary_metrics':secondary,
             'peak_process_tree_rss_bytes':peak,'elapsed_seconds':round(time.monotonic()-started,3),
             'physical_fits_attempted':raw.get('physical_fits_attempted',0),
             'worker_output_sha256':digest(encoded(raw)),'worker_output':raw if raw['status']=='COMPLETED' else None}
    path.write_bytes(encoded(receipt));return receipt


def main(action='run'):
    verify_phase0()
    manifest=read(ROOT_OUT/'PHASE1_PILOT_FAMILY_MANIFEST.json')
    registry=candidate_registry()
    target=OUT/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json';OUT.mkdir(parents=True,exist_ok=True)
    if target.exists() and target.read_bytes()!=encoded(registry):raise ValueError('Adaptive-k design drift')
    if not target.exists():target.write_bytes(encoded(registry))
    status={'processed':0,'complete':0,'failed':0,'timeout':0}
    began=time.monotonic()
    families=manifest['families']
    candidates=registry['candidates']
    if action=='smoke':
        ordered=sorted(families,key=lambda x:x['rows'])
        families=[ordered[0],ordered[len(ordered)//2],ordered[-1]]
        candidates=[candidates[0],candidates[7],candidates[-1]]
    for family in families:
        for candidate in candidates:
            if psutil.virtual_memory().available<2*1024**3:raise RuntimeError('ADAPTIVE_K_RAM_STOP')
            row=run_one(family,candidate)
            status['processed']+=1
            status['complete']+=row['status']=='COMPLETED'
            status['timeout']+=row['status']=='TIMEOUT'
            status['failed']+=row['status'] not in ('COMPLETED','TIMEOUT')
            if status['processed']%20==0:
                print(json.dumps({**status,'wall_seconds':round(time.monotonic()-began)},sort_keys=True),flush=True)
                (OUT/'status.json').write_bytes(encoded(status))
    elapsed=round(time.monotonic()-began)
    if action=='smoke':
        report={**status,'wall_seconds':elapsed,'projected_300_evaluations_wall_seconds':round(elapsed/max(1,status['processed'])*300),
                'status':'COST_SMOKE_COMPLETE' if status['timeout']==0 and status['failed']==0 else 'REVIEW_COST_SMOKE',
                'worker_count':1,'gpu_fits':0}
        (OUT/'PHASE1_COST_SMOKE_REPORT.json').write_bytes(encoded(report))
    else:
        report={**status,'wall_seconds':elapsed,'status':'EXECUTION_COMPLETE'}
    print(json.dumps(report,sort_keys=True),flush=True)

if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else 'run'
    if action not in ('smoke','run'):raise SystemExit('Usage: modeling_dataset_phase1_unknown_k.py smoke|run')
    main(action)
