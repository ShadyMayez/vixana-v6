"""Resume an interrupted frozen corpus run without changing its V6 sources.

This is a corpus executor only. It never imports an LLM trainer.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from backend.automl.v6.corpus_acquisition_5_10 import sha_file, write_json


def assert_hashes(expected):
    changed = [name for name, digest in expected.items()
               if not Path(name).is_file() or sha_file(Path(name)) != digest]
    if changed:
        raise ValueError(f"Frozen inputs changed: {changed}")


def checkpoint_matches(receipt, candidates, descriptor, manifest_hash):
    """Reject stale/cross-dataset checkpoints before skipping any model fits."""
    actual = [e['candidate_digest'] for e in receipt['all_evaluations']]
    expected = [c.candidate_digest for c in candidates]
    return (sorted(actual) == sorted(expected)
            and receipt['dataset_id'] == descriptor['dataset_id']
            and receipt['dataset_sha256'] == descriptor['dataset_sha256']
            and receipt['descriptor'] == descriptor
            and receipt['acquisition_manifest_sha256'] == manifest_hash)


def resume_dataset(root, did):
    from backend.automl.v6 import corpus_evaluation_5_10b as evaluator
    manifest_path = root / 'acquisition_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    descriptor = next(d for d in manifest['datasets'] if d['dataset_id'] == did)
    payload = json.loads(Path(descriptor['data_path']).read_text())
    manifest_hash = sha_file(manifest_path)
    original = evaluator.run_dataset

    def checkpointed(run_root, dataset_id, *, candidate_factory, output_path):
        if output_path.exists():
            receipt = json.loads(output_path.read_text())
            candidates = candidate_factory(payload, evaluator.make_survivors(payload), did)
            if not checkpoint_matches(receipt, candidates, descriptor, manifest_hash):
                # Not a recoverable model failure: fail the worker, never hide drift.
                raise AssertionError(f'Checkpoint custody mismatch: {output_path}')
            print('CHECKPOINT_REUSED', did, output_path.name, flush=True)
            return
        return original(run_root, dataset_id, candidate_factory=candidate_factory,
                        output_path=output_path)

    evaluator.run_dataset = checkpointed
    evaluator.run_one(root, did)


def finished_jobs(root):
    """Recover durable completion events, including declared timeout quarantines."""
    finished = {}
    for name in ('evaluation.log', 'evaluation_resume.log'):
        path = root / 'logs' / name
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            if line.startswith('DATASET_FINISHED '):
                event = ast.literal_eval(line.split(' ', 3)[3])
                if event['exit_code'] not in (0, 'TIMEOUT'):
                    raise ValueError(f'Unexpected previous worker failure: {event}')
                finished[event['dataset_id']] = event
    for did, event in finished.items():
        if event['exit_code'] == 0 and not (root / 'evaluations' / f'{did}.json').exists():
            log = Path(event['log']).read_text()
            if 'DATASET_QUARANTINED_NO_COMPLETE_BATCH' not in log:
                raise ValueError(f'Missing completed dataset receipt: {did}')
    return finished


def resume(root):
    lock = (root / 'resume.lock').open('w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if (root / 'review_package/STATUS.json').exists():
        raise FileExistsError('Review package already exists; inspect instead of resuming')
    if (root / 'corpus').exists():
        raise FileExistsError('Rendering already started; this recovery handles evaluation interruptions only')
    recovery_hash = sha_file(Path(__file__))
    frozen = json.loads((root / 'frozen_inputs.json').read_text())
    assert_hashes(frozen['sources'])
    assert_hashes(frozen['preserved_artifacts'])
    plan = json.loads((root / 'evaluation_plan.json').read_text())
    if plan['acquisition_manifest_sha256'] != sha_file(root / 'acquisition_manifest.json'):
        raise ValueError('Frozen acquisition manifest drift')
    completed = finished_jobs(root)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    receipts = list((root / 'evaluations').glob('*.json')) + list((root / 'batches').glob('*/*.json'))
    write_json(root / 'resume_history' / f'{stamp}.json', {
        'reason': 'User reported accidental chat closure; original process absent',
        'sources_unchanged': True, 'preserved_baselines_unchanged': True,
        'completed_jobs': list(completed),
        'checkpoint_sha256': {str(p): sha_file(p) for p in receipts},
        'recovery_script_sha256': recovery_hash,
        'original_run_started_clean': True, 'uninterrupted_run': False,
    })
    pending = [did for did in plan['datasets'] if did not in completed]
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1',
               MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1', TOKENIZERS_PARALLELISM='false')
    began = time.monotonic()

    def job(did):
        path = root / 'logs' / f'evaluation_{did}.log'
        with path.open('a') as stream:
            stream.write('\nRESUMED_FROM_CHECKPOINTS\n')
            stream.flush()
            try:
                proc = subprocess.run([sys.executable, '-m', 'scripts.resume_foundation_5_10b',
                    '--root', str(root), '--dataset-id', did], env=env, stdout=stream,
                    stderr=subprocess.STDOUT, timeout=plan['dataset_timeout_seconds'])
                return {'dataset_id': did, 'exit_code': proc.returncode, 'log': str(path)}
            except subprocess.TimeoutExpired:
                return {'dataset_id': did, 'exit_code': 'TIMEOUT', 'log': str(path)}

    with (root / 'logs/evaluation_resume.log').open('a') as log:
        with ThreadPoolExecutor(max_workers=plan['workers']) as pool:
            futures = [pool.submit(job, did) for did in pending]
            for future in as_completed(futures):
                result = future.result()
                completed[result['dataset_id']] = result
                line = f'DATASET_FINISHED {len(completed)} {len(plan["datasets"])} {result}'
                print(line, file=log, flush=True)
                print(line, flush=True)
                write_json(root / 'execution_results.json', list(completed.values()))
                write_json(root / 'logs/status.json', {'phase': 'EVALUATION',
                    'finished': len(completed), 'total': len(plan['datasets']),
                    'resumed_after_interruption': True, 'llm_training_started': False})
    if any(r['exit_code'] not in (0, 'TIMEOUT') for r in completed.values()):
        raise ValueError('Unexpected worker failure during recovery')
    results = json.loads((root / 'stage_results.json').read_text())
    results.append({'stage': 'evaluation', 'exit_code': 0,
        'seconds_after_resume': round(time.monotonic() - began, 3),
        'resumed_after_interruption': True,
        'original_log_sha256': sha_file(root / 'logs/evaluation.log'),
        'resume_log_sha256': sha_file(root / 'logs/evaluation_resume.log')})
    write_json(root / 'stage_results.json', results)
    for stage, module, args in (
        ('render', 'corpus_render_5_10b', []),
        ('verification', 'corpus_verify_5_10b', []),
        ('refits', 'corpus_verify_5_10b', ['--refits']),
    ):
        write_json(root / 'logs/status.json', {'phase': stage.upper(), 'llm_training_started': False})
        print('STAGE_START', stage, flush=True)
        began = time.monotonic()
        log = root / 'logs' / f'{stage}.log'
        with log.open('w') as stream:
            proc = subprocess.run([sys.executable, '-m', 'backend.automl.v6.' + module,
                '--root', str(root), *args], env=env, stdout=stream, stderr=subprocess.STDOUT)
        results.append({'stage': stage, 'exit_code': proc.returncode,
            'seconds': round(time.monotonic() - began, 3), 'log_sha256': sha_file(log)})
        write_json(root / 'stage_results.json', results)
        if proc.returncode:
            write_json(root / 'logs/status.json', {'phase': 'FAILED', 'stage': stage,
                'READY_FOR_PRODUCTION_CORPUS_HUMAN_REVIEW': 'NO', 'MAIN_FINE_TUNING_STARTED': 'NO'})
            return proc.returncode
    assert_hashes(frozen['sources'])
    assert_hashes(frozen['preserved_artifacts'])
    assert_hashes({str(Path(__file__)): recovery_hash})
    traces = [p.name for p in (root / 'logs').glob('*.log')
              if 'Traceback (most recent call last)' in p.read_text(errors='replace')]
    if traces:
        raise ValueError(f'Unhandled tracebacks in run logs: {traces}')
    write_json(root / 'clean_run_verification.json', {'status': 'PASS',
        'clean_start': True, 'uninterrupted_run': False, 'resumed_after_interruption': True,
        'resume_history_sha256': {str(p): sha_file(p) for p in (root / 'resume_history').glob('*.json')},
        'all_stages': results, 'unhandled_traceback_count': 0,
        'preserved_artifact_count': len(frozen['preserved_artifacts']),
        'preserved_artifact_mismatches': [], 'source_files_unchanged_during_run': True,
        'frozen_inputs_sha256': sha_file(root / 'frozen_inputs.json'),
        'acquisition_mode': 'Original clean acquisition; same-run checkpoints retained after accidental chat closure'})
    from backend.automl.v6.corpus_package_5_10b import package
    stats = package(root)
    print('READY_FOR_HUMAN_REVIEW', json.dumps(stats), flush=True)
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--dataset-id')
    args = parser.parse_args()
    if args.dataset_id:
        resume_dataset(args.root, args.dataset_id)
    else:
        sys.exit(resume(args.root))
