"""Emit the Phase-2 hard-stop report from certified Phase-2A evidence."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, atomic_write


def main():
    verify_phase0()
    phase0 = PHASE0 / 'PHASE0_SEAL_MANIFEST.json'
    phase1 = ROOT / 'artifacts/modeling_dataset_v2/phase1/PHASE1_SEAL_MANIFEST.json'
    if digest(phase1.read_bytes()) != PHASE1_SHA:
        raise ValueError('Phase-1 seal changed')
    for relative_path, expected in read(phase1)['critical_artifact_sha256'].items():
        path = ROOT / relative_path
        if not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError('Phase-1 artifact changed: ' + relative_path)
    manifest = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST.json')
    gate = read(OUT / 'PHASE2A_DEVELOPMENT_POOL_GATE.json')
    alias = read(OUT / 'PHASE2_ALIAS_AUDIT.json')
    meta = read(OUT / 'PHASE2A_METADATA_QUALIFIED.json')
    rights = read(OUT / 'PHASE2_LICENSE_MANIFEST.json')
    if gate['total_certified_development_families'] != len(manifest['families']):
        raise ValueError('Phase-2A gate count drift')
    if gate['decision'] != 'STOP_INSUFFICIENT_DEVELOPMENT_FAMILIES':
        raise ValueError('This report is only for the <150 hard stop')
    if manifest['phase0_seal_sha256'] != digest(phase0.read_bytes()):
        raise ValueError('Phase-0 authority drift')
    if manifest['phase1_seal_sha256'] != PHASE1_SHA:
        raise ValueError('Phase-1 authority drift')
    if alias['confirmatory_intersection'] != 0:
        raise ValueError('Confirmatory overlap')
    if any(f['license_status'] != 'APPROVED' for f in manifest['families']):
        raise ValueError('Unapproved license in development pool')

    quarantine = Counter(x['reason'] for x in manifest['quarantine'])
    license_blocked = len({x['family_id'] for x in meta['quarantine']
                           if x['reason'].startswith('LICENSE_')})
    unresolved_offered = len({x['family_id'] for x in meta['quarantine']
                              if x['reason'] == 'UNRESOLVED_ALIAS_CLUSTER'})
    disk_bytes = sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file())
    qc = {
        'schema_version': '1.0',
        'phase2_status': 'BLOCKED_INSUFFICIENT_INDEPENDENT_DEVELOPMENT_FAMILIES',
        'phase0_seal_valid': True,
        'phase1_seal_valid': True,
        'confirmatory_intersection': 0,
        'confirmatory_executions': 0,
        'confirmatory_public_outcomes_mined': 0,
        'certified_development_families': manifest['family_count'],
        'development_pool_gate': gate['decision'],
        'all_selected_families_have_approved_source_rights': True,
        'raw_quarantine_count': len(manifest['quarantine']),
        'raw_quarantine_reasons': dict(quarantine),
        'exact_content_duplicate_quarantine_count': alias['duplicate_content_quarantine_count'],
        'metadata_alias_unresolved_cluster_count': alias['unresolved_cluster_count'],
        'phase2a_unresolved_offered_family_count': unresolved_offered,
        'license_blocked_candidate_families': license_blocked,
        'phase2b_started': False,
        'supervised_physical_fits': 0,
        'unsupervised_physical_fits': 0,
        'not_applicable_cells_executed': 0,
        'llm_training_steps': 0,
        'phase3_started': False,
        'warehouse_qc': 'PHASE2A_GATE_FAILED; PHASE2B_NOT_EXECUTED',
    }
    atomic_write(OUT / 'PHASE2_QC_REPORT.json', qc)
    projection = {
        'schema_version': '1.0',
        'status': 'NOT_APPLICABLE_DEVELOPMENT_POOL_HARD_STOP',
        'certified_families': manifest['family_count'],
        'minimum_families_to_start_phase2b': 180,
        'applicable_evaluations': None,
        'physical_fits': 0,
        'cpu_core_hours_projected': None,
        'gpu_hours_projected': None,
        'wall_time_projected': None,
        'oof_disk_gb_projected': None,
        'reason': 'Phase 2B cannot start below 150 certified independent development families.',
    }
    atomic_write(OUT / 'PHASE2_COST_PROJECTION.json', projection)
    fields = {
        'PHASE2_STATUS': qc['phase2_status'],
        'PHASE0_SEAL_VERIFIED': 'TRUE', 'PHASE1_SEAL_VERIFIED': 'TRUE',
        'DEVELOPMENT_FAMILIES_TOTAL': manifest['family_count'],
        'BINARY_FAMILIES': gate['binary_count'],
        'MULTICLASS_FAMILIES': gate['multiclass_count'],
        'REGRESSION_FAMILIES': gate['regression_count'],
        'SYNTHETIC_FAMILIES': 0,
        'NEW_FAMILIES_ADDED_IN_PHASE2': gate['new_families_added'],
        'UNRESOLVED_ALIAS_FAMILIES': unresolved_offered,
        'LICENSE_BLOCKED_FAMILIES': license_blocked,
        'CLASSIFICATION_CANDIDATES': 32, 'REGRESSION_CANDIDATES': 26,
        'CLUSTERING_CANDIDATES': 18, 'ANOMALY_CANDIDATES': 12,
        'DIM_REDUCTION_CANDIDATES': 12,
        'SUPERVISED_COMPLETE_OOF_EVALUATIONS': 0,
        'SUPERVISED_PHYSICAL_FITS': 0,
        'CONFIRMATION_PASS_EVALUATIONS': 0,
        'CLUSTERING_EVALUATIONS': 0, 'ANOMALY_EVALUATIONS': 0,
        'DIM_REDUCTION_EVALUATIONS': 0, 'LANDMARKER_EVALUATIONS': 0,
        'TIMEOUTS': 0, 'FIT_FAILURES': 0, 'OOM_FAILURES': 0,
        'NOT_APPLICABLE_CELLS': 'NOT_COMPUTED_PHASE2B_NOT_STARTED',
        'CPU_CORE_HOURS': 'NOT_MEASURED_FOR_PHASE2A',
        'GPU_HOURS': 0,
        'DISK_USED_GB': round(disk_bytes / 1e9, 3),
        'OOF_PREDICTION_COVERAGE': 'NOT_APPLICABLE_PHASE2B_NOT_STARTED',
        'CONFIRMATORY_FAMILIES_CONSUMED': 0,
        'CONFIRMATORY_PUBLIC_OUTCOMES_MINED': 0,
        'PHASE0_ARTIFACTS_MODIFIED': 'NO', 'PHASE1_ARTIFACTS_MODIFIED': 'NO',
        'LLM_TRAINING_EXECUTED': 'NO', 'PHASE3_STARTED': 'NO',
        'WAREHOUSE_QC': qc['warehouse_qc'],
        'NEXT_STEP': 'HUMAN_REVIEW_OF_DEVELOPMENT_POOL_GAP',
        'STOP_MARKER': 'READY_FOR_HUMAN_REVIEW',
        'MODELING_DATASET_V2_PHASE2': qc['phase2_status'],
    }
    lines = ['# Phase 2A development pool report', '',
             'Phase 2B was not started because the certified independent development pool has '
             f"{manifest['family_count']} families, below the specified hard stop of 150.", '',
             '## Required fields', '']
    lines += [f'- {key} = {value}' for key, value in fields.items()]
    lines += ['', '## Evidence', '',
              f"- Metadata qualified: {meta['family_count']} families; raw or duplicate quarantine: {len(manifest['quarantine'])}.",
              f"- Exact content duplicate families removed: {alias['duplicate_content_quarantine_count']}.",
              f"- Prior Phase-0 development families retained after raw checks: {sum(f['inherited_phase0_development'] for f in manifest['families'])}.",
              '- New families use frozen Phase-0 alias clusters; confirmatory intersection is zero.',
              '- Public model outcomes were not used; no candidate evaluation or model training ran.',
              '- Versioned CC BY-SA data, if present, retain attribution, change notice, and share-alike obligations in the license manifest.',
              '', '## Raw quarantine reasons', '']
    lines += [f'- {reason}: {count}' for reason, count in sorted(quarantine.items())]
    lines += ['', 'The 50-family confirmatory reserve and both sealed input phases remain untouched.', '']
    (OUT / 'PHASE2_REPORT.md').write_text('\n'.join(lines))
    print(json.dumps({'status': qc['phase2_status'], 'families': manifest['family_count'],
                      'license_blocked': license_blocked, 'disk_gb': fields['DISK_USED_GB']}, sort_keys=True))


if __name__ == '__main__':
    main()
