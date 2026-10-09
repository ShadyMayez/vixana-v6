"""Certify the Phase-2A rescue without changing either sealed pool or prior gate."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, EXPOSURES, atomic_write
from modeling_dataset_phase2a_certify import content_sketch
from modeling_dataset_phase2a_materialize import file_sha

PRIOR_MANIFEST_SHA = 'dfc53e7156bcafb3f50a8cb2bbad7f602eff8a6c76d14e9f9a27556cec8aca1b'
PRIOR_GATE_SHA = '920bf426c3aa5d5f39b154577c1de87e3fee02bd7230de725da420dc83733817'
PHASE0_SHA = 'a84bfdbb4c75beadef4a1f87ca61999430068097f8f44810b7dd1bdbf0ab4b14'


def source_record(spec, group):
    did = spec['dataset_id']
    folder = 'expansion_receipts' if group == 'DISCOVERY' else 'materialization_receipts'
    receipt = read(OUT / 'rescue' / folder / (did.replace(':', '_') + '.json'))
    if receipt['status'] != 'CERTIFIED' or receipt['family_id'] != spec['family_id']:
        return None, {'dataset_id': did, 'reason': receipt.get('reason', 'NOT_CERTIFIED')}
    if group == 'DISCOVERY' and receipt['license_status'] != 'APPROVED_GENERAL':
        raise ValueError('Expansion rights drift: ' + did)
    if group != 'DISCOVERY' and spec['license_status'] != 'APPROVED':
        raise ValueError('Rescue rights drift: ' + did)
    path = ROOT / receipt['data_path']
    raw = ROOT / receipt['raw_path']
    if not path.is_file() or file_sha(path) != receipt['data_sha256']:
        raise ValueError('Payload hash drift: ' + did)
    if not raw.is_file() or file_sha(raw) != receipt['raw_sha256']:
        raise ValueError('Raw hash drift: ' + did)
    payload = read(path)
    if (payload['source_dataset_id'], payload['source_family_id'], payload['task_type']) != (did, spec['family_id'], receipt['task_type']):
        raise ValueError('Payload identity drift: ' + did)
    rows = len(payload['targets'])
    if rows != receipt['materialized_rows'] or len(payload['data']) != receipt['features'] or any(len(v) != rows for v in payload['data'].values()):
        raise ValueError('Payload dimensions drift: ' + did)
    if not 0 < rows <= 20000 or receipt['sampling_seed'] != 62052:
        raise ValueError('Sampling policy drift: ' + did)
    counts = Counter(map(str, payload['targets']))
    task = receipt['task_type']
    if task in {'BINARY', 'MULTICLASS'}:
        expected = 'STRATIFIED_3_FOLD_RARE_CLASS' if min(counts.values()) < 5 else 'STRATIFIED_5_FOLD'
        if len(counts) < 2 or (task == 'BINARY') != (len(counts) == 2) or min(counts.values()) < 3:
            raise ValueError('Class policy failure: ' + did)
    elif task == 'REGRESSION':
        expected = 'K_FOLD_5'
        if len(counts) < 5:
            raise ValueError('Regression target failure: ' + did)
    else:
        raise ValueError('Task type failure: ' + did)
    if receipt['cv_policy'] != expected or payload['cv_policy'] != expected:
        raise ValueError('Fold policy drift: ' + did)
    item = {**spec, 'alias_cluster_id': spec['family_id'], 'status': 'CERTIFIED_DEVELOPMENT',
            'task_type': task, 'rows': rows, 'features': receipt['features'], 'materialized_rows': rows,
            'materialized_features': receipt['features'], 'numeric_features': receipt['numeric_features'],
            'categorical_features': receipt['categorical_features'], 'class_counts': receipt['class_counts'],
            'license_status': 'APPROVED_GENERAL', 'cv_policy': expected,
            'identity_confidence': 'HIGH_SOURCE_AND_HASH_VERIFIED',
            'confirmatory_overlap': False, 'historical_overlap': False, 'diagnostic_overlap': False,
            'admission_reason': spec.get('target_evidence') or spec.get('review_reason') or group,
            'rescue_group': 'LICENSE_REVIEW' if group == 'DISCOVERY' and (did.startswith('uci:') or did == 'openml:45688') else group,
            'data_path': receipt['data_path'], 'data_sha256': receipt['data_sha256'],
            'raw_path': receipt['raw_path'], 'raw_sha256': receipt['raw_sha256'],
            'source_feature_transformations': receipt['transformations'],
            'content_sketch': content_sketch(payload)}
    if 'CC BY' in str(spec.get('license', '')).upper():
        item['license_obligations'] = ['ATTRIBUTION']
    if spec.get('rights_basis') == 'EXPLICIT_VERSIONED_SHAREALIKE_LOCAL_ANALYSIS':
        item['license_obligations'] = ['ATTRIBUTION', 'SHARE_ALIKE_IF_DERIVED_DATA_REDISTRIBUTED']
    return item, None


def main():
    verify_phase0()
    if digest((PHASE0 / 'PHASE0_SEAL_MANIFEST.json').read_bytes()) != PHASE0_SHA:
        raise ValueError('Phase-0 seal drift')
    if digest((ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json').read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal drift')
    if digest((OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json').read_bytes()) != PRIOR_MANIFEST_SHA:
        raise ValueError('Original development manifest changed')
    if digest((OUT / 'PHASE2A_DEVELOPMENT_POOL_GATE.json').read_bytes()) != PRIOR_GATE_SHA:
        raise ValueError('Original gate changed')
    baseline = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')
    if baseline['family_count'] != 142 or len(baseline['families']) != 142:
        raise ValueError('Baseline family count drift')
    registry = read(PHASE0 / 'DATASET_REGISTRY.json')
    by_id = {r['canonical_dataset_id']: r for r in registry['datasets']}
    reserve = {f['alias_cluster_id'] for f in read(PHASE0 / 'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    exposed = {r['alias_cluster_id'] for r in registry['datasets'] if set(r.get('exposures', [])) & EXPOSURES}
    unresolved = {by_id[e[k]]['alias_cluster_id'] for e in read(PHASE0 / 'CONTAMINATION_REGISTRY.json')['edges']
                  if e['relationship'] == 'UNRESOLVED' for k in ('dataset_A', 'dataset_B')}
    selected = []
    metadata = {x['dataset_id']: x for x in read(OUT / 'PHASE2A_METADATA_QUALIFIED.json')['families']}
    review_names = [('HIGH_CARDINALITY', 'PHASE2A_HIGH_CARDINALITY_REVIEW.json'),
                    ('RARE_CLASS', 'PHASE2A_RARE_CLASS_REVIEW.json'), ('TARGET', 'PHASE2A_TARGET_REVIEW.json')]
    for group, filename in review_names:
        for row in read(OUT / filename)['records']:
            if row['admitted']:
                spec = {**metadata[row['dataset_id']], 'review_reason': row.get('reason') or row.get('classification') or group}
                if group == 'TARGET':
                    spec['task_type'] = row['corrected_task_type']
                selected.append((group, spec))
    for spec in read(OUT / 'rescue/expansion_selection.json')['families']:
        selected.append(('DISCOVERY', spec))
    certified = list(baseline['families'])
    clusters = {x['family_id'] for x in certified}
    exact = {x['content_sketch']['content_multiset_sha256']: x['dataset_id'] for x in certified}
    column = {x['content_sketch']['unnamed_column_multiset_sha256']: x['dataset_id'] for x in certified}
    admitted, quarantine = [], []
    for group, spec in selected:
        did, cluster = spec['dataset_id'], spec['family_id']
        if cluster != by_id[did]['alias_cluster_id']:
            raise ValueError('Registry alias drift: ' + did)
        if cluster in reserve | exposed | unresolved:
            quarantine.append({'dataset_id': did, 'reason': 'PROTECTED_OR_EXPOSED_ALIAS_CLUSTER'}); continue
        if cluster in clusters:
            quarantine.append({'dataset_id': did, 'reason': 'ALIAS_CLUSTER_ALREADY_OCCUPIED'}); continue
        item, failure = source_record(spec, group)
        if failure:
            quarantine.append(failure); continue
        sketch = item['content_sketch']
        fp = sketch['content_multiset_sha256']
        cf = sketch['unnamed_column_multiset_sha256']
        if fp in exact:
            quarantine.append({'dataset_id': did, 'reason': 'IDENTICAL_CONTENT_TO_' + exact[fp]}); continue
        if cf in column:
            quarantine.append({'dataset_id': did, 'reason': 'COLUMN_VALUE_FINGERPRINT_COLLISION:' + column[cf]}); continue
        clusters.add(cluster); exact[fp] = did; column[cf] = did
        certified.append(item); admitted.append(item)
    if len(clusters) != len(certified):
        raise ValueError('Certified cluster uniqueness failure')
    if clusters & reserve:
        raise ValueError('Confirmatory overlap')
    counts = Counter(x['task_type'] for x in certified)
    groups = Counter(x['rescue_group'] for x in admitted)
    total = len(certified)
    status = ('PASS_READY_FOR_PHASE2B_HUMAN_REVIEW' if total >= 180 else
              'PARTIAL_PASS_HUMAN_DECISION_REQUIRED' if total >= 150 else
              'BLOCKED_INSUFFICIENT_FAMILIES')
    prior_reasons = {x['dataset_id']: x['reason'] for x in baseline['quarantine']}
    fields = {'PHASE2A_RESCUE_STATUS': status, 'STARTING_CERTIFIED_FAMILIES': 142,
              'FINAL_CERTIFIED_FAMILIES': total, 'NEWLY_RECOVERED_FAMILIES': len(admitted),
              'BINARY_FINAL': counts['BINARY'], 'MULTICLASS_FINAL': counts['MULTICLASS'],
              'REGRESSION_FINAL': counts['REGRESSION'], 'ALIAS_UNRESOLVED_REVIEWED': 17,
              'ALIAS_RECOVERED': 0, 'HIGH_CARDINALITY_REVIEWED': 21,
              'HIGH_CARDINALITY_RECOVERED': groups['HIGH_CARDINALITY'],
              'RARE_CLASS_REVIEWED': 11, 'RARE_CLASS_RECOVERED_WITH_3FOLD': groups['RARE_CLASS'],
              'REGRESSION_TARGET_INVALID_REVIEWED': 13,
              'REGRESSION_TARGET_RECOVERED': sum(x['rescue_group'] == 'TARGET' and prior_reasons.get(x['dataset_id']) == 'REGRESSION_TARGET_INVALID' for x in admitted),
              'CLASS_COUNT_CONTRADICTIONS_REVIEWED': 5,
              'CLASS_COUNT_RECOVERED': sum(x['rescue_group'] == 'TARGET' and prior_reasons.get(x['dataset_id']) == 'CLASS_COUNT_CONTRADICTS_TASK' for x in admitted),
              'SOURCE_FAILURES_RETRIED': 3, 'SOURCE_FAILURES_RECOVERED': 1,
              'SOURCE_FAILURES_ADMITTED': 0,
              'LICENSE_CANDIDATES_REVIEWED': read(OUT / 'PHASE2A_LICENSE_REVIEW.json')['reviewed_candidate_count'],
              'LICENSE_CANDIDATES_ADMITTED': groups['LICENSE_REVIEW'],
              'DISCOVERY_ADMITTED': groups['DISCOVERY'],
              'CONFIRMATORY_INTERSECTION': 0, 'CONFIRMATORY_EXECUTIONS': 0,
              'PUBLIC_PERFORMANCE_OUTCOMES_MINED': 0, 'MODEL_FITS_EXECUTED': 0,
              'LLM_TRAINING_EXECUTED': 'NO', 'PHASE2B_STARTED': 'NO',
              'NEXT_STEP': 'HUMAN_REVIEW_BEFORE_PHASE2B', 'STOP_MARKER': 'READY_FOR_HUMAN_REVIEW'}
    manifest = {'schema_version': '2.0', 'supersedes_sha256': PRIOR_MANIFEST_SHA,
                'phase0_seal_sha256': PHASE0_SHA, 'phase1_seal_sha256': PHASE1_SHA,
                'family_count': total, 'new_family_count': len(admitted), 'task_counts': dict(counts),
                'confirmatory_intersection': 0, 'families': certified, 'rescue_quarantine': quarantine,
                'model_fits_executed': 0, 'phase2b_started': False}
    atomic_write(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json', manifest)
    audit = {'schema_version': '2.0', 'fields': fields, 'baseline_manifest_sha256': PRIOR_MANIFEST_SHA,
             'baseline_gate_sha256': PRIOR_GATE_SHA, 'new_manifest_sha256': file_sha(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json'),
             'newly_admitted': [{k: x[k] for k in ('dataset_id','family_id','alias_cluster_id','source','task_type','rows','features','license_status','admission_reason','identity_confidence','cv_policy','confirmatory_overlap','historical_overlap','diagnostic_overlap','rescue_group')} for x in admitted],
             'quarantine': quarantine,
             'source_failure_note': 'One source retry downloaded, but the stock time-series task was not admitted; both HTTP 404s remained unavailable.',
             'duplicate_screen': 'Phase-0 typed content and column fingerprints over first 512 deterministic materialized rows, plus exact raw/payload hashes and Phase-0 alias clusters.',
             'human_review_required': True, 'public_model_outcomes_inspected': False}
    atomic_write(OUT / 'PHASE2A_RESCUE_AUDIT.json', audit)
    gate = {'schema_version': '2.0', 'decision': status, 'certified_family_count': total,
            'binary_count': counts['BINARY'], 'multiclass_count': counts['MULTICLASS'],
            'regression_count': counts['REGRESSION'], 'confirmatory_intersection': 0,
            'phase2b_started': False, 'human_review_required': True,
            'previous_gate_sha256': PRIOR_GATE_SHA,
            'new_manifest_sha256': audit['new_manifest_sha256'], 'stop_marker': 'READY_FOR_HUMAN_REVIEW'}
    atomic_write(OUT / 'PHASE2A_DEVELOPMENT_POOL_GATE_V2.json', gate)
    lines = ['# Phase 2A development pool rescue', '',
             f'**Status:** {status}', '',
             f'{total} certified independent development families, up from 142: '
             f'{counts["BINARY"]} binary, {counts["MULTICLASS"]} multiclass, {counts["REGRESSION"]} regression.', '',
             '## Certification', '',
             'The Phase 0 and Phase 1 seals, original development manifest, and original gate hashes were verified. '
             'The sealed confirmatory reserve has zero alias intersection. No confirmatory raw rows, public model outcomes, model fits, or Phase 2B execution were used.', '',
             'All new families have source and target evidence, explicit approved rights, deterministic ingestion receipts, raw and materialized SHA-256 hashes, '
             'typed content fingerprints, and a recorded fold policy. Attribution and share-alike duties remain attached to applicable source records.', '',
             f'Alias review: 17 inspected, 0 recovered. High-cardinality review: 21 inspected, {groups["HIGH_CARDINALITY"]} admitted. '
             f'Rare-class review: 11 inspected, {groups["RARE_CLASS"]} admitted with a predeclared three-fold policy. '
             f'Target review: 18 inspected, {groups["TARGET"]} admitted. Source failures: 3 retried, 1 raw source recovered, 0 admitted. '
             f'Rights review: {fields["LICENSE_CANDIDATES_REVIEWED"]} inspected, {groups["LICENSE_REVIEW"]} admitted. '
             f'Additional discovery: {groups["DISCOVERY"]} admitted.', '',
             'Category review records use `admitted` for selection into rematerialization; final admission is the `newly_admitted` list in the rescue audit. The rare-class text task failed raw validation, and the solar-flare task was excluded by the historical-exposure firewall.', '',
             '## Human review', '',
             'Review `PHASE2A_RESCUE_AUDIT.json`, `DEVELOPMENT_FAMILY_MANIFEST_V2.json`, the category review files, '
             'and `PHASE2A_DEVELOPMENT_POOL_GATE_V2.json` before authorizing Phase 2B. '
             'The original manifest and gate remain intact. Stop marker: `READY_FOR_HUMAN_REVIEW`.', '',
             '## Required fields', '']
    lines += [f'- {key} = {value}' for key, value in fields.items()]
    (OUT / 'PHASE2A_RESCUE_REPORT.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({'gate': gate, 'new_group_counts': dict(groups), 'quarantined': quarantine}, sort_keys=True))


if __name__ == '__main__':
    main()
