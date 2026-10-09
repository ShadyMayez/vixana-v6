"""Immutable input verification and resource projection for Phase 2B."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from modeling_dataset_phase1 import PHASE0, digest, read, verify_phase0
from modeling_dataset_phase2a_discover import OUT, PHASE1_SHA, atomic_write

PHASE1 = ROOT / 'artifacts/modeling_dataset_v2/phase1'
MANIFEST_SHA = '579a469bedf4c2b87462495b4db6f6bd155d5d7c66f551e4890236cc334f5a9e'
PHASE0_SHA = 'a84bfdbb4c75beadef4a1f87ca61999430068097f8f44810b7dd1bdbf0ab4b14'
UNIVERSES = {'classification': ('PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json', 32),
             'regression': ('PHASE1_FINAL_SUPERVISED_REGRESSION_UNIVERSE.json', 26),
             'clustering': ('PHASE1_FINAL_CLUSTERING_UNIVERSE.json', 18),
             'anomaly': ('PHASE1_FINAL_ANOMALY_UNIVERSE.json', 12),
             'dimensionality_reduction': ('PHASE1_FINAL_DIM_REDUCTION_UNIVERSE.json', 12)}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def authority():
    verify_phase0()
    if sha(PHASE0 / 'PHASE0_SEAL_MANIFEST.json') != PHASE0_SHA:
        raise ValueError('Phase-0 seal drift')
    if sha(PHASE1 / 'PHASE1_SEAL_MANIFEST.json') != PHASE1_SHA:
        raise ValueError('Phase-1 seal drift')
    if sha(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json') != MANIFEST_SHA:
        raise ValueError('Phase-2A development manifest drift')
    seal = read(PHASE1 / 'PHASE1_SEAL_MANIFEST.json')
    for relative, expected in seal['critical_artifact_sha256'].items():
        path = ROOT / relative
        if not path.is_file() or sha(path) != expected:
            raise ValueError('Phase-1 critical artifact drift: ' + relative)
    manifest = read(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json')
    families = manifest['families']
    counts = Counter(x['task_type'] for x in families)
    if len(families) != 184 or counts != {'BINARY': 62, 'MULTICLASS': 42, 'REGRESSION': 80}:
        raise ValueError('Certified family count drift')
    reserve = {f['alias_cluster_id'] for f in read(PHASE0 / 'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    clusters = {x['family_id'] for x in families}
    if len(clusters) != 184 or clusters & reserve:
        raise ValueError('Confirmatory overlap or duplicate family')
    universes = {}
    for name, (filename, expected) in UNIVERSES.items():
        path = PHASE1 / filename
        doc = read(path)
        if len(doc['candidate_configs']) != expected or len(set(doc['candidate_ids'])) != expected:
            raise ValueError('Sealed candidate count drift: ' + name)
        if [x['candidate_id'] for x in doc['candidate_configs']] != doc['candidate_ids']:
            raise ValueError('Sealed candidate order drift: ' + name)
        universes[name] = doc
    return families, universes


def projection(families, universes):
    # Phase-1 local pilot timings are resource evidence; no public outcomes are read.
    # 2.556 s and 7.649 s are respectively the observed median and p90 across
    # 3,084 local Phase-1 candidate receipts, including two timeout receipts.
    primary_cells = sum(32 if f['task_type'] != 'REGRESSION' else 26 for f in families)
    folds = sum((3 if f.get('cv_policy') == 'STRATIFIED_3_FOLD_RARE_CLASS' else 5) *
                (32 if f['task_type'] != 'REGRESSION' else 26) for f in families)
    confirmation_cells = 8 * len(families)
    confirmation_fits = sum(8 * (3 if f.get('cv_policy') == 'STRATIFIED_3_FOLD_RARE_CLASS' else 5) for f in families)
    predicted_rows = sum(f['materialized_rows'] * (32 if f['task_type'] != 'REGRESSION' else 26) for f in families)
    disk = shutil.disk_usage(OUT)
    try:
        import psutil
        ram_available = psutil.virtual_memory().available
    except ImportError:
        ram_available = 0
    median_s, p90_s = 2.556, 7.649
    # Conservative multiplier for larger Phase-2A samples and fresh process startup.
    projected_seconds = (primary_cells + confirmation_cells) * p90_s * 2.0
    oof_bytes = predicted_rows * 80  # row ID, prediction vector, target and metadata in compressed columnar form
    doc = {'schema_version': '1.0', 'status': 'PROJECTED_BEFORE_PHASE2B_FITS',
           'phase0_seal_sha256': PHASE0_SHA, 'phase1_seal_sha256': PHASE1_SHA,
           'development_manifest_sha256': MANIFEST_SHA,
           'certified_families': len(families), 'classification_candidates': 32,
           'regression_candidates': 26, 'supervised_primary_cells': primary_cells,
           'supervised_primary_physical_fits_if_successful': folds,
           'confirmation_cells_if_all_families_have_eight_successes': confirmation_cells,
           'confirmation_physical_fits_if_successful': confirmation_fits,
           'predicted_primary_oof_rows': predicted_rows,
           'phase1_local_receipt_runtime_median_seconds': median_s,
           'phase1_local_receipt_runtime_p90_seconds': p90_s,
           'estimated_cpu_core_hours': round(projected_seconds / 3600, 2),
           'estimated_gpu_hours': 0.0,
           'estimated_serial_wall_hours': round(projected_seconds / 3600, 2),
           'estimated_oof_storage_gb': round(oof_bytes / 1e9, 2),
           'estimated_peak_worker_ram_gb': 2.2,
           'estimated_peak_vram_gb': 0.0,
           'available_ram_gb': round(ram_available / 1e9, 2),
           'free_disk_gb': round(disk.free / 1e9, 2),
           'worker_policy': 'One CPU worker with one numerical thread and a 2.2 GiB process-tree RSS guard; no GPU substitution.',
           'scientific_scope': 'Local Phase-1 execution timings only; no confirmatory or public performance outcomes used.',
           'safety_decision': 'SAFE_TO_START' if ram_available >= 3e9 and disk.free >= 40e9 else 'STOP_RESOURCE_HEADROOM'}
    atomic_write(OUT / 'PHASE2B_COST_PROJECTION.json', doc)
    return doc


if __name__ == '__main__':
    families, universes = authority()
    print(json.dumps(projection(families, universes), sort_keys=True))
