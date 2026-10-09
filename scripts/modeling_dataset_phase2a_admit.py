"""Phase 2A metadata admission from the frozen identity graph and source rights."""
from __future__ import annotations

from collections import Counter,defaultdict
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,digest,read,verify_phase0
from modeling_dataset_phase2a_discover import OUT,PHASE1_SHA,EXPOSURES,atomic_write


def license_decision(value):
    raw=str(value or '').strip();normalized=re.sub(r'\s+',' ',raw).lower()
    if any(marker in normalized for marker in ('cc by-nc','cc-by-nc','non-commercial','noncommercial')):
        return 'RESTRICTED','NONCOMMERCIAL_RESTRICTION'
    if re.search(r'\bcc[ -]by[ -]sa[ -](?:3\.0|4\.0)\b',normalized):
        return 'APPROVED','EXPLICIT_VERSIONED_SHAREALIKE_LOCAL_ANALYSIS'
    if any(marker in normalized for marker in ('cc by-sa','cc-by-sa','odbl','open database license')):
        return 'PENDING_REVIEW','SHARE_ALIKE_OR_DATABASE_TERMS'
    if ('cc0' in normalized or 'public domain' in normalized or 'cczero' in normalized):
        return 'APPROVED','EXPLICIT_PUBLIC_DOMAIN_DECLARATION'
    if ('cc by 4.0' in normalized or 'cc by 3.0' in normalized or
        'cc by 2.0' in normalized or 'attribution 4.0 international' in normalized):
        return 'APPROVED','EXPLICIT_ATTRIBUTION_LICENSE'
    if normalized in {'mit','mit license','bsd license'}:
        return 'APPROVED','EXPLICIT_PERMISSIVE_LICENSE_DECLARATION'
    if not normalized or normalized in {'unknown','none'}:
        return 'UNKNOWN','NO_LICENSE_DECLARATION'
    return 'PENDING_REVIEW','AMBIGUOUS_OR_UNREVIEWED_DECLARATION'


def main():
    verify_phase0()
    phase1=ROOT/'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json'
    if digest(phase1.read_bytes())!=PHASE1_SHA:raise ValueError('Phase-1 seal changed')
    source=read(PHASE0/'DATASET_REGISTRY.json');records=source['datasets']
    by_id={r['canonical_dataset_id']:r for r in records}
    by_cluster=defaultdict(list)
    for row in records:by_cluster[row['alias_cluster_id']].append(row)
    reserve={f['alias_cluster_id'] for f in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed={r['alias_cluster_id'] for r in records if set(r.get('exposures',[]))&EXPOSURES}
    uncertain={by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0/'CONTAMINATION_REGISTRY.json')['edges']
               if e['relationship']=='UNRESOLVED' for k in ('dataset_A','dataset_B')}
    dev=set(source['development_pool_cluster_ids'])
    rights=[];qualified={};quarantine=[]
    def offer(rec,license_value,license_source,target,source_class,*,inherited=False,metadata_sha=None):
        did=rec['canonical_dataset_id'];cluster=rec['alias_cluster_id']
        decision,reason=license_decision(license_value)
        obligations=(['attribute_source_and_license','mark_transformations',
            'share_adapted_material_under_same_or_compatible_license_if_distributed']
            if reason=='EXPLICIT_VERSIONED_SHAREALIKE_LOCAL_ANALYSIS' else [])
        if inherited and rec.get('license_status') in {'EXPLICIT_UPSTREAM_DECLARATION','VERIFIED_PRIMARY_SOURCE'} and decision!='RESTRICTED':
            decision,reason='APPROVED','SEALED_PHASE0_DEVELOPMENT_RIGHTS'
        rights.append({'dataset_id':did,'family_id':cluster,'license':license_value,
            'license_source':license_source,'license_status':decision,'reason':reason,
            'license_obligations':obligations,'metadata_sha256':metadata_sha})
        rejection=None
        if rec['display_name'].lower().startswith('limesoda_'):
            rejection='RELATED_LIMESODA_GENERATOR_LINEAGE'
        if not inherited and cluster in reserve:rejection='CONFIRMATORY_ALIAS_CLUSTER'
        elif not inherited and cluster in exposed:rejection='HISTORICAL_OR_DIAGNOSTIC_ALIAS_CLUSTER'
        elif not inherited and cluster in uncertain:rejection='UNRESOLVED_ALIAS_CLUSTER'
        elif not inherited and cluster in dev:rejection='ALREADY_INHERITED_DEVELOPMENT'
        elif decision!='APPROVED':rejection='LICENSE_'+decision
        elif rec.get('task_type') not in {'BINARY','MULTICLASS','REGRESSION'} and source_class!='UCI':
            rejection='TASK_UNRESOLVED'
        elif not target or ',' in str(target):rejection='TARGET_MISSING_OR_MULTIPLE'
        elif not inherited and not (50<=(rec.get('rows') or 0)<=200000 and 2<=(rec.get('feature_count') or 0)<=1000):
            rejection='SHAPE_OUTSIDE_BOUNDED_SCOPE'
        if rejection:
            quarantine.append({'dataset_id':did,'family_id':cluster,'reason':rejection});return
        task=rec.get('task_type')
        if task is None and source_class=='UCI':
            task='CLASSIFICATION_UNRESOLVED' if rec['declared_tasks']==['Classification'] else 'REGRESSION'
        row={'dataset_id':did,'family_id':cluster,'task_type':task,
             'source':source_class,'source_name':rec['display_name'],
             'rows_metadata':rec['rows'],'features_metadata':rec['feature_count'],
             'numeric_features_metadata':rec.get('numeric_feature_count'),
             'categorical_features_metadata':rec.get('categorical_feature_count'),
             'class_count_metadata':rec.get('class_count'),
             'target_column':target,'license':license_value,
             'license_source':license_source,'license_status':'APPROVED',
             'rights_basis':reason,'license_obligations':obligations,
             'metadata_sha256':metadata_sha,
             'inherited_phase0_development':inherited,
             'phase0_registry_sha256':digest((PHASE0/'DATASET_REGISTRY.json').read_bytes()),
             'alias_evidence':{'phase0_cluster_id':cluster,
                 'cluster_members':[x['canonical_dataset_id'] for x in by_cluster[cluster]],
                 'phase0_contamination_registry_sha256':digest((PHASE0/'CONTAMINATION_REGISTRY.json').read_bytes())},
             'status':'METADATA_QUALIFIED_NEEDS_RAW_VALIDATION'}
        previous=qualified.get(cluster)
        if previous is None or (inherited and not previous['inherited_phase0_development']):
            qualified[cluster]=row
    # The 41 sealed Phase-0 development representatives are inherited as the
    # declared baseline. New family exclusion rules apply to new admissions.
    for did in source['development_pool_representative_ids']:
        rec=by_id[did]
        license_source=rec.get('source_url') or next(iter(rec.get('metadata_sources',[])),None)
        offer(rec,rec.get('license'),license_source,rec.get('target_column'),rec['source'],inherited=True)
    for rec in records:
        if rec['alias_cluster_id'] in dev:continue
        if rec.get('license_status') not in {'EXPLICIT_UPSTREAM_DECLARATION','VERIFIED_PRIMARY_SOURCE'}:continue
        if rec['source'] not in {'OpenML','UCI'}:continue
        target=rec.get('target_column')
        if not target and rec['source']=='OpenML':
            p=OUT/'inputs/openml_descriptions'/f"{rec['source_dataset_id']}.json"
            if p.exists():target=read(p)['metadata'].get('default_target_attribute')
        offer(rec,rec.get('license'),rec.get('source_url') or next(iter(rec.get('metadata_sources',[])),None),
              target,rec['source'])
    rights_path=ROOT/'artifacts/llm_finetune/foundation_5_10b_development/licensing/resolutions.json'
    if rights_path.exists():
        for did,evidence in read(rights_path)['datasets'].items():
            rec=by_id.get('openml:'+did)
            if not rec or rec['alias_cluster_id'] in dev:continue
            prior=ROOT/'artifacts/llm_finetune/foundation_5_10b_development/acquisition'/f'metadata_{did}.json'
            if not prior.exists() or digest(prior.read_bytes())!=evidence['openml_metadata_sha256']:
                quarantine.append({'dataset_id':'openml:'+did,'reason':'PRIMARY_RIGHTS_METADATA_BINDING_FAILED'});continue
            target=rec.get('target_column') or read(prior)['data_set_description'].get('default_target_attribute')
            offer(rec,evidence['license'],evidence['license_source'],target,'OpenML',
                  metadata_sha=evidence['openml_metadata_sha256'])
    for path in sorted((OUT/'inputs/openml_descriptions').glob('*.json')):
        doc=read(path);rec=by_id.get(doc['dataset_id'])
        if not rec or rec['alias_cluster_id'] in dev:continue
        meta=doc['metadata']
        if meta.get('status')!='active':continue
        offer(rec,meta.get('licence'),doc['source_url'],meta.get('default_target_attribute'),
              'OpenML',metadata_sha=digest(path.read_bytes()))
    for path in sorted((OUT/'inputs/uci_rights').glob('*.json')):
        doc=read(path);rec=by_id.get(doc['dataset_id'])
        if not rec or rec['alias_cluster_id'] in dev:continue
        offer(rec,doc.get('license'),doc.get('source_url'),doc.get('target_column'),
              'UCI',metadata_sha=digest(path.read_bytes()))
    # A cluster may have several licensed aliases. The frozen cluster identity
    # remains the unit of counting; no aliases become extra families.
    rows=sorted(qualified.values(),key=lambda x:(not x['inherited_phase0_development'],x['task_type'],x['dataset_id']))
    counts=Counter(r['task_type'] for r in rows)
    rights_doc={'schema_version':'1.0','records':rights,'status_counts':dict(Counter(r['license_status'] for r in rights)),
                'source':'Phase-0 metadata, current OpenML descriptions, UCI primary landing pages',
                'availability_is_not_license':True}
    atomic_write(OUT/'PHASE2_LICENSE_MANIFEST.json',rights_doc)
    alias={'schema_version':'1.0','phase0_registry_sha256':digest((PHASE0/'DATASET_REGISTRY.json').read_bytes()),
           'phase0_contamination_registry_sha256':digest((PHASE0/'CONTAMINATION_REGISTRY.json').read_bytes()),
           'confirmatory_cluster_count':len(reserve),'new_candidate_exposed_cluster_count':len(exposed),
           'unresolved_cluster_count':len(uncertain),
           'selected_family_count':len(rows),'selected_alias_cluster_ids':[r['family_id'] for r in rows],
           'confirmatory_intersection':len({r['family_id'] for r in rows}&reserve),
           'new_family_historical_or_diagnostic_intersection':len({r['family_id'] for r in rows if not r['inherited_phase0_development']}&exposed),
           'new_family_unresolved_intersection':len({r['family_id'] for r in rows if not r['inherited_phase0_development']}&uncertain),
           'identity_rule':'Frozen Phase-0 alias clusters and contamination edges; no protected raw data inspected.'}
    if any(alias[k] for k in ('confirmatory_intersection','new_family_historical_or_diagnostic_intersection','new_family_unresolved_intersection')):
        raise ValueError('Phase-2A alias firewall failed')
    atomic_write(OUT/'PHASE2_ALIAS_AUDIT.json',alias)
    doc={'schema_version':'1.0','status':'METADATA_QUALIFIED_NEEDS_RAW_VALIDATION',
         'phase0_seal_sha256':digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),
         'phase1_seal_sha256':PHASE1_SHA,'family_count':len(rows),
         'inherited_phase0_development_count':sum(r['inherited_phase0_development'] for r in rows),
         'task_counts':dict(counts),'families':rows,
         'quarantine':quarantine,'public_model_outcomes_inspected':False,
         'raw_data_validated':False,'phase2b_started':False}
    atomic_write(OUT/'PHASE2A_METADATA_QUALIFIED.json',doc)
    print(json.dumps({'qualified':len(rows),'task_counts':dict(counts),
       'inherited':doc['inherited_phase0_development_count'],'quarantine':len(quarantine)},sort_keys=True))


if __name__=='__main__':main()
