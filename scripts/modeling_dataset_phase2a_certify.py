"""Certify materialized Phase-2A families and enforce the Phase-2B gate."""
from __future__ import annotations

from collections import Counter,defaultdict
import json
import math
from pathlib import Path
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,digest,read,verify_phase0
from modeling_dataset_phase0_core import fingerprint_table
from modeling_dataset_phase2a_discover import OUT,PHASE1_SHA,atomic_write


def content_sketch(payload):
    columns=list(payload['data'])
    indices=range(min(512,len(payload['targets'])))
    rows=[[payload['data'][col][i] for col in columns] for i in indices]
    dtypes=['numeric' if col in payload['numeric_columns'] else 'categorical' for col in columns]
    raw=fingerprint_table(columns,dtypes,rows)
    return {k:raw[k] for k in ('algorithm','rows','columns','schema_unordered_sha256',
             'content_multiset_sha256','row_bottom_k','unnamed_column_multiset_sha256')}


def main():
    verify_phase0()
    if digest((ROOT/'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes())!=PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    meta=read(OUT/'PHASE2A_METADATA_QUALIFIED.json')
    if meta['phase1_seal_sha256']!=PHASE1_SHA:raise ValueError('Metadata authority drift')
    reserve={f['alias_cluster_id'] for f in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    certified=[];quarantine=[];seen_clusters=set();seen_exact={};seen_column={}
    for family in meta['families']:
        path=OUT/'materialization_receipts'/f"{family['dataset_id'].replace(':','_')}.json"
        if not path.exists():
            quarantine.append({'dataset_id':family['dataset_id'],'reason':'RAW_MATERIALIZATION_NOT_ATTEMPTED'});continue
        receipt=read(path)
        if receipt['status']!='CERTIFIED':
            quarantine.append({'dataset_id':family['dataset_id'],'reason':receipt.get('reason','RAW_VALIDATION_FAILED')});continue
        dataset=ROOT/receipt['data_path']
        if digest(dataset.read_bytes())!=receipt['data_sha256']:
            raise ValueError('Materialized payload hash drift:'+family['dataset_id'])
        payload=read(dataset)
        if payload['source_dataset_id']!=family['dataset_id'] or payload['source_family_id']!=family['family_id']:
            raise ValueError('Materialized payload identity drift')
        if len(payload['targets'])!=receipt['materialized_rows'] or any(
            len(v)!=receipt['materialized_rows'] for v in payload['data'].values()):
            raise ValueError('Materialized row completeness failure')
        if family['family_id'] in reserve:raise ValueError('Confirmatory alias in Phase-2A payload')
        if family['family_id'] in seen_clusters:raise ValueError('Duplicate development alias cluster')
        sketch=content_sketch(payload)
        exact=sketch['content_multiset_sha256'];column=sketch['unnamed_column_multiset_sha256']
        if exact in seen_exact:
            quarantine.append({'dataset_id':family['dataset_id'],
                'reason':'IDENTICAL_CONTENT_TO_'+seen_exact[exact]});continue
        if column in seen_column:
            other=seen_column[column]
            # Equal entire-column multisets can be a renamed/reordered copy.
            quarantine.append({'dataset_id':family['dataset_id'],
                'reason':'COLUMN_VALUE_FINGERPRINT_COLLISION_REQUIRES_REVIEW:'+other});continue
        seen_clusters.add(family['family_id']);seen_exact[exact]=family['dataset_id'];seen_column[column]=family['dataset_id']
        item={**family,'task_type':receipt['task_type'],'status':'CERTIFIED_DEVELOPMENT',
              'data_path':receipt['data_path'],'data_sha256':receipt['data_sha256'],
              'raw_sha256':receipt['raw_sha256'],'materialized_rows':receipt['materialized_rows'],
              'materialized_features':receipt['features'],
              'materialized_numeric_features':receipt['numeric_features'],
              'materialized_categorical_features':receipt['categorical_features'],
              'class_counts':receipt['class_counts'],'missing_feature_fraction':receipt['missing_feature_fraction'],
              'source_row_sample_cap':receipt['maximum_rows'],'source_row_sample_seed':receipt['sampling_seed'],
              'content_sketch':sketch}
        certified.append(item)
    counts=Counter(x['task_type'] for x in certified)
    unresolved=sum(x['task_type'] not in {'BINARY','MULTICLASS','REGRESSION'} for x in certified)
    if unresolved:raise ValueError('Certified task unresolved')
    total=len(certified)
    decision='PHASE2B_ALLOWED' if total>=180 else 'STOP_INSUFFICIENT_DEVELOPMENT_FAMILIES' if total<150 else 'HUMAN_REVIEW_150_TO_179_FAMILIES'
    manifest={'schema_version':'1.0','status':'PHASE2A_CERTIFIED',
      'phase0_seal_sha256':digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),
      'phase1_seal_sha256':PHASE1_SHA,'family_count':total,'task_counts':dict(counts),
      'synthetic_family_count':0,'new_family_count':sum(not x['inherited_phase0_development'] for x in certified),
      'confirmatory_intersection':0,'families':certified,'quarantine':quarantine,
      'public_model_outcomes_inspected':False,'model_fits_executed':0,
      'development_pool_gate':decision,'data_policy':'Maximum 20,000 sampled rows per source family, deterministic seed 62052; one sample per alias cluster.'}
    atomic_write(OUT/'DEVELOPMENT_FAMILY_MANIFEST.json',manifest)
    registry={'schema_version':'2.0','phase0_registry_sha256':digest((PHASE0/'DATASET_REGISTRY.json').read_bytes()),
      'phase2_family_count':total,'datasets':certified,'quarantine':quarantine,
      'source':'Frozen Phase-0 identity registry extended with Phase-2A rights and materialization evidence; no public model outcomes.'}
    atomic_write(OUT/'DATASET_REGISTRY_V2.json',registry)
    alias=read(OUT/'PHASE2_ALIAS_AUDIT.json')
    alias.update(certified_family_count=total,
       certified_alias_cluster_ids=[x['family_id'] for x in certified],
       duplicate_content_quarantine_count=sum('CONTENT' in x['reason'] or 'FINGERPRINT' in x['reason'] for x in quarantine),
       content_sketch_policy='Phase-0 typed row/column fingerprint on first 512 deterministic materialized rows; exact raw/materialized file hashes retained.',
       confirmatory_intersection=0)
    atomic_write(OUT/'PHASE2_ALIAS_AUDIT.json',alias)
    gate={'schema_version':'1.0','total_certified_development_families':total,
          'binary_count':counts['BINARY'],'multiclass_count':counts['MULTICLASS'],
          'regression_count':counts['REGRESSION'],'synthetic_count':0,
          'new_families_added':manifest['new_family_count'],
          'metadata_qualified_families':meta['family_count'],
          'raw_quarantine_count':len(quarantine),'decision':decision,
          'rule':'Phase 2B may proceed only at >=180 clean independent families; <150 is a hard stop; 150-179 requires human review.',
          'confirmatory_intersection':0,'phase2b_started':False}
    atomic_write(OUT/'PHASE2A_DEVELOPMENT_POOL_GATE.json',gate)
    print(json.dumps(gate,sort_keys=True),flush=True)


if __name__=='__main__':main()
