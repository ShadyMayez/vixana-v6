"""Resolve UCI development candidates from primary landing pages only."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,read,verify_phase0
from modeling_dataset_phase2a_discover import OUT,EXPOSURES,atomic_write


def candidates():
    verify_phase0()
    doc=read(PHASE0/'DATASET_REGISTRY.json');registry=doc['datasets']
    by_id={r['canonical_dataset_id']:r for r in registry}
    reserve={f['alias_cluster_id'] for f in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed={r['alias_cluster_id'] for r in registry if set(r.get('exposures',[]))&EXPOSURES}
    unresolved={by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0/'CONTAMINATION_REGISTRY.json')['edges']
                if e['relationship']=='UNRESOLVED' for k in ('dataset_A','dataset_B')}
    blocked=reserve|exposed|unresolved|set(doc['development_pool_cluster_ids'])
    return [r for r in registry if r['source']=='UCI' and r['alias_cluster_id'] not in blocked
            and 100<=(r.get('rows') or 0) and 2<=(r.get('feature_count') or 0)
            and len(r.get('declared_targets',[]))==1
            and len(r.get('declared_tasks',[]))==1
            and r['declared_tasks'][0] in {'Classification','Regression'}]


def fetch(rec):
    did=rec['source_dataset_id'];path=OUT/'inputs/uci_rights'/f'{did}.json'
    if path.exists():return read(path)
    url=rec.get('source_url') or f'https://archive.ics.uci.edu/dataset/{did}'
    if not url.startswith('https://archive.ics.uci.edu/dataset/'):
        return {'dataset_id':rec['canonical_dataset_id'],'status':'UNRESOLVED_SOURCE_URL'}
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'Vixana-Phase2A-Rights/1.0'})
        with urllib.request.urlopen(req,timeout=30) as response:raw=response.read()
        html=raw.decode('utf-8',errors='replace')
        section='This dataset is licensed under' in html
        urls=sorted(set(re.findall(r'https?://creativecommons\.org/(?:licenses|publicdomain)/[^\s"<>]+',html)))
        by4=any('creativecommons.org/licenses/by/4.0' in u for u in urls)
        zero=any('creativecommons.org/publicdomain/zero/1.0' in u for u in urls)
        status='APPROVED' if section and (by4 or zero) else 'PENDING_REVIEW'
        obj={'dataset_id':rec['canonical_dataset_id'],'source_url':url,
             'landing_page_sha256':hashlib.sha256(raw).hexdigest(),
             'license_section_present':section,'license_urls':urls,
             'license':'CC BY 4.0' if by4 else 'CC0' if zero else None,
             'license_status':status,'task_declaration':rec['declared_tasks'][0],
             'target_column':rec['declared_targets'][0],
             'public_model_outcomes_inspected':False,'raw_data_downloaded':False}
        atomic_write(path,obj);return obj
    except (OSError,ValueError) as exc:
        return {'dataset_id':rec['canonical_dataset_id'],'status':'ERROR',
                'error_class':type(exc).__name__,'error':str(exc)[:200]}


def main():
    rows=candidates()
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch,rows))
    summary={'schema_version':'1.0','candidate_count':len(rows),
      'status_counts':dict(Counter(x.get('license_status',x.get('status')) for x in results)),
      'results':results,'public_model_outcomes_inspected':False,'raw_data_downloaded':False}
    atomic_write(OUT/'PHASE2A_UCI_RIGHTS_AUDIT.json',summary)
    print(json.dumps({'candidate_count':len(rows),'status_counts':summary['status_counts']},sort_keys=True))


if __name__=='__main__':main()
