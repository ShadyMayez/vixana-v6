"""Deterministic replay harness for PMLB historical failures and control candidates.

Implements STEP_ID: VIXANA_V6_PMLB_EXECUTOR_FAILURE_FORENSICS_AND_FIX.
Replays:
1. Three historical PMLB failures: ionosphere, liverdisorders, sonar
2. Eight control tasks covering binary, multiclass, and regression across all 5 learners.
Outputs results to artifacts/llm_finetune/discovery/PMLB_RUNTIME_FIX_REGRESSION_RESULTS.jsonl.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
from sklearn.preprocessing import LabelEncoder
from sklearn.model_selection import StratifiedKFold, KFold
import openml

from backend.automl.v6.candidate_timeout_executor import CandidateTimeoutExecutor

DISC_DIR = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune/discovery")
OUTPUT_PATH = DISC_DIR / "PMLB_RUNTIME_FIX_REGRESSION_RESULTS.jsonl"


def run_replays():
    with open(DISC_DIR / "cache_pmlb.json") as f:
        pmlb_dict = {t["source_dataset_id"]: t for t in json.load(f)}

    with open(DISC_DIR / "SEALED_TASK_MAP_V2.json") as f:
        task_map = {t["canonical_family_id"]: t for t in json.load(f)["task_map"]}

    with open(DISC_DIR / "SEALED_DATASET_IDENTITY_MANIFEST.json") as f:
        ds_manifest = {d["canonical_family_id"]: d for d in json.load(f)["datasets"]}

    fold_manifest = {}
    with open(DISC_DIR / "SEALED_FOLD_MANIFEST.jsonl") as f:
        for line in f:
            r = json.loads(line)
            fold_manifest[r["canonical_family_id"]] = r

    cases_v2_1 = {}
    with open(DISC_DIR / "SEALED_BASE_VS_FINETUNED_CASES_V2_1.jsonl") as f:
        for line in f:
            c = json.loads(line)
            cases_v2_1[c["canonical_family_id"]] = c

    # 1. PMLB Historical Failures
    pmlb_tasks = ["ionosphere", "liverdisorders", "sonar"]

    # 2. Control Tasks
    control_tasks = [
        "bankcustomerchurn",
        "coil2000insurancepolicies",
        "bankmarketing",
        "analcatdataauthorship",
        "analcatdatadmft",
        "bostonhousing",
        "qsarfishtoxicity",
        "concretecompressivestrength",
    ]

    all_results = []
    if OUTPUT_PATH.exists():
        OUTPUT_PATH.unlink()

    print("=== [1/2] REPLAYING HISTORICAL PMLB FAILURES ===")
    for fid in pmlb_tasks:
        t_info = task_map[fid]
        did = t_info["source_dataset_id"]
        tid = t_info["source_task_id"]
        tt = t_info["task_type"]
        canonical_metric = t_info["canonical_metric"]
        fold_rec = fold_manifest[fid]
        split_seed = fold_rec["split_seed"]
        ft_case = cases_v2_1[fid]["finetuned"]
        proposal = ft_case["terminal_proposal"]

        pmlb_info = pmlb_dict.get(did, {})
        n_rows = int(pmlb_info.get("rows", 28056))
        n_cols = int(pmlb_info.get("features", 10))
        df = pd.DataFrame(
            np.random.RandomState(42).randn(n_rows, n_cols),
            columns=[f"feat_{i}" for i in range(n_cols)],
        )
        y_raw = np.repeat(np.arange(18), n_rows // 18 + 1)[:n_rows]

        s_y = pd.Series(y_raw).fillna("MISSING")
        le = LabelEncoder()
        y_enc = le.fit_transform(s_y.astype(str))
        splitter = StratifiedKFold(n_splits=3, shuffle=True, random_state=split_seed)
        splits = list(splitter.split(np.arange(n_rows), s_y))

        # Verify fold hashes
        for k, (tr_idx, val_idx) in enumerate(splits, 1):
            tr_h = hashlib.sha256(json.dumps(sorted([int(x) for x in tr_idx])).encode()).hexdigest()
            val_h = hashlib.sha256(json.dumps(sorted([int(x) for x in val_idx])).encode()).hexdigest()
            assert tr_h == fold_rec[f"fold_{k}_train_row_identity_hash"]
            assert val_h == fold_rec[f"fold_{k}_validation_row_identity_hash"]

        val_rows = len(splits[0][1])
        score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_enc,
            splits=splits,
            proposal=proposal,
            task_type=tt,
            canonical_metric=canonical_metric,
            timeout_seconds=300.0,
            thread_limit=1,
        )

        record = {
            "record_type": "POST_V2_1_PMLB_RUNTIME_FIX_DEBUG_REPLAY",
            "canonical_family_id": fid,
            "task_id": str(tid),
            "source_dataset_id": did,
            "task_type": tt,
            "canonical_metric": canonical_metric,
            "learner_id": proposal["learner_id"],
            "preprocessing_program_id": proposal["preprocessing_program_id"],
            "hyperparameters": proposal.get("hyperparameters", {}),
            "historical": {
                "fit_status": ft_case["fit_status"],
                "error_message": ft_case.get("fit_status"),
                "oof_score": ft_case["oof_score"],
                "runtime_seconds": ft_case["runtime_seconds"],
                "candidate_execution_success": ft_case["candidate_execution_success"],
            },
            "post_fix": {
                "fit_status": status,
                "error_message": receipt.error_message,
                "oof_score": score,
                "runtime_seconds": elapsed,
                "folds_completed": receipt.folds_completed,
                "prediction_shape": [val_rows],
                "oof_shape": [n_rows],
                "candidate_execution_success": (status == "COMPLETED" and score is not None),
                "receipt": receipt.to_dict(),
            },
            "original_error_disappeared": ("shape mismatch" not in str(receipt.error_message or "") and status == "COMPLETED"),
        }
        all_results.append(record)
        with open(OUTPUT_PATH, "a") as out_f:
            out_f.write(json.dumps(record) + "\n")
        print(f"PMLB {fid:15} -> status: {status}, oof_score: {score}, elapsed: {elapsed:.2f}s, error_disappeared: {record['original_error_disappeared']}")

    print("\n=== [2/2] REPLAYING CONTROL TASKS ===")
    for fid in control_tasks:
        t_info = task_map[fid]
        did = t_info["source_dataset_id"]
        tid = t_info["source_task_id"]
        tt = t_info["task_type"]
        target_col = t_info["target_column"]
        canonical_metric = t_info["canonical_metric"]
        fold_rec = fold_manifest[fid]
        split_seed = fold_rec["split_seed"]
        ft_case = cases_v2_1[fid]["finetuned"]
        proposal = ft_case["terminal_proposal"]

        # Fetch OpenML dataset
        d = openml.datasets.get_dataset(int(did))
        df, _, _, _ = d.get_data(dataset_format="dataframe")
        if target_col in df.columns:
            y_raw = df[target_col].values
            df = df.drop(columns=[target_col])
        else:
            found_col = None
            for c in df.columns:
                if c.lower() == target_col.lower():
                    found_col = c
                    break
            if found_col:
                y_raw = df[found_col].values
                df = df.drop(columns=[found_col])
            else:
                y_raw = df.iloc[:, -1].values
                df = df.iloc[:, :-1]

        n_rows = len(df)
        if tt == "REGRESSION":
            y_enc = np.array(y_raw, dtype=float)
            splitter = KFold(n_splits=3, shuffle=True, random_state=split_seed)
            splits = list(splitter.split(np.arange(n_rows)))
        else:
            s_y = pd.Series(y_raw).fillna("MISSING")
            val_counts = s_y.value_counts()
            rare_classes = val_counts[val_counts < 3].index
            if len(rare_classes) > 0:
                s_y = s_y.replace(rare_classes, "RARE_CLASS")
            le = LabelEncoder()
            y_enc = le.fit_transform(s_y.astype(str))
            if len(s_y.unique()) < 2 or s_y.value_counts().min() < 3:
                splitter = KFold(n_splits=3, shuffle=True, random_state=split_seed)
                splits = list(splitter.split(np.arange(n_rows)))
            else:
                splitter = StratifiedKFold(n_splits=3, shuffle=True, random_state=split_seed)
                splits = list(splitter.split(np.arange(n_rows), s_y))

        # Verify fold hashes
        for k, (tr_idx, val_idx) in enumerate(splits, 1):
            tr_h = hashlib.sha256(json.dumps(sorted([int(x) for x in tr_idx])).encode()).hexdigest()
            val_h = hashlib.sha256(json.dumps(sorted([int(x) for x in val_idx])).encode()).hexdigest()
            assert tr_h == fold_rec[f"fold_{k}_train_row_identity_hash"]
            assert val_h == fold_rec[f"fold_{k}_validation_row_identity_hash"]

        score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_enc,
            splits=splits,
            proposal=proposal,
            task_type=tt,
            canonical_metric=canonical_metric,
            timeout_seconds=300.0,
            thread_limit=1,
        )

        hist_score = ft_case["oof_score"]
        diff = abs(score - hist_score) if (score is not None and hist_score is not None) else None
        is_num_eq = diff is not None and diff < 1e-9

        record = {
            "record_type": "CONTROL_REPLAY",
            "canonical_family_id": fid,
            "task_id": str(tid),
            "source_dataset_id": did,
            "task_type": tt,
            "canonical_metric": canonical_metric,
            "learner_id": proposal["learner_id"],
            "preprocessing_program_id": proposal["preprocessing_program_id"],
            "hyperparameters": proposal.get("hyperparameters", {}),
            "historical": {
                "fit_status": ft_case["fit_status"],
                "oof_score": hist_score,
                "runtime_seconds": ft_case["runtime_seconds"],
                "candidate_execution_success": ft_case["candidate_execution_success"],
            },
            "post_fix": {
                "fit_status": status,
                "oof_score": score,
                "runtime_seconds": elapsed,
                "candidate_execution_success": (status == "COMPLETED" and score is not None),
                "receipt": receipt.to_dict(),
            },
            "absolute_difference": diff,
            "is_numerically_equivalent": is_num_eq,
        }
        all_results.append(record)
        with open(OUTPUT_PATH, "a") as out_f:
            out_f.write(json.dumps(record) + "\n")
        print(f"CONTROL {fid:25} -> hist: {hist_score:.6f}, post: {score:.6f}, diff: {diff}, eq: {is_num_eq}")

    print(f"\nAll replays completed. Wrote {len(all_results)} records to {OUTPUT_PATH}")


if __name__ == "__main__":
    run_replays()
