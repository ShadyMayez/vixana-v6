"""Acquire only two sealed development representatives for anomaly remediation."""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
import numpy as np
import pandas as pd
from sklearn.datasets import fetch_openml
from modeling_dataset_phase1 import PHASE0,PHASE1,SEED,digest,encoded,read,verify_phase0

IDS=(41150,42477)
OUT=PHASE1/'unsupervised/inputs'


def clean(value):
    if pd.isna(value):return None
    if isinstance(value,np.generic):value=value.item()
    if isinstance(value,(bool,int,float,str)):return value
    return str(value)


def acquire(dataset_id):
    verify_phase0()
    registry=read(PHASE0/'DATASET_REGISTRY.json')
    did=f'openml:{dataset_id}'
    if did not in registry['development_pool_representative_ids']:
        raise ValueError('Not a Phase-0 development representative')
    record=next(row for row in registry['datasets'] if row['canonical_dataset_id']==did)
    protected={row['alias_cluster_id'] for row in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    if record['alias_cluster_id'] in protected or record['license_status']!='EXPLICIT_UPSTREAM_DECLARATION':
        raise ValueError('Protected or rights-ineligible source')
    output=OUT/f'openml_{dataset_id}_anomaly.json'
    if output.exists():
        payload=read(output)
        if payload['source_dataset_id']!=did or payload['source_alias_cluster_id']!=record['alias_cluster_id']:
            raise ValueError('Existing materialization identity drift')
        return {'dataset_id':did,'data_sha256':digest(output.read_bytes()),'rows':len(payload['targets']),'cached':True}
    fetched=fetch_openml(data_id=dataset_id,as_frame=True,parser='auto',cache=True)
    features=fetched.data
    target=fetched.target
    if len(features)!=len(target) or len(features)!=record['rows']:
        raise ValueError('OpenML source row count drift')
    indices=np.sort(np.random.default_rng(SEED).choice(len(features),min(2000,len(features)),replace=False))
    selected=features.iloc[indices].reset_index(drop=True)
    labels=target.iloc[indices].reset_index(drop=True)
    numeric=[];categorical=[];data={}
    for i,column in enumerate(selected.columns):
        name=f'feature_{i}'
        series=selected[column]
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            numeric.append(name)
        else:
            categorical.append(name)
        data[name]=[clean(value) for value in series.tolist()]
    payload={'source_dataset_id':did,'source_alias_cluster_id':record['alias_cluster_id'],
             'source_url':record['source_url'],'source_license_status':record['license_status'],
             'source_rows':len(features),'source_row_indices':indices.tolist(),
             'source_feature_names':[str(column) for column in selected.columns],
             'data':data,'targets':[str(value) for value in labels.tolist()],
             'numeric_columns':numeric,'categorical_columns':categorical,
             'task_type':record['task_type'],'selection_rule':'Seeded uniform row sample independent of labels; at most 2000 rows.',
             'seed':SEED}
    if len(data)!=record['columns']-1:
        raise ValueError('OpenML feature/target column count drift')
    OUT.mkdir(parents=True,exist_ok=True)
    output.write_bytes(encoded(payload))
    return {'dataset_id':did,'data_sha256':digest(output.read_bytes()),'rows':len(indices),'cached':False}


if __name__=='__main__':
    if len(sys.argv)!=2 or int(sys.argv[1]) not in IDS:
        raise SystemExit('Usage: modeling_dataset_phase1_remediation_acquire.py 41150|42477')
    print(json.dumps(acquire(int(sys.argv[1])),sort_keys=True))
