"""Materialize and validate the dense supervised warehouse and confirmation pass."""
from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase2a_discover import OUT,atomic_write
from modeling_dataset_phase2b_preflight import authority,sha
from modeling_dataset_phase2b_supervised import BASE,fold_document,validate_summary,execute_family,atomic_parquet
from modeling_dataset_phase1 import read


def candidate_rows(families,universes,repetition='PRIMARY'):
    rows=[];missing=[]
    for family in families:
        candidates=universes['regression' if family['task_type']=='REGRESSION' else 'classification']['candidate_configs']
        for candidate in candidates:
            path=BASE/'RECEIPTS'/repetition/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
            if not path.exists():
                missing.append((family['dataset_id'],candidate['candidate_id']))
                continue
            row=read(path)
            if (row['family_id'],row['candidate_id'],row['source_data_sha256'])!=(family['family_id'],candidate['candidate_id'],family['data_sha256']):
                raise ValueError('Warehouse receipt identity drift')
            rows.append(row)
    return rows,missing


class ConfirmationIneligible(ValueError):
    def __init__(self,family,completed,status_counts):
        self.family=family
        self.completed=completed
        self.status_counts=dict(status_counts)
        super().__init__(f"Fewer than eight completed primary candidates: {family['dataset_id']}")

    def as_dict(self):
        return {'dataset_id':self.family['dataset_id'],'family_id':self.family['family_id'],
                'status':'CONFIRMATION_INELIGIBLE','required_completed_primary_candidates':8,
                'completed_primary_candidates':self.completed,
                'primary_status_counts':self.status_counts,
                'reason':'Fewer than eight completed primary candidates'}


def record_confirmation_exclusion(error):
    entry=error.as_dict()
    atomic_write(BASE/'CONFIRMATION_EXCLUSIONS'/
                 (entry['dataset_id'].replace(':','_')+'.json'),entry)
    return entry


def primary_matrix(strict=True):
    families,universes=authority()
    rows,missing=candidate_rows(families,universes)
    if strict and missing:
        raise ValueError(f'{len(missing)} primary cells have no receipt')
    frame=pd.DataFrame(rows)
    if not frame.empty:
        atomic_parquet(BASE/'EMPIRICAL_RESULTS.parquet',frame.drop(columns=['fold_receipts'],errors='ignore'))
        matrix=frame.pivot(index='family_id',columns='candidate_id',values='canonical_loss') if 'canonical_loss' in frame else pd.DataFrame()
        atomic_parquet(BASE/'PERFORMANCE_MATRIX.parquet',matrix.reset_index())
    return {'expected_cells':5408,'recorded_cells':len(rows),'missing_cells':len(missing),
            'status_counts':dict(Counter(x['status'] for x in rows)),
            'complete_oof_evaluations':sum(x['status']=='COMPLETED' for x in rows),
            'physical_fits':sum(x.get('physical_fits',0) for x in rows)}


def confirmation_selection(family,universe):
    rows=[];statuses=Counter()
    for candidate in universe['candidate_configs']:
        path=BASE/'RECEIPTS'/'PRIMARY'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
        if not path.exists():
            raise ValueError('Primary matrix incomplete for family: '+family['dataset_id'])
        row=read(path)
        statuses[row['status']]+=1
        if row['status']=='COMPLETED':
            rows.append((float(row['canonical_loss']),candidate['candidate_id'],candidate))
    if len(rows)<8:
        raise ConfirmationIneligible(family,len(rows),statuses)
    rows.sort(key=lambda x:(x[0],x[1]))
    return [x[2] for x in rows[:8]]


def run_confirmation(max_families=None,shard_index=0,shard_count=1):
    families,universes=authority()
    primary_rows,primary_missing=candidate_rows(families,universes,'PRIMARY')
    if primary_missing:raise ValueError(f'{len(primary_missing)} primary cells missing')
    status={'recorded_cells':len(primary_rows)}
    if shard_count<1 or not 0<=shard_index<shard_count:raise ValueError('Invalid confirmation shard')
    processed=0;excluded=[]
    for family_index,family in enumerate(families[:max_families]):
        if family_index%shard_count!=shard_index:continue
        universe=universes['regression' if family['task_type']=='REGRESSION' else 'classification']
        try:selected=confirmation_selection(family,universe)
        except ConfirmationIneligible as exc:
            excluded.append(record_confirmation_exclusion(exc))
            print(json.dumps({'confirmation_skipped':excluded[-1]},sort_keys=True),flush=True)
            continue
        execute_family(family,selected,'CONFIRMATION')
        processed+=1
    print(json.dumps({'primary':status,'families_confirmation_attempted':processed,
                      'families_confirmation_ineligible':len(excluded)},sort_keys=True),flush=True)


def aggregate_confirmation(strict=True):
    families,universes=authority()
    rows=[];missing=[];excluded=[];eligible_expected=0
    for family in families:
        universe=universes['regression' if family['task_type']=='REGRESSION' else 'classification']
        try:selected=confirmation_selection(family,universe)
        except ConfirmationIneligible as exc:
            excluded.append(record_confirmation_exclusion(exc))
            continue
        eligible_expected+=len(selected)
        for candidate in selected:
            path=BASE/'RECEIPTS'/'CONFIRMATION'/family['dataset_id'].replace(':','_')/(candidate['candidate_id']+'.json')
            if path.exists():rows.append(read(path))
            else:missing.append((family['dataset_id'],candidate['candidate_id']))
    if strict and missing:raise ValueError(f'{len(missing)} eligible confirmation cells missing')
    if rows:
        atomic_parquet(BASE/'CONFIRMATION_RESULTS.parquet',pd.DataFrame(rows).drop(columns=['fold_receipts'],errors='ignore'))
    atomic_write(BASE/'CONFIRMATION_EXCLUSIONS.json',{
        'schema_version':'1.0','required_candidates_per_family':8,
        'excluded_family_count':len(excluded),'excluded_confirmation_slots':8*len(excluded),
        'families':excluded})
    return {'expected_confirmation_cells':1472,'recorded_confirmation_cells':len(rows),
            'eligible_confirmation_cells':eligible_expected,
            'missing_confirmation_cells':len(missing),
            'ineligible_family_count':len(excluded),'ineligible_confirmation_slots':8*len(excluded),
            'ineligible_families':excluded,'status_counts':dict(Counter(x['status'] for x in rows)),
            'confirmation_physical_fits':sum(x.get('physical_fits',0) for x in rows)}


if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else 'primary_partial'
    if action=='primary_partial':print(json.dumps(primary_matrix(strict=False)))
    elif action=='primary_strict':print(json.dumps(primary_matrix(strict=True)))
    elif action=='confirm':run_confirmation(
        int(sys.argv[2]) if len(sys.argv)>2 and sys.argv[2]!='all' else None,
        int(sys.argv[3]) if len(sys.argv)>3 else 0,
        int(sys.argv[4]) if len(sys.argv)>4 else 1)
    elif action=='confirmation_partial':print(json.dumps(aggregate_confirmation(strict=False)))
    elif action=='confirmation_strict':print(json.dumps(aggregate_confirmation(strict=True)))
    else:raise SystemExit('primary_partial|primary_strict|confirm|confirmation_partial|confirmation_strict')
