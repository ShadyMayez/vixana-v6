"""Feature-only workers and separate deterministic unsupervised evaluators."""
from __future__ import annotations

from collections import Counter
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
os.environ['VIXANA_MODELING_LLM_ENABLED']='0'

import numpy as np
import pandas as pd
import psutil
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.model_selection import KFold
from sklearn.metrics import (adjusted_mutual_info_score,adjusted_rand_score,
    normalized_mutual_info_score,silhouette_score,calinski_harabasz_score,
    davies_bouldin_score,average_precision_score,roc_auc_score)

from modeling_dataset_phase1 import PHASE1,SEED,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_compatibility import unsupervised_applicability

BASE=PHASE1/'unsupervised'
TRACKS=('clustering','anomaly_detection','dimensionality_reduction')
LIMIT_BYTES=2200*1024**2
TIMEOUT=90


def load_feature_only(family):
    """Return X and the evaluation label separately; X excludes all target columns."""
    path=ROOT/family['data_path']
    if digest(path.read_bytes())!=family['data_sha256']:
        raise ValueError('Unsupervised source drift:'+family['dataset_id'])
    if family['dataset_id'].startswith('uci:'):
        meta_path=PHASE1.parent/'phase0/inputs'/('uci_'+family['dataset_id'].split(':')[1]+'_identity.json')
        meta=read(meta_path)['metadata']
        if digest(meta_path.read_bytes())!=family['identity_metadata_sha256']:
            raise ValueError('UCI identity metadata changed')
        frame=pd.read_csv(path)
        variables=meta['variables']
        if len(variables)!=len(frame.columns):
            raise ValueError('UCI metadata/CSV column count mismatch')
        mapped=list(zip(variables,frame.columns))
        targets=[column for variable,column in mapped if variable.get('role')=='Target']
        numeric=[column for variable,column in mapped if variable.get('role')=='Feature' and variable.get('type') in ('Integer','Real','Continuous')]
        cols=[column for variable,column in mapped if variable.get('role')=='Feature']
        target_columns=[column for variable,column in mapped if variable.get('role')=='Target' and variable['name']==family['target_column']]
        if len(target_columns)!=1 or target_columns[0] not in targets:
            raise ValueError('UCI target role mismatch')
        y=frame[target_columns[0]].astype(str).to_numpy()
        x=frame[cols].copy()
        categorical=[c for c in cols if c not in numeric]
    else:
        payload=read(path)
        x=pd.DataFrame(payload['data'])
        y=np.asarray(payload['targets']).astype(str)
        numeric=[c for c in payload['numeric_columns'] if c in x]
        categorical=[c for c in payload['categorical_columns'] if c in x]
    if len(x)!=len(y) or not len(x) or not len(x.columns):
        raise ValueError('Feature/evaluation-label shape invalid')
    if family['target_column'].casefold() in {c.casefold() for c in x.columns}:
        raise ValueError('Evaluation target included among model features')
    if set(numeric)&set(categorical) or set(x.columns)!=(set(numeric)|set(categorical)):
        raise ValueError('Feature type partition incomplete')
    return x,y,tuple(numeric),tuple(categorical)


def preprocess(x_train,x_val,numeric,categorical):
    # UCI categorical columns can mix numeric codes and textual missing markers.
    # Canonical strings keep OneHotEncoder's categories type-consistent.
    if categorical:
        x_train=x_train.copy();x_val=x_val.copy()
        for column in categorical:
            x_train[column]=x_train[column].astype('string').fillna('__MISSING__').astype(str)
            x_val[column]=x_val[column].astype('string').fillna('__MISSING__').astype(str)
    transformers=[]
    if numeric:
        transformers.append(('numeric',__import__('sklearn.pipeline',fromlist=['make_pipeline']).make_pipeline(
            SimpleImputer(strategy='median',keep_empty_features=True),StandardScaler()),list(numeric)))
    if categorical:
        transformers.append(('categorical',OneHotEncoder(handle_unknown='ignore',sparse_output=False),list(categorical)))
    pipe=ColumnTransformer(transformers,sparse_threshold=0)
    train=pipe.fit_transform(x_train);val=pipe.transform(x_val)
    train=np.asarray(train,dtype=float);val=np.asarray(val,dtype=float)
    if not np.isfinite(train).all() or not np.isfinite(val).all():
        raise ValueError('Nonfinite preprocessed features')
    return train,val


def estimator(candidate):
    from sklearn.cluster import KMeans,MiniBatchKMeans,DBSCAN,HDBSCAN,AgglomerativeClustering,Birch
    from sklearn.mixture import GaussianMixture
    from sklearn.ensemble import IsolationForest
    from sklearn.neighbors import LocalOutlierFactor
    from sklearn.svm import OneClassSVM
    from sklearn.decomposition import PCA,IncrementalPCA,TruncatedSVD
    classes={x.__name__:x for x in (KMeans,MiniBatchKMeans,DBSCAN,HDBSCAN,AgglomerativeClustering,Birch,
             GaussianMixture,IsolationForest,LocalOutlierFactor,OneClassSVM,PCA,IncrementalPCA,TruncatedSVD)}
    algorithm=candidate['algorithm']
    if algorithm not in classes:raise ValueError('Unregistered unsupervised learner')
    params=dict(candidate['hyperparameters'])
    if algorithm in {'KMeans','MiniBatchKMeans','GaussianMixture','IsolationForest','PCA','TruncatedSVD'}:
        params['random_state']=SEED
    if algorithm=='LocalOutlierFactor':params['novelty']=True
    if algorithm=='IsolationForest':params['n_jobs']=1
    # sklearn constructor is a deterministic parameter-name validator here.
    model=classes[algorithm](**params)
    for name,value in candidate['hyperparameters'].items():
        if name not in model.get_params() or model.get_params()[name]!=value:
            raise ValueError('Algorithm parameter not admitted:'+name)
    return model


def worker(task,candidate,features,numeric,categorical,split_indices,temp_path):
    """No label argument, no label import, no target-aware preprocessing."""
    try:
        started=time.monotonic();model=estimator(candidate);fits=0
        if task=='clustering':
            matrix,_=preprocess(features,features,numeric,categorical)
            if candidate['algorithm']=='GaussianMixture':
                model.fit(matrix);assign=model.predict(matrix)
            else:
                assign=model.fit_predict(matrix)
            fits=1
            assign=np.asarray(assign).astype(int)
            unique=set(assign.tolist())
            valid=assign!=-1
            internal={}
            if 2<=len(set(assign[valid].tolist()))<sum(valid):
                clean=matrix[valid];labels=assign[valid]
                if len(clean)>1000:
                    rng=np.random.default_rng(SEED);indices=np.sort(rng.choice(len(clean),1000,replace=False))
                    clean=clean[indices];labels=labels[indices]
                if 2<=len(set(labels.tolist()))<len(labels):
                    internal={'silhouette_sampled':float(silhouette_score(clean,labels)),
                              'calinski_harabasz':float(calinski_harabasz_score(clean,labels)),
                              'davies_bouldin':float(davies_bouldin_score(clean,labels))}
            output={'assignments':assign.tolist(),'internal_metrics':internal,'cluster_count':len(unique),
                    'noise_count':int(sum(~valid))}
        else:
            predictions=np.zeros(len(features),dtype=float)
            fold_metrics=[]
            for tr,va in split_indices:
                train,val=preprocess(features.iloc[tr],features.iloc[va],numeric,() if task=='dimensionality_reduction' else categorical)
                model=estimator(candidate)
                if task=='anomaly_detection':
                    model.fit(train);fits+=1
                    if candidate['algorithm']=='OneClassSVM':score=-model.decision_function(val)
                    else:score=-model.score_samples(val)
                    predictions[va]=np.asarray(score,dtype=float).reshape(-1)
                else:
                    n=candidate['hyperparameters']['n_components']
                    bound=min(train.shape[0],train.shape[1])
                    if n>bound or (candidate['algorithm']=='TruncatedSVD' and
                                   candidate['hyperparameters']['algorithm']=='arpack' and n>=bound):
                        raise ValueError('PREFLIGHT_COMPONENT_RULE_DRIFT')
                    if candidate['algorithm']=='IncrementalPCA' and n>candidate['hyperparameters']['batch_size']:
                        raise ValueError('NOT_APPLICABLE_BATCH_SIZE')
                    model.fit(train);fits+=1
                    representation=model.transform(val);reconstructed=model.inverse_transform(representation)
                    error=float(np.mean((val-reconstructed)**2))
                    baseline=max(float(np.mean(val**2)),1e-12)
                    fold_metrics.append({'normalized_reconstruction_mse':error/baseline,
                                         'explained_variance_ratio':float(np.sum(model.explained_variance_ratio_))})
            if task=='anomaly_detection':
                output={'anomaly_scores':predictions.tolist()}
            else:
                output={'per_fold_metrics':fold_metrics,
                        'normalized_reconstruction_mse':float(np.mean([x['normalized_reconstruction_mse'] for x in fold_metrics])),
                        'explained_variance_ratio':float(np.mean([x['explained_variance_ratio'] for x in fold_metrics]))}
        output.update(status='COMPLETED',algorithm=candidate['algorithm'],candidate_id=candidate['candidate_id'],
                      task=task,folds_fitted=fits,elapsed_seconds=round(time.monotonic()-started,3),
                      sklearn_version=__import__('sklearn').__version__,seed=SEED)
        temp_path.write_bytes(encoded(output))
    except BaseException as exc:
        status='NOT_APPLICABLE' if 'NOT_APPLICABLE' in str(exc) else 'FAILED'
        temp_path.write_bytes(encoded({'status':status,'algorithm':candidate['algorithm'],
            'candidate_id':candidate['candidate_id'],'task':task,'reason':f'{type(exc).__name__}: {str(exc)[:350]}',
            'folds_fitted':locals().get('fits',0)}))


def evaluate(task,raw,y,family,candidate):
    if raw['status']!='COMPLETED':
        return {'status':raw['status'],'reason':raw.get('reason'),'folds_fitted':raw.get('folds_fitted',0)}
    if task=='clustering':
        assignment=np.asarray(raw['assignments'])
        if len(assignment)!=len(y):raise ValueError('Clustering row mismatch')
        return {'status':'COMPLETED','authoritative_metric':'adjusted_mutual_info',
            'original_metric':float(adjusted_mutual_info_score(y,assignment)),
            'secondary_metrics':{'adjusted_rand':float(adjusted_rand_score(y,assignment)),
            'normalized_mutual_info':float(normalized_mutual_info_score(y,assignment)),**raw['internal_metrics']},
            'folds_fitted':raw['folds_fitted']}
    if task=='anomaly_detection':
        labels=np.asarray([str(z)==family['positive_evaluation_label'] for z in y],dtype=int)
        scores=np.asarray(raw['anomaly_scores'],dtype=float)
        if len(labels)!=len(scores) or len(set(labels))!=2:raise ValueError('Anomaly target invalid')
        return {'status':'COMPLETED','authoritative_metric':'average_precision',
            'original_metric':float(average_precision_score(labels,scores)),
            'secondary_metrics':{'roc_auc':float(roc_auc_score(labels,scores))},
            'evaluation_positive_label':family['positive_evaluation_label'],'folds_fitted':raw['folds_fitted']}
    return {'status':'COMPLETED','authoritative_metric':'normalized_reconstruction_mse',
            'original_metric':raw['normalized_reconstruction_mse'],
            'secondary_metrics':{'explained_variance_ratio':raw['explained_variance_ratio']},
            'folds_fitted':raw['folds_fitted']}


def terminate_tree(pid):
    try:
        root=psutil.Process(pid);members=root.children(recursive=True)+[root]
        for proc in members:proc.terminate()
        _,alive=psutil.wait_procs(members,timeout=2)
        for proc in alive:proc.kill()
    except psutil.Error:pass


def run_one(task,family,candidate,*,smoke=False):
    output=BASE/task/('cost_smoke' if smoke else 'results')/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
    x,y,numeric,categorical=load_feature_only(family)
    if task=='dimensionality_reduction':
        x=x[list(numeric)]
        categorical=()
        if len(numeric)<4:raise ValueError('DR numeric feature eligibility changed')
    split_indices=None
    if task!='clustering':
        kfold=KFold(n_splits=5,shuffle=True,random_state=SEED)
        split_indices=[(tr,va) for tr,va in kfold.split(np.arange(len(x)))]
    cv_doc={'dataset_id':family['dataset_id'],'data_sha256':family['data_sha256'],
            'seed':SEED,'task':task,'rows':len(x),'feature_columns':list(x.columns),
            'numeric_columns':list(numeric),'categorical_columns':list(categorical),
            'split_indices':[{'train':tr.tolist(),'validation':va.tolist()} for tr,va in split_indices] if split_indices else None}
    cv_digest=digest(encoded(cv_doc))
    cv_path=BASE/task/'cv'/f"{family['dataset_id'].replace(':','_')}.json"
    cv_path.parent.mkdir(parents=True,exist_ok=True)
    if cv_path.exists() and cv_path.read_bytes()!=encoded(cv_doc):raise ValueError('CV identity drift')
    if not cv_path.exists():cv_path.write_bytes(encoded(cv_doc))
    if output.exists():
        old=read(output)
        if old['cv_sha256']!=cv_digest or old['data_sha256']!=family['data_sha256']:
            raise ValueError('Result identity drift')
        return old
    output.parent.mkdir(parents=True,exist_ok=True)
    decision,reason=unsupervised_applicability(task,family,candidate,cv_doc)
    if decision!='APPLICABLE':
        raw={'status':'NOT_APPLICABLE','reason':reason,'folds_fitted':0,
             'preflight_only':True,'evaluation_labels_seen':False}
        receipt={'task':task,'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                 'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
                 'data_sha256':family['data_sha256'],'cv_sha256':cv_digest,
                 'feature_columns_sha256':digest(encoded(list(x.columns))),
                 'worker_received_evaluation_labels':False,'worker_output_sha256':digest(encoded(raw)),
                 'worker_output':None,'peak_process_tree_rss_bytes':0,'elapsed_seconds':0,
                 'preflight_only':True,**evaluate(task,raw,y,family,candidate)}
        output.write_bytes(encoded(receipt))
        return receipt
    temp=output.with_suffix('.tmp')
    if temp.exists():temp.unlink()
    proc=mp.get_context('fork').Process(target=worker,args=(task,candidate,x,numeric,categorical,split_indices,temp))
    proc.start();started=time.monotonic();peak=0;forced=None
    while proc.is_alive():
        try:
            family_procs=[psutil.Process(proc.pid)]+psutil.Process(proc.pid).children(recursive=True)
            peak=max(peak,sum(q.memory_info().rss for q in family_procs if q.is_running()))
            if peak>LIMIT_BYTES:forced='MEMORY_LIMIT';break
        except psutil.Error:pass
        if time.monotonic()-started>TIMEOUT:forced='TIMEOUT';break
        proc.join(0.1)
    if forced:
        terminate_tree(proc.pid);proc.join(timeout=1)
        raw={'status':forced,'reason':'Phase-1 unsupervised external resource guard','folds_fitted':0}
    elif temp.exists():
        raw=read(temp);temp.unlink()
    else:
        raw={'status':'FAILED','reason':f'Worker exit {proc.exitcode} without receipt','folds_fitted':0}
    score=evaluate(task,raw,y,family,candidate)
    receipt={'task':task,'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
             'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
             'data_sha256':family['data_sha256'],'cv_sha256':cv_digest,
             'feature_columns_sha256':digest(encoded(list(x.columns))),
             'worker_received_evaluation_labels':False,
             'worker_output_sha256':digest(encoded(raw)),
             'worker_output':raw if raw['status']=='COMPLETED' else None,
             'peak_process_tree_rss_bytes':peak,'elapsed_seconds':round(time.monotonic()-started,3),
             **score}
    output.write_bytes(encoded(receipt))
    return receipt


def cost_smoke():
    verify_phase0()
    if psutil.virtual_memory().available<4*1024**3:
        raise RuntimeError('AVAILABLE_RAM_BELOW_CONCURRENT_SMOKE_FLOOR')
    summary={}
    for task in TRACKS:
        directory=BASE/task
        manifest=read(directory/'PHASE1_PILOT_FAMILY_MANIFEST.json')
        candidates=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']
        families=manifest['families']
        # Size strata chosen before fitting by metadata row counts.
        sorted_f=sorted(families,key=lambda f:f['rows'])
        picked=[sorted_f[0],sorted_f[len(sorted_f)//2],sorted_f[-1]] if len(families)>=3 else sorted_f
        by_algorithm={}
        for c in candidates:by_algorithm.setdefault(c['algorithm'],[]).append(c)
        smoke_candidates=[]
        for algorithm,rows in sorted(by_algorithm.items()):
            smoke_candidates.extend([rows[0],rows[len(rows)//2],rows[-1]])
        receipts=[]
        for f in picked:
            for c in smoke_candidates:
                row=run_one(task,f,c,smoke=True);receipts.append(row)
                print(json.dumps({'task':task,'dataset_id':f['dataset_id'],'algorithm':c['algorithm'],
                    'status':row['status'],'elapsed_seconds':row['elapsed_seconds']}),flush=True)
        observed=sum(x['elapsed_seconds'] for x in receipts)
        complete=sum(x['status']=='COMPLETED' for x in receipts)
        projected=observed/max(1,len(receipts))*len(families)*len(candidates)
        inapplicable=sum(x['status']=='NOT_APPLICABLE' for x in receipts)
        result={'status':'COMPLETE_WITH_DECLARED_INAPPLICABILITY' if inapplicable else 'COMPLETE',
                'task':task,'families_sampled':[f['dataset_id'] for f in picked],
                'candidate_sample_count':len(smoke_candidates),'receipts':len(receipts),
                'complete':complete,'failed':sum(x['status'] in {'FAILED','MEMORY_LIMIT'} for x in receipts),
                'not_applicable':inapplicable,
                'timeout':sum(x['status']=='TIMEOUT' for x in receipts),
                'observed_wall_seconds':round(observed,3),
                'naive_projected_full_wall_seconds':round(projected),
                'peak_process_tree_rss_bytes':max(x['peak_process_tree_rss_bytes'] for x in receipts),
                'worker_count':1,'gpu_fits':0,
                'method':'Low/middle/high configuration index for each algorithm across small/median/large metadata-size development families. Projection is approximate and includes inapplicabilities.'}
        (directory/'PHASE1_COST_SMOKE_REPORT.json').write_bytes(encoded(result))
        summary[task]=result
    print(json.dumps({k:{z:v[z] for z in ('status','naive_projected_full_wall_seconds','peak_process_tree_rss_bytes')} for k,v in summary.items()},sort_keys=True),flush=True)


def reassess_smoke():
    verify_phase0()
    for task in TRACKS:
        path=BASE/task/'PHASE1_COST_SMOKE_REPORT.json'
        doc=read(path)
        receipts=[]
        for result in (BASE/task/'cost_smoke').glob('*/*.json'):
            receipts.append(read(result))
        statuses=Counter(x['status'] for x in receipts)
        doc['not_applicable']=statuses['NOT_APPLICABLE']
        doc['failed']=sum(statuses[s] for s in ('FAILED','MEMORY_LIMIT'))
        doc['status']='COMPLETE_WITH_DECLARED_INAPPLICABILITY' if doc['not_applicable'] else 'COMPLETE'
        path.write_bytes(encoded(doc))


def run_full():
    verify_phase0()
    smoke={task:read(BASE/task/'PHASE1_COST_SMOKE_REPORT.json') for task in TRACKS}
    for task,report in smoke.items():
        if report['failed'] or report['timeout'] or report['peak_process_tree_rss_bytes']>LIMIT_BYTES:
            raise RuntimeError('UNSUPERVISED_COST_GATE_FAILED:'+task)
        if report['naive_projected_full_wall_seconds']>6*3600:
            raise RuntimeError('UNSUPERVISED_WALL_PROJECTION_EXCESSIVE:'+task)
    began=time.monotonic();counts=Counter();last=None
    for task in TRACKS:
        directory=BASE/task
        manifest=read(directory/'PHASE1_PILOT_FAMILY_MANIFEST.json')
        registry=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
        if manifest['phase0_seal_sha256']!=registry['phase0_seal_sha256']:
            raise ValueError('Unsupervised authority mismatch')
        for family in manifest['families']:
            for candidate in registry['candidates']:
                if psutil.virtual_memory().available<2*1024**3:
                    raise RuntimeError('UNSUPERVISED_RAM_STABILITY_STOP')
                if psutil.disk_usage(str(BASE)).free<40*1024**3:
                    raise RuntimeError('UNSUPERVISED_DISK_STABILITY_STOP')
                row=run_one(task,family,candidate)
                counts[(task,row['status'])]+=1
                last=(task,family['dataset_id'],candidate['candidate_id'])
                completed=sum(counts.values())
                if completed%50==0:
                    note={'processed':completed,'expected_total':20*80+5*80+20*80,
                          'status_counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(counts.items())},
                          'last':last,'wall_seconds':round(time.monotonic()-began),
                          'gpu_fits':0,'worker_count':1}
                    (BASE/'status.json').write_bytes(encoded(note))
                    print(json.dumps(note,sort_keys=True),flush=True)
                    if completed>=100 and note['wall_seconds']/completed*(3600-completed)>6*3600:
                        raise RuntimeError('UNSUPERVISED_OBSERVED_WALL_EXCESSIVE_STOP')
    print(json.dumps({'status':'EXECUTION_COMPLETE','processed':sum(counts.values()),
                      'counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(counts.items())},
                      'wall_seconds':round(time.monotonic()-began)},sort_keys=True),flush=True)


def run_remediation(task, smoke=False, shard_index=0, shard_count=1):
    """Resume only missing DR cells or expanded anomaly families."""
    if task not in {'dimensionality_reduction','anomaly_detection'}:
        raise ValueError('Unsupported remediation task')
    verify_phase0()
    directory=BASE/task
    name='PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json' if task=='anomaly_detection' else 'PHASE1_PILOT_FAMILY_MANIFEST.json'
    manifest=read(directory/name)
    registry=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
    if manifest['phase0_seal_sha256']!=registry['phase0_seal_sha256']:
        raise ValueError('Unsupervised authority mismatch')
    old_ids={f['dataset_id'] for f in read(directory/'PHASE1_PILOT_FAMILY_MANIFEST.json')['families']}
    families=[f for f in manifest['families'] if task=='dimensionality_reduction' or f['dataset_id'] not in old_ids]
    if smoke:
        if task!='anomaly_detection':raise ValueError('Smoke is for expanded anomaly only')
        by_algorithm={}
        for c in registry['candidates']:by_algorithm.setdefault(c['algorithm'],[]).append(c)
        candidates=[rows[len(rows)//2] for rows in by_algorithm.values()]
        families=[families[0],families[len(families)//2],families[-1]]
    else:candidates=registry['candidates']
    if not 0<=shard_index<shard_count:raise ValueError('Invalid remediation shard')
    families=[f for index,f in enumerate(families) if index%shard_count==shard_index]
    began=time.monotonic();counts=Counter()
    for family in families:
        for candidate in candidates:
            if psutil.virtual_memory().available<2*1024**3:raise RuntimeError('RAM_STABILITY_STOP')
            if psutil.disk_usage(str(BASE)).free<40*1024**3:raise RuntimeError('DISK_STABILITY_STOP')
            row=run_one(task,family,candidate,smoke=smoke)
            counts[row['status']]+=1
            if sum(counts.values())%50==0:
                print(json.dumps({'task':task,'processed':sum(counts.values()),'counts':dict(counts),
                    'wall_seconds':round(time.monotonic()-began)},sort_keys=True),flush=True)
    summary={'task':task,'smoke':smoke,'processed':sum(counts.values()),'counts':dict(counts),
             'wall_seconds':round(time.monotonic()-began),'worker_count':1,'gpu_fits':0}
    print(json.dumps(summary,sort_keys=True),flush=True)
    return summary


if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else ''
    if action=='smoke':cost_smoke()
    elif action=='reassess':reassess_smoke()
    elif action=='run':run_full()
    elif action=='remediate' and len(sys.argv)==3:run_remediation(sys.argv[2])
    elif action=='remediation_smoke' and len(sys.argv)==3:run_remediation(sys.argv[2],smoke=True)
    elif action=='remediate_shard' and len(sys.argv)==5:run_remediation(sys.argv[2],shard_index=int(sys.argv[4]),shard_count=int(sys.argv[3]))
    else:raise SystemExit('Usage: modeling_dataset_phase1_unsupervised_run.py smoke|reassess|run|remediate TASK|remediation_smoke TASK')
