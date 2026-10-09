"""Certify a bounded set of additional development datasets and primary rights.

Only raw dataset/target metadata and upstream license declarations are used.
No public performance results, learner fits, or confirmatory raw rows are read.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import sys
import time
import urllib.request
import zipfile

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, encoded, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, EXPOSURES, atomic_write
from modeling_dataset_phase2a_admit import license_decision
from modeling_dataset_phase2a_materialize import download, file_sha, normalize, uci_frame
from modeling_dataset_phase2a_rescue_materialize import RESCUE, transform

# Target identity is declared in the cached OpenML source description and
# checked against the raw column. Feature exclusions are source identifiers,
# duplicate outcome fields, or explicit later-time/derived values.
OPENML = {
    43382: ('Drug', 'MULTICLASS', {}, 'Source calls Drug type the target feature.'),
    43390: ('Exited', 'BINARY', {'drop': ['RowNumber', 'CustomerId', 'Surname']}, 'Source defines churn and names row/customer/name identifiers.'),
    43415: ('Class', 'MULTICLASS', {}, 'Source defines a three-level educational performance class.'),
    43455: ('class', 'MULTICLASS', {'drop': ['objid', 'specobjid', 'redshift', 'plate', 'mjd', 'fiberid']}, 'Photometric star/galaxy/quasar classification; IDs and spectroscopic fields excluded.'),
    43546: ('Solubility', 'REGRESSION', {'drop': ['ID', 'Name', 'InChI', 'InChIKey', 'SMILES']}, 'Experimental solubility target with retained numeric molecular descriptors.'),
    43581: ('Class', 'MULTICLASS', {'drop': ['CAS', 'SMILES', 'Set', 'logBCF']}, 'Mechanistic BCF class; identity, split marker, and measured BCF outcome excluded.'),
    43635: ('blue_win', 'BINARY', {'drop': ['Unnamed:_0', 'matchId']}, 'Source defines first-15-minute game outcome; row and match IDs excluded.'),
    43788: ('Fare', 'REGRESSION', {'drop': ['Uniq_Id', 'Flight_Number'], 'datetime': ['Crawl_Timestamp']}, 'Listed fare prediction from route, operator and schedule data.'),
    43540: ('CO2_EMISSIONS', 'REGRESSION', {}, 'Source explicitly names carbon dioxide emissions as target.'),
    43433: ('Crystal_System', 'MULTICLASS', {'drop': ['Materials_Id', 'Spacegroup']}, 'Three crystal-system classes; ID and determining space group excluded.'),
    43681: ('chf_exp_[MW/m2]', 'REGRESSION', {'drop': ['id']}, 'Experimental critical heat flux from boundary conditions.'),
    43454: ('loan_status', 'BINARY', {}, 'Source defines loan_status as default outcome.'),
    43814: ('price', 'REGRESSION', {'drop': ['id', 'price_per_sqft']}, 'Anonymized Dubai apartment price; row ID and price-derived feature excluded.'),
    43826: ('Personal_Loan', 'BINARY', {'drop': ['ID']}, 'Campaign loan conversion outcome; customer record ID excluded.'),
    43837: ('price', 'REGRESSION', {'drop': ['Unnamed:_0']}, 'New Delhi asking rent from property and location data.'),
    43855: ('sports_car', 'BINARY', {'drop': ['tau']}, 'Source defines sports-car category; derived tau criterion excluded.'),
    45934: ('Price', 'REGRESSION', {'drop': ['Unnamed: 0', 'Address'], 'allow': ['Zip']}, 'Amsterdam property price; listing index/address excluded, ZIP retained as categorical.'),
}

# Source UCI pages declare the target roles and CC BY 4.0. Other target columns
# are excluded from X. UCI 579 uses only admission-time columns authorized by
# its data description (one-indexed columns 2-112, excluding 93-95,100-105).
UCI = {
    184: ('bladder-inflammation', 'BINARY', 'Acute inflammation target from UCI; nephritis is a separate outcome.'),
    193: ('NSP', 'MULTICLASS', 'Three-state fetal class from UCI; CLASS is the alternate target.'),
    373: ('cannabis', 'MULTICLASS', 'Seven-level cannabis use target; all other drug-use targets excluded.'),
    383: ('Biopsy', 'BINARY', 'Biopsy result from UCI cervical-risk data; screening and diagnosis outcomes excluded.'),
    579: ('LET_IS', 'MULTICLASS', 'Eight-level outcome from admission-time MI predictors only.'),
}

REVIEW_PENDING = (46981, 46999, 46863, 46873, 46879, 46880, 45714,
                  45688, 46808, 46788, 46866, 46674, 46515, 46442, 45940)


def uci_rights(number, rec=None):
    source_url = rec['source_url'] if rec and rec.get('source_url') else f'https://archive.ics.uci.edu/dataset/{number}'
    path = RESCUE / 'inputs/uci_rights' / f'{number}.json'
    if path.exists():
        return read(path)
    req = urllib.request.Request(source_url, headers={'User-Agent': 'Vixana-Phase2A-Rescue-Rights/1.0'})
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read()
    page = raw.decode('utf-8', errors='replace')
    approved = 'This dataset is licensed under' in page and 'creativecommons.org/licenses/by/4.0/' in page
    doc = {'uci_id': number, 'license': 'CC BY 4.0' if approved else None,
           'license_source': source_url, 'license_status': 'APPROVED_GENERAL' if approved else 'PENDING_LEGAL_REVIEW',
           'allowed_research_use': approved, 'redistribution_permitted_with_attribution': approved,
           'commercial_use_permitted_with_attribution': approved,
           'landing_page_sha256': hashlib.sha256(raw).hexdigest()}
    atomic_write(path, doc)
    return doc


def teaching_assistant_identity():
    url = 'https://archive.ics.uci.edu/static/public/100/teaching+assistant+evaluation.zip'
    path = RESCUE / 'inputs/uci_100_teaching_assistant.zip'
    download(url, path)
    with zipfile.ZipFile(path) as archive:
        original = pd.read_csv(io.BytesIO(archive.read('tae.data')), header=None)
    copy = pd.read_parquet(OUT / 'raw/openml/45688.parquet')
    if original.shape != (151, 6) or copy.shape != (151, 7) or not copy['ID'].is_unique:
        raise ValueError('Teaching-assistant source shape/identity drift')
    if not (copy.drop(columns=['ID']).astype(str).to_numpy() == original.astype(str).to_numpy()).all():
        raise ValueError('Teaching-assistant OpenML/UCI raw rows differ')
    return {'uci_source_url': url, 'uci_zip_sha256': file_sha(path),
            'openml_raw_sha256': file_sha(OUT / 'raw/openml/45688.parquet'),
            'row_identity': '151/151 rows and all six source values equal in source order after excluding OpenML row ID'}


def source_frame(spec):
    did = spec['dataset_id']
    if spec['source'] == 'UCI':
        frame, raw, ignored = uci_frame(spec)
    else:
        number = did.split(':')[1]
        meta = read(RESCUE / 'inputs/openml_descriptions' / (number + '.json'))['metadata']
        if str(meta['id']) != number or meta.get('status') != 'active':
            raise ValueError('OpenML metadata identity or status drift')
        raw = OUT / 'raw/openml' / (number + '.parquet')
        if not meta.get('parquet_url'):
            raise ValueError('NO_OPENML_PARQUET_URL')
        download(meta['parquet_url'], raw)
        frame = pd.read_parquet(raw)
        ignored = [x.strip() for x in str(meta.get('ignore_attribute') or '').split(',') if x.strip()]
        if meta.get('row_id_attribute'):
            ignored.append(meta['row_id_attribute'])
    return frame, raw, ignored


def selections():
    registry = read(PHASE0 / 'DATASET_REGISTRY.json')
    by_id = {r['canonical_dataset_id']: r for r in registry['datasets']}
    reserve = {f['alias_cluster_id'] for f in read(PHASE0 / 'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed = {r['alias_cluster_id'] for r in registry['datasets'] if set(r.get('exposures', [])) & EXPOSURES}
    uncertain = {by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0 / 'CONTAMINATION_REGISTRY.json')['edges']
                 if e['relationship'] == 'UNRESOLVED' for k in ('dataset_A', 'dataset_B')}
    occupied = {f['family_id'] for f in read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')['families']}
    selected = []
    for number, (target, task, policy, reason) in OPENML.items():
        did = f'openml:{number}'
        rec = by_id[did]
        if rec['alias_cluster_id'] in reserve | exposed | uncertain | occupied:
            raise ValueError('OpenML rescue alias blocked: ' + did)
        document = read(RESCUE / 'inputs/openml_descriptions' / f'{number}.json')
        metadata = document['metadata']
        status, rights_basis = license_decision(metadata.get('licence'))
        if status != 'APPROVED':
            raise ValueError('OpenML rights not approved: ' + did)
        selected.append({'dataset_id': did, 'family_id': rec['alias_cluster_id'], 'source': 'OpenML',
                         'source_name': rec['display_name'], 'task_type': task, 'target_column': target,
                         'feature_policy': policy, 'target_evidence': reason,
                         'license': metadata['licence'], 'license_source': document['source_url'],
                         'license_status': 'APPROVED_GENERAL', 'rights_basis': rights_basis,
                         'source_metadata_sha256': digest((RESCUE / 'inputs/openml_descriptions' / f'{number}.json').read_bytes()),
                         'rows_metadata': rec['rows'], 'features_metadata': rec['feature_count'],
                         'alias_cluster_members': [x['canonical_dataset_id'] for x in registry['datasets']
                                                   if x['alias_cluster_id'] == rec['alias_cluster_id']]})
    for number, (target, task, reason) in UCI.items():
        did = f'uci:{number}'
        rec = by_id[did]
        if rec['alias_cluster_id'] in reserve | exposed | uncertain | occupied:
            raise ValueError('UCI rescue alias blocked: ' + did)
        rights = uci_rights(number, rec)
        if rights['license_status'] != 'APPROVED_GENERAL':
            raise ValueError('UCI rights not approved: ' + did)
        other_targets = [x for x in rec.get('declared_targets', []) if x != target]
        if number == 383:
            other_targets = ['Hinselmann', 'Schiller', 'Citology', 'Dx:Cancer', 'Dx:CIN', 'Dx:HPV', 'Dx']
        policy = {'drop': other_targets}
        if number == 579:
            frame, _, _ = uci_frame({'dataset_id': did})
            policy['drop'] += [frame.columns[i - 1] for i in (93, 94, 95, 100, 101, 102, 103, 104, 105)]
        selected.append({'dataset_id': did, 'family_id': rec['alias_cluster_id'], 'source': 'UCI',
                         'source_name': rec['display_name'], 'task_type': task, 'target_column': target,
                         'feature_policy': policy, 'target_evidence': reason,
                         'license': rights['license'], 'license_source': rights['license_source'],
                         'license_status': rights['license_status'], 'rights_basis': 'VERIFIED_PRIMARY_UCI_LICENSE',
                         'source_metadata_sha256': rights['landing_page_sha256'],
                         'rows_metadata': rec['rows'], 'features_metadata': rec['feature_count'],
                         'alias_cluster_members': [x['canonical_dataset_id'] for x in registry['datasets']
                                                   if x['alias_cluster_id'] == rec['alias_cluster_id']]})
    number = 45688
    rec = by_id[f'openml:{number}']
    if rec['alias_cluster_id'] in reserve | exposed | uncertain | occupied:
        raise ValueError('Teaching-assistant alias blocked')
    rights = uci_rights(100, by_id['uci:100'])
    if rights['license_status'] != 'APPROVED_GENERAL':
        raise ValueError('Teaching-assistant primary rights blocked')
    proof = teaching_assistant_identity()
    selected.append({'dataset_id': f'openml:{number}', 'family_id': rec['alias_cluster_id'],
                     'source': 'OpenML', 'source_name': rec['display_name'], 'task_type': 'MULTICLASS',
                     'target_column': 'class', 'feature_policy': {'drop': ['ID']},
                     'target_evidence': 'UCI Teaching Assistant Evaluation declares 3-class class; raw OpenML values exactly match UCI.',
                     'license': rights['license'], 'license_source': rights['license_source'],
                     'license_status': rights['license_status'], 'rights_basis': 'VERIFIED_PRIMARY_UCI_LICENSE_WITH_ROW_IDENTITY',
                     'source_metadata_sha256': digest((RESCUE / 'inputs/openml_descriptions/45688.json').read_bytes()),
                     'source_identity_proof': proof, 'rows_metadata': rec['rows'],
                     'features_metadata': rec['feature_count'],
                     'alias_cluster_members': [rec['canonical_dataset_id'], 'uci:100']})
    if len({x['family_id'] for x in selected}) != len(selected):
        raise ValueError('New selections include duplicate alias clusters')
    return selected


def materialize(spec):
    did = spec['dataset_id']
    path = RESCUE / 'expansion_receipts' / (did.replace(':', '_') + '.json')
    policy_hash = digest(encoded(spec))
    if path.exists():
        receipt = read(path)
        if receipt.get('policy_sha256') != policy_hash:
            raise ValueError('Expansion policy drift: ' + did)
        if receipt['status'] == 'CERTIFIED':
            data = ROOT / receipt['data_path']
            if not data.is_file() or file_sha(data) != receipt['data_sha256']:
                raise ValueError('Expansion payload drift: ' + did)
        return receipt
    start = time.monotonic()
    try:
        frame, raw, ignored = source_frame(spec)
        if spec['target_column'] not in frame:
            raise ValueError('DECLARED_TARGET_COLUMN_MISSING')
        frame, transformations = transform(frame, spec, spec['feature_policy'])
        payload, profile = normalize(spec, frame, ignored,
                                     allow_high_cardinality=frozenset(spec['feature_policy'].get('allow', [])))
        payload['cv_policy'] = 'STRATIFIED_5_FOLD' if payload['task_type'] in {'BINARY', 'MULTICLASS'} else 'K_FOLD_5'
        payload['rescue_group'] = 'LICENSE_REVIEW' if did == 'openml:45688' else 'DISCOVERY'
        payload['source_feature_transformations'] = transformations
        data_path = RESCUE / 'expansion_datasets' / (did.replace(':', '_') + '.json')
        atomic_write(data_path, payload)
        receipt = {'status': 'CERTIFIED', 'dataset_id': did, 'family_id': spec['family_id'],
                   'task_type': payload['task_type'], 'cv_policy': payload['cv_policy'],
                   'policy_sha256': policy_hash, 'data_path': str(data_path.relative_to(ROOT)),
                   'data_sha256': file_sha(data_path), 'raw_path': str(raw.relative_to(ROOT)),
                   'raw_sha256': file_sha(raw), 'license': spec['license'],
                   'license_source': spec['license_source'], 'license_status': spec['license_status'],
                   'sampling_seed': 62052, 'maximum_rows': 20000,
                   'transformations': transformations, 'elapsed_seconds': round(time.monotonic() - start, 3),
                   **profile}
    except Exception as exc:
        receipt = {'status': 'QUARANTINED', 'dataset_id': did, 'family_id': spec['family_id'],
                   'policy_sha256': policy_hash, 'error_class': type(exc).__name__,
                   'reason': str(exc)[:300], 'elapsed_seconds': round(time.monotonic() - start, 3)}
    atomic_write(path, receipt)
    return receipt


def main():
    verify_phase0()
    if digest((ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    selected = selections()
    review = []
    discovery = read(OUT / 'PHASE2A_RESCUE_DISCOVERY_METADATA.json')
    rights_by_id = {x['dataset_id']: x for x in selected}
    for number in REVIEW_PENDING:
        did = f'openml:{number}'
        row = next(x for x in discovery['candidates'] if x['dataset_id'] == did)
        if did == 'openml:45688':
            status, reason, source = 'APPROVED_GENERAL', 'UCI primary CC BY 4.0; exact 151-row source match', rights_by_id[did]['license_source']
        elif did == 'openml:46981':
            status, reason, source = 'RESTRICTED', 'Original Zenodo record declares CC BY-NC 4.0', 'https://zenodo.org/api/records/7669442'
        elif did in {'openml:46999', 'openml:46863'}:
            status, reason, source = 'APPROVED_GENERAL', 'UCI primary CC BY 4.0; same-source UCI family selected once', 'https://archive.ics.uci.edu/dataset/' + ('383' if number == 46999 else '193')
        else:
            decision, reason = license_decision(row['license'])
            status = 'APPROVED_GENERAL' if decision == 'APPROVED' else 'RESTRICTED' if decision == 'RESTRICTED' else 'PENDING_LEGAL_REVIEW'
            source = row['source_url']
        review.append({'dataset_id': did, 'family_id': row['family_id'], 'license_name':
                       ('CC BY 4.0' if number in (45688, 46999, 46863) else 'CC BY-NC 4.0' if number == 46981 else row['license']),
                       'license_source': source, 'license_status': status,
                       'research_use_allowed': status == 'APPROVED_GENERAL',
                       'redistribution_permitted': status == 'APPROVED_GENERAL',
                       'commercial_use_allowed': status == 'APPROVED_GENERAL',
                       'rights_reason': reason, 'admitted': did == 'openml:45688',
                       'admission_note': 'Exact UCI row identity' if did == 'openml:45688' else 'Task/lineage/rights gate or alternate representative'})
    for number in UCI:
        rights = uci_rights(number)
        review.append({'dataset_id': f'uci:{number}', 'family_id': rights_by_id[f'uci:{number}']['family_id'],
                       'license_name': rights['license'], 'license_source': rights['license_source'],
                       'license_status': rights['license_status'], 'research_use_allowed': rights['allowed_research_use'],
                       'redistribution_permitted': rights['redistribution_permitted_with_attribution'],
                       'commercial_use_allowed': rights['commercial_use_permitted_with_attribution'],
                       'rights_reason': 'Primary UCI CC BY 4.0 page', 'admitted': True,
                       'admission_note': 'Source target and alternate-target exclusion reviewed'})
    atomic_write(OUT / 'PHASE2A_LICENSE_REVIEW.json', {'schema_version': '2.0',
                 'reviewed_candidate_count': len(review), 'preselected_admission_count': sum(x['admitted'] for x in review),
                 'records': review, 'public_model_outcomes_inspected': False})
    atomic_write(RESCUE / 'expansion_selection.json', {'schema_version': '2.0',
                 'selected_count': len(selected), 'families': selected, 'confirmatory_intersection': 0})
    counts = Counter()
    for spec in selected:
        receipt = materialize(spec)
        counts[receipt['status']] += 1
        print(json.dumps({'dataset_id': spec['dataset_id'], 'status': receipt['status'],
                          'reason': receipt.get('reason')}, sort_keys=True), flush=True)
    print(json.dumps({'selected': len(selected), 'counts': dict(counts)}, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
