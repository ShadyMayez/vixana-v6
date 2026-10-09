"""Checkpointed raw-data validation for Phase 2A development families."""
from __future__ import annotations

from collections import Counter
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import numpy as np
import pandas as pd
from modeling_dataset_phase1 import digest,encoded,read,verify_phase0
from modeling_dataset_phase2a_discover import OUT,PHASE1_SHA,atomic_write

SEED=62052
MAX_ROWS=20_000
MAX_DOWNLOAD_BYTES=100_000_000
CACHE_ROOTS=[ROOT/'artifacts/llm_finetune'/name for name in (
    'foundation_5_10b','foundation_5_10b_development','foundation_5_10b_rights_preflight',
    'foundation_5_10b_full_preflight','foundation_5_10b_scout')]


def file_sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def download(url,path):
    if path.exists():return
    if not url.startswith(('https://data.openml.org/','https://openml.org/',
                            'https://www.openml.org/','https://archive.ics.uci.edu/')):
        raise ValueError('Unapproved raw-data host')
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.partial')
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'Vixana-Phase2A-Raw/1.0'})
        with urllib.request.urlopen(req,timeout=60) as response,temp.open('wb') as out:
            count=0
            while block:=response.read(1024*1024):
                count+=len(block)
                if count>MAX_DOWNLOAD_BYTES:raise ValueError('SOURCE_DOWNLOAD_EXCEEDS_100MB')
                out.write(block)
        temp.replace(path)
    finally:temp.unlink(missing_ok=True)


def openml_frame(family):
    did=family['dataset_id'].split(':')[1]
    path=OUT/'raw/openml'/f'{did}.parquet'
    if not path.exists():
        for root in CACHE_ROOTS:
            prior=root/'raw'/f'{did}.parquet'
            if prior.exists():
                path.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(prior,path)
                break
    desc_path=OUT/'inputs/openml_full_descriptions'/f'{did}.json'
    if not desc_path.exists():
        url=f'https://www.openml.org/api/v1/json/data/{did}'
        req=urllib.request.Request(url,headers={'User-Agent':'Vixana-Phase2A-Raw-Identity/1.0'})
        with urllib.request.urlopen(req,timeout=30) as response:raw=response.read()
        desc=json.loads(raw)['data_set_description']
        if str(desc['id'])!=did:raise ValueError('OPENML_DESCRIPTION_IDENTITY_DRIFT')
        atomic_write(desc_path,{'dataset_id':family['dataset_id'],'source_url':url,
            'raw_response_sha256':hashlib.sha256(raw).hexdigest(),
            'metadata':{k:desc.get(k) for k in ('id','name','licence','default_target_attribute',
                'ignore_attribute','row_id_attribute','parquet_url','original_data_url','md5_checksum')},
            'public_model_outcomes_inspected':False})
    desc=read(desc_path)['metadata']
    if desc['default_target_attribute']!=family['target_column']:
        raise ValueError('OPENML_TARGET_IDENTITY_DRIFT')
    if not path.exists():
        if not desc.get('parquet_url'):raise ValueError('NO_OPENML_PARQUET_URL')
        download(desc['parquet_url'],path)
    frame=pd.read_parquet(path)
    ignored=[x.strip() for x in str(desc.get('ignore_attribute') or '').split(',') if x.strip()]
    if desc.get('row_id_attribute'):ignored.append(desc['row_id_attribute'])
    return frame,path,ignored


def uci_frame(family):
    did=family['dataset_id'].split(':')[1]
    source=ROOT/'artifacts/modeling_dataset_v2/phase0/inputs'/f'uci_{did}_identity.json'
    metadata=read(source)['metadata']
    url=metadata.get('data_url')
    if not url:raise ValueError('NO_UCI_DATA_URL')
    suffix='.csv' if url.lower().endswith('.csv') else '.zip' if url.lower().endswith('.zip') else '.bin'
    path=OUT/'raw/uci'/f'{did}{suffix}'
    download(url,path)
    if suffix=='.csv':frame=pd.read_csv(path,low_memory=False)
    elif suffix=='.zip':
        with zipfile.ZipFile(path) as archive:
            candidates=[n for n in archive.namelist() if n.lower().endswith('.csv') and not n.startswith('__MACOSX')]
            if len(candidates)!=1:raise ValueError('UCI_ARCHIVE_CSV_AMBIGUOUS')
            frame=pd.read_csv(io.BytesIO(archive.read(candidates[0])),low_memory=False)
    else:raise ValueError('UCI_DATA_FORMAT_UNSUPPORTED')
    ignored=metadata.get('index_col') or []
    if isinstance(ignored,str):ignored=[ignored]
    return frame,path,ignored


def normalize(family,frame,ignored,*,allow_high_cardinality=frozenset(),
              minimum_class_count=5,max_classes=30,minimum_regression_values=10):
    target=family['target_column']
    if target not in frame.columns:
        matches=[c for c in frame.columns if str(c).lower()==str(target).lower()]
        if len(matches)!=1:raise ValueError('TARGET_COLUMN_NOT_FOUND')
        target=matches[0]
    if frame.columns.duplicated().any():raise ValueError('DUPLICATE_SOURCE_COLUMNS')
    raw_rows=len(frame)
    valid=np.flatnonzero(frame[target].notna().to_numpy())
    valid_count=len(valid)
    if len(valid)<50:raise ValueError('TOO_FEW_VALID_TARGET_ROWS')
    if len(valid)>MAX_ROWS:
        rng=np.random.default_rng(SEED)
        valid=np.sort(rng.choice(valid,MAX_ROWS,replace=False))
    frame=frame.iloc[valid].reset_index(drop=True)
    y=frame[target]
    drop=[target]+[c for c in ignored if c in frame and c!=target]
    x=frame.drop(columns=drop)
    if not 2<=len(x.columns)<=1000:raise ValueError('FEATURE_COUNT_OUTSIDE_SCOPE')
    task=family['task_type']
    if task=='CLASSIFICATION_UNRESOLVED':task='BINARY' if y.nunique()==2 else 'MULTICLASS'
    if task in {'BINARY','MULTICLASS'}:
        labels=y.astype(str)
        counts=labels.value_counts()
        if (len(counts)!=2 if task=='BINARY' else not 3<=len(counts)<=max_classes):
            raise ValueError('CLASS_COUNT_CONTRADICTS_TASK')
        if int(counts.min())<minimum_class_count:raise ValueError('CLASS_TOO_RARE_FOR_FIVE_FOLDS')
        targets=labels.tolist();class_counts={str(k):int(v) for k,v in counts.items()}
    elif task=='REGRESSION':
        values=pd.to_numeric(y,errors='coerce').to_numpy(dtype=float)
        if not np.isfinite(values).all() or len(np.unique(values))<minimum_regression_values:
            raise ValueError('REGRESSION_TARGET_INVALID')
        targets=values.tolist();class_counts=None
    else:raise ValueError('TASK_UNRESOLVED')
    data={};numeric=[];categorical=[]
    for i,col in enumerate(x.columns):
        key=f'feature_{i}'
        series=x[col]
        if pd.api.types.is_numeric_dtype(series.dtype) and not isinstance(series.dtype,pd.CategoricalDtype):
            numeric.append(key)
            arr=pd.to_numeric(series,errors='coerce').to_numpy(dtype=float)
            data[key]=[float(v) if math.isfinite(v) else None for v in arr]
        else:
            values=[None if pd.isna(v) else str(v) for v in series]
            distinct=len(set(v for v in values if v is not None))
            if distinct>min(2000,len(values)*.8) and col not in allow_high_cardinality:
                raise ValueError('HIGH_CARDINALITY_TEXT_OR_IDENTIFIER')
            categorical.append(key);data[key]=values
    if not data or all(len(set(str(v) for v in values if v is not None))<2 for values in data.values()):
        raise ValueError('NO_VARYING_FEATURES')
    payload={'schema_version':'1.0','source_dataset_id':family['dataset_id'],
        'source_family_id':family['family_id'],'data':data,'targets':targets,
        'task_type':task,'numeric_columns':numeric,'categorical_columns':categorical,
        'source_row_indices':[int(i) for i in valid],
        'sampling_policy':'All valid-target rows up to 20,000; deterministic feature-independent uniform sample without replacement, seed 62052.',
        'target_values_used_for_sampling':False}
    return payload,{'source_rows':raw_rows,'valid_target_rows':valid_count,
                    'materialized_rows':len(frame),'features':len(data),
                    'numeric_features':len(numeric),'categorical_features':len(categorical),
                    'class_counts':class_counts,'missing_feature_fraction':sum(v is None for col in data.values() for v in col)/(len(frame)*len(data))}


def materialize_one(family):
    did=family['dataset_id'].replace(':','_')
    receipt_path=OUT/'materialization_receipts'/f'{did}.json'
    if receipt_path.exists():
        old=read(receipt_path)
        if old['status']=='CERTIFIED':
            p=ROOT/old['data_path']
            if not p.exists() or file_sha(p)!=old['data_sha256']:
                raise ValueError('Certified payload drift: '+family['dataset_id'])
        return old
    start=time.monotonic()
    try:
        if family['license_status']!='APPROVED':raise ValueError('LICENSE_NOT_APPROVED')
        if family['source']=='OpenML':frame,raw_path,ignored=openml_frame(family)
        elif family['source']=='UCI':frame,raw_path,ignored=uci_frame(family)
        else:raise ValueError('SOURCE_UNSUPPORTED')
        payload,profile=normalize(family,frame,ignored)
        data_path=OUT/'datasets'/f'{did}.json'
        atomic_write(data_path,payload)
        result={'status':'CERTIFIED','dataset_id':family['dataset_id'],'family_id':family['family_id'],
                'task_type':payload['task_type'],'data_path':str(data_path.relative_to(ROOT)),
                'data_sha256':file_sha(data_path),'raw_path':str(raw_path.relative_to(ROOT)),
                'raw_sha256':file_sha(raw_path),'source_metadata_sha256':family.get('metadata_sha256'),
                'license':family['license'],'license_source':family['license_source'],
                'sampling_seed':SEED,'maximum_rows':MAX_ROWS,'elapsed_seconds':round(time.monotonic()-start,3),
                **profile}
    except Exception as exc:
        result={'status':'QUARANTINED','dataset_id':family['dataset_id'],
                'family_id':family['family_id'],'error_class':type(exc).__name__,
                'reason':str(exc)[:300],'elapsed_seconds':round(time.monotonic()-start,3)}
    atomic_write(receipt_path,result)
    return result


def run(limit=None,shard_index=0,shard_count=1):
    verify_phase0()
    phase1=ROOT/'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json'
    if digest(phase1.read_bytes())!=PHASE1_SHA:raise ValueError('Phase-1 seal changed')
    doc=read(OUT/'PHASE2A_METADATA_QUALIFIED.json')
    families=doc['families'] if limit is None else doc['families'][:limit]
    if not 0<=shard_index<shard_count:raise ValueError('Invalid materialization shard')
    families=[family for i,family in enumerate(families) if i%shard_count==shard_index]
    counts=Counter()
    for i,family in enumerate(families,1):
        row=materialize_one(family);counts[row['status']]+=1
        if i%10==0 or i==len(families):
            print(json.dumps({'processed':i,'total':len(families),'counts':dict(counts),
                'last':family['dataset_id']},sort_keys=True),flush=True)
    return counts


if __name__=='__main__':
    if len(sys.argv)==1:run()
    elif len(sys.argv)==2:run(int(sys.argv[1]))
    elif len(sys.argv)==3:run(shard_index=int(sys.argv[1]),shard_count=int(sys.argv[2]))
    else:raise SystemExit('Usage: phase2a_materialize.py [limit | shard_index shard_count]')
