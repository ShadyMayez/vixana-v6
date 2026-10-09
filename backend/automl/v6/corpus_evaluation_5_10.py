"""Real CPU Complete-OOF corpus evaluations. No LLM training or model deployment."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

import numpy as np
from sklearn.model_selection import train_test_split
from threadpoolctl import threadpool_limits

from .canonical import canonical_digest
from .contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from .corpus_acquisition_5_10 import sha_file, write_json
from .modeling_search import ModelCandidate, ModelingSearchBudget, ModelingSearchEngine
from .preprocessing_programs import OperatorInvocation as Op, PreprocessingProgram
from .preprocessing_search import SurvivorRecipeDescriptor

ROOT = Path('artifacts/llm_finetune/foundation_5_10')


def make_survivors(payload):
    numeric = tuple(payload['numeric_columns']); categorical = tuple(payload['categorical_columns'])
    survivors = []
    for name, scale in [('surv_standard_ordinal', 'NUMERIC_STANDARD_SCALE'),
                        ('surv_robust_ordinal', 'NUMERIC_ROBUST_SCALE'),
                        ('surv_native_categorical', None)]:
        if scale is None and not categorical:
            continue
        num = (Op('NUMERIC_IMPUTE_MEDIAN', input_columns=numeric),) if numeric else ()
        if scale and numeric:
            num += (Op(scale, input_columns=numeric),)
        cat = ()
        if categorical:
            cat = (Op('CATEGORICAL_IMPUTE_MISSING_TOKEN', input_columns=categorical),
                   Op('CATEGORICAL_ORDINAL' if scale else 'NATIVE_CATEGORICAL_PASSTHROUGH', input_columns=categorical))
        program = PreprocessingProgram(program_id=name, numeric_branch=num, categorical_branch=cat)
        # No fake probe scores: these are declared compatible candidates, not claimed champions.
        survivors.append(SurvivorRecipeDescriptor(name, program.digest, program, (), '', None,
                          'Declared preprocessing candidate; compatibility and Complete-OOF measured by Vixana.'))
    return tuple(survivors)


def configs(learner, rng):
    choices = {
        'logistic_regression': {'C':[.001,.01,.1,1.,10.,100.], 'max_iter':[100,200,400,800], 'solver':['lbfgs'], 'penalty':['l2']},
        'ridge_regression': {'alpha':[.001,.01,.1,1.,10.,100.], 'solver':['auto']},
        'catboost': {'iterations':[30,60,90,120], 'depth':[3,4,5,6], 'learning_rate':[.01,.03,.05,.1,.2,.3], 'l2_leaf_reg':[1.,3.,5.,7.,10.]},
        'extra_trees': {'n_estimators':[20,40,60,80], 'max_depth':[3,5,8,12,16,20], 'min_samples_split':[2,5,10,20], 'min_samples_leaf':[1,2,5,10], 'max_features':['sqrt','log2']},
        'hist_gradient_boosting': {'max_iter':[20,40,60,100], 'max_depth':[3,5,8,12], 'learning_rate':[.01,.03,.05,.1,.2,.3], 'min_samples_leaf':[5,10,20,40], 'l2_regularization':[0.,.1,1.,5.,10.]},
    }
    unique = {}
    while len(unique) < 5:
        params = {key: rng.choice(values) for key, values in choices[learner].items()}
        unique[canonical_digest(params)] = params
    return list(unique.values())


def candidate_pool(payload, survivors, dataset_id):
    task = TaskType(payload['task_type'])
    rng = random.Random(510 + int(dataset_id))
    linear = 'ridge_regression' if task is TaskType.REGRESSION else 'logistic_regression'
    candidates = []
    for survivor in survivors:
        learners = ['catboost','hist_gradient_boosting'] if survivor.candidate_id == 'surv_native_categorical' else [linear,'extra_trees','catboost','hist_gradient_boosting']
        for learner in learners:
            for params in configs(learner, rng):
                cand = ModelCandidate(candidate_id=f'candidate_{len(candidates):03d}', learner_id=learner,
                         task_type=task, hyperparameters=params, preprocessing_recipe_digest=survivor.program_digest,
                         seed=510, search_origin='new_vixana_empirical_corpus')
                candidates.append(cand)
    rng.shuffle(candidates)
    return tuple(candidates)


def run_dataset(root: Path, dataset_id: str, *, candidate_factory=None, output_path=None):
    manifest_path = root / 'acquisition_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    descriptor = next(r for r in manifest['datasets'] if r['dataset_id'] == dataset_id)
    out = output_path or root / 'evaluations' / f'{dataset_id}.json'
    if out.exists():
        old = json.loads(out.read_text())
        if old['acquisition_manifest_sha256'] != sha_file(manifest_path):
            raise ValueError('Frozen acquisition identity mismatch')
        return
    path = Path(descriptor['data_path'])
    if sha_file(path) != descriptor['dataset_sha256']:
        raise ValueError('Dataset identity changed')
    payload = json.loads(path.read_text())
    task_type = TaskType(payload['task_type'])
    indices = np.arange(len(payload['targets']))
    train_indices, outer_indices = train_test_split(indices, test_size=.2, random_state=510,
              stratify=payload['targets'] if task_type is not TaskType.REGRESSION else None)
    # Stable original row ordering; protected outer rows never reach profile, fit or prompt.
    train_indices = sorted(int(i) for i in train_indices)
    outer_indices = sorted(int(i) for i in outer_indices)
    features = {k:[v[i] for i in train_indices] for k,v in payload['data'].items()}
    targets = [payload['targets'][i] for i in train_indices]
    row_ids = [f'r{i}' for i in train_indices]
    class_labels = tuple(sorted(set(targets))) if task_type is not TaskType.REGRESSION else ()
    metric = 'rmse' if task_type is TaskType.REGRESSION else 'roc_auc' if task_type is TaskType.BINARY else 'log_loss'
    direction = MetricDirection.MAXIMIZE if metric == 'roc_auc' else MetricDirection.MINIMIZE
    task = TaskSpec(task_id=f'data_{dataset_id}', task_type=task_type, target_column='target',
                    metric=MetricSpec(metric_id=metric, direction=direction, objective_id=metric, reporting_name=metric),
                    class_labels=class_labels)
    survivors = make_survivors(payload)
    candidates = (candidate_factory or candidate_pool)(payload, survivors, dataset_id)
    print(f"EVALUATING dataset={dataset_id} rows={len(row_ids)} candidates={len(candidates)} task={task_type.value}", flush=True)
    began = time.monotonic()
    with threadpool_limits(limits=1):
        result = ModelingSearchEngine.search(
            outer_train_data=features, outer_train_row_ids=row_ids, outer_train_targets=targets,
            task_spec=task, preprocessing_survivors=survivors,
            dataset_fingerprint=descriptor['dataset_sha256'],
            outer_train_fingerprint=canonical_digest({'row_ids':row_ids,'features':features,'targets':targets}),
            num_inner_folds=3, custom_candidates=candidates,
            budget=ModelingSearchBudget(max_candidates=len(candidates), max_fits=3*len(candidates),
                max_failed_candidates=len(candidates), per_fit_timeout_sec=60, thread_limit=1,
                memory_limit_bytes=1024**3),
            resource_policy={'thread_limit':1,'memory_limit_bytes':1024**3},
            isolate_worker=False, seed=510,
        )
    evidence = result.to_dict()
    evidence.update(dataset_id=dataset_id, descriptor=descriptor,
                    acquisition_manifest_sha256=sha_file(manifest_path),
                    development_indices=train_indices, protected_outer_indices=outer_indices,
                    preprocessing_survivors=[s.to_dict() for s in survivors],
                    elapsed_seconds=round(time.monotonic()-began,3),
                    dataset_sha256=descriptor['dataset_sha256'])
    write_json(out,evidence)
    completed = sum(e['status']=='COMPLETED' for e in evidence['all_evaluations'])
    print(f"COMPLETED dataset={dataset_id} complete_oof={completed}/{len(candidates)} seconds={evidence['elapsed_seconds']}",flush=True)


def launch(root: Path, workers: int = 3):
    manifest = json.loads((root/'acquisition_manifest.json').read_text())
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1')
    failures=[]
    def run(row):
        did=row['dataset_id']
        with (root/'logs'/f'evaluation_{did}.log').open('a') as stream:
            try:
                result=subprocess.run([sys.executable,'-m',__name__ if __name__!='__main__' else 'backend.automl.v6.corpus_evaluation_5_10',
                                       '--root',str(root),'--dataset-id',did],env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=900)
                return did,result.returncode
            except subprocess.TimeoutExpired:
                return did,'DATASET_TIMEOUT_900_SECONDS'
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(run,row):row for row in manifest['datasets']}
        done=0
        for future in as_completed(futures):
            did,code=future.result();done+=1
            if code!=0:failures.append({'dataset_id':did,'reason':code})
            total=0
            for path in (root/'evaluations').glob('*.json'):
                total+=sum(e['status']=='COMPLETED' for e in json.loads(path.read_text())['all_evaluations'])
            write_json(root/'logs/status.json',{'phase':'COMPLETE_OOF_EVALUATION','datasets_finished':done,
                'datasets_total':len(manifest['datasets']),'completed_evaluations':total,'failures':failures,
                'llm_training_started':False})
            print(f'PROGRESS datasets={done}/{len(manifest["datasets"])} complete_oof={total} last={did} exit={code}',flush=True)
    write_json(root/'evaluation_failures.json',failures)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--dataset-id')
    args=parser.parse_args()
    if args.dataset_id:run_dataset(args.root,args.dataset_id)
    else:launch(args.root)
