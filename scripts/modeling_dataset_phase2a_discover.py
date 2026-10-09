"""Phase 2A OpenML identity and license metadata discovery only.

The protected reserve is filtered using sealed Phase-0 metadata. This module
never requests raw protected rows or OpenML model-result endpoints.
"""
from __future__ import annotations

from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,SEAL_SHA,digest,encoded,read,verify_phase0

OUT=ROOT/'artifacts/modeling_dataset_v2/phase2'
PHASE1_SHA='6d6e007696cb63ce80116aa3a774a19b2c9c4a3acee022d50c1395a731415635'
EXPOSURES={'HISTORICAL_STAGE3_TRAINING','CONSUMED_DIAGNOSTIC','PRIOR_VIXANA_DEVELOPMENT','STAGE2_OUTCOME_ACQUISITION'}
TASK_LIMITS={'BINARY':400,'MULTICLASS':600,'REGRESSION':400}
FIELDS=('id','name','version','licence','default_target_attribute','row_id_attribute',
        'ignore_attribute','status','md5_checksum','original_data_url','url','citation','paper_url')


def atomic_write(path:Path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(encoded(obj))
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def partition(record):
    rows=record['rows'];width=record['feature_count']
    return (min(3,int(math.log10(rows))),min(2,int(math.log10(width))))


def shortlist():
    verify_phase0()
    phase1=ROOT/'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json'
    if digest(phase1.read_bytes())!=PHASE1_SHA:raise ValueError('Phase-1 seal changed')
    registry_doc=read(PHASE0/'DATASET_REGISTRY.json')
    registry=registry_doc['datasets']
    by_id={r['canonical_dataset_id']:r for r in registry}
    reserve={f['alias_cluster_id'] for f in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed={r['alias_cluster_id'] for r in registry if set(r.get('exposures',[]))&EXPOSURES}
    unresolved={by_id[edge[key]]['alias_cluster_id'] for edge in read(PHASE0/'CONTAMINATION_REGISTRY.json')['edges']
                if edge['relationship']=='UNRESOLVED' for key in ('dataset_A','dataset_B')}
    blocked=reserve|exposed|unresolved|set(registry_doc['development_pool_cluster_ids'])
    groups=defaultdict(list)
    for rec in registry:
        if rec['source']!='OpenML' or rec['task_type'] not in TASK_LIMITS:continue
        if rec['alias_cluster_id'] in blocked:continue
        if rec['license_status'] in {'EXPLICIT_UPSTREAM_DECLARATION','VERIFIED_PRIMARY_SOURCE'}:continue
        if not (100<=(rec.get('rows') or 0)<=100000 and 2<=(rec.get('feature_count') or 0)<=300):continue
        groups[rec['task_type'],partition(rec)].append(rec)
    # Prefer newer uploads with more explicit rights, while cycling size/width
    # strata. One representative per frozen Phase-0 alias cluster.
    for group in groups.values():group.sort(key=lambda r:(-int(r['source_dataset_id']),r['canonical_dataset_id']))
    chosen={task:[] for task in TASK_LIMITS};seen=set()
    for task,limit in TASK_LIMITS.items():
        keys=sorted(k for k in groups if k[0]==task)
        while len(chosen[task])<limit and any(groups[k] for k in keys):
            for key in keys:
                while groups[key] and groups[key][0]['alias_cluster_id'] in seen:groups[key].pop(0)
                if not groups[key]:continue
                rec=groups[key].pop(0);seen.add(rec['alias_cluster_id'])
                chosen[task].append({'dataset_id':rec['canonical_dataset_id'],
                    'alias_cluster_id':rec['alias_cluster_id'],'task_type':task,
                    'name':rec['display_name'],'rows':rec['rows'],'features':rec['feature_count'],
                    'phase0_license_status':rec['license_status']})
                if len(chosen[task])>=limit:break
    result={'schema_version':'1.0','phase0_seal_sha256':SEAL_SHA,'phase1_seal_sha256':PHASE1_SHA,
      'selection':'Development-only frozen Phase-0 independent alias clusters; bounded row/width, cycle size strata, newest metadata first.',
      'limits':TASK_LIMITS,'candidate_counts':{k:len(v) for k,v in chosen.items()},
      'candidates':[x for task in TASK_LIMITS for x in chosen[task]],
      'excluded_cluster_counts':{'confirmatory':len(reserve),'exposed':len(exposed),'unresolved':len(unresolved)},
      'public_model_outcomes_inspected':False,'raw_data_downloaded':False}
    path=OUT/'DISCOVERY_SHORTLIST.json'
    if path.exists() and path.read_bytes()!=encoded(result):raise ValueError('Discovery shortlist drift')
    if not path.exists():atomic_write(path,result)
    return result


def fetch_one(candidate):
    did=candidate['dataset_id'].split(':',1)[1]
    path=OUT/'inputs/openml_descriptions'/f'{did}.json'
    if path.exists():
        old=read(path)
        if old['dataset_id']!=candidate['dataset_id']:raise ValueError('Cached identity drift')
        return {'dataset_id':candidate['dataset_id'],'status':'CACHED',
                'license':old['metadata'].get('licence')}
    url=f'https://www.openml.org/api/v1/json/data/{did}'
    for attempt in range(3):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Vixana-Phase2A-Metadata/1.0'})
            with urllib.request.urlopen(req,timeout=30) as response:raw=response.read()
            obj=json.loads(raw)['data_set_description']
            if str(obj['id'])!=did:raise ValueError('OpenML metadata identity mismatch')
            doc={'dataset_id':candidate['dataset_id'],'source_url':url,
                'raw_response_sha256':hashlib.sha256(raw).hexdigest(),
                'metadata':{key:obj.get(key) for key in FIELDS},
                'public_model_outcomes_inspected':False,'raw_data_downloaded':False}
            atomic_write(path,doc)
            return {'dataset_id':candidate['dataset_id'],'status':'ACQUIRED',
                    'license':obj.get('licence')}
        except (OSError,ValueError,KeyError,TypeError) as exc:
            if attempt==2:return {'dataset_id':candidate['dataset_id'],'status':'ERROR',
                                  'error_class':type(exc).__name__,'error':str(exc)[:200]}
            time.sleep(0.5*(attempt+1))
    raise AssertionError('Unreachable')


def acquire():
    design=shortlist();candidates=design['candidates']
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch_one,candidates))
    counts=Counter(r['status'] for r in results)
    licenses=Counter(str(r.get('license')) for r in results if r['status']!='ERROR')
    summary={'schema_version':'1.0','shortlist_sha256':digest((OUT/'DISCOVERY_SHORTLIST.json').read_bytes()),
             'counts':dict(counts),'licenses':dict(licenses),'results':results,
             'public_model_outcomes_inspected':False,'raw_data_downloaded':False}
    atomic_write(OUT/'PHASE2A_OPENML_METADATA_AUDIT.json',summary)
    print(json.dumps({'counts':dict(counts),'licenses':dict(licenses)},sort_keys=True),flush=True)


if __name__=='__main__':acquire()
