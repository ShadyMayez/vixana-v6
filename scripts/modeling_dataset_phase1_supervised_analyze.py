"""Analyze complete development-only supervised Phase-1 OOF evidence."""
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
from backend.automl.v6.canonical import canonical_digest
from modeling_dataset_phase1 import PHASE1,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_analysis_core import (normalize_successes,candidate_table,
    saturation,redundancy,leave_one_family_out_portfolios)

OUT=PHASE1/'supervised'


def collect():
    verify_phase0()
    pilot=read(OUT/'PHASE1_PILOT_FAMILY_MANIFEST.json')
    plan=read(OUT/'PHASE1_SUPERVISED_EXECUTION_PLAN.json')
    registry={c['candidate_id']:c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
    expected=0;rows=[];missing=[]
    for family in pilot['families']:
        for cid in plan['selected_candidate_ids']:
            candidate=registry[cid]
            if family['task_type'] not in candidate['applicable_tasks']:continue
            expected+=1
            path=OUT/'results'/family['dataset_id'].replace(':','_')/(cid+'.json')
            if not path.is_file():missing.append(str(path));continue
            receipt=read(path)
            if receipt['candidate_id']!=cid or receipt['dataset_id']!=family['dataset_id'] or receipt['family_id']!=family['alias_cluster_id'] or receipt['source_data_sha256']!=family['local_data_sha256']:
                raise ValueError('Result identity mismatch:'+str(path))
            fold_path=OUT/'cv'/f"{family['dataset_id'].replace(':','_')}.json"
            fold=read(fold_path)
            if receipt['fold_manifest_sha256']!=fold['fold_manifest_sha256'] or len(fold['folds'])!=5:
                raise ValueError('CV identity mismatch:'+str(path))
            status=receipt['status'];evaluation=receipt.get('evaluation')
            score=None;loss=None;oof_digest=None;fits=0
            if status=='COMPLETED':
                if not evaluation or evaluation['status']!='COMPLETED':raise ValueError('False completion:'+str(path))
                art=evaluation['oof_artifact']
                if not art:raise ValueError('Missing OOF:'+str(path))
                ids=art['row_ids']
                if len(ids)!=fold['row_count'] or len(set(ids))!=len(ids) or len(art['predictions'])!=len(ids) or len(art['true_targets'])!=len(ids):
                    raise ValueError('Incomplete OOF:'+str(path))
                if len(evaluation['fold_results'])!=5 or len(evaluation['per_fold_metrics'])!=5:
                    raise ValueError('Incomplete folds:'+str(path))
                proof={k:art[k] for k in ('candidate_digest','evaluation_digest','row_ids','predictions','true_targets','task_type','metric_name','primary_metric_score','class_order','schema_version')}
                if canonical_digest(proof)!=art['digest']:
                    raise ValueError('OOF digest mismatch:'+str(path))
                score=evaluation['primary_oof_metric']
                if not isinstance(score,(int,float)) or not math.isfinite(score):raise ValueError('Nonfinite OOF metric')
                if score!=art['primary_metric_score']:raise ValueError('OOF score mismatch')
                if any(not math.isfinite(x) for x in evaluation['per_fold_metrics']):raise ValueError('Nonfinite fold metric')
                oof_digest=art['digest'];fits=5
            elif evaluation:
                fits=len(evaluation.get('fold_results',[]))
            metric='rmse' if family['task_type']=='REGRESSION' else 'roc_auc' if family['task_type']=='BINARY' else 'log_loss'
            rows.append({'family_id':family['alias_cluster_id'],'dataset_id':family['dataset_id'],
                         'task_type':family['task_type'],'metric':metric,
                         'candidate_id':cid,'learner_id':candidate['learner_id'],
                         'preprocessing_program_id':candidate['preprocessing_program_id'],
                         'is_preprocessing_control':candidate['origin'].startswith('PREPROCESSING_CONTROL'),
                         'status':status,'reason':receipt.get('reason'),'original_metric':score,
                         'elapsed_seconds':receipt.get('elapsed_seconds'),
                         'peak_process_tree_rss_bytes':receipt.get('peak_process_tree_rss_bytes'),
                         'physical_fits_completed':fits,'oof_digest':oof_digest,
                         'result_sha256':digest(path.read_bytes()),
                         'fold_manifest_sha256':receipt['fold_manifest_sha256']})
    if missing:raise ValueError(f'{len(missing)} expected supervised evaluations missing; first={missing[0]}')
    if len(rows)!=expected:raise ValueError('Evaluation count mismatch')
    return rows,pilot,plan,registry


def select_final(rows,registry,saturation_report,task_class):
    desired={'classification':{'catboost':8,'hist_gradient_boosting':8,'extra_trees':6,'logistic_regression':5,'preprocessing_controls':5},
             'regression':{'catboost':7,'hist_gradient_boosting':7,'extra_trees':5,'ridge_regression':4,'preprocessing_controls':3}}[task_class]
    families=sorted({x['family_id'] for x in rows})
    scores={(x['family_id'],x['candidate_id']):x['normalized_regret'] for x in rows if x['status']=='COMPLETED'}
    table={x['candidate_id']:x for x in candidate_table(rows,'learner_id')}
    selected=[];counts={};rationale={}
    for learner,nominal in desired.items():
        if learner=='preprocessing_controls':continue
        candidates=[c for c in registry.values() if c['learner_id']==learner and not c['origin'].startswith('PREPROCESSING_CONTROL') and c['candidate_id'] in table]
        point=saturation_report.get(learner,{}).get('provisional_saturation_point',nominal)
        quota=min(nominal,max(3,point+2))
        roster=[]
        defaults=[c for c in candidates if c['origin']=='DEFAULT']
        if defaults:roster.append(defaults[0]['candidate_id'])
        while len(roster)<quota:
            best=None;best_key=None
            for candidate in candidates:
                cid=candidate['candidate_id']
                if cid in roster:continue
                stats=table[cid]
                if stats['completed']==0 or stats['failure_rate']>.25:continue
                trial=roster+[cid]
                family_losses=[min(scores[(f,k)] for k in trial if (f,k) in scores)
                               for f in families if any((f,k) in scores for k in trial)]
                if not family_losses:continue
                key=(len(family_losses),-statistics.mean(family_losses),
                     -(stats['median_runtime_sec'] or 0),cid)
                if best_key is None or key>best_key:best,best_key=cid,key
            if best is None:break
            roster.append(best)
        selected.extend(roster);counts[learner]=len(roster)
        rationale[learner]={'pilot_saturation_point':point,'nominal_quota':nominal,'selected':len(roster)}
    controls=[c for c in registry.values() if c['origin'].startswith('PREPROCESSING_CONTROL') and c['candidate_id'] in table]
    controls.sort(key=lambda c:(table[c['candidate_id']]['mean_normalized_regret'] if table[c['candidate_id']]['mean_normalized_regret'] is not None else 2,
                                table[c['candidate_id']]['failure_rate'],c['candidate_id']))
    prep=[]
    seen_prep=set()
    for c in controls:
        if len(prep)>=desired['preprocessing_controls']:break
        if table[c['candidate_id']]['completed']==0:continue
        key=(c['learner_id'],c['preprocessing_program_id'])
        if key in seen_prep:continue
        prep.append(c['candidate_id']);seen_prep.add(key)
    selected+=prep;counts['preprocessing_controls']=len(prep)
    return {'status':'PROPOSED_FOR_HUMAN_REVIEW','task_class':task_class,
            'candidate_count':len(selected),'candidate_ids':selected,'counts':counts,
            'learner_saturation_rationale':rationale,
            'selection_rule':'Pilot-only learner-specific greedy coverage and normalized regret, defaults retained, failure-rate threshold 25%, runtime tie-break, explicit preprocessing-pair diversity, provisional saturation caps.',
            'pilot_overfitting_warning':'The same development families designed this roster; its measured pilot performance is optimistic. No confirmatory family was used.',
            'not_sealed':True}


def analyze():
    rows,pilot,plan,registry=collect()
    by_task={'classification':[r for r in rows if r['task_type'] in {'BINARY','MULTICLASS'}],
             'regression':[r for r in rows if r['task_type']=='REGRESSION']}
    global_report={'status':'COMPLETE','task_separation':'Classification and regression metrics normalized within family; separate analysis and proposal files.',
                   'expected_evaluations':len(rows),'status_counts':dict(Counter(r['status'] for r in rows)),
                   'physical_fits_completed':sum(r['physical_fits_completed'] for r in rows),
                   'total_candidate_wall_seconds':sum(r['elapsed_seconds'] or 0 for r in rows),
                   'peak_process_tree_rss_bytes':max(r['peak_process_tree_rss_bytes'] or 0 for r in rows),
                   'original_250_registry_sha256':plan['original_250_registry_sha256'],
                   'execution_plan_sha256':digest((OUT/'PHASE1_SUPERVISED_EXECUTION_PLAN.json').read_bytes())}
    (OUT/'PHASE1_SUPERVISED_EXECUTION_SUMMARY.json').write_bytes(encoded(global_report))
    for task,items in by_task.items():
        normalize_successes(items,maximize=False) # canonical loss assigned below per metric
        # Binary AUC is higher-is-better while log loss and RMSE are lower.
        for row in items:
            if row['status']=='COMPLETED':
                row['canonical_loss']=-row['original_metric'] if row['metric']=='roc_auc' else row['original_metric']
        # Re-rank using the corrected metric direction.
        by_family=defaultdict(list)
        for row in items:
            if row['status']=='COMPLETED':by_family[row['family_id']].append(row)
        for family,group in by_family.items():
            lo=min(x['canonical_loss'] for x in group);hi=max(x['canonical_loss'] for x in group)
            for rank,x in enumerate(sorted(group,key=lambda x:(x['canonical_loss'],x['candidate_id'])),1):
                x['normalized_regret']=(x['canonical_loss']-lo)/max(hi-lo,1e-12)
                x['within_family_rank']=rank;x['family_candidate_count']=len(group)
        for family,group in by_family.items():
            by_learner=defaultdict(list)
            for x in group:by_learner[x['learner_id']].append(x)
            for learner,sub in by_learner.items():
                for rank,x in enumerate(sorted(sub,key=lambda x:(x['canonical_loss'],x['candidate_id'])),1):
                    x['learner_specific_rank']=rank
        output=OUT/task;output.mkdir(parents=True,exist_ok=True)
        compact=[{k:v for k,v in row.items() if k not in {'reason'}} for row in items]
        pd.DataFrame(compact).to_parquet(output/'PHASE1_CANDIDATE_PERFORMANCE_TABLE.parquet',index=False)
        table=candidate_table(items,'learner_id')
        sat=saturation(items,'learner_id')
        red=redundancy(items,minimum_shared=5)
        portfolios=leave_one_family_out_portfolios(items)
        preproc=defaultdict(list)
        for row in items:
            if row['status']=='COMPLETED':preproc[(row['learner_id'],row['preprocessing_program_id'])].append(row['normalized_regret'])
        prep_report={'means':{f'{k[0]}:{k[1]}':statistics.mean(v) for k,v in sorted(preproc.items())},
                     'note':'Pilot-only same-family normalized regret; preprocessing variants are not multiplied across the entire pool.'}
        proposal=select_final(items,registry,sat,task)
        for name,obj in [('PHASE1_CANDIDATE_QUALITY.json',table),('PHASE1_LEARNER_SATURATION.json',sat),
                         ('PHASE1_CANDIDATE_REDUNDANCY.json',red),('PHASE1_STATIC_PORTFOLIO_ANALYSIS.json',portfolios),
                         ('PHASE1_PREPROCESSING_ANALYSIS.json',prep_report),('PROPOSED_CANDIDATE_UNIVERSE.json',proposal)]:
            (output/name).write_bytes(encoded(obj))
        print(json.dumps({'task':task,'families':len(by_family),'evaluations':len(items),
                          'complete':sum(x['status']=='COMPLETED' for x in items),
                          'proposed_candidates':proposal['candidate_count']}),flush=True)
    print(json.dumps(global_report,sort_keys=True),flush=True)


if __name__=='__main__':analyze()
