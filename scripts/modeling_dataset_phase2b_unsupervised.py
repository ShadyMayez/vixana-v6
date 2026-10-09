"""Sealed unsupervised execution with feature-only workers and label-only evaluators."""
from __future__ import annotations

from collections import Counter
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sys
import time

for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
os.environ['CUDA_VISIBLE_DEVICES']=''

import numpy as np
import pandas as pd
import psutil
from sklearn.metrics import adjusted_rand_score,adjusted_mutual_info_score,normalized_mutual_info_score
from sklearn.model_selection import KFold

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import digest,encoded,read
from modeling_dataset_phase1_compatibility import unsupervised_applicability
from modeling_dataset_phase2a_discover import OUT,atomic_write
from modeling_dataset_phase2b_preflight import authority,sha,MANIFEST_SHA
from modeling_dataset_phase2b_supervised import atomic_parquet
import modeling_dataset_phase1_unsupervised_run as phase1_unsup
import modeling_dataset_phase1_unknown_k as unknown_k

SEED=62052
MAX_ROWS={'clustering':2000,'anomaly':2000,'dimensionality_reduction':5000}
MAX_FEATURES=150
MEMORY_LIMIT=2200*1024**2
TIMEOUT=180
DEST={'clustering':'CLUSTERING','anomaly':'ANOMALY','dimensionality_reduction':'DIMENSIONALITY_REDUCTION'}


def suitable(family,task):
    if family['materialized_rows']>MAX_ROWS[task] or family['materialized_features']>MAX_FEATURES:
        return False
    if task=='clustering':return family['task_type'] in {'BINARY','MULTICLASS'}
    if task=='anomaly':return family['task_type']=='BINARY'
    return True


def write_selection(task,families,candidate_count):
    selected=[];excluded=[]
    for family in families:
        item={'family_id':family['family_id'],'dataset_id':family['dataset_id'],
              'rows':family['materialized_rows'],'features':family['materialized_features'],
              'task_type':family['task_type']}
        if suitable(family,task):selected.append(item)
        else:
            reason=('ROW_BOUND' if family['materialized_rows']>MAX_ROWS[task] else
                    'FEATURE_BOUND' if family['materialized_features']>MAX_FEATURES else 'TASK_TYPE')
            excluded.append({**item,'reason':reason})
    document={'schema_version':'1.0','development_manifest_sha256':MANIFEST_SHA,
              'task':task,'selected_count':len(selected),'candidate_count':candidate_count,
              'selected':selected,'excluded':excluded,
              'selection_rule':{'max_rows':MAX_ROWS[task],'max_features':MAX_FEATURES,
                   'task_type':'classification' if task=='clustering' else 'binary' if task=='anomaly' else 'any'},
              'label_values_used_for_selection':False}
    path=OUT/DEST[task]/'FAMILY_SELECTION.json'
    if path.exists() and read(path)!=document:raise ValueError('Unsupervised family selection drift')
    if not path.exists():atomic_write(path,document)
    return selected

def feature_only(family):
    path=ROOT/family['data_path']
    if sha(path)!=family['data_sha256']:
        raise ValueError('Certified payload drift')
    payload=read(path)
    x=pd.DataFrame(payload['data'])
    numeric=[c for c in payload['numeric_columns'] if c in x]
    categorical=[c for c in payload['categorical_columns'] if c in x]
    if set(x)!=(set(numeric)|set(categorical)):
        raise ValueError('Feature partition invalid')
    return x,np.asarray(payload['targets']).astype(str),numeric,categorical


def run_one(task,family,candidate,x,y,numeric,categorical):
    did,cid=family['dataset_id'],candidate['candidate_id']
    folder=OUT/DEST[task]
    path=folder/'RECEIPTS'/did.replace(':','_')/f'{cid}.json'
    candidate_sha=digest(encoded(candidate))
    if path.exists():
        row=read(path)
        if row['candidate_sha256']!=candidate_sha or row['data_sha256']!=family['data_sha256']:
            raise ValueError('Unsupervised receipt drift')
        return row
    decision,reason=unsupervised_applicability(
        'anomaly_detection' if task=='anomaly' else task,
        {**family,'rows':len(x),'numeric_feature_count':len(numeric),'categorical_feature_count':len(categorical)},
        candidate,{'rows':len(x),'numeric_columns':numeric,'categorical_columns':categorical})
    base={'schema_version':'1.0','family_id':family['family_id'],'dataset_id':did,
          'candidate_id':cid,'candidate_sha256':candidate_sha,'data_sha256':family['data_sha256'],
          'task':task,'k_mode':candidate.get('k_mode'),'backend':'scikit-learn CPU',
          'evaluation_labels_seen_by_worker':False,'sampling_policy':'Complete certified materialization; source families above fixed row/feature bound excluded before execution.'}
    if decision!='APPLICABLE':
        result={**base,'status':'NOT_APPLICABLE','reason':reason,'physical_fits':0}
        atomic_write(path,result);return result
    if psutil.virtual_memory().available<3*1024**3 or psutil.disk_usage(str(OUT)).free<40*1024**3:
        raise RuntimeError('UNSUPERVISED_RESOURCE_STABILITY_STOP')
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp.json')
    if temp.exists():temp.unlink()
    if task=='clustering' and candidate.get('k_mode')=='UNKNOWN_K_INTERNAL_FEATURE_SELECTION':
        target=unknown_k.worker
        args=(candidate,x,numeric,categorical,temp)
    else:
        target=phase1_unsup.worker
        split=tuple(KFold(n_splits=5,shuffle=True,random_state=SEED).split(x)) if task!='clustering' else ()
        args=('anomaly_detection' if task=='anomaly' else task,candidate,x,numeric,categorical,split,temp)
    process=mp.get_context('fork').Process(target=target,args=args)
    process.start();began=time.monotonic();peak=0;forced=None
    while process.is_alive():
        try:
            p=psutil.Process(process.pid)
            rss=sum(m.memory_info().rss for m in [p]+p.children(recursive=True) if m.is_running())
            peak=max(peak,rss)
            if rss>MEMORY_LIMIT:forced='OOM';break
        except psutil.Error:pass
        if time.monotonic()-began>TIMEOUT:forced='TIMEOUT';break
        process.join(.1)
    if forced:
        phase1_unsup.terminate_tree(process.pid);process.join(timeout=2)
        raw={'status':forced,'reason':'Phase-2B resource guard','evaluation_labels_seen':False}
    elif temp.exists():
        raw=read(temp);temp.unlink()
    else:
        raw={'status':'FIT_EXCEPTION','reason':f'Worker exit {process.exitcode} without output','evaluation_labels_seen':False}
    if raw.get('evaluation_labels_seen') not in (False,None):
        raise ValueError('Worker label exposure')
    if raw.get('candidate_id',cid)!=cid:
        raise ValueError('Worker candidate identity drift')
    if raw['status']=='COMPLETED':
        if task=='clustering' and candidate.get('k_mode')=='UNKNOWN_K_INTERNAL_FEATURE_SELECTION':
            assignments=np.asarray(raw['assignments']);
            if len(assignments)!=len(y):raise ValueError('Assignment row count failure')
            metrics={'ari':float(adjusted_rand_score(y,assignments)),
                     'ami':float(adjusted_mutual_info_score(y,assignments)),
                     'nmi':float(normalized_mutual_info_score(y,assignments)),
                     'silhouette':raw.get('internal_objective') if candidate.get('selection_metric')=='silhouette' else None,
                     'calinski_harabasz':None,'davies_bouldin':None}
        elif task=='clustering':
            assignments=np.asarray(raw['assignments'])
            if len(assignments)!=len(y):raise ValueError('Assignment row count failure')
            metrics={'ari':float(adjusted_rand_score(y,assignments)),
                     'ami':float(adjusted_mutual_info_score(y,assignments)),
                     'nmi':float(normalized_mutual_info_score(y,assignments)),
                     'silhouette':raw['internal_metrics'].get('silhouette_sampled'),
                     'calinski_harabasz':raw['internal_metrics'].get('calinski_harabasz'),
                     'davies_bouldin':raw['internal_metrics'].get('davies_bouldin')}
        elif task=='anomaly':
            positive=min(Counter(y).items(),key=lambda item:(item[1],item[0]))[0]
            eval_family={'positive_evaluation_label':positive}
            evaluated=phase1_unsup.evaluate('anomaly_detection',raw,y,eval_family,candidate)
            metrics={'roc_auc':evaluated['secondary_metrics']['roc_auc'],
                     'pr_auc':evaluated['original_metric'],
                     'anomaly_prevalence':float(np.mean(y==positive))}
        else:
            metrics={'explained_variance':raw['explained_variance_ratio'],
                     'reconstruction_error':raw['normalized_reconstruction_mse'],
                     'output_dimensionality':candidate['hyperparameters']['n_components']}
        if any(isinstance(v,(int,float)) and not math.isfinite(v) for v in metrics.values()):
            raise ValueError('Nonfinite unsupervised metric')
        status='COMPLETED'
    else:
        metrics={}
        reason_text=str(raw.get('reason','')).lower()
        status=('TIMEOUT' if raw['status']=='TIMEOUT' else 'OOM' if raw['status'] in {'OOM','MEMORY_LIMIT'}
                else 'NOT_APPLICABLE' if raw['status']=='NOT_APPLICABLE'
                else 'PREPROCESSING_EXCEPTION' if any(term in reason_text for term in ('preprocess','imput','encoder','nonfinite preprocessed'))
                else 'FIT_EXCEPTION')
    output={**base,'status':status,'reason':raw.get('reason'),'metrics':metrics,
            'runtime_seconds':round(time.monotonic()-began,3),'peak_ram_bytes':peak,
            'physical_fits':raw.get('physical_fits_attempted',raw.get('folds_fitted',0)),
            'worker_output_sha256':digest(encoded(raw)),
            'library_version':raw.get('sklearn_version',__import__('sklearn').__version__),
            'device':'CPU','peak_vram_bytes':0}
    atomic_write(path,output)
    return output


def aggregate(task,families):
    rows=[]
    for family in families:
        path=OUT/DEST[task]/'RECEIPTS'/family['dataset_id'].replace(':','_')
        if path.exists():rows.extend(read(x) for x in path.glob('*.json'))
    if rows:
        frame=pd.DataFrame([{**x,'peak_vram_bytes':x.get('peak_vram_bytes',0),**x.get('metrics',{})} for x in rows]).drop(columns=['metrics'],errors='ignore')
        atomic_parquet(OUT/DEST[task]/'EMPIRICAL_RESULTS.parquet',frame)
    return len(rows),dict(Counter(x['status'] for x in rows))


def run(task,max_families=None,max_candidates=None):
    families,universes=authority()
    candidates=universes[task]['candidate_configs']
    selected=write_selection(task,families,len(candidates))
    chosen=[x for x in families if suitable(x,task)]
    if len(chosen)!=len(selected):raise ValueError('Unsupervised selection count drift')
    if not chosen:raise ValueError('No suitable certified development families')
    for family in chosen[:max_families]:
        x,y,numeric,categorical=feature_only(family)
        for candidate in candidates[:max_candidates]:
            row=run_one(task,family,candidate,x,y,numeric,categorical)
            print(json.dumps({'task':task,'family':family['dataset_id'],'candidate':candidate['candidate_id'],'status':row['status']}),flush=True)
    print(json.dumps({'task':task,'selected_families':len(chosen),'processed':aggregate(task,chosen[:max_families])}),flush=True)


if __name__=='__main__':
    task=sys.argv[1] if len(sys.argv)>1 else 'clustering'
    if task not in DEST:raise SystemExit('clustering|anomaly|dimensionality_reduction')
    run(task,int(sys.argv[2]) if len(sys.argv)>2 else None,int(sys.argv[3]) if len(sys.argv)>3 else None)
