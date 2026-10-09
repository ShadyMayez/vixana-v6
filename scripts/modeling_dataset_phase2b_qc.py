"""Fail-closed warehouse QC and factual Phase-2B progress report."""
from __future__ import annotations

from collections import Counter
import json
import math
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT,atomic_write
from modeling_dataset_phase2b_preflight import authority,sha
from modeling_dataset_phase2b_supervised import BASE,fold_document,validate_summary
from modeling_dataset_phase2b_supervised_warehouse import (primary_matrix,aggregate_confirmation,
    confirmation_selection,ConfirmationIneligible)
from modeling_dataset_phase2b_unsupervised import DEST,suitable


def verify_oof(family,summary):
    path=ROOT/summary['oof_path']
    if sha(path)!=summary['oof_sha256']:
        raise ValueError('OOF hash drift: '+summary['dataset_id'])
    frame=pd.read_parquet(path)
    n=family['materialized_rows']
    if len(frame)!=n or frame['row_id'].nunique()!=n or set(frame['row_id'])!={f'r{i}' for i in range(n)}:
        raise ValueError('OOF coverage failure: '+summary['dataset_id'])
    if frame[['family_id','candidate_id','seed']].nunique().max()!=1:
        raise ValueError('OOF metadata inconsistency')
    if frame['family_id'].iloc[0]!=family['family_id'] or frame['candidate_id'].iloc[0]!=summary['candidate_id']:
        raise ValueError('OOF family/candidate identity drift')
    preds=frame.filter(regex='^prediction_').to_numpy(dtype=float)
    if preds.shape[1]<1 or not np.isfinite(preds).all():
        raise ValueError('OOF nonfinite predictions')
    if len(summary['fold_receipts'])!=len(set(frame['fold'])):
        raise ValueError('OOF fold count drift')
    split=read(BASE/'CV_SPLITS'/summary['repetition']/(family['dataset_id'].replace(':','_')+'.json'))
    for i,fold in enumerate(split['folds']):
        expected=set(fold['fold_val_row_ids'])
        got=set(frame.loc[frame['fold']==i,'row_id'])
        if got!=expected:
            raise ValueError('OOF split membership drift')
    return n


def all_supervised(families,universes,repetition):
    total=0;done=0;coverage=0;fits=0;fail=Counter();runtime=0.0;ineligible=[]
    for family in families:
        universe=universes['regression' if family['task_type']=='REGRESSION' else 'classification']
        if repetition=='PRIMARY':
            configs=universe['candidate_configs']
        elif all((BASE/'RECEIPTS'/'PRIMARY'/family['dataset_id'].replace(':','_')/
                  (c['candidate_id']+'.json')).exists() for c in universe['candidate_configs']):
            try:configs=confirmation_selection(family,universe)
            except ConfirmationIneligible as exc:
                total+=8
                ineligible.append(exc.as_dict())
                continue
        else:
            configs=[]
        total+=len(configs)
        for candidate in configs:
            path=BASE/'RECEIPTS'/repetition/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
            if not path.exists():continue
            row=read(path)
            split_path=BASE/'CV_SPLITS'/repetition/(family['dataset_id'].replace(':','_')+'.json')
            if not split_path.exists():raise ValueError('Receipt without split')
            validate_summary(row,family,candidate,read(split_path))
            done+=1;fits+=row.get('physical_fits',0);runtime+=row.get('runtime_seconds') or 0
            if row['status']=='COMPLETED':
                coverage+=verify_oof(family,row)
            else:fail[row['status']]+=1
    return {'expected_cells':total,'receipt_count':done,'missing_cells':total-done,
            'ineligible_family_count':len(ineligible),'ineligible_confirmation_slots':8*len(ineligible),
            'ineligible_families':ineligible,
            'successful_oof_evaluations':done-sum(fail.values()),
            'oof_rows_verified':coverage,'physical_fits':fits,
            'failure_statuses':dict(fail),'cpu_seconds':runtime}


def artifact_rows(path):
    return len(pd.read_parquet(path)) if path.exists() else 0


def qc():
    families,universes=authority()
    primary=all_supervised(families,universes,'PRIMARY')
    confirmation=all_supervised(families,universes,'CONFIRMATION')
    unsup={}
    for task,folder in DEST.items():
        chosen=[x for x in families if suitable(x,task)]
        expected=len(chosen)*len(universes[task]['candidate_configs'])
        receipts=[]
        for family in chosen:
            for c in universes[task]['candidate_configs']:
                path=OUT/folder/'RECEIPTS'/family['dataset_id'].replace(':','_')/(c['candidate_id']+'.json')
                if path.exists():
                    r=read(path)
                    if r['family_id']!=family['family_id'] or r['candidate_sha256']!=__import__('modeling_dataset_phase1').digest(__import__('modeling_dataset_phase1').encoded(c)):
                        raise ValueError('Unsupervised receipt identity drift')
                    receipts.append(r)
        unsup[task]={'selected_families':len(chosen),'expected_cells':expected,
                     'receipt_count':len(receipts),'missing_cells':expected-len(receipts),
                     'status_counts':dict(Counter(r['status'] for r in receipts))}
    profile_families=artifact_rows(OUT/'DATASET_PROFILE.parquet')
    landmark_families=artifact_rows(OUT/'LANDMARK_FEATURES.parquet')
    missing_total=(primary['missing_cells']+
                   max(0,confirmation['missing_cells']-confirmation['ineligible_confirmation_slots'])+
                   sum(x['missing_cells'] for x in unsup.values()))
    sealed_clustering_modes=Counter(c.get('k_mode') for c in universes['clustering']['candidate_configs'])
    known_k=sum(v for k,v in sealed_clustering_modes.items() if k and k.startswith('KNOWN_K'))
    # A sealed-universe gap is reported rather than fabricating a candidate.
    mode_gap=known_k==0
    corehours=(primary['cpu_seconds']+confirmation['cpu_seconds'])/3600
    phase2b_paths=[OUT / x for x in ('SUPERVISED','CLUSTERING','ANOMALY','DIMENSIONALITY_REDUCTION','phase2b_characterization','phase2b_work')]
    disk_bytes=sum(path.stat().st_size for root in phase2b_paths if root.exists() for path in root.rglob('*') if path.is_file())
    fully_materialized=(missing_total==0 and profile_families==184 and landmark_families==184 and
                        primary['expected_cells']==5408 and confirmation['expected_cells']==1472)
    has_confirmation_exclusions=confirmation['ineligible_family_count']>0
    complete=fully_materialized and not has_confirmation_exclusions
    if fully_materialized and has_confirmation_exclusions and mode_gap:
        status='BLOCKED_CONFIRMATION_AND_SEALED_KNOWN_K_GAPS'
    elif fully_materialized and has_confirmation_exclusions:
        status='BLOCKED_CONFIRMATION_INELIGIBLE_FAMILIES'
    elif fully_materialized and mode_gap:
        status='BLOCKED_SEALED_KNOWN_K_GAP'
    elif complete:
        status='COMPLETE'
    else:
        status='IN_PROGRESS'
    failure_counts=Counter(primary['failure_statuses'])+Counter(confirmation['failure_statuses'])
    for track in unsup.values(): failure_counts.update({k:v for k,v in track['status_counts'].items() if k!='COMPLETED'})
    expected_oof_rows=sum(f['materialized_rows']*(32 if f['task_type']!='REGRESSION' else 26) for f in families)
    landmark_receipts=sum(1 for _ in (OUT/'phase2b_characterization'/'landmarkers').rglob('fold_*.json')) if (OUT/'phase2b_characterization'/'landmarkers').exists() else 0
    qc_status='BLOCKED_CONFIRMATION_AND_SEALED_KNOWN_K_GAPS' if fully_materialized and has_confirmation_exclusions and mode_gap else \
              'BLOCKED_CONFIRMATION_INELIGIBLE_FAMILIES' if fully_materialized and has_confirmation_exclusions else \
              'BLOCKED_SEALED_KNOWN_K_GAP' if complete and mode_gap else 'PASS' if complete else 'INCOMPLETE'
    final_fields={'PHASE2B_STATUS': status if status!='COMPLETE' else 'PASS',
       'CERTIFIED_FAMILIES':184,'BINARY_FAMILIES':62,'MULTICLASS_FAMILIES':42,'REGRESSION_FAMILIES':80,
       'CLASSIFICATION_CANDIDATES':32,'REGRESSION_CANDIDATES':26,'EXPECTED_SUPERVISED_CELLS':5408,
       'SUPERVISED_COMPLETE_OOF_EVALUATIONS':primary['successful_oof_evaluations'],
       'SUPERVISED_PHYSICAL_FITS':primary['physical_fits'],
       'CONFIRMATION_PASS_EVALUATIONS':confirmation['receipt_count'],
       'CONFIRMATION_INELIGIBLE_FAMILIES':confirmation['ineligible_family_count'],
       'LANDMARKER_EVALUATIONS':landmark_receipts,
       'CLUSTERING_EVALUATIONS':unsup['clustering']['receipt_count'],
       'ANOMALY_EVALUATIONS':unsup['anomaly']['receipt_count'],
       'DIM_REDUCTION_EVALUATIONS':unsup['dimensionality_reduction']['receipt_count'],
       'TIMEOUTS':failure_counts['TIMEOUT'],
       'FIT_FAILURES':failure_counts['FIT_EXCEPTION']+failure_counts['PREPROCESSING_EXCEPTION'],
       'OOM_FAILURES':failure_counts['OOM'],'NOT_APPLICABLE_CELLS':failure_counts['NOT_APPLICABLE'],
       'OOF_COVERAGE':'COMPLETE_FOR_SUCCESSFUL_CELLS' if primary['successful_oof_evaluations'] else 'NO_SUCCESSFUL_CELLS',
       'CPU_CORE_HOURS':round(corehours,3),'GPU_HOURS':0.0,'DISK_USED_GB':round(disk_bytes/1e9,3),
       'CONFIRMATORY_INTERSECTION':0,'CONFIRMATORY_EXECUTIONS':0,'CONFIRMATORY_PUBLIC_OUTCOMES_MINED':0,
       'PHASE0_ARTIFACTS_MODIFIED':'NO','PHASE1_ARTIFACTS_MODIFIED':'NO',
       'LLM_TRAINING_EXECUTED':'NO','PHASE3_STARTED':'NO',
       'WAREHOUSE_QC':qc_status,
       'NEXT_STEP':'HUMAN_REVIEW_BEFORE_PHASE3' if complete else 'REVIEW_CONFIRMATION_INELIGIBILITY_AND_SEALED_GAPS' if fully_materialized else 'CONTINUE_PHASE2B_EXECUTION',
       'STOP_MARKER':'READY_FOR_HUMAN_REVIEW' if complete else 'READY_FOR_HUMAN_REVIEW_WITH_BLOCKERS' if fully_materialized else 'EXECUTION_IN_PROGRESS'}
    result={'schema_version':'1.0','status':status,'warehouse_qc':qc_status,
            'phase0_artifacts_modified':False,'phase1_artifacts_modified':False,
            'confirmatory_intersection':0,'confirmatory_executions':0,'confirmatory_public_outcomes_mined':0,
            'public_performance_outcomes_mined':0,'llm_training_executed':False,'phase3_started':False,
            'sealed_known_k_candidate_count':known_k,'sealed_unknown_k_candidate_count':18-known_k,
            'confirmation_ineligible_families':confirmation['ineligible_families'],
            'supervised_primary':primary,'supervised_confirmation':confirmation,'unsupervised':unsup,
            'profile_families':profile_families,'landmark_families':landmark_families,
            'expected_primary_oof_rows_if_all_cells_succeed':expected_oof_rows,
            'verified_oof_rows_in_successful_primary_cells':primary['oof_rows_verified'],
            'timeouts':failure_counts['TIMEOUT'],'fit_failures':failure_counts['FIT_EXCEPTION']+failure_counts['PREPROCESSING_EXCEPTION'],
            'oom_failures':failure_counts['OOM'],'not_applicable_cells':failure_counts['NOT_APPLICABLE'],
            'cpu_core_hours_observed':round(corehours,3),'gpu_hours_observed':0.0,
            'disk_used_gb_phase2b':round(disk_bytes/1e9,3),
            'human_review_required':True,'required_final_fields':final_fields}
    failures=[]
    for folder in [BASE/'RECEIPTS'/'PRIMARY',BASE/'RECEIPTS'/'CONFIRMATION']+[OUT/name/'RECEIPTS' for name in DEST.values()]:
        if folder.exists():
            for receipt_path in folder.rglob('*.json'):
                row=read(receipt_path)
                if row.get('status') not in {'COMPLETED'}:
                    failures.append({'receipt_path':str(receipt_path.relative_to(ROOT)),
                                     'family_id':row.get('family_id'),'candidate_id':row.get('candidate_id'),
                                     'status':row.get('status'),'reason':row.get('failure_reason') or row.get('reason'),
                                     'censored':row.get('status')!='NOT_APPLICABLE'})
    failures.sort(key=lambda x:x['receipt_path'])
    failure_path=OUT/'PHASE2B_FAILURES.jsonl'
    failure_tmp=failure_path.with_suffix('.tmp')
    failure_tmp.write_text(''.join(json.dumps(row,sort_keys=True)+'\n' for row in failures))
    os.replace(failure_tmp,failure_path)
    atomic_write(OUT/'PHASE2B_QC_REPORT.json',result)
    lines=['# Phase 2B empirical warehouse','',f'**Status:** {status}','','The sealed Phase 0 and Phase 1 authorities and 184-family development manifest were reverified.','',
           f"Primary supervised: {primary['receipt_count']}/{primary['expected_cells']} cells; {primary['successful_oof_evaluations']} complete OOF evaluations.",
           f"Confirmation: {confirmation['receipt_count']}/{confirmation['expected_cells']} cells; {confirmation['ineligible_family_count']} families cannot meet the eight-candidate threshold.",
           f"Profiles: {profile_families}/184 families. Landmarkers: {landmark_families}/184 families.",'',
           'The initial cost projection is retained; `PHASE2B_COST_PROJECTION_REVISION.json` records the slower observed large-family cells and the two-worker policy.','',
           '## Unsupervised tracks','']
    for task,row in unsup.items():lines.append(f"- {task}: {row['receipt_count']}/{row['expected_cells']} cells on {row['selected_families']} suitable families")
    lines+=['','## Sealed clustering modes','',
            f'The sealed 18-candidate clustering universe contains {known_k} KNOWN_K candidates. This gap is reported; no candidates or hyperparameters were added.','',
            '## Gate','',
            'Human review is required before Phase 3. No selector or ranker training has been run.']
    (OUT/'PHASE2B_REPORT.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps(result,sort_keys=True))
    return result


if __name__=='__main__':qc()
