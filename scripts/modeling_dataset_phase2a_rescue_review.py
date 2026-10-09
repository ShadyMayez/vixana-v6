"""Review Phase-2A quarantines without changing the sealed or prior gate artifacts.

This stage reads development-only metadata/raw data. It never reads public model
results, executes learners, or opens confirmatory-family raw data.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, atomic_write
from modeling_dataset_phase2a_materialize import MAX_ROWS, SEED, openml_frame, uci_frame

ALIAS_DECISIONS = {
    'cluster:6889b306d9842576d327': ('STILL_UNRESOLVED', 'HMEQ versions share a named source; raw lineage of all versions is not proven.'),
    'cluster:d1325c37fb31b735afa9': ('SAME_FAMILY', 'Titanic versions share 891 rows, target, and source lineage.'),
    'cluster:0fa3ec0ca970c2c30935': ('RELATED_FAMILY', 'OpenML description points to UCI Heart Disease; heart-statlog is already selected.'),
    'cluster:bf7a7fffd9ba8749a5b5': ('SAME_FAMILY', 'Cached covertype and CookbookReviews frames are byte-identical after loading.'),
    'cluster:3fdde5509c3bbdda5505': ('RELATED_FAMILY', 'Credit-score classification versions share name, 100000-row shape and target lineage.'),
    'cluster:1f4eb819653d3705d610': ('STILL_UNRESOLVED', 'Fraud Detection and Updated share schema and size but have no exact row overlap.'),
    'cluster:d73ed78540e9f327dcc8': ('STILL_UNRESOLVED', 'Company finance and total_score share schema/target/size, without exact row overlap.'),
    'cluster:634873c7ffa8da942310': ('STILL_UNRESOLVED', 'China credit-risk versions share schema/target/size, without exact row overlap.'),
    'cluster:fb46c439b80faf709638': ('STILL_UNRESOLVED', 'Company finance and total_score share schema/target/size, without exact row overlap.'),
    'cluster:827d6d2762c8aaff2ba8': ('RELATED_FAMILY', 'Credit-score versions share target and 100000-row lineage, with a selected downsampled relative.'),
    'cluster:a4bd4cd67559b6c7aa87': ('STILL_UNRESOLVED', 'Credit-risk versions share schema/target/size, without exact row overlap.'),
    'cluster:e1997a56b73732ff9c15': ('STILL_UNRESOLVED', 'China credit-risk versions share schema/target/size, without exact row overlap.'),
    'cluster:a7c93e184356e3b152a1': ('STILL_UNRESOLVED', 'Credit-risk versions share schema/target/size, without exact row overlap.'),
    'cluster:fee4e4552c0e9f07d721': ('SAME_FAMILY', 'Corporate credit frames have identical columns and 2029/2029 row hashes.'),
    'cluster:660de97db26ab3522a2b': ('RELATED_FAMILY', 'Corporate credit versions share source lineage; a corporate-credit relative is selected.'),
    'cluster:ff67077e7066b612c138': ('RELATED_FAMILY', 'Corporate credit rating versions share 2029-row source lineage.'),
    'cluster:64d0150cd2046ae78dda': ('RELATED_FAMILY', 'OpenML description points to UCI Online Shoppers dataset.'),
}

# Each allowed feature transformation is chosen by source semantics and uses X only.
# Long free text, image/audio blobs, and unresolved unique keys stay quarantined.
HIGH_CARD_POLICIES = {
    'openml:42738': ('UNRESOLVED', {}, 'status target and Dispute_Status_for_Publication feature may encode the same payment status.'),
    'openml:43607': ('RECOVERED_TABULAR', {'birth_year': ['DOB']}, 'Birth date becomes year only; the source ID is already ignored.'),
    'uci:357': ('UNRESOLVED', {}, 'Sequential sensor observations need a temporal/group split beyond the sealed IID protocol.'),
    'uci:380': ('TRUE_TEXT_TASK', {}, 'Comment content is the primary predictive free-text feature.'),
    'uci:732': ('RECOVERED_TABULAR', {'drop': ['ID']}, 'ID is a unique participant record key; 450 handwriting features remain.'),
    'uci:74': ('UNRESOLVED', {}, 'Unique conformation names can encode molecule grouping; IID fold safety is unresolved.'),
    'uci:864': ('UNRESOLVED', {}, 'Time-series occupancy observations need a group/time split policy.'),
    'openml:373': ('TRUE_TEXT_TASK', {}, 'Session contains long command-history sequences.'),
    'openml:42805': ('RECOVERED_TABULAR', {'allow': ['In_what_ZIP_code_is_your_home_located']}, 'ZIP code is a legitimate high-cardinality geographic category.'),
    'openml:43327': ('TRUE_TEXT_TASK', {}, 'Data column contains serialized audio/image-like payloads over 200000 characters.'),
    'openml:46878': ('UNRESOLVED', {}, 'Indicator target identifies a repeated survey measure; IID task semantics are unclear.'),
    'openml:42125': ('UNRESOLVED', {}, 'Historical gross pay and current salary target have unclear observation timing.'),
    'openml:42635': ('RECOVERED_TABULAR', {'numeric': ['sqft_lot15'], 'drop': ['attribute_0', 'id']}, 'Lot size is numeric text; attribute_0 and id are unique transaction row keys.'),
    'openml:42876': ('TRUE_TEXT_TASK', {}, 'ClaimDescription is substantive free text and cannot be removed just to qualify.'),
    'openml:43462': ('RECOVERED_TABULAR', {'allow': ['street']}, 'Street is a geographic category, with other structured real-estate features.'),
    'openml:43714': ('RECOVERED_TABULAR', {'allow': ['Model']}, 'Camera model is a legitimate product category; structured specifications remain.'),
    'openml:43785': ('TRUE_TEXT_TASK', {}, 'Book title is substantive long free text.'),
    'openml:46729': ('UNRESOLVED', {}, 'Date-indexed climate observations need a temporal split beyond the sealed IID protocol.'),
    'openml:46754': ('RECOVERED_TABULAR', {'drop': ['Participant_ID']}, 'Participant_ID is an explicit unique record key.'),
    'openml:47245': ('UNRESOLVED', {}, 'ddG_AB target is algebraically related to ddG_int and thermodynamic coupling features.'),
    'uci:183': ('RECOVERED_TABULAR', {'drop': ['communityname']}, 'Unique community name is a geographic record key; structured community indicators remain.'),
}

TARGET_POLICIES = {
    'openml:46957': ('RECOVERED_REGRESSION', 'REGRESSION', 3, 'OpenML description states the intended solar-flare count task is regression.'),
    'openml:42464': ('RECOVERED_CLASSIFICATION', 'BINARY', 10, 'Target is explicitly named class and has two balanced values.'),
    'openml:42636': ('UNRESOLVED', None, None, 'Two-valued y in a stock-position dataset lacks authoritative task semantics.'),
    'openml:43389': ('RECOVERED_CLASSIFICATION', 'BINARY', 10, 'Survived is a binary passenger outcome; passenger/name identifiers must be removed.'),
    'openml:43431': ('TRUE_TEXT_TASK', None, None, 'Rating is ordinal, but Review_Text and related fields are substantive NLP features.'),
    'openml:43549': ('RECOVERED_CLASSIFICATION', 'BINARY', 10, 'Legendary is an explicit binary Pokémon class; name and dex number are identifiers.'),
    'openml:43606': ('UNRESOLVED', None, None, 'Fire-risk target is binary, but station/date rows require temporal/group split control.'),
    'openml:43686': ('RECOVERED_CLASSIFICATION', 'BINARY', 10, 'Source description defines kidney-disease diagnosis as binary Class.'),
    'openml:43812': ('RECOVERED_CLASSIFICATION', 'BINARY', 10, 'Source description defines Target as NBA career >=5 years, binary.'),
    'openml:44971': ('RECOVERED_REGRESSION', 'REGRESSION', 3, 'Wine quality is a numeric ordinal score used for regression; white-wine lineage selected.'),
    'openml:44972': ('RELATED_FAMILY', None, None, 'Red and white wine share source study and schema; counted as one lineage.'),
    'openml:47016': ('UNRESOLVED', None, None, 'Binary TRS target has no clear task semantics in source description.'),
    'uci:851': ('UNRESOLVED', None, None, 'Load_Type is categorical, but contemporaneous Usage_kWh is present and target derivation/leakage is unresolved.'),
    'openml:42123': ('UNRESOLVED', None, None, 'Journal name has 3169 classes among 3615 rows; target is near unique.'),
    'openml:42166': ('UNRESOLVED', None, None, 'Bean type has 41 levels with singleton classes.'),
    'openml:43723': ('RECOVERED_REGRESSION', 'REGRESSION', 10, 'Source defines monthly CAD rent; currency-formatted Price parses completely to numeric.'),
    'openml:46782': ('RECOVERED_CLASSIFICATION', 'MULTICLASS', 10, 'Source defines 36 alphanumeric glyph classes, 39 examples each.'),
    'openml:47246': ('TRUE_TEXT_TASK', None, None, 'translated_text is a text-generation target, not an ordinary tabular class.'),
}


def sampled_target(family):
    frame, raw, ignored = uci_frame(family) if family['source'] == 'UCI' else openml_frame(family)
    target = family['target_column']
    valid = np.flatnonzero(frame[target].notna().to_numpy())
    if len(valid) > MAX_ROWS:
        valid = np.sort(np.random.default_rng(SEED).choice(valid, MAX_ROWS, replace=False))
    return frame, frame[target].iloc[valid], ignored, raw


def main():
    verify_phase0()
    if digest((ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    metadata = read(OUT / 'PHASE2A_METADATA_QUALIFIED.json')
    old = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')
    families = {f['dataset_id']: f for f in metadata['families']}
    rejected = defaultdict(list)
    for row in metadata['quarantine']:
        rejected[row['reason']].append(row)
    quarantine = defaultdict(list)
    for row in old['quarantine']:
        quarantine[row['reason']].append(row)

    registry = read(PHASE0 / 'DATASET_REGISTRY.json')
    by_id = {r['canonical_dataset_id']: r for r in registry['datasets']}
    edges = read(PHASE0 / 'CONTAMINATION_REGISTRY.json')['edges']
    unresolved = {r['family_id'] for r in rejected['UNRESOLVED_ALIAS_CLUSTER']}
    if unresolved != set(ALIAS_DECISIONS):
        raise ValueError('Unresolved alias-family set drift')
    alias_rows = []
    for cluster in sorted(unresolved):
        pair_edges = [e for e in edges if e['relationship'] == 'UNRESOLVED' and
                      any(by_id[e[k]]['alias_cluster_id'] == cluster for k in ('dataset_A', 'dataset_B'))]
        comparison = []
        for edge in pair_edges:
            pair = [edge['dataset_A'], edge['dataset_B']]
            paths = [ROOT / 'artifacts/llm_finetune/foundation_5_10b_development/raw' /
                     f"{did.split(':')[1]}.parquet" for did in pair]
            evidence = {'dataset_ids': pair, 'phase0_evidence': edge.get('evidence'),
                        'raw_pair_available': all(p.is_file() for p in paths)}
            if all(p.is_file() for p in paths):
                a, b = (pd.read_parquet(p) for p in paths)
                evidence.update(shape_a=list(a.shape), shape_b=list(b.shape),
                                columns_equal=list(a.columns) == list(b.columns),
                                frames_equal=a.equals(b),
                                raw_sha256=[digest(p.read_bytes()) for p in paths])
                if list(a.columns) == list(b.columns):
                    ha = set(pd.util.hash_pandas_object(a.astype(str), index=False).to_numpy())
                    hb = set(pd.util.hash_pandas_object(b.astype(str), index=False).to_numpy())
                    evidence['exact_row_hash_overlap'] = len(ha & hb)
            comparison.append(evidence)
        classification, reason = ALIAS_DECISIONS[cluster]
        alias_rows.append({'family_id': cluster, 'offered_dataset_ids': sorted({x['dataset_id'] for x in rejected['UNRESOLVED_ALIAS_CLUSTER'] if x['family_id'] == cluster}),
                           'classification': classification, 'reason': reason,
                           'pair_checks': comparison, 'admitted': False})
    atomic_write(OUT / 'PHASE2A_ALIAS_RESOLUTION.json', {'schema_version': '2.0', 'reviewed_families': len(alias_rows),
                 'recovered_families': 0, 'records': alias_rows, 'protected_raw_data_inspected': False})

    hc_ids = {r['dataset_id'] for r in quarantine['HIGH_CARDINALITY_TEXT_OR_IDENTIFIER']}
    if hc_ids != set(HIGH_CARD_POLICIES):
        raise ValueError('High-cardinality quarantine set drift')
    hc_rows = []
    for did in sorted(hc_ids):
        family = families[did]
        frame, target, ignored, raw = sampled_target(family)
        classification, policy, reason = HIGH_CARD_POLICIES[did]
        details = []
        for column in frame.columns:
            if column == family['target_column'] or column in ignored:
                continue
            series = frame[column]
            if pd.api.types.is_numeric_dtype(series):
                continue
            cardinality = int(series.nunique(dropna=True))
            if cardinality > min(2000, len(frame) * .8):
                length = series.dropna().astype(str).str.len()
                details.append({'column': str(column), 'distinct': cardinality,
                                'median_text_length': float(length.median()) if len(length) else None})
        hc_rows.append({'dataset_id': did, 'family_id': family['family_id'], 'classification': classification,
                        'feature_policy': policy, 'reason': reason, 'flagged_columns': details,
                        'raw_sha256': digest(raw.read_bytes()), 'rows': len(frame),
                        'target_identity': family['target_column'], 'admitted': classification == 'RECOVERED_TABULAR'})
    atomic_write(OUT / 'PHASE2A_HIGH_CARDINALITY_REVIEW.json', {'schema_version': '2.0', 'reviewed': len(hc_rows),
                 'selected_for_rematerialization': sum(x['admitted'] for x in hc_rows), 'records': hc_rows})

    rare_ids = {r['dataset_id'] for r in quarantine['CLASS_TOO_RARE_FOR_FIVE_FOLDS']}
    rare_rows = []
    for did in sorted(rare_ids):
        family = families[did]
        frame, target, _, raw = sampled_target(family)
        counts = target.astype(str).value_counts()
        minimum = int(counts.min())
        fold_policy = 'STRATIFIED_5_FOLD' if minimum >= 5 else 'STRATIFIED_3_FOLD_RARE_CLASS' if minimum >= 3 else 'QUARANTINE_TOO_RARE'
        rare_rows.append({'dataset_id': did, 'family_id': family['family_id'],
                          'class_count': len(counts), 'minimum_class_count': minimum,
                          'materialized_rows': len(target), 'cv_policy': fold_policy,
                          'raw_sha256': digest(raw.read_bytes()),
                          'admitted': fold_policy == 'STRATIFIED_3_FOLD_RARE_CLASS'})
    atomic_write(OUT / 'PHASE2A_RARE_CLASS_REVIEW.json', {'schema_version': '2.0', 'reviewed': len(rare_rows),
                 'selected_for_rematerialization': sum(x['admitted'] for x in rare_rows),
                 'candidate_independent_policy': 'Minimum sampled class count >=5: stratified 5-fold; >=3: stratified 3-fold; <3: quarantine.',
                 'records': rare_rows})

    target_ids = {r['dataset_id'] for key in ('REGRESSION_TARGET_INVALID', 'CLASS_COUNT_CONTRADICTS_TASK') for r in quarantine[key]}
    if target_ids != set(TARGET_POLICIES):
        raise ValueError('Target-review quarantine set drift')
    target_rows = []
    for did in sorted(target_ids):
        family = families[did]
        frame, target, _, raw = sampled_target(family)
        classification, corrected_task, minimum_values, reason = TARGET_POLICIES[did]
        numeric = pd.to_numeric(target.astype(str).str.replace(r'[^0-9.\-]', '', regex=True), errors='coerce')
        target_rows.append({'dataset_id': did, 'family_id': family['family_id'],
                            'original_task_type': family['task_type'], 'classification': classification,
                            'corrected_task_type': corrected_task, 'minimum_regression_values': minimum_values,
                            'reason': reason, 'target_column': family['target_column'],
                            'nonmissing_rows': len(target), 'distinct_target_values': int(target.nunique()),
                            'numeric_parse_fraction': float(numeric.notna().mean()),
                            'minimum_class_count': int(target.astype(str).value_counts().min()),
                            'raw_sha256': digest(raw.read_bytes()),
                            'admitted': classification.startswith('RECOVERED_')})
    atomic_write(OUT / 'PHASE2A_TARGET_REVIEW.json', {'schema_version': '2.0', 'reviewed': len(target_rows),
                 'regression_target_invalid_reviewed': len(quarantine['REGRESSION_TARGET_INVALID']),
                 'class_count_contradictions_reviewed': len(quarantine['CLASS_COUNT_CONTRADICTS_TASK']),
                 'selected_for_rematerialization': sum(x['admitted'] for x in target_rows),
                 'records': target_rows})
    print(json.dumps({'alias_reviewed': len(alias_rows), 'high_cardinality_recovered_for_retry': sum(x['admitted'] for x in hc_rows),
                      'rare_class_recovered_for_retry': sum(x['admitted'] for x in rare_rows),
                      'target_recovered_for_retry': sum(x['admitted'] for x in target_rows)}, sort_keys=True))


if __name__ == '__main__':
    main()
