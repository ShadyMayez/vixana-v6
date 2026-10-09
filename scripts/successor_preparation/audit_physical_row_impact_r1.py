"""Classify frozen physical-row DIDs without trusting lossy old row hashes.

Only local raw payloads whose bytes match the stored raw SHA-256 can prove
source replay availability. Metadata or derived parquet files cannot do so.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path

import rfc8785

ROOT = Path(__file__).resolve().parents[2]
PRE2 = ROOT / 'backend/outputs/successor_preparation/successor_pre2'
OUT = PRE2 / 'remediation1'
OLD = PRE2 / 'successor_physical_row_materialization_r6.json'
CACHE = Path('/home/shady/.cache/openml/org/openml/www/datasets')


def main() -> None:
    old_raw = OLD.read_bytes()
    old = json.loads(old_raw)
    rows = old['materialized_datasets']
    assert len(rows) == len({row['did'] for row in rows}) == 3270
    members = []
    by_raw: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        did = row['did']
        expected = row['raw_sha256']
        source_candidates = [CACHE / str(did) / f'dataset_{did}.arff', CACHE / str(did) / f'dataset_{did}.arff.gz']
        confirmed = []
        for p in source_candidates:
            if not p.is_file():
                continue
            with p.open('rb') as f:
                actual = hashlib.file_digest(f, 'sha256').hexdigest()
            if actual == expected:
                confirmed.append(str(p))
        entry = {
            'did': did,
            'canonical_schema_sha256': row['canonical_schema_sha256'],
            'file_id': row['file_id'],
            'old_raw_sha256': expected,
            'old_byte_length': row['byte_length'],
            'old_retrieval_status': row['retrieval_status'],
            'classification': 'IMPACT_UNRESOLVED_REQUIRES_SOURCE_REPLAY',
            'classification_reason': 'Old row hashes erased the relevant distinctions; no independently verified corrected source replay exists.',
            'verified_local_raw_source_paths': confirmed,
            'derived_openml_parquet_present': (CACHE / str(did) / f'dataset_{did}.pq').is_file(),
        }
        members.append(entry)
        by_raw[expected].append(entry)
    unique_objects = []
    for digest, group in sorted(by_raw.items()):
        lengths = {x['old_byte_length'] for x in group if x['old_byte_length'] is not None}
        unique_objects.append({'old_raw_sha256': digest,'dids': sorted(x['did'] for x in group),'old_byte_lengths': sorted(lengths),'locally_verified': any(x['verified_local_raw_source_paths'] for x in group)})
    estimated = sum(max(obj['old_byte_lengths'],default=0) for obj in unique_objects if not obj['locally_verified'])
    result = {
        'step_id': 'G6-SUCCESSOR-PRE2-R6-PHYSICAL-ROW-EVIDENCE-REMEDIATION1',
        'input_old_materialization_raw_sha256': hashlib.sha256(old_raw).hexdigest(),
        'scope': 'Complete old 3270-DID target inventory. No row-level safety inference from old hashes.',
        'TARGET_DID_COUNT': len(members),
        'PROVEN_UNAFFECTED_DID_COUNT': 0,
        'PROVEN_AFFECTED_DID_COUNT': 0,
        'UNRESOLVED_DID_COUNT': len(members),
        'LOCAL_SOURCE_REPLAY_AVAILABLE_COUNT': sum(bool(x['verified_local_raw_source_paths']) for x in members),
        'NETWORK_RETRIEVAL_REQUIRED_COUNT': sum(not x['locally_verified'] for x in unique_objects),
        'NETWORK_RETRIEVAL_COUNT_UNIT': 'distinct old raw SHA-256 object, conditional on provider still serving matching bytes',
        'ESTIMATED_NETWORK_BYTES': estimated,
        'MAX_RETRIEVAL_BYTES': max((max(x['old_byte_lengths'],default=0) for x in unique_objects if not x['locally_verified']),default=0),
        'DERIVED_OPENML_PARQUET_DID_COUNT': sum(x['derived_openml_parquet_present'] for x in members),
        'distinct_old_raw_object_count': len(unique_objects),
        'members': members,
        'distinct_old_raw_objects': unique_objects,
        'source_limitation': 'OpenML parquet/pickle cache is derived representation; it cannot prove original token quoting, whitespace, or exact numeric lexemes.',
        'network_request_count': 0,
    }
    result['target_membership_sha256'] = hashlib.sha256(rfc8785.dumps(sorted(x['did'] for x in members))).hexdigest()
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/'did_semantic_impact_manifest.json'
    if path.exists():
        raise FileExistsError(path)
    path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k: v for k,v in result.items() if k in ('TARGET_DID_COUNT','PROVEN_UNAFFECTED_DID_COUNT','PROVEN_AFFECTED_DID_COUNT','UNRESOLVED_DID_COUNT','LOCAL_SOURCE_REPLAY_AVAILABLE_COUNT','NETWORK_RETRIEVAL_REQUIRED_COUNT','ESTIMATED_NETWORK_BYTES','MAX_RETRIEVAL_BYTES','DERIVED_OPENML_PARQUET_DID_COUNT','distinct_old_raw_object_count','target_membership_sha256')}))


if __name__ == '__main__':
    main()
