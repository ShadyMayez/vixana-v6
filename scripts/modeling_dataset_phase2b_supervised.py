"""Resume-safe Phase-2B dense supervised execution with complete OOF receipts."""
from __future__ import annotations

from collections import Counter
import hashlib
import importlib.metadata
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sys
import time
import warnings

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'
os.environ['CUDA_VISIBLE_DEVICES'] = ''
os.environ['VIXANA_MODELING_LLM_ENABLED'] = '0'

import numpy as np
import pandas as pd
import psutil
from sklearn.exceptions import ConvergenceWarning

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.preprocessing_search import generate_development_folds
from modeling_dataset_phase1 import digest, encoded, read
from modeling_dataset_phase1_compatibility import supervised_applicability, supervised_feature_view
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, projection, sha
import modeling_dataset_phase1_supervised_run as phase1_runner

BASE = OUT / 'SUPERVISED'
SEED = 62052
TIMEOUT = 150
MEMORY_LIMIT = 2200 * 1024**2


def atomic_parquet(path: Path, frame: pd.DataFrame):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp.parquet')
    frame.to_parquet(temporary, index=False, compression='zstd')
    os.replace(temporary, path)


def family_fold_policy(family):
    policy = family.get('cv_policy')
    if policy is None:
        policy = 'K_FOLD_5' if family['task_type'] == 'REGRESSION' else 'STRATIFIED_5_FOLD'
    expected = 'K_FOLD_5' if family['task_type'] == 'REGRESSION' else 'STRATIFIED_3_FOLD_RARE_CLASS' if policy == 'STRATIFIED_3_FOLD_RARE_CLASS' else 'STRATIFIED_5_FOLD'
    if policy != expected:
        raise ValueError('Manifest fold policy incompatible with task: ' + family['dataset_id'])
    return policy, 3 if policy == 'STRATIFIED_3_FOLD_RARE_CLASS' else 5


def fold_document(family, payload, repetition):
    policy, count = family_fold_policy(family)
    seed = SEED if repetition == 'PRIMARY' else SEED + 100003
    ids = [f'r{i}' for i in range(len(payload['targets']))]
    folds = generate_development_folds(ids, num_folds=count, seed=seed,
                                       task_type=TaskType(family['task_type']), targets=payload['targets'])
    doc = {'schema_version': '1.0', 'family_id': family['family_id'],
           'dataset_id': family['dataset_id'], 'source_data_sha256': family['data_sha256'],
           'repetition': repetition, 'seed': seed, 'cv_policy': policy,
           'row_count': len(ids), 'folds': [f.to_dict() for f in folds]}
    doc['fold_manifest_sha256'] = digest(encoded(doc))
    path = BASE / 'CV_SPLITS' / repetition / (family['dataset_id'].replace(':', '_') + '.json')
    if path.exists() and read(path) != doc:
        raise ValueError('Fold assignment drift: ' + family['dataset_id'])
    if not path.exists():
        atomic_write(path, doc)
    return doc


def candidate_identity(candidate):
    return digest(encoded(candidate))


def validate_summary(summary, family, candidate, fold_doc):
    if summary['family_id'] != family['family_id'] or summary['dataset_id'] != family['dataset_id']:
        raise ValueError('Receipt family drift')
    if summary['candidate_id'] != candidate['candidate_id'] or summary['candidate_sha256'] != candidate_identity(candidate):
        raise ValueError('Receipt candidate drift')
    if summary['fold_manifest_sha256'] != fold_doc['fold_manifest_sha256'] or summary['source_data_sha256'] != family['data_sha256']:
        raise ValueError('Receipt data or split drift')
    if summary['status'] == 'COMPLETED':
        path = ROOT / summary['oof_path']
        if not path.exists() or sha(path) != summary['oof_sha256']:
            raise ValueError('OOF payload drift')
        for item in summary['fold_receipts']:
            p = ROOT / item['receipt_path']
            if not p.exists() or sha(p) != item['receipt_sha256']:
                raise ValueError('Fold receipt drift')
    return True


def process_raw(raw, family, candidate, fold_doc, repetition):
    did, cid = family['dataset_id'], candidate['candidate_id']
    base = {'schema_version': '1.0', 'family_id': family['family_id'], 'dataset_id': did,
            'candidate_id': cid, 'candidate_sha256': candidate_identity(candidate),
            'source_data_sha256': family['data_sha256'],
            'fold_manifest_sha256': fold_doc['fold_manifest_sha256'],
            'cv_policy': fold_doc['cv_policy'], 'seed': fold_doc['seed'], 'model_seed': phase1_runner.SEED,
            'repetition': repetition, 'backend': 'Vixana V6 ModelingSearchEngine CPU',
            'device': 'CPU', 'library_versions': {'scikit_learn': __import__('sklearn').__version__,
               'pandas': pd.__version__, 'numpy': np.__version__,
               'catboost': importlib.metadata.version('catboost') if candidate['learner_id']=='catboost' else None},
            'runtime_seconds': raw.get('elapsed_seconds'),
            'peak_process_tree_rss_bytes': raw.get('peak_process_tree_rss_bytes'),
            'peak_vram_bytes': 0,
            'convergence_warning_count': raw.get('convergence_warning_count'),
            'convergence_warning_messages': raw.get('convergence_warning_messages')}
    status = raw['status']
    if status != 'COMPLETED':
        reason = raw.get('reason') or 'UNKNOWN_FAILURE'
        if status == 'TIMEOUT': kind = 'TIMEOUT'
        elif status in {'MEMORY_LIMIT', 'OOM'}: kind = 'OOM'
        elif 'preprocess' in reason.lower() or status == 'COMPILER_REJECTED': kind = 'PREPROCESSING_EXCEPTION'
        elif status == 'NOT_APPLICABLE': kind = 'NOT_APPLICABLE'
        else: kind = 'FIT_EXCEPTION'
        return {**base, 'status': kind, 'failure_reason': reason,
                'censored': kind not in {'NOT_APPLICABLE'}, 'fold_receipts': []}
    evaluation = raw['evaluation']
    oof = evaluation['oof_artifact']
    if oof is None or len(evaluation['fold_results']) != len(fold_doc['folds']):
        raise ValueError('Complete fold evidence missing: ' + did + '/' + cid)
    fold_by_row = {}
    fold_receipts = []
    for fold_index, artifact in enumerate(evaluation['fold_results']):
        fold = fold_doc['folds'][fold_index]
        expected = set(fold['fold_val_row_ids'])
        got = artifact['prediction_row_ids']
        if len(got) != len(expected) or set(got) != expected:
            raise ValueError('Fold row identity failure')
        for row_id in got:
            if row_id in fold_by_row:
                raise ValueError('OOF row predicted twice')
            fold_by_row[row_id] = fold_index
        fold_doc_out = {**base, 'fold_index': fold_index, 'fold_id': artifact['fold_id'],
                        'validation_row_count': len(got), 'fold_digest': artifact['fold_digest'],
                        'metric': evaluation['per_fold_metrics'][fold_index],
                        'status': 'COMPLETED'}
        fold_path = BASE / 'RECEIPTS' / repetition / did.replace(':', '_') / cid / f'fold_{fold_index}.json'
        if fold_path.exists() and read(fold_path) != fold_doc_out:
            raise ValueError('Existing fold receipt drift')
        if not fold_path.exists():
            atomic_write(fold_path, fold_doc_out)
        fold_receipts.append({'receipt_path': str(fold_path.relative_to(ROOT)),
                              'receipt_sha256': sha(fold_path)})
    row_ids = oof['row_ids']
    if len(row_ids) != fold_doc['row_count'] or set(row_ids) != set(fold_by_row):
        raise ValueError('Incomplete OOF row coverage')
    predictions = oof['predictions']
    targets = oof['true_targets']
    if len(predictions) != len(row_ids) or len(targets) != len(row_ids):
        raise ValueError('OOF vector length drift')
    pred_width = len(predictions[0])
    if any(len(p) != pred_width or any(not math.isfinite(float(v)) for v in p) for p in predictions):
        raise ValueError('NaN/Inf or inconsistent prediction width')
    records = {'family_id': [family['family_id']] * len(row_ids),
               'candidate_id': [cid] * len(row_ids),
               'fold': [fold_by_row[r] for r in row_ids],
               'seed': [fold_doc['seed']] * len(row_ids),
               'row_id': row_ids, 'target': list(map(str, targets))}
    for j in range(pred_width):
        records[f'prediction_{j}'] = [float(p[j]) for p in predictions]
    oof_path = BASE / 'OOF_PREDICTIONS' / repetition / did.replace(':', '_') / f'{cid}.parquet'
    atomic_parquet(oof_path, pd.DataFrame(records))
    metric = raw['metric']
    direction = 'MAXIMIZE' if metric == 'roc_auc' else 'MINIMIZE'
    score = float(evaluation['primary_oof_metric'])
    if not math.isfinite(score):
        raise ValueError('Nonfinite authoritative OOF metric')
    return {**base, 'status': 'COMPLETED', 'censored': False,
            'metric': metric, 'metric_direction': direction,
            'raw_authoritative_metric': score,
            'canonical_loss': 1.0 - score if direction == 'MAXIMIZE' else score,
            'fold_metrics': evaluation['per_fold_metrics'], 'aggregate_oof_metric': score,
            'oof_rows': len(row_ids), 'oof_path': str(oof_path.relative_to(ROOT)),
            'oof_sha256': sha(oof_path), 'fold_receipts': fold_receipts,
            'physical_fits': len(fold_receipts),
            'class_order': oof.get('class_order')}


def evaluate_with_warning_receipt(payload, family, fold_doc, candidate, result_tmp, view_doc):
    """Keep fold convergence diagnostics in the cell receipt without log spam."""
    convergence_messages = []
    original_showwarning = warnings.showwarning

    def capture_warning(message, category, filename, lineno, file=None, line=None):
        if issubclass(category, ConvergenceWarning):
            convergence_messages.append(str(message).splitlines()[0])
        else:
            original_showwarning(message, category, filename, lineno, file=file, line=line)

    warnings.showwarning = capture_warning
    try:
        phase1_runner.child_evaluate(payload, family, fold_doc, candidate, result_tmp, view_doc)
    finally:
        warnings.showwarning = original_showwarning

    if result_tmp.exists():
        result = read(result_tmp)
        result['convergence_warning_count'] = len(convergence_messages)
        result['convergence_warning_messages'] = sorted(set(convergence_messages))
        result_tmp.write_bytes(encoded(result))


def wait_for_ram():
    ram_floor_gib = float(os.environ.get('VIXANA_PHASE2B_RAM_FLOOR_GIB', '3'))
    if ram_floor_gib <= 0:
        raise ValueError('VIXANA_PHASE2B_RAM_FLOOR_GIB must be positive')
    ram_floor = int(ram_floor_gib * 1024**3)
    ram_wait_started = time.monotonic()
    next_report = 0.0
    while psutil.virtual_memory().available < ram_floor:
        elapsed = time.monotonic() - ram_wait_started
        if elapsed >= next_report:
            print(json.dumps({'resource_wait': 'RAM', 'available_bytes': psutil.virtual_memory().available,
                              'required_bytes': ram_floor, 'elapsed_seconds': int(elapsed),
                              'waiting': True}), flush=True)
            next_report = elapsed + 300
        time.sleep(15)


def run_worker(payload, family, fold_doc, candidate, raw_path, view_doc):
    wait_for_ram()
    if psutil.disk_usage(str(OUT)).free < 40 * 1024**3:
        raise RuntimeError('DISK_STABILITY_STOP')
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    temp = raw_path.with_suffix('.tmp.json')
    if temp.exists():
        temp.unlink()
    phase1_runner.OUT = OUT / 'phase2b_work' / fold_doc['repetition']
    phase1_runner.TIMEOUT_SEC = TIMEOUT
    phase1_runner.MEMORY_LIMIT = MEMORY_LIMIT
    adapter = {**family, 'alias_cluster_id': family['family_id'],
               'local_data_sha256': family['data_sha256']}
    # Phase-1 evaluator uses the sealed candidate, preprocessing survivor and
    # complete held-out OOF protocol. Repetition is determined solely by folds.
    ctx = mp.get_context('fork')
    worker = ctx.Process(target=evaluate_with_warning_receipt,
                         args=(payload, adapter, fold_doc, candidate, temp, view_doc))
    worker.start()
    began = time.monotonic()
    peak = 0
    stop = None
    while worker.is_alive():
        try:
            proc = psutil.Process(worker.pid)
            members = [proc] + proc.children(recursive=True)
            rss = sum(p.memory_info().rss for p in members if p.is_running())
            peak = max(peak, rss)
            if rss > MEMORY_LIMIT:
                stop = 'MEMORY_LIMIT'; break
        except psutil.Error:
            pass
        if time.monotonic() - began > TIMEOUT:
            stop = 'TIMEOUT'; break
        worker.join(0.1)
    if stop:
        phase1_runner.terminate_tree(worker.pid)
        worker.join(timeout=2)
        row = {'family_id': family['family_id'], 'dataset_id': family['dataset_id'],
               'candidate_id': candidate['candidate_id'], 'status': stop,
               'reason': 'Phase-2B external ' + stop, 'elapsed_seconds': round(time.monotonic()-began,3)}
        atomic_write(raw_path, row)
    elif temp.exists():
        os.replace(temp, raw_path)
    else:
        atomic_write(raw_path, {'family_id': family['family_id'], 'dataset_id': family['dataset_id'],
                                'candidate_id': candidate['candidate_id'], 'status': 'FAILED',
                                'reason': f'Worker exit {worker.exitcode} without receipt',
                                'elapsed_seconds': round(time.monotonic()-began,3)})
    row = read(raw_path)
    row['peak_process_tree_rss_bytes'] = peak
    atomic_write(raw_path, row)
    return row


def interrupted_worker(row):
    reason = str(row.get('reason') or row.get('failure_reason') or '')
    return reason.startswith('Worker exit -') or 'KeyboardInterrupt' in reason


def archive_interrupted(path):
    if not path.exists():return
    relative=path.relative_to(BASE)
    destination=BASE/'INTERRUPTED_ARCHIVE'/relative.parent/(path.stem+'_'+sha(path)[:12]+path.suffix)
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if destination.read_bytes()!=path.read_bytes():raise ValueError('Interrupted archive collision')
        path.unlink()
    else:os.replace(path,destination)

def execute_family(family, candidates, repetition='PRIMARY', limit_candidates=None):
    # Wait before materializing a dataset so a RAM pause doesn't keep a large
    # family payload resident and make the resource shortage harder to clear.
    wait_for_ram()
    path = ROOT / family['data_path']
    if not path.is_file() or sha(path) != family['data_sha256']:
        raise ValueError('Certified payload drift: ' + family['dataset_id'])
    payload = read(path)
    folds = fold_document(family, payload, repetition)
    viewed, view_doc = supervised_feature_view(payload, family['dataset_id'])
    done = []
    for candidate in candidates[:limit_candidates]:
        did, cid = family['dataset_id'], candidate['candidate_id']
        summary_path = BASE / 'RECEIPTS' / repetition / did.replace(':', '_') / f'{cid}.json'
        raw_path = BASE / 'RAW_EVALUATIONS' / repetition / did.replace(':', '_') / f'{cid}.json'
        if summary_path.exists():
            summary = read(summary_path)
            if summary['status']=='FIT_EXCEPTION' and interrupted_worker(summary):
                archive_interrupted(summary_path)
                archive_interrupted(raw_path)
            else:
                validate_summary(summary, family, candidate, folds)
                done.append(summary)
                continue
        if raw_path.exists():
            raw = read(raw_path)
            if raw['family_id'] != family['family_id'] or raw['candidate_id'] != cid:
                raise ValueError('Raw evaluation identity drift')
            if interrupted_worker(raw):
                archive_interrupted(raw_path)
                raw = run_worker(viewed, family, folds, candidate, raw_path, view_doc)
        else:
            decision, reason = supervised_applicability(family, candidate, viewed, feature_view_applied=True)
            if decision != 'APPLICABLE':
                raw = {'family_id': family['family_id'], 'dataset_id': did,
                       'candidate_id': cid, 'status': 'NOT_APPLICABLE', 'reason': reason,
                       'elapsed_seconds': 0, 'peak_process_tree_rss_bytes': 0}
                atomic_write(raw_path, raw)
            else:
                raw = run_worker(viewed, family, folds, candidate, raw_path, view_doc)
        summary = process_raw(raw, family, candidate, folds, repetition)
        atomic_write(summary_path, summary)
        validate_summary(summary, family, candidate, folds)
        done.append(summary)
        print(json.dumps({'family': did, 'candidate': cid, 'repetition': repetition,
                          'status': summary['status'], 'seconds': summary.get('runtime_seconds'),
                          'convergence_warning_count': summary.get('convergence_warning_count')},
                         sort_keys=True), flush=True)
    return done


def run(max_families=None, max_candidates=None, shard_index=0, shard_count=1):
    families, universes = authority()
    cost = read(OUT / 'PHASE2B_COST_PROJECTION.json')
    if cost['development_manifest_sha256'] != sha(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json') or cost['safety_decision'] != 'SAFE_TO_START':
        raise ValueError('Preflight cost projection missing, drifted, or unsafe')
    if shard_count < 1 or not 0 <= shard_index < shard_count:
        raise ValueError('Invalid family shard')
    count = 0
    for family_index, family in enumerate(families[:max_families]):
        if family_index % shard_count != shard_index:
            continue
        universe = universes['regression' if family['task_type'] == 'REGRESSION' else 'classification']
        execute_family(family, universe['candidate_configs'], 'PRIMARY', max_candidates)
        count += 1
        if count % 5 == 0:
            authority()
            print(json.dumps({'periodic_qc': 'AUTHORITY_AND_FIREWALL_PASS', 'families_processed': count}), flush=True)
    print(json.dumps({'status': 'PRIMARY_RUN_LOOP_COMPLETE', 'families_processed': count}), flush=True)


if __name__ == '__main__':
    max_families = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] != 'all' else None
    max_candidates = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] != 'all' else None
    shard_index = int(sys.argv[3]) if len(sys.argv)>3 else 0
    shard_count = int(sys.argv[4]) if len(sys.argv)>4 else 1
    run(max_families, max_candidates, shard_index, shard_count)
