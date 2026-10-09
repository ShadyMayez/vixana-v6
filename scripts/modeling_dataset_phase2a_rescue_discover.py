"""Bounded OpenML rights/task metadata review for the Phase-2A rescue gap."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, atomic_write, EXPOSURES

RESCUE = OUT / 'rescue'
# Bounded shortlist. High-value multiclass tasks lead; familiar lineage copies,
# synthetic siblings, text tasks and protected clusters are filtered below.
REVIEW_IDS = (
    46981, 46999, 46863, 46873, 46879, 46880, 45714, 45688,
    46808, 46788, 46866, 46674, 46515, 46442, 45940,
    43382, 43387, 43390, 43415, 43455, 43531, 43546, 43581,
    43635, 43664, 43788, 43505, 43596, 43694, 43773,
    43451, 43443, 43540, 43433, 43581, 43561, 43681,
    43545, 43692, 43722, 43749, 43401, 43338, 43454,
    43814, 43826, 43830, 43836, 43837, 43845, 43855,
    45934, 45969, 46076,
)


def fetch(rec):
    did = rec['canonical_dataset_id']
    number = did.split(':')[1]
    path = RESCUE / 'inputs/openml_descriptions' / (number + '.json')
    if path.exists():
        doc = read(path)
        if doc['dataset_id'] != did:
            raise ValueError('Cached OpenML identity drift: ' + did)
        return doc
    url = f'https://www.openml.org/api/v1/json/data/{number}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Vixana-Phase2A-Rescue-Metadata/1.0'})
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read()
    metadata = json.loads(raw)['data_set_description']
    if str(metadata['id']) != number:
        raise ValueError('OpenML identity mismatch: ' + did)
    doc = {'dataset_id': did, 'source_url': url, 'raw_response_sha256': hashlib.sha256(raw).hexdigest(),
           'metadata': {key: metadata.get(key) for key in ('id', 'name', 'version', 'status', 'licence',
                       'default_target_attribute', 'row_id_attribute', 'ignore_attribute',
                       'original_data_url', 'parquet_url', 'md5_checksum', 'description')},
           'public_model_outcomes_inspected': False}
    atomic_write(path, doc)
    return doc


def main():
    verify_phase0()
    if digest((ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    registry = read(PHASE0 / 'DATASET_REGISTRY.json')
    by_id = {r['canonical_dataset_id']: r for r in registry['datasets']}
    reserve = {f['alias_cluster_id'] for f in read(PHASE0 / 'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed = {r['alias_cluster_id'] for r in registry['datasets'] if set(r.get('exposures', [])) & EXPOSURES}
    unresolved = {by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0 / 'CONTAMINATION_REGISTRY.json')['edges']
                  if e['relationship'] == 'UNRESOLVED' for k in ('dataset_A', 'dataset_B')}
    old = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')
    occupied = {f['family_id'] for f in old['families']}
    offered = []
    skipped = []
    for number in dict.fromkeys(REVIEW_IDS):
        did = 'openml:' + str(number)
        rec = by_id.get(did)
        if rec is None:
            skipped.append({'dataset_id': did, 'reason': 'NOT_IN_FROZEN_PHASE0_IDENTITY_REGISTRY'}); continue
        cluster = rec['alias_cluster_id']
        if cluster in reserve | exposed | unresolved | occupied:
            skipped.append({'dataset_id': did, 'reason': 'PROTECTED_OR_ALREADY_DEVELOPMENT_ALIAS_CLUSTER'}); continue
        if not 50 <= (rec.get('rows') or 0) <= 200000 or not 2 <= (rec.get('feature_count') or 0) <= 1000:
            skipped.append({'dataset_id': did, 'reason': 'BOUNDED_SHAPE_POLICY'}); continue
        offered.append(rec)
    documents = []
    failures = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [(rec, pool.submit(fetch, rec)) for rec in offered]
        for rec, future in futures:
            try:
                doc = future.result()
                meta = doc['metadata']
                desc = re.sub(r'\s+', ' ', meta.get('description') or '')
                terms = re.findall(r'(?:CC[ -]?(?:BY(?:[ -]SA)?|0)[ -]?(?:[234]\.0)?|Apache[ -]?2\.0|BSD|MIT)', desc, re.I)
                documents.append({'dataset_id': doc['dataset_id'], 'family_id': rec['alias_cluster_id'],
                                  'source_name': rec['display_name'], 'phase0_task_type': rec['task_type'],
                                  'rows_metadata': rec['rows'], 'features_metadata': rec['feature_count'],
                                  'license': meta.get('licence'), 'default_target_attribute': meta.get('default_target_attribute'),
                                  'original_data_url': meta.get('original_data_url'),
                                  'description_license_terms': terms[:10],
                                  'description_preview': desc[:360],
                                  'source_metadata_sha256': digest((RESCUE / 'inputs/openml_descriptions' /
                                                                   (rec['source_dataset_id'] + '.json')).read_bytes()),
                                  'source_url': doc['source_url']})
            except Exception as exc:
                failures.append({'dataset_id': rec['canonical_dataset_id'],
                                 'error_class': type(exc).__name__, 'reason': str(exc)[:200]})
    result = {'schema_version': '2.0', 'requested_count': len(dict.fromkeys(REVIEW_IDS)),
              'offered_count': len(offered), 'metadata_acquired_count': len(documents),
              'failures': failures, 'skipped': skipped, 'candidates': documents,
              'public_model_outcomes_inspected': False, 'raw_data_downloaded': False}
    atomic_write(OUT / 'PHASE2A_RESCUE_DISCOVERY_METADATA.json', result)
    print(json.dumps({'offered': len(offered), 'acquired': len(documents),
                      'failures': len(failures), 'skipped': len(skipped)}, sort_keys=True))


if __name__ == '__main__':
    main()
