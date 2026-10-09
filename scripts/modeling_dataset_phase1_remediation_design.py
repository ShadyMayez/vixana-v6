"""Freeze an expanded, development-only anomaly pilot with event semantics."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
from modeling_dataset_phase1 import PHASE0,PHASE1,SEAL_SHA,digest,encoded,read,verify_phase0
from modeling_dataset_phase1_unsupervised_design import source_record,write_once
from modeling_dataset_phase1_unsupervised_run import load_feature_only

BASE=PHASE1/'unsupervised'
EVENTS={
    'openml:41150':('True','Particle signal against background'),
    'openml:42477':('1','Credit card default'),
    'openml:46918':('bad','Bad credit outcome'),
    'openml:46925':('Leave','Employee departure'),
    'openml:46935':('Yes','Employee job-change intent'),
    'openml:46938':('Yes','Bad customer event'),
    'openml:46941':('high risk','High maternal health risk'),
    'openml:46948':('Yes','Phishing website'),
    'openml:46950':('Yes','Company bankruptcy'),
    'openml:46956':('Yes','High-energy seismic bump'),
    'openml:46959':('Stains','Specific rare steel surface fault'),
    'openml:46960':('Dropout','Student dropout'),
    'openml:46963':('Suspicious','Rare suspicious website class'),
    'uci:63':('4','Fibrosis diagnosis; numeric class index 4 in UCI dictionary'),
    'uci:915':('Yes','Thyroid cancer recurrence'),
}


def build():
    verify_phase0()
    registry=read(PHASE0/'DATASET_REGISTRY.json')
    by_id={row['canonical_dataset_id']:row for row in registry['datasets']}
    development=set(registry['development_pool_representative_ids'])
    protected={row['alias_cluster_id'] for row in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    clustering=read(BASE/'clustering/PHASE1_PILOT_FAMILY_MANIFEST.json')
    existing={row['dataset_id']:row for row in clustering['families']}
    if len(EVENTS)!=15 or not set(EVENTS)<=development:
        raise ValueError('Expanded anomaly development admission failed')
    families=[];admission=[]
    for did,(positive,meaning) in sorted(EVENTS.items()):
        source=by_id[did]
        if source['alias_cluster_id'] in protected or source['license_status'] not in {
                'EXPLICIT_UPSTREAM_DECLARATION','VERIFIED_PRIMARY_SOURCE'}:
            raise ValueError('Protected or rights-ineligible anomaly source:'+did)
        if did in existing:family=dict(existing[did])
        else:
            family=source_record(source)
            path=BASE/'inputs'/f"openml_{did.split(':')[1]}_anomaly.json"
            payload=read(path)
            if payload['source_dataset_id']!=did or payload['source_alias_cluster_id']!=source['alias_cluster_id']:
                raise ValueError('Acquisition identity drift:'+did)
            family.update(data_path=str(path.relative_to(ROOT)),data_sha256=digest(path.read_bytes()),
                          acquisition_url=source['source_url'])
        family['positive_evaluation_label']=positive
        family['event_meaning']=meaning
        x,y,numeric,categorical=load_feature_only(family)
        counts=Counter(y)
        if positive not in counts or len(counts)<2 or counts[positive]<2 or len(y)-counts[positive]<2:
            raise ValueError('Invalid anomaly ground truth:'+did)
        if len(x.columns)!=len(set(x.columns)):
            raise ValueError('Duplicate model feature names:'+did)
        family['materialized_rows']=len(x)
        family['materialized_numeric_features']=len(numeric)
        family['materialized_categorical_features']=len(categorical)
        families.append(family)
        admission.append({'dataset_id':did,'family_id':family['alias_cluster_id'],
                          'event_meaning':meaning,'positive_evaluation_label':positive,
                          'positive_count':counts[positive],'negative_count':len(y)-counts[positive],
                          'positive_rate':round(counts[positive]/len(y),6),
                          'source_data_sha256':family['data_sha256'],
                          'license_status':family['license_status'],
                          'source_url':family['acquisition_url'],
                          'feature_columns_sha256':digest(encoded(list(x.columns)))})
    if len({f['alias_cluster_id'] for f in families})!=15:
        raise ValueError('Anomaly family aliases collide')
    old=read(BASE/'anomaly_detection/PHASE1_PILOT_FAMILY_MANIFEST.json')
    manifest={'schema_version':'2.0','phase0_seal_sha256':SEAL_SHA,
              'task_class':'ANOMALY_DETECTION','families':families,
              'metric_policy':old['metric_policy'],
              'candidate_registry_sha256':digest((BASE/'anomaly_detection/PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json').read_bytes()),
              'selection_basis':'Declared event semantics and development-family identity, with label counts used only to verify event presence and rate diversity. No candidate setting or preprocessing uses labels.',
              'confirmatory_cluster_intersection':0,
              'label_custody':'Only the deterministic parent evaluator reads event labels after feature-only worker scoring.'}
    write_once(BASE/'anomaly_detection/PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json',manifest)
    summary={'status':'ADMITTED_FOR_PHASE1_REMEDIATION','phase0_seal_sha256':SEAL_SHA,
             'family_count':15,'families':admission,'minimum_positive_rate':min(x['positive_rate'] for x in admission),
             'maximum_positive_rate':max(x['positive_rate'] for x in admission),
             'confirmatory_cluster_intersection':0,
             'candidate_count':80,
             'source_manifest_sha256':digest((BASE/'anomaly_detection/PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json').read_bytes()),
             'caveat':'Event ranking pilot; a rare specific fault/diagnosis may be compared with other adverse classes. The four-positive UCI fibrosis family is high variance and receives explicit review.'}
    write_once(PHASE1/'PHASE1_ANOMALY_EXPANDED_PILOT.json',summary)
    return summary


if __name__=='__main__':
    import json
    print(json.dumps(build(),sort_keys=True))
