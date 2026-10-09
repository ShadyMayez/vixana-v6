"""Development-only replay of authorized binary landmark evidence and costs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha
from modeling_dataset_phase3c_r3_landmarks import (
    AuthorizedTrainingBoundary, MODEL_NAMES, DIFFERENCES, compute_selector_evidence, digest,
)

DEST = OUT.parent / "phase3/phase3c/certification_r3"


def boundary_for(family, payload, raw, allowed, sealed, manifest_sha):
    cols = list(payload["data"])
    schema = {"columns": cols, "numeric": [x for x in payload["numeric_columns"] if x in cols],
              "categorical": [x for x in payload["categorical_columns"] if x in cols]}
    labels = sorted(map(str, set(payload["targets"])))
    return AuthorizedTrainingBoundary(
        family_id=family["family_id"], dataset_id=family["dataset_id"],
        dataset_version_sha256=family["data_sha256"],
        allowed_row_ids_sha256=digest([f"r{i}" for i in range(len(payload["targets"]))]),
        expected_feature_schema_sha256=digest(schema),
        expected_target_schema_sha256=digest({"task": "BINARY", "classes": labels,
                                               "target_type": "string_labels"}),
        role="CERTIFIED_DEVELOPMENT", allowed_family_ids=frozenset(allowed),
        sealed_confirmatory_family_ids=frozenset(sealed), protected_row_ids=frozenset(),
        authority_manifest_sha256=manifest_sha)


def run(seed, max_families=None):
    families, _ = authority()
    reserve = {f["alias_cluster_id"] for f in read(OUT.parent / "phase0/CONFIRMATORY_50_FAMILY_MANIFEST.json")["families"]}
    allowed = {f["family_id"] for f in families}
    if allowed & reserve or len(reserve) != 50:
        raise ValueError("Sealed reserve intersects development authority")
    binary = sorted((f for f in families if f["task_type"] == "BINARY"), key=lambda f: f["dataset_id"])
    if len(binary) != 62:
        raise ValueError("Binary development identity drift")
    if max_families is not None:
        binary = binary[:max_families]
    manifest_sha = sha(OUT / "DEVELOPMENT_FAMILY_MANIFEST_V2.json")
    code_sha = digest({"interface": sha(ROOT / "scripts/modeling_dataset_phase3c_r3_landmarks.py"),
                       "historical_characterizer": sha(ROOT / "scripts/modeling_dataset_phase2b_characterize.py")})
    historical = pd.read_parquet(OUT / "LANDMARK_FEATURES.parquet").set_index("family_id")
    receipt_dir = DEST / "replay" / f"seed_{seed}"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    cache_hits = 0
    fresh = 0
    for family in binary:
        did = family["dataset_id"]
        fid = family["family_id"]
        path = ROOT / family["data_path"]
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != family["data_sha256"]:
            raise ValueError("Certified payload changed: " + did)
        payload = json.loads(raw)
        boundary = boundary_for(family, payload, raw, allowed, reserve, manifest_sha)
        receipt_path = receipt_dir / (did.replace(":", "_") + ".json")
        loaded_from_cache = receipt_path.exists()
        if loaded_from_cache:
            item = read(receipt_path)
            check = dict(item)
            recorded = check.pop("evidence_generation_receipt_sha256")
            check.pop("deterministic_feature_sha256")
            if digest(check) != recorded or item["provenance"]["dataset_version_sha256"] != family["data_sha256"] or item["provenance"]["split_seed"] != seed or item["provenance"]["profiling_code_sha256"] != code_sha:
                raise ValueError("Cached replay receipt drift: " + did)
            cache_hits += 1
        else:
            item = compute_selector_evidence(raw, boundary, seed=seed, code_sha256=code_sha)
            atomic_write(receipt_path, item)
            fresh += 1
        for name in MODEL_NAMES + tuple(x[0] for x in DIFFERENCES):
            actual = item["landmarks"].get(name)
            old = historical.loc[fid, name] if name in historical else None
            if pd.isna(old):
                old = None
            same = actual is not None and old is not None and abs(actual - old) <= 1e-10
            if actual is None and old is None:
                comparison_status = "BOTH_MISSING"
            elif seed == 62052:
                comparison_status = "MATCH" if same else "MISMATCH"
            else:
                comparison_status = "SAME_VALUE_DIFFERENT_SEED" if same else "DIFFERENT_CV_SEED"
            rows.append({"family_id": fid, "dataset_id": did, "seed": seed,
                         "landmark": name, "historical_score": old, "replay_score": actual,
                         "absolute_difference": abs(actual - old) if actual is not None and old is not None else None,
                         "status": comparison_status,
                         "receipt_sha256": sha(receipt_path),
                         "profile_seconds": item["cost"]["profile_wall_seconds"],
                         "preprocessing_seconds": item["cost"]["shared_preprocessing_wall_seconds"],
                         "landmarker_seconds": item["cost"]["landmark_fit_score_wall_seconds"],
                         "total_seconds": item["cost"]["total_wall_seconds"],
                         "cpu_seconds": item["cost"]["cpu_seconds"],
                         "peak_rss_bytes": item["cost"]["peak_process_rss_bytes"],
                         "failed_cells": item["cost"]["failed_landmarker_cells"]})
        print(json.dumps({"family": did, "seed": seed, "done": fresh + cache_hits,
                          "total": len(binary), "seconds": round(item["cost"]["total_wall_seconds"], 3),
                          "cache": loaded_from_cache}), flush=True)
    frame = pd.DataFrame(rows)
    frame.to_parquet(DEST / f"LANDMARK_REPLAY_SEED_{seed}.parquet", index=False)
    print(json.dumps({"seed": seed, "families": len(binary), "fresh": fresh,
                      "cache_hits": cache_hits, "mismatches": int((frame.status == "MISMATCH").sum())}, sort_keys=True), flush=True)
    return frame


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=62052)
    parser.add_argument("--max-families", type=int)
    args = parser.parse_args()
    run(args.seed, args.max_families)
