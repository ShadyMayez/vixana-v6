"""Versioned discovery and clean materialization for the 5.10B empirical corpus."""
from __future__ import annotations
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import time
import hashlib
from urllib.parse import urlsplit
import requests
import numpy as np
import pandas as pd
import pyarrow as pa
from .canonical import canonical_digest
from .corpus_acquisition_5_10 import acquire_one, family_key, sha_file, write_json
from .type_inference import infer_column_type

PILOT=Path('artifacts/llm_finetune/foundation_5_10')
DEV=Path('artifacts/llm_finetune/foundation_5_10b_development')
LICENSES={'CC0','CC0: Public Domain','CC BY 4.0','CC BY 3.0','CC BY 2.0','Public Domain','MIT License','MIT',
 'CCZero','CC0PublicDomain','Attribution 4.0 International (CC BY 4.0)','Attribution40InternationalCCBY40',
 'CC BY-SA 4.0','CC BY-SA 3.0'}
ALIASES={'spectfheart':'spectheart','statlogheart':'heartdisease','automobile':'autompg','autohorsefixed':'autompg','banknoteauthenticationuci':'banknote','banknoteauthentication':'banknote',
 'forestfirearea':'forestfires','calculateconcretestrength':'concretecompressivestrength',
 'bostonhousepricedata':'bostonhousing','housing':'bostonhousing',
 'indianliverpatientrecords':'indianliverpatient','indianliverpatientpatientrecordskfolds5folds':'indianliverpatient','ilpd':'indianliverpatient',
 'creditg':'germancredit','creditgerman':'germancredit',
 'polishbankruptcy5year':'polishcompaniesbankruptcy','autismscreening':'autismadultdata',
 'contraceptivemethodchoice':'cmcdata','carinfo':'laboratoriodatasetcar','hmeqdata':'hmeqp',
 'heartdiseaseprediction':'heartdisease','heartdiseasedatasetcomprehensive':'heartdisease',
 'mathstudents':'studentperformance','students':'studentperformance'}
EXCLUDE=re.compile(r'(?i)(bng|fri_|synthetic|artificial|random|autouniv|test|stock|weather|daily|time.series|electricity|treasury|lorenz|mauna|covid|covid19|currency|bitcoin|dogecoin|ethereum|gold.rate|traffic|ozone|laser|sbilife|sells|premier.league|matches|serie.a|climate|air.quality|sunup|moonrise|interest.rate|consumer.price|nifty|sensex|wheat.price|bike.sharing|ponys.ai)')
BASELINE=re.compile(r'(?i)(iris|diabetes|wine|breast|wisconsin|mnist|digits)')


def unsupported_source(description):
    text=str(description.get('description',''))
    return bool(EXCLUDE.search(description.get('name','')) or re.search(
        r'(?i)(survival dataset|synthetic|artificially generated|simulat(?:ed|ion)|dataset.*pour test|hourly data|every 10 minutes|at 10 min|daily (?:electric|air)|naval propulsion|numerical experiment)',text)
        or re.search(r'(?i)(waveform|monks|tic.tac.toe|balance.scale|eeg.eye.state|multiple.features|chess)',description.get('name','')))


def family(name):
    name=re.sub(r'(?i)^dataset[_-]', '', name)
    name=re.sub(r'(?i)[_-](cat|num|nominal|numeric|regression|classification)$', '', name)
    key=family_key(name)
    if 'pokemon' in key:return 'pokemon'
    return ALIASES.get(key,key)


def origin_key(value):
    """Only dataset-specific upstream locators, never a site's generic homepage."""
    if not isinstance(value,str):return None
    parsed=urlsplit(value)
    host=parsed.netloc.lower().removeprefix('www.')
    path=parsed.path.rstrip('/').lower()
    if not any(marker in path for marker in ('/datasets/','/dataset/','/d/','/10.')):return None
    return host+path


def fetch_json(url,path):
    if path.exists():return json.loads(path.read_text())
    for attempt in range(3):
        try:
            response=requests.get(url,timeout=(10,35))
            if response.status_code in (429,500,502,503,504):
                if attempt<2:time.sleep(3*(attempt+1));continue
            response.raise_for_status();value=response.json();write_json(path,value);return value
        except (requests.RequestException,ValueError):
            if attempt==2:raise
            time.sleep(2)


def discover(root=DEV):
    acq=root/'acquisition';acq.mkdir(parents=True,exist_ok=True)
    catalog=fetch_json('https://www.openml.org/api/v1/json/data/list/status/active/number_instances/100..100000/number_features/2..75/limit/10000',acq/'catalog.json')['data']['dataset']
    for cache in (PILOT/'acquisition',PILOT/'heldout_extension/acquisition'):
        for p in cache.glob('metadata_*.json'):
            if not (acq/p.name).exists():shutil.copyfile(p,acq/p.name)
    research=json.loads(Path('docs/research/modeling_qwen_phase3/source_manifest.json').read_text())['records']
    priority={str(r.get('dataset_id')) for r in research}
    ranked=sorted(catalog,key=lambda r:(str(r['did']) not in priority,not 46903<=r['did']<=46970,-r['did']))
    candidates=[];rejected=[];seen=set()
    for row in ranked:
        q={x['name']:float(x['value']) for x in row['quality']};name=row['name'];key=family(name)
        reason='HISTORICAL_BASELINE_FAMILY_EXCLUDED' if BASELINE.search(name) else 'NON_IID_OR_SYNTHETIC_SCOPE' if EXCLUDE.search(name) else None
        if q.get('NumberOfClasses',0)>15:reason='MORE_THAN_15_CLASSES'
        if key in seen:reason='KNOWN_ALIAS_OR_VERSION_DISCOVERY'
        if reason:rejected.append({'dataset_id':str(row['did']),'name':name,'reason':reason});continue
        seen.add(key);candidates.append(row)
    # Exhaust this bounded catalogue, prioritizing inspected sources; do not stop at a row-count target.
    def one(row):
        try:
            d=fetch_json(f"https://www.openml.org/api/v1/json/data/{row['did']}",acq/f"metadata_{row['did']}.json")['data_set_description']
            print('METADATA',row['did'],d.get('licence'),d.get('default_target_attribute'),flush=True)
            return {'dataset_id':str(row['did']),'status':'FETCHED'}
        except (requests.RequestException,ValueError,KeyError) as e:
            return {'dataset_id':str(row['did']),'status':'QUARANTINED','reason':f'METADATA_FETCH: {type(e).__name__}: {e}'}
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(one,candidates))
    write_json(acq/'discovery.json',{'catalog_entries':len(catalog),'candidate_count':len(candidates),'results':results,'excluded':rejected})
    print('DISCOVERY_DONE',len(candidates),flush=True)


def row_signatures(payload):
    # Column-order/name and row-order invariant numeric/category contents, preserving multiplicity.
    columns=sorted(payload['data'].values(),key=lambda col:canonical_digest(sorted(map(canonical_digest,col))))
    return Counter(canonical_digest(list(row)) for row in zip(*columns))


def normalized_row_signatures(payload):
    """Near-copy detector for affine-rescaled numeric features, with six-digit rounding."""
    converted={}
    for name,values in payload['data'].items():
        if name not in payload['numeric_columns']:
            converted[name]=values
            continue
        array=np.asarray([np.nan if v is None else v for v in values],dtype=float)
        mean=float(np.nanmean(array));scale=float(np.nanstd(array)) or 1.0
        converted[name]=[None if np.isnan(v) else round(float((v-mean)/scale),6) for v in array]
    return row_signatures({'data':converted})


def acquire(root,cache=DEV,sample_cap=2000):
    """Materialize from raw immutable source bytes, never reuse evaluation or rendering outputs."""
    if (root/'acquisition_manifest.json').exists():raise FileExistsError('Use a clean output directory')
    (root/'acquisition').mkdir(parents=True,exist_ok=True)
    shutil.copyfile(cache/'acquisition/catalog.json',root/'acquisition/catalog.json') if root!=cache else None
    catalog={str(r['did']):r for r in json.loads((cache/'acquisition/catalog.json').read_text())['data']['dataset']}
    rights={};rights_quarantine=[]
    if (cache/'licensing/resolutions.json').exists():
        rights_manifest=json.loads((cache/'licensing/resolutions.json').read_text())
        rights=rights_manifest['datasets'];rights_quarantine=rights_manifest.get('quarantine',[])
        shutil.copytree(cache/'licensing',root/'licensing')
    inherited={};pilot_origins={}
    for base in (PILOT,PILOT/'heldout_extension'):
        m=json.loads((base/'acquisition_manifest.json').read_text())
        for d in m['datasets']:
            key=family(d['dataset_name'])
            if key in inherited and inherited[key]!=d['split']:raise ValueError('Pilot family alias split conflict')
            inherited[key]=d['split']
            origin=origin_key(d.get('attribution',{}).get('original_data_url'))
            if origin:pilot_origins[origin]=key
    research=json.loads(Path('docs/research/modeling_qwen_phase3/source_manifest.json').read_text())['records']
    ancestors={}
    for r in research:ancestors.setdefault(str(r.get('dataset_id')),[]).append(r['source_record_id'])
    pending=[];quarantine=list(rights_quarantine)
    for path in sorted((cache/'acquisition').glob('metadata_*.json'),key=lambda p:int(p.stem.split('_')[-1]),reverse=True):
        d=json.loads(path.read_text()).get('data_set_description',{});did=str(d.get('id'));name=d.get('name','')
        resolved=rights.get(did)
        if resolved and resolved['openml_metadata_sha256']!=sha_file(path):raise ValueError('Upstream rights/source identity drift')
        reason=None
        if did not in catalog:reason='OUTSIDE_CATALOG_SNAPSHOT'
        elif d.get('licence') not in LICENSES and not resolved:reason='EXPLICIT_RIGHTS_NOT_ADMITTED'
        elif not d.get('default_target_attribute'):reason='NO_EXPLICIT_TARGET'
        elif BASELINE.search(name):reason='HISTORICAL_BASELINE_FAMILY_EXCLUDED'
        elif unsupported_source(d):reason='NON_IID_OR_SYNTHETIC_SCOPE'
        elif family(name) in ('munichrentindex1999','waveenergy'):reason='KNOWN_TARGET_PROXY_OR_SIMULATED_OUTPUT_REQUIRES_SEPARATE_CUSTODY'
        elif resolved and resolved['uci_id']==65:reason='META_BENCHMARK_HAS_CROSS_DATASET_DEPENDENCIES'
        elif did=='46287':reason='UPSTREAM_DESCRIPTION_DATASET_IDENTITY_CONFLICT'
        elif not d.get('original_data_url') and not re.search(r'https?://',str(d.get('description',''))):
            reason='UPSTREAM_DATASET_ORIGIN_UNRESOLVED'
        elif 'NumberOfClasses' not in {q['name'] for q in catalog[did]['quality']}:reason='TASK_TYPE_UNRESOLVED'
        if reason:quarantine.append({'dataset_id':did,'name':name,'reason':reason});continue
        if path!=root/'acquisition'/path.name:shutil.copyfile(path,root/'acquisition'/path.name)
        pending.append(d)
    admitted=[];seen=set();contents=[];near_contents=[];seen_origins={}
    for d in pending:
        did=str(d['id']);resolved=rights.get(did);key=resolved['canonical_family'] if resolved else family(d['name'])
        origin=origin_key(d.get('original_data_url'))
        if origin and origin in pilot_origins and pilot_origins[origin]!=key:
            quarantine.append({'dataset_id':did,'reason':'PILOT_UPSTREAM_SOURCE_ALIAS','existing_family':pilot_origins[origin]});continue
        if origin and origin in seen_origins:
            quarantine.append({'dataset_id':did,'reason':'DUPLICATE_UPSTREAM_DATASET_LOCATOR','existing_family':seen_origins[origin]});continue
        if key in seen:
            quarantine.append({'dataset_id':did,'reason':'KNOWN_DATASET_ALIAS'});continue
        try:
            raw=root/'raw'/f'{did}.parquet'
            if not raw.exists():
                for location in (cache,PILOT,PILOT/'heldout_extension'):
                    source=location/'raw'/raw.name
                    if source.exists():raw.parent.mkdir(exist_ok=True);shutil.copyfile(source,raw);break
            conversion_description=dict(d,licence=resolved['license']) if resolved else d
            conversion_catalog=catalog[did];task_resolution=None
            if resolved:
                primary=json.loads((root/'licensing'/f"uci_{resolved['uci_id']}.json").read_text())['data']
                qualities={q['name']:float(q['value']) for q in conversion_catalog['quality']}
                if primary.get('tasks')==['Classification'] and qualities.get('NumberOfClasses')==0:
                    # OpenML's numeric attribute quality is not a task definition. An explicitly linked
                    # primary classification target stays classification; no external score is reused.
                    task_resolution={'source':resolved['uci_api_url'],'declared_tasks':primary['tasks'],
                      'reason':'Primary source defines classification despite numeric-coded OpenML target',
                      'original_openml_number_of_classes':0,'resolved_target':d['default_target_attribute']}
            item=acquire_one(root,conversion_description,conversion_catalog,sample_cap=sample_cap,
                             classification=True if task_resolution else None)
            if resolved:
                item.update(license_source=resolved['license_source'],upstream_license_resolution=resolved)
                item['attribution'].update(uci_name=primary['name'],uci_creators=primary.get('creators'),
                    uci_dataset_doi=primary.get('dataset_doi'),uci_repository_url=primary['repository_url'])
            if task_resolution:item['source_task_resolution']=task_resolution
            payload=json.loads(Path(item['data_path']).read_text())
            for name,values in payload['data'].items():
                kind=infer_column_type(pa.chunked_array([values]),column_name=name).inferred_type.value
                if kind not in ('NUMERIC_FLOAT','NUMERIC_INTEGER','CATEGORICAL','BOOLEAN'):
                    raise ValueError(f'UNSUPPORTED_FEATURE_ROLE:{kind}')
            sig=row_signatures(payload)
            overlap=None
            for prior,prev in contents:
                shared=sum((sig & prev).values())
                if shared/min(sum(sig.values()),sum(prev.values()))>=.8:overlap=prior;break
            if overlap:raise ValueError(f'SOURCE_CONTENT_OVERLAP_WITH:{overlap}')
            normalized=normalized_row_signatures(payload)
            for prior,prev in near_contents:
                if sum((normalized&prev).values())/min(sum(normalized.values()),sum(prev.values()))>=.8:
                    raise ValueError(f'NEAR_DUPLICATE_AFFINE_FEATURES:{prior}')
            item.update(family=key,source_row_sample_cap=sample_cap,external_research_ancestors=ancestors.get(did,[]),
                        source_content_multiset_digest=canonical_digest(sorted(sig.items())))
            item['split']=inherited.get(key) or ('held_out' if int(hashlib.sha256(('510b:'+key).encode()).hexdigest(),16)%10==0 else 'validation' if int(hashlib.sha256(('510b:'+key).encode()).hexdigest(),16)%10==1 else 'train')
            admitted.append(item);seen.add(key);contents.append((key,sig))
            near_contents.append((key,normalized))
            if origin:seen_origins[origin]=key
            print('ACQUIRED',did,key,item['task_type'],item['split'],flush=True)
        except Exception as e:
            quarantine.append({'dataset_id':did,'name':d['name'],'reason':f'{type(e).__name__}: {e}'})
            print('QUARANTINED',did,str(e),flush=True)
    discovery=json.loads((cache/'acquisition/discovery.json').read_text()) if (cache/'acquisition/discovery.json').exists() else {}
    quarantine+=discovery.get('excluded',[])+[r for r in discovery.get('results',[]) if r['status']!='FETCHED']
    accounted={str(r['dataset_id']) for r in admitted+quarantine}
    for did in sorted(set(catalog)-accounted):
        quarantine.append({'dataset_id':did,'name':catalog[did]['name'],'reason':'METADATA_NOT_ACQUIRED_WITHIN_BOUNDED_DISCOVERY'})
    manifest={'datasets':admitted,'quarantine':quarantine,'families':len(admitted),
      'split_assignments':{r['family']:r['split'] for r in admitted},'inherited_pilot_splits':inherited,
      'source':'OpenML licensed source tables; new Vixana performance only','source_scores_admitted':0,
      'raw_datasets_discovered':len(set(catalog)|{str(q['dataset_id']) for q in quarantine}),
      'metadata_sources_considered':len(list((cache/'acquisition').glob('metadata_*.json'))),
      'frozen_before_evaluation':True,'research_manifest_sha256':sha_file(Path('docs/research/modeling_qwen_phase3/source_manifest.json')),
      'source_catalog_sha256':sha_file(root/'acquisition/catalog.json'),'sample_cap':sample_cap,
      'alias_policy':ALIASES,'content_dedup_policy':'Row/column order invariant feature multisets; affine-normalized numeric near copies at six decimals; >=80% overlap of smaller table quarantined; repeated upstream dataset locators excluded'}
    write_json(root/'acquisition_manifest.json',manifest)
    print('FROZEN',len(admitted),dict(Counter(d['split'] for d in admitted)),flush=True)
    return manifest

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('command',choices=['discover','acquire']);p.add_argument('--root',type=Path,default=DEV);p.add_argument('--cache',type=Path,default=DEV)
    a=p.parse_args();discover(a.root) if a.command=='discover' else acquire(a.root,a.cache)
