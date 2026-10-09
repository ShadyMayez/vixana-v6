"""Rematerialize approved Phase-2A rescue candidates into a new namespace."""
from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import digest, encoded, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, atomic_write
from modeling_dataset_phase2a_materialize import file_sha, normalize, openml_frame, uci_frame

RESCUE = OUT / 'rescue'
TARGET_FEATURE_POLICIES = {
    'openml:43389': {'drop': ['PassengerId', 'Firstname', 'Lastname']},
    'openml:43549': {'drop': ['Pokedex_No.', 'Name']},
    'openml:43606': {'drop': ['Stn_Id'], 'datetime': ['Date']},
    'openml:43812': {'drop': ['Name']},
    'openml:43723': {'currency_target': True},
}
SOURCE_FAILURE_REASONS = {'HTTP Error 404: Not Found', '<urlopen error [Errno 111] Connection refused>'}


def transform(frame, family, policy):
    frame = frame.copy()
    dropped = []
    for column in policy.get('drop', []):
        if column == family['target_column'] or column not in frame:
            raise ValueError('UNVERIFIED_DROP_COLUMN:' + column)
        dropped.append(column)
    if dropped:
        frame = frame.drop(columns=dropped)
    for column in policy.get('numeric', []):
        if column == family['target_column'] or column not in frame:
            raise ValueError('UNVERIFIED_NUMERIC_COLUMN:' + column)
        parsed = pd.to_numeric(frame[column], errors='coerce')
        invalid = int((frame[column].notna() & parsed.isna()).sum())
        if invalid > max(2, math.ceil(len(frame) * .001)):
            raise ValueError('NUMERIC_PARSE_LOSS_EXCEEDS_POLICY:' + column)
        frame[column] = parsed
    for column in policy.get('datetime', []):
        if column == family['target_column'] or column not in frame:
            raise ValueError('UNVERIFIED_DATE_COLUMN:' + column)
        parsed = pd.to_datetime(frame[column], errors='coerce', utc=True, format='mixed')
        invalid = int((frame[column].notna() & parsed.isna()).sum())
        if invalid > max(2, math.ceil(len(frame) * .001)):
            raise ValueError('DATE_PARSE_LOSS_EXCEEDS_POLICY:' + column)
        value = parsed.astype('int64').to_numpy(dtype=float) / 1e9
        value[parsed.isna().to_numpy()] = np.nan
        frame[column] = value
    for column in policy.get('birth_year', []):
        if column == family['target_column'] or column not in frame:
            raise ValueError('UNVERIFIED_BIRTH_DATE_COLUMN:' + column)
        parsed = pd.to_datetime(frame[column], errors='coerce', utc=True, format='mixed')
        if (frame[column].notna() & parsed.isna()).any():
            raise ValueError('BIRTH_DATE_PARSE_FAILED:' + column)
        frame[column] = parsed.dt.year.astype(float)
    for column in policy.get('interval', []):
        if column == family['target_column'] or column not in frame:
            raise ValueError('UNVERIFIED_INTERVAL_COLUMN:' + column)
        source = frame[column]
        pair = source.astype(str).str.extract(r'^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*-\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*$')
        if (source.notna() & pair.isna().any(axis=1)).any():
            raise ValueError('INTERVAL_PARSE_FAILED:' + column)
        frame[column + '_lower'] = pd.to_numeric(pair[0], errors='coerce')
        frame[column + '_upper'] = pd.to_numeric(pair[1], errors='coerce')
        frame = frame.drop(columns=[column])
    if policy.get('currency_target'):
        column = family['target_column']
        source = frame[column]
        parsed = pd.to_numeric(source.astype(str).str.replace(r'[^0-9.\-]', '', regex=True), errors='coerce')
        if (source.notna() & parsed.isna()).any():
            raise ValueError('CURRENCY_TARGET_PARSE_FAILED')
        frame[column] = parsed
    return frame, {'dropped_feature_columns': dropped,
                   'numeric_parsed_columns': policy.get('numeric', []),
                   'datetime_parsed_columns': policy.get('datetime', []),
                   'birth_year_columns': policy.get('birth_year', []),
                   'interval_parsed_columns': policy.get('interval', []),
                   'currency_target_parsed': bool(policy.get('currency_target'))}


def selected():
    metadata = read(OUT / 'PHASE2A_METADATA_QUALIFIED.json')
    families = {f['dataset_id']: f for f in metadata['families']}
    high = read(OUT / 'PHASE2A_HIGH_CARDINALITY_REVIEW.json')['records']
    rare = read(OUT / 'PHASE2A_RARE_CLASS_REVIEW.json')['records']
    target = read(OUT / 'PHASE2A_TARGET_REVIEW.json')['records']
    chosen = []
    for group, rows in [('HIGH_CARDINALITY', high), ('RARE_CLASS', rare), ('TARGET', target)]:
        for row in rows:
            if row['admitted']:
                chosen.append((group, families[row['dataset_id']], row))
    old = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')
    failures = [r for r in old['quarantine'] if r['reason'] in SOURCE_FAILURE_REASONS]
    for row in failures:
        chosen.append(('SOURCE_RETRY', families[row['dataset_id']], row))
    ids = [f['dataset_id'] for _, f, _ in chosen]
    if len(ids) != len(set(ids)):
        raise ValueError('Rescue candidate selected twice')
    return chosen


def materialize_one(group, family, review):
    did = family['dataset_id']
    policy = review.get('feature_policy', {}) if group == 'HIGH_CARDINALITY' else TARGET_FEATURE_POLICIES.get(did, {})
    policy_sha256 = digest(encoded({'group': group, 'family_id': family['family_id'],
                                    'policy': policy, 'review': review}))
    receipt_path = RESCUE / 'materialization_receipts' / (did.replace(':', '_') + '.json')
    if receipt_path.exists():
        old = read(receipt_path)
        if old.get('policy_sha256') != policy_sha256:
            raise ValueError('Rescue policy changed; archive the old receipt before retrying: ' + did)
        if old['status'] == 'CERTIFIED':
            path = ROOT / old['data_path']
            if not path.is_file() or file_sha(path) != old['data_sha256']:
                raise ValueError('Rescue receipt payload drift: ' + did)
        return old
    start = time.monotonic()
    try:
        if family['license_status'] != 'APPROVED':
            raise ValueError('LICENSE_NOT_APPROVED')
        frame, raw_path, ignored = uci_frame(family) if family['source'] == 'UCI' else openml_frame(family)
        frame, transformation = transform(frame, family, policy)
        updated = dict(family)
        if group == 'TARGET':
            updated['task_type'] = review['corrected_task_type']
        kwargs = {'allow_high_cardinality': frozenset(policy.get('allow', [])),
                  'minimum_class_count': 3 if group == 'RARE_CLASS' else 5,
                  'max_classes': 40 if did == 'openml:46782' else 30,
                  'minimum_regression_values': (review['minimum_regression_values'] if group == 'TARGET' and updated['task_type'] == 'REGRESSION' else 10)}
        payload, profile = normalize(updated, frame, ignored, **kwargs)
        if group == 'RARE_CLASS' and min(profile['class_counts'].values()) < 3:
            raise ValueError('THREE_FOLD_MINIMUM_CLASS_COUNT_FAILED')
        cv_policy = 'STRATIFIED_3_FOLD_RARE_CLASS' if group == 'RARE_CLASS' else 'STRATIFIED_5_FOLD' if payload['task_type'] in {'BINARY', 'MULTICLASS'} else 'K_FOLD_5'
        payload['cv_policy'] = cv_policy
        payload['rescue_group'] = group
        payload['source_feature_transformations'] = transformation
        data_path = RESCUE / 'datasets' / (did.replace(':', '_') + '.json')
        atomic_write(data_path, payload)
        result = {'status': 'CERTIFIED', 'dataset_id': did, 'family_id': family['family_id'],
                  'rescue_group': group, 'task_type': payload['task_type'], 'cv_policy': cv_policy,
                  'policy_sha256': policy_sha256,
                  'data_path': str(data_path.relative_to(ROOT)), 'data_sha256': file_sha(data_path),
                  'raw_path': str(raw_path.relative_to(ROOT)), 'raw_sha256': file_sha(raw_path),
                  'license': family['license'], 'license_source': family['license_source'],
                  'sampling_seed': 62052, 'maximum_rows': 20000,
                  'transformations': transformation, 'review_reason': review.get('reason'),
                  'elapsed_seconds': round(time.monotonic() - start, 3), **profile}
    except Exception as exc:
        result = {'status': 'QUARANTINED', 'dataset_id': did, 'family_id': family['family_id'],
                  'rescue_group': group, 'error_class': type(exc).__name__,
                  'policy_sha256': policy_sha256,
                  'reason': str(exc)[:300], 'elapsed_seconds': round(time.monotonic() - start, 3)}
    atomic_write(receipt_path, result)
    return result


def main():
    verify_phase0()
    if digest((ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    counts = Counter()
    for group, family, review in selected():
        result = materialize_one(group, family, review)
        counts[(group, result['status'])] += 1
        print(json.dumps({'dataset_id': family['dataset_id'], 'group': group,
                          'status': result['status'], 'reason': result.get('reason')}, sort_keys=True), flush=True)
    print(json.dumps({'counts': {str(k): v for k, v in counts.items()}}, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
