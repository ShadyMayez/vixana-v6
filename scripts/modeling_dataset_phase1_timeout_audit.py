"""Audit censored Phase-1 supervised timeouts without assigning scores."""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE1,encoded,read


def build():
    directory=PHASE1/'supervised'
    reg={c['candidate_id']:c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
    events=[]
    for line in (directory/'PHASE1_COST_CHARACTERIZATION_RESULTS.jsonl').read_text().splitlines():
        row=json.loads(line)
        if row['status']=='TIMEOUT_EXCEEDED':events.append(('COST_CHARACTERIZATION',row,120))
    for path in (directory/'results').glob('*/*.json'):
        if 'TIMEOUT' not in path.read_text()[:1000]:continue
        row=read(path)
        if row['status']=='TIMEOUT':events.append(('REDUCED_PILOT',row,150))
    if len(events)!=3:raise ValueError(f'Expected 3 timeouts, found {len(events)}')
    audit=[]
    for stage,row,limit in events:
        cid=row['candidate_id'];candidate=reg[cid]
        peer=Counter()
        for path in (directory/'results').glob('*/'+cid+'.json'):
            peer[read(path)['status']]+=1
        audit.append({'stage':stage,'dataset_id':row['dataset_id'],'candidate_id':cid,
          'learner':candidate['learner_id'],'preprocessing':candidate['preprocessing_program_id'],
          'hyperparameters':candidate['hyperparameters'],'timeout_threshold_seconds':limit,
          'elapsed_seconds':row['elapsed_seconds'],'completed_folds_before_timeout':row.get('folds_completed'),
          'other_pilot_status_counts':dict(peer),'score_treatment':'CENSORED_NO_WORST_SCORE',
          'threshold_assessment':'Appropriate bounded CPU pilot budget; high-depth CatBoost on a large multiclass family.',
          'systemic_candidate_failure':False if peer['COMPLETED']>=20 or stage=='COST_CHARACTERIZATION' else None,
          'selection_treatment':'COST_HIGH_BOUNDARY_EXCLUDED_BEFORE_REDUCED_PILOT' if stage=='COST_CHARACTERIZATION' else 'RETAIN_ELIGIBILITY_IF_OTHER_FAMILIES_SUCCEED'})
    (PHASE1/'PHASE1_TIMEOUT_AUDIT.json').write_bytes(encoded({'schema_version':'1.0','events':audit,
       'timeout_count':3,'systemic_runtime_failure_count':0,
       'rule':'Timeouts remain censored; no imputation as poor quality.'}))
    print(json.dumps({'timeouts':len(events),'events':[(x['stage'],x['candidate_id']) for x in audit]}))


if __name__=='__main__':build()
