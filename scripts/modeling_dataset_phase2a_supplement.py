"""Bounded metadata supplement for Phase-0 indexed development sources."""
from __future__ import annotations

from collections import Counter,defaultdict
import json
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,digest,encoded,read,verify_phase0
from modeling_dataset_phase2a_discover import OUT,EXPOSURES,PHASE1_SHA,atomic_write,fetch_one


def main():
    verify_phase0()
    if digest((ROOT/'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes())!=PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    doc=read(PHASE0/'DATASET_REGISTRY.json');rows=doc['datasets'];by_id={r['canonical_dataset_id']:r for r in rows}
    reserve={r['alias_cluster_id'] for r in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed={r['alias_cluster_id'] for r in rows if set(r.get('exposures',[]))&EXPOSURES}
    uncertain={by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0/'CONTAMINATION_REGISTRY.json')['edges']
               if e['relationship']=='UNRESOLVED' for k in ('dataset_A','dataset_B')}
    old={r['alias_cluster_id'] for r in read(OUT/'DISCOVERY_SHORTLIST.json')['candidates']}
    blocked=reserve|exposed|uncertain|set(doc['development_pool_cluster_ids'])|old
    candidates=[];seen=set()
    for rec in sorted(rows,key=lambda r:(r.get('task_type')!='MULTICLASS',
                                       r.get('task_type')!='BINARY',-int(r.get('source_dataset_id') or 0)
                                       if r['source']=='OpenML' else 0)):
        if rec['source']!='OpenML' or rec['task_type'] not in {'BINARY','MULTICLASS','REGRESSION'}:continue
        if rec['alias_cluster_id'] in blocked|seen:continue
        if rec['license_status'] in {'EXPLICIT_UPSTREAM_DECLARATION','VERIFIED_PRIMARY_SOURCE'}:continue
        if not 50<=(rec.get('rows') or 0)<=200000 or not 2<=(rec.get('feature_count') or 0)<=1000:continue
        seen.add(rec['alias_cluster_id'])
        candidates.append({'dataset_id':rec['canonical_dataset_id'],'alias_cluster_id':rec['alias_cluster_id'],
                           'task_type':rec['task_type'],'name':rec['display_name'],
                           'rows':rec['rows'],'features':rec['feature_count']})
    design={'schema_version':'1.0','phase0_seal_sha256':digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),
            'phase1_seal_sha256':PHASE1_SHA,'candidate_count':len(candidates),'candidates':candidates,
            'scope':'Previously indexed Phase-0 independent clusters outside first shortlist; 50..200000 rows, 2..1000 features.',
            'public_model_outcomes_inspected':False}
    path=OUT/'PHASE2A_SUPPLEMENT_SHORTLIST.json'
    if path.exists() and path.read_bytes()!=encoded(design):raise ValueError('Supplement shortlist drift')
    if not path.exists():atomic_write(path,design)
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch_one,candidates))
    summary={'schema_version':'1.0','shortlist_sha256':digest(path.read_bytes()),
             'counts':dict(Counter(r['status'] for r in results)),
             'licenses':dict(Counter(str(r.get('license')) for r in results if r['status']!='ERROR')),
             'results':results,'public_model_outcomes_inspected':False}
    atomic_write(OUT/'PHASE2A_SUPPLEMENT_METADATA_AUDIT.json',summary)
    print(json.dumps({'candidate_count':len(candidates),'counts':summary['counts']},sort_keys=True))


if __name__=='__main__':main()
