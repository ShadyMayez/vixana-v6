"""Low/default/high Phase-1 CPU cost characterization on development data."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""

import numpy as np
import pandas as pd
import psutil
from backend.automl.v6.candidate_timeout_executor import CandidateTimeoutExecutor
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.corpus_evaluation_5_10 import make_survivors
from backend.automl.v6.modeling_compiler import ModelingCompatibilityCompiler
from backend.automl.v6.modeling_programs import ModelingProgram
from modeling_dataset_phase1 import PHASE1, SEED, digest, encoded, read, verify_phase0

OUT = PHASE1 / "supervised"
IDS = ("openml:42370", "openml:46959", "openml:46910")


def memory_sampler(stop: threading.Event, readings: list[int]):
    proc = psutil.Process()
    while not stop.is_set():
        try:
            family = [proc] + proc.children(recursive=True)
            readings.append(sum(p.memory_info().rss for p in family if p.is_running()))
        except psutil.Error:
            pass
        stop.wait(0.05)


def main():
    verify_phase0()
    OUT.mkdir(parents=True, exist_ok=True)
    pilot = read(PHASE1 / "PHASE1_PILOT_FAMILY_MANIFEST.json")
    pool = read(PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json")
    by_id = {x["dataset_id"]: x for x in pilot["families"]}
    compiler = ModelingCompatibilityCompiler()
    results_path = OUT / "PHASE1_COST_CHARACTERIZATION_RESULTS.jsonl"
    existing = {}
    if results_path.exists():
        for line in results_path.read_text().splitlines():
            row = json.loads(line)
            existing[(row["dataset_id"], row["candidate_id"])] = row
    for did in IDS:
        family = by_id[did]
        payload_path = ROOT / family["local_data_path"]
        if digest(payload_path.read_bytes()) != family["local_data_sha256"]:
            raise ValueError("Development source drift: " + did)
        payload = read(payload_path)
        frame = pd.DataFrame(payload["data"])
        targets = np.asarray(payload["targets"])
        split = read(PHASE1 / "smoke_splits" / (did.replace(":", "_") + ".json"))
        if len(targets) != split["row_count"] or len(frame) != len(targets):
            raise ValueError("CV row count drift: " + did)
        splits = [(np.asarray(f["train"]), np.asarray(f["validation"])) for f in split["folds"]]
        survivors = {x.candidate_id: x for x in make_survivors(payload)}
        survivor = survivors["surv_standard_ordinal"]
        task = TaskType(family["task_type"])
        metric = "rmse" if task is TaskType.REGRESSION else "roc_auc" if task is TaskType.BINARY else "log_loss"
        classes = () if task is TaskType.REGRESSION else tuple(sorted(map(str, set(targets))))
        task_spec = TaskSpec(task_id=did, task_type=task, target_column="target", class_labels=classes,
                             metric=MetricSpec(metric_id=metric,
                             direction=MetricDirection.MAXIMIZE if metric == "roc_auc" else MetricDirection.MINIMIZE,
                             objective_id=metric, reporting_name=metric))
        view = type("Phase1FeatureView", (), {"feature_count": len(frame.columns),
                    "row_count": len(frame), "is_sparse": False,
                    "native_categorical_indices": (),
                    "estimated_memory_bytes": len(frame)*len(frame.columns)*8,
                    "program_digest": survivor.program_digest})()
        legal = [x for x in pool["candidates"] if x["preprocessing_program_id"] == "surv_standard_ordinal"
                 and task.value in x["applicable_tasks"]]
        learners = sorted({x["learner_id"] for x in legal})
        for learner in learners:
            for origin in ("BOUNDARY_LOW", "DEFAULT", "BOUNDARY_HIGH"):
                cand = next(x for x in legal if x["learner_id"] == learner and x["origin"] == origin)
                key = (did, cand["candidate_id"])
                if key in existing:
                    continue
                program = ModelingProgram(program_id=cand["candidate_id"], learner_id=learner,
                                          preprocessing_program_digest=survivor.program_digest,
                                          hyperparameters=cand["hyperparameters"], seed=SEED,
                                          task_type=task, metric_contract=metric)
                admission = compiler.compile_and_validate(program, view, task_spec,
                    resource_policy={"memory_limit_bytes": 2*1024**3},
                    expected_preprocessing_digest=survivor.program_digest)
                if not admission.admitted:
                    row = {"dataset_id": did, "candidate_id": cand["candidate_id"], "learner_id": learner,
                           "cost_stratum": origin, "status": "COMPILER_REJECTED", "reason": list(admission.rejection_codes),
                           "elapsed_seconds": 0.0, "folds_started": 0, "folds_completed": 0,
                           "peak_process_tree_rss_bytes": None, "metric": metric,
                           "split_sha256": split["split_sha256"]}
                else:
                    readings: list[int] = []
                    stop = threading.Event()
                    sampler = threading.Thread(target=memory_sampler, args=(stop,readings), daemon=True)
                    sampler.start()
                    try:
                        score, _status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
                            frame, targets, splits,
                            {"learner_id": learner, "preprocessing_program_id": "surv_standard_ordinal",
                             "hyperparameters": cand["hyperparameters"], "deterministic_seed": SEED},
                            task.value, metric, timeout_seconds=120, thread_limit=1)
                    finally:
                        stop.set();sampler.join(timeout=1)
                    row = {"dataset_id": did, "candidate_id": cand["candidate_id"], "learner_id": learner,
                           "cost_stratum": origin, "status": receipt.status, "reason": receipt.error_message,
                           "elapsed_seconds": round(elapsed,3), "folds_started": receipt.folds_started,
                           "folds_completed": receipt.folds_completed,
                           "peak_process_tree_rss_bytes": max(readings) if readings else None,
                           "metric": metric, "original_metric": score if receipt.status == "COMPLETED" else None,
                           "split_sha256": split["split_sha256"]}
                with results_path.open("a") as handle:
                    handle.write(json.dumps(row,sort_keys=True,default=str)+"\n")
                print(json.dumps({k:row[k] for k in ('dataset_id','learner_id','cost_stratum','status','elapsed_seconds','peak_process_tree_rss_bytes')}),flush=True)
    rows=[json.loads(line) for line in results_path.read_text().splitlines()]
    if len(rows)!=36:
        raise ValueError(f"Expected 36 low/default/high receipts, got {len(rows)}")
    by_key={(x['learner_id'],by_id[x['dataset_id']]['task_type'],x['cost_stratum']):x for x in rows}
    pairs=[(c,f) for c in pool['candidates'] for f in pilot['families'] if f['task_type'] in c['applicable_tasks']]
    estimate_default=sum(by_key[(c['learner_id'],f['task_type'],'DEFAULT')]['elapsed_seconds'] for c,f in pairs)
    estimate_high=sum(by_key[(c['learner_id'],f['task_type'],'BOUNDARY_HIGH')]['elapsed_seconds'] for c,f in pairs)
    peak=max(x['peak_process_tree_rss_bytes'] or 0 for x in rows)
    info={'status':'COMPLETE' if all(x['status']=='COMPLETED' for x in rows) else 'REVIEW_FAILURES',
          'phase0_seal_sha256':digest((PHASE1.parent/'phase0/PHASE0_SEAL_MANIFEST.json').read_bytes()),
          'dataset_ids':list(IDS),'strata':['BOUNDARY_LOW','DEFAULT','BOUNDARY_HIGH'],
          'result_count':len(rows),'complete':sum(x['status']=='COMPLETED' for x in rows),
          'failures':sum(x['status'] not in ('COMPLETED','TIMEOUT_EXCEEDED') for x in rows),
          'timeouts':sum(x['status']=='TIMEOUT_EXCEEDED' for x in rows),
          'physical_fits_started':sum(x['folds_started'] for x in rows),
          'applicable_family_candidate_pairs':len(pairs),
          'projected_default_seconds':round(estimate_default),
          'projected_all_high_seconds':round(estimate_high),
          'peak_process_tree_rss_bytes':peak,
          'results_sha256':digest(results_path.read_bytes()),
          'interpretation':'One representative family per task. All-high projection is a stress envelope, not an expected duration; cost depends on dataset and implementation. No full pilot launch decision follows automatically.'}
    (OUT/'PHASE1_SUPERVISED_COST_CHARACTERIZATION.json').write_bytes(encoded(info))
    print(json.dumps(info,sort_keys=True),flush=True)

if __name__ == '__main__':
    main()
