"""Separate evaluation and compact proposals for Phase-1 unsupervised tracks."""
from __future__ import annotations

from collections import Counter,defaultdict
import json
import math
from pathlib import Path
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
import pandas as pd
from modeling_dataset_phase1 import PHASE1,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_analysis_core import (normalize_successes,candidate_table,
    saturation,redundancy,leave_one_family_out_portfolios)

BASE=PHASE1/'unsupervised'
QUOTAS={
 'clustering':{'KMeans':5,'MiniBatchKMeans':3,'DBSCAN':3,'HDBSCAN':2,
               'GaussianMixture':3,'AgglomerativeClustering':2,'Birch':2},
 'anomaly_detection':{'IsolationForest':5,'LocalOutlierFactor':4,'OneClassSVM':3},
 'dimensionality_reduction':{'PCA':5,'IncrementalPCA':4,'TruncatedSVD':3}}


def collect(task):
    directory=BASE/task
    manifest_path=directory/('PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json' if task=='anomaly_detection' else 'PHASE1_PILOT_FAMILY_MANIFEST.json')
    manifest=read(manifest_path)
    registry=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
    if manifest['phase0_seal_sha256']!=registry['phase0_seal_sha256']:
        raise ValueError('Unsupervised authority mismatch')
    rows=[];missing=[]
    for family in manifest['families']:
        cv_path=directory/'cv'/f"{family['dataset_id'].replace(':','_')}.json"
        cv=read(cv_path);cv_sha=digest(encoded(cv))
        for candidate in registry['candidates']:
            path=directory/'results'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
            if not path.exists():missing.append(str(path));continue
            receipt=read(path)
            if receipt['dataset_id']!=family['dataset_id'] or receipt['family_id']!=family['alias_cluster_id'] or receipt['candidate_id']!=candidate['candidate_id'] or receipt['data_sha256']!=family['data_sha256'] or receipt['cv_sha256']!=cv_sha:
                raise ValueError('Unsupervised receipt identity mismatch:'+str(path))
            if receipt['worker_received_evaluation_labels'] is not False:
                raise ValueError('Evaluation label custody violation:'+str(path))
            status=receipt['status'];metric=receipt.get('original_metric')
            if status=='COMPLETED':
                if metric is None or not math.isfinite(metric):raise ValueError('Nonfinite successful metric')
                raw=receipt['worker_output']
                if digest(encoded(raw))!=receipt['worker_output_sha256']:
                    raise ValueError('Worker output hash mismatch')
                if task=='clustering' and len(raw['assignments'])!=cv['rows']:
                    raise ValueError('Incomplete cluster assignment')
                if task=='anomaly_detection' and len(raw['anomaly_scores'])!=cv['rows']:
                    raise ValueError('Incomplete anomaly scores')
                if task=='dimensionality_reduction' and len(raw['per_fold_metrics'])!=5:
                    raise ValueError('Incomplete reduction folds')
            rows.append({'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
              'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
              'status':status,'reason':receipt.get('reason'),'original_metric':metric,
              'elapsed_seconds':receipt['elapsed_seconds'],
              'peak_process_tree_rss_bytes':receipt['peak_process_tree_rss_bytes'],
              'physical_fits_completed':receipt.get('folds_fitted',0),
              'result_sha256':digest(path.read_bytes()),'cv_sha256':cv_sha})
    if missing:raise ValueError(f'{len(missing)} unsupervised evaluations missing; first={missing[0]}')
    expected=len(manifest['families'])*len(registry['candidates'])
    if len(rows)!=expected:raise ValueError('Unsupervised evaluation count mismatch')
    return rows,manifest,registry


def select_final(rows,registry,saturation_report,task):
    by_candidate={c['candidate_id']:c for c in registry['candidates']}
    table={x['candidate_id']:x for x in candidate_table(rows,'algorithm')}
    families=sorted({x['family_id'] for x in rows})
    scores={(x['family_id'],x['candidate_id']):x['normalized_regret'] for x in rows if x['status']=='COMPLETED'}
    roster=[];by_algorithm={};why={}
    for algorithm,nominal in QUOTAS[task].items():
        candidates=[c for c in registry['candidates'] if c['algorithm']==algorithm]
        point=saturation_report.get(algorithm,{}).get('provisional_saturation_point',nominal)
        quota=min(nominal,max(2,point+1))
        chosen=[]
        # Keep the declared default/boundary anchor only when it completed on
        # at least one family; failures stay separate from scored regret.
        anchors=[c for c in candidates if c['origin']=='DEFAULT_OR_BOUNDARY']
        for anchor in anchors:
            if table[anchor['candidate_id']]['completed']:
                chosen.append(anchor['candidate_id']);break
        while len(chosen)<quota:
            best=None;best_key=None
            for candidate in candidates:
                cid=candidate['candidate_id']
                if cid in chosen:continue
                stats=table[cid]
                if stats['completed']<max(2,len(families)//4):continue
                trial=chosen+[cid]
                observed=[min(scores[(f,k)] for k in trial if (f,k) in scores)
                          for f in families if any((f,k) in scores for k in trial)]
                if not observed:continue
                key=(len(observed),-statistics.mean(observed),-(stats['median_runtime_sec'] or 0),cid)
                if best_key is None or key>best_key:best,best_key=cid,key
            if best is None:break
            chosen.append(best)
        roster.extend(chosen);by_algorithm[algorithm]=len(chosen)
        why[algorithm]={'pilot_saturation_point':point,'nominal_quota':nominal,'selected':len(chosen)}
    return {'status':'PROPOSED_FOR_HUMAN_REVIEW','task_class':registry['task_class'],
      'candidate_count':len(roster),'candidate_ids':roster,'counts':by_algorithm,
      'saturation_rationale':why,'evaluation_metric':{'clustering':'adjusted_mutual_info',
        'anomaly_detection':'average_precision','dimensionality_reduction':'normalized_reconstruction_mse'}[task],
      'selection_rule':'Algorithm coverage, declared default anchor, learner-specific greedy pilot coverage and normalized regret, runtime tie-break, saturation caps. Inapplicable configurations are not imputed as worst losses.',
      'known_k_mode':'NOT_EVALUATED_NO_USER_SUPPLIED_K' if task=='clustering' else None,
      'pilot_overfitting_warning':'These same development families were used for candidate-universe design; pilot performance is optimistic. No confirmatory family was consumed.',
      'production_note':'Standalone Phase-1 research proposal; Vixana unsupervised task contracts require a separate architecture change.',
      'not_sealed':True}


def clustering_unknown_k(rows,manifest,registry):
    """Keep fixed-k probes separate from feature-estimated unknown-k models."""
    density=[r for r in rows if r['algorithm'] in {'DBSCAN','HDBSCAN'}]
    fixed=[r for r in rows if r['algorithm'] not in {'DBSCAN','HDBSCAN'}]
    adaptive_dir=BASE/'clustering/unknown_k_adaptive'
    adaptive_registry=read(adaptive_dir/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')
    for family in manifest['families']:
        for candidate in adaptive_registry['candidates']:
            path=adaptive_dir/'results'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
            if not path.is_file():raise ValueError('Adaptive-k result missing:'+str(path))
            receipt=read(path)
            if receipt['family_id']!=family['alias_cluster_id'] or receipt['dataset_id']!=family['dataset_id'] or receipt['data_sha256']!=family['data_sha256'] or receipt['evaluation_labels_seen_by_worker'] is not False:
                raise ValueError('Adaptive-k custody/identity mismatch')
            if receipt['status']=='COMPLETED':
                raw=receipt['worker_output']
                if digest(encoded(raw))!=receipt['worker_output_sha256'] or len(raw['assignments'])!=read(BASE/'clustering/cv'/f"{family['dataset_id'].replace(':','_')}.json")['rows']:
                    raise ValueError('Adaptive-k output incomplete')
            density.append({'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                'candidate_id':candidate['candidate_id'],'algorithm':candidate['algorithm'],
                'status':receipt['status'],'reason':receipt.get('reason'),
                'original_metric':receipt['original_metric'],'elapsed_seconds':receipt['elapsed_seconds'],
                'peak_process_tree_rss_bytes':receipt['peak_process_tree_rss_bytes'],
                'physical_fits_completed':receipt['physical_fits_attempted'],
                'result_sha256':digest(path.read_bytes()),'cv_sha256':family['data_sha256']})
    combined={'task_class':'CLUSTERING','candidates':
        [c for c in registry['candidates'] if c['algorithm'] in {'DBSCAN','HDBSCAN'}]+
        [dict(c,origin='INTERNAL_K_SELECTION') for c in adaptive_registry['candidates']]}
    fixed_summary={'status':'SEPARATE_FIXED_K_EXPLORATION_ONLY',
        'candidate_count':len(registry['candidates'])-20,
        'evaluation_count':len(fixed),
        'status_counts':dict(Counter(r['status'] for r in fixed)),
        'rule':'These configurations have a globally fixed k chosen before each dataset, not a task-supplied known k or a feature-estimated unknown k. They do not enter the unknown-k proposal or leaderboard.'}
    return density,combined,fixed,fixed_summary


def analyze():
    verify_phase0()
    summary={}
    for task in QUOTAS:
        directory=BASE/task
        rows,manifest,registry=collect(task)
        exploratory_evaluations=len(rows)
        if task=='clustering':
            rows,registry,fixed,fixed_summary=clustering_unknown_k(rows,manifest,registry)
            (directory/'PHASE1_FIXED_K_EXPLORATION_SUMMARY.json').write_bytes(encoded(fixed_summary))
            pd.DataFrame([{k:v for k,v in row.items() if k!='reason'} for row in fixed]).to_parquet(
                directory/'PHASE1_FIXED_K_EXPLORATORY_RESULTS.parquet',index=False)
        normalize_successes(rows,maximize=task!='dimensionality_reduction')
        table=candidate_table(rows,'algorithm')
        sat=saturation(rows,'algorithm')
        red=redundancy(rows,minimum_shared=4 if task=='anomaly_detection' else 5)
        portfolios=leave_one_family_out_portfolios(rows)
        proposal=select_final(rows,registry,sat,task)
        pd.DataFrame([{k:v for k,v in row.items() if k!='reason'} for row in rows]).to_parquet(
            directory/'PHASE1_CANDIDATE_PERFORMANCE_TABLE.parquet',index=False)
        for name,obj in [('PHASE1_CANDIDATE_QUALITY.json',table),('PHASE1_LEARNER_SATURATION.json',sat),
                         ('PHASE1_CANDIDATE_REDUNDANCY.json',red),('PHASE1_STATIC_PORTFOLIO_ANALYSIS.json',portfolios),
                         ('PROPOSED_CANDIDATE_UNIVERSE.json',proposal)]:
            (directory/name).write_bytes(encoded(obj))
        summary[task]={'families':len(manifest['families']),
                       'exploratory_candidates':95 if task=='clustering' else len(registry['candidates']),
                       'unknown_k_candidates':len(registry['candidates']) if task=='clustering' else None,
                       'fixed_k_exploratory_evaluations':len(fixed) if task=='clustering' else 0,
                       'evaluations':len(rows),'all_exploratory_evaluations':exploratory_evaluations+(300 if task=='clustering' else 0),
                       'status_counts':dict(Counter(x['status'] for x in rows)),
                       'physical_fits_completed':sum(x['physical_fits_completed'] for x in rows),
                       'candidate_wall_seconds':sum(x['elapsed_seconds'] for x in rows),
                       'peak_process_tree_rss_bytes':max(x['peak_process_tree_rss_bytes'] or 0 for x in rows),
                       'proposed_candidates':proposal['candidate_count'],
                       'proposal_sha256':digest((directory/'PROPOSED_CANDIDATE_UNIVERSE.json').read_bytes())}
        print(json.dumps({'task':task,**summary[task]},sort_keys=True),flush=True)
    (BASE/'PHASE1_UNSUPERVISED_EXECUTION_SUMMARY.json').write_bytes(encoded(summary))


if __name__=='__main__':analyze()
