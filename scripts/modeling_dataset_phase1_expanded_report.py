"""Validate Phase-1 track evidence and write the human-review stop report."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
from modeling_dataset_phase1 import PHASE0,PHASE1,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_supervised_analyze import collect as supervised_collect
from modeling_dataset_phase1_unsupervised_analyze import collect as unsupervised_collect

UNSUP=PHASE1/'unsupervised'
TRACKS=('clustering','anomaly_detection','dimensionality_reduction')


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def receipts(folder):
    return [read(path) for path in sorted(folder.glob('*/*.json'))]


def report():
    verify_phase0()
    supervised,pilot,plan,_=supervised_collect()
    if len(supervised)!=3106:
        raise ValueError('Supervised receipt count incomplete')
    supervised_status=Counter(row['status'] for row in supervised)
    summary=read(UNSUP/'PHASE1_UNSUPERVISED_EXECUTION_SUMMARY.json')
    if {task:summary[task]['all_exploratory_evaluations'] for task in TRACKS}!={
            'clustering':1900,'anomaly_detection':400,'dimensionality_reduction':1600}:
        raise ValueError('Unsupervised analysis incomplete')
    protected={row['alias_cluster_id'] for row in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    family_sets=[{row['alias_cluster_id'] for row in pilot['families']}]
    all_unsupervised=[]
    for task in TRACKS:
        rows,manifest,_=unsupervised_collect(task)
        all_unsupervised.extend(rows)
        family_sets.append({row['alias_cluster_id'] for row in manifest['families']})
    if any(protected & families for families in family_sets):
        raise ValueError('Protected family consumed')
    adaptive=receipts(UNSUP/'clustering/unknown_k_adaptive/results')
    if len(adaptive)!=300 or any(row['evaluation_labels_seen_by_worker'] is not False for row in adaptive):
        raise ValueError('Adaptive unknown-k custody/count violation')
    if any(row['worker_received_evaluation_labels'] is not False for task in TRACKS
           for row in receipts(UNSUP/task/'results')):
        raise ValueError('Unsupervised worker saw evaluation labels')
    unsup_results=[row for task in TRACKS for row in receipts(UNSUP/task/'results')]+adaptive
    if len(unsup_results)!=3900:
        raise ValueError('Unsupervised receipt count incomplete')
    sup_results=receipts(PHASE1/'supervised/results')
    if len(sup_results)!=3106:
        raise ValueError('Supervised result files incomplete')
    characterization=jsonl(PHASE1/'supervised/PHASE1_COST_CHARACTERIZATION_RESULTS.jsonl')
    original_smoke=jsonl(PHASE1/'PHASE1_EMPIRICAL_RESULTS.jsonl')
    unsup_smoke=[row for task in TRACKS for row in receipts(UNSUP/task/'cost_smoke')]
    archive=[read(path) for path in sorted((UNSUP/'repair_archive_2026_10_05').glob('**/results/*/*.json'))]
    all_records=sup_results+unsup_results+characterization+original_smoke+unsup_smoke+archive
    slot_seconds=sum(row.get('elapsed_seconds',0) or 0 for row in all_records)
    pilot_seconds=sum(row.get('elapsed_seconds',0) or 0 for row in sup_results+unsup_results)
    fits=(sum(row.get('physical_fits_completed',0) for row in supervised)
          +sum(row.get('folds_fitted',0) for row in unsup_results)
          +sum(row.get('physical_fits_attempted',0) for row in adaptive)
          +sum(row.get('folds_started',0) for row in characterization+original_smoke)
          +sum(row.get('folds_fitted',0) for row in unsup_smoke+archive))
    proposals={}
    for task,path in {
        'supervised_classification':PHASE1/'supervised/classification/PROPOSED_CANDIDATE_UNIVERSE.json',
        'supervised_regression':PHASE1/'supervised/regression/PROPOSED_CANDIDATE_UNIVERSE.json',
        **{task:UNSUP/task/'PROPOSED_CANDIDATE_UNIVERSE.json' for task in TRACKS},
    }.items():
        doc=read(path)
        if doc['status']!='PROPOSED_FOR_HUMAN_REVIEW' or not doc['not_sealed']:
            raise ValueError('Proposal review status mismatch:'+task)
        proposals[task]={'candidate_count':doc['candidate_count'],'sha256':digest(path.read_bytes()),
                         'path':str(path.relative_to(ROOT))}
    failed_families=sorted({row['dataset_id'] for row in supervised if row['status']=='FAILED'})
    if failed_families!=['openml:46918','openml:46960']:
        raise ValueError('Unexpected supervised failure family')
    if any(row['status'] in {'FAILED','TIMEOUT','MEMORY_LIMIT'} for row in unsup_results):
        raise ValueError('Unsupervised final failure or timeout')
    cost_timeouts=sum(row['status'] in {'TIMEOUT','TIMEOUT_EXCEEDED'} for row in characterization)
    pilot_timeouts=supervised_status['TIMEOUT']
    status={
        'STEP_ID':'VIXANA_V6_MODELING_DATASET_V2_PHASE1_EXPAND_SUPERVISED_AND_UNSUPERVISED',
        'SUPERVISED_PILOT_STATUS':'COMPLETE_WITH_RECORDED_SCHEMA_FAILURES_AND_TIMEOUTS',
        'SUPERVISED_EXPLORATORY_CONFIGS':250,
        'SUPERVISED_EXECUTED_CONFIGS':plan['count'],
        'SUPERVISED_COMPLETE_EVALUATIONS':supervised_status['COMPLETED'],
        'SUPERVISED_PROPOSED_FINAL_CONFIGS':sum(proposals[task]['candidate_count'] for task in ('supervised_classification','supervised_regression')),
        'SUPERVISED_CLASSIFICATION_PROPOSED_CONFIGS':proposals['supervised_classification']['candidate_count'],
        'SUPERVISED_REGRESSION_PROPOSED_CONFIGS':proposals['supervised_regression']['candidate_count'],
        'SUPERVISED_STATUS_COUNTS':dict(supervised_status),
        'SUPERVISED_FAILED_FAMILIES':failed_families,
        'CLUSTERING_DATASETS':20,
        'CLUSTERING_EXPLORATORY_CONFIGS':95,
        'CLUSTERING_UNKNOWN_K_SCORED_CONFIGS':35,
        'CLUSTERING_FIXED_K_EXPLORATORY_CONFIGS':60,
        'CLUSTERING_PROPOSED_FINAL_CONFIGS':proposals['clustering']['candidate_count'],
        'ANOMALY_DATASETS':5,
        'ANOMALY_EXPLORATORY_CONFIGS':80,
        'ANOMALY_PROPOSED_FINAL_CONFIGS':proposals['anomaly_detection']['candidate_count'],
        'DIM_REDUCTION_DATASETS':20,
        'DIM_REDUCTION_EXPLORATORY_CONFIGS':80,
        'DIM_REDUCTION_PROPOSED_FINAL_CONFIGS':proposals['dimensionality_reduction']['candidate_count'],
        'CPU_CORE_HOURS':round(slot_seconds/3600,3),
        'CPU_PILOT_CORE_HOURS':round(pilot_seconds/3600,3),
        'CPU_CORE_HOURS_METHOD':'Sum of recorded one-CPU-worker candidate elapsed time, including pilot, cost characterization, smoke and superseded repair receipts. It is a worker-slot estimate, not process CPU accounting; interrupted work is not recorded.',
        'GPU_HOURS':0,
        'GPU_ACCELERATED_FITS':0,
        'CPU_ONLY_FITS':fits,
        'CPU_ONLY_FITS_METHOD':'Recorded completed or attempted physical fits across final pilot, smoke, characterization and archived repair receipts; unreceipted interrupted work is excluded.',
        'FAILED_FITS':supervised_status['FAILED'],
        'FAILED_FITS_METHOD':'Final pilot candidate evaluations rejected by Vixana preprocessing schema validation before model fitting.',
        'SUPERSEDED_DEBUG_FAILURE_RECEIPTS':sum(row['status']=='FAILED' for row in archive),
        'TIMEOUTS':pilot_timeouts+cost_timeouts,
        'PILOT_TIMEOUTS':pilot_timeouts,
        'COST_CHARACTERIZATION_TIMEOUTS':cost_timeouts,
        'CONFIRMATORY_FAMILIES_CONSUMED':0,
        'SUPERVISED_UNSUPERVISED_LABEL_MIXING':'NO',
        'UNSUPERVISED_EVALUATION_LABEL_LEAKAGE':'NO',
        'PHASE0_ARTIFACTS_MODIFIED':'NO',
        'PHASE0_SEAL_SHA256':digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),
        'LLM_TRAINING_EXECUTED':'NO',
        'PROPOSALS':proposals,
        'NEXT_STEP':'HUMAN_REVIEW_OF_ALL_PROPOSED_CANDIDATE_UNIVERSES',
        'STOP_MARKER':'READY_FOR_HUMAN_REVIEW',
    }
    (PHASE1/'PHASE1_EXPANDED_STATUS.json').write_bytes(encoded(status))
    return status


if __name__=='__main__':
    print(json.dumps(report(),sort_keys=True))
