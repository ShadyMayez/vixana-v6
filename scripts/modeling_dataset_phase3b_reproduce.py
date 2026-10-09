"""Independent Phase-3A K=3 reconstruction and Phase-3B entry gate."""
from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"


def calculate_loss(group, candidate_ids):
    completed = group[group.status == "COMPLETED"]
    scores = completed.canonical_loss.to_numpy(dtype=float)
    if not len(scores):
        return math.nan
    spread = float(np.quantile(scores, .9) - np.quantile(scores, .1))
    if spread < 1e-6:
        return math.nan
    candidate_losses = dict(zip(completed.candidate_id, completed.canonical_loss))
    chosen = [candidate_losses[cid] for cid in candidate_ids if cid in candidate_losses]
    return (min(chosen) - min(scores)) / spread if chosen else math.nan


def run():
    families, universes = authority()
    acceptance = read(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json")
    accepted_hashes = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json")
    manifest = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")
    qc = read(P3 / "PHASE3A_QC_REPORT.json")
    split = read(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json")
    if sha(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json") != accepted_hashes["acceptance_sha256"]:
        raise ValueError("Phase-2B acceptance drift")
    if sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json") != accepted_hashes["manifest_sha256"]:
        raise ValueError("Accepted warehouse manifest drift")
    if qc["acceptance_sha256"] != accepted_hashes["acceptance_sha256"] or qc["accepted_warehouse_manifest_sha256"] != accepted_hashes["manifest_sha256"]:
        raise ValueError("Phase-3A input provenance drift")
    if qc["protocol_sha256"] != sha(P3 / "PHASE3A_PROTOCOL.md") or split["protocol_sha256"] != qc["protocol_sha256"]:
        raise ValueError("Phase-3A protocol drift")
    if not split["family_disjoint_verified"] or len(split["folds"]) != 5:
        raise ValueError("Phase-3A family folds drift")
    for relative, expected in manifest["files"].items():
        path = ROOT / relative
        if not path.exists() or path.stat().st_size != expected["bytes"] or sha(path) != expected["sha256"]:
            raise ValueError("Accepted evidence drift: " + relative)
    primary = pd.read_parquet(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet")
    results = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    by_family = {fid: group for fid, group in primary.groupby("family_id")}
    family_task = {family["family_id"]: family["task_type"] for family in families}
    censored = set(acceptance["supervised"]["zero_success_families"][i]["family_id"] for i in range(10))
    if len(censored) != 10 or any((by_family[fid].status == "COMPLETED").any() for fid in censored):
        raise ValueError("Censored-family labels drift")
    seen_test = set()
    for fold in split["folds"]:
        train, test = set(fold["train_family_ids"]), set(fold["test_family_ids"])
        if train & test or seen_test & test:
            raise ValueError("Cross-family leakage")
        seen_test.update(test)
        train_frame = primary[primary.family_id.isin(train) & (primary.status == "COMPLETED")].copy()
        train_frame["task_type"] = train_frame.family_id.map(family_task)
        train_frame["rank"] = train_frame.groupby("family_id").canonical_loss.rank(
            method="average", ascending=True)
        counts = train_frame.groupby("family_id").candidate_id.transform("count")
        train_frame["rank_pct"] = (train_frame["rank"] - 1) / (counts - 1).clip(lower=1)
        for fid in test:
            task = family_task[fid]
            task_train = train_frame[train_frame.task_type == task]
            scores = task_train.groupby("candidate_id").rank_pct.mean().to_dict()
            key = "regression" if task == "REGRESSION" else "classification"
            ids = [x["candidate_id"] for x in universes[key]["candidate_configs"]]
            expected_order = sorted(ids, key=lambda cid: (scores.get(cid, math.inf), cid))
            row = results[(results.family_id == fid) & (results.method == "TASK_SPECIFIC_PORTFOLIO")
                          & (results.k == 3)]
            if len(row) != 1 or list(row.iloc[0].selected_candidate_ids) != expected_order[:3]:
                raise ValueError("Static portfolio used wrong family training set: " + fid)
    if seen_test != set(by_family):
        raise ValueError("Outer folds do not cover all 184 families")
    selected = results[(results.k == 3) & results.method.isin(
        ["PROFILE_RIDGE_DIAGNOSTIC", "TASK_SPECIFIC_PORTFOLIO"])]
    reconstructed = []
    for row in selected.itertuples():
        actual = calculate_loss(by_family[row.family_id], list(row.selected_candidate_ids))
        if not ((np.isnan(actual) and np.isnan(row.normalized_regret))
                or abs(actual - row.normalized_regret) < 1e-11):
            raise ValueError("Phase-3A K=3 normalized regret does not reproduce")
        reconstructed.append((row.family_id, row.method, actual))
    wide = pd.DataFrame(reconstructed, columns=["family_id", "method", "value"]).pivot(
        index="family_id", columns="method", values="value").dropna()
    delta = (wide["PROFILE_RIDGE_DIAGNOSTIC"] - wide["TASK_SPECIFIC_PORTFOLIO"]).to_numpy()
    rng = np.random.default_rng(63031)
    boots = rng.choice(delta, size=(2000, len(delta)), replace=True).mean(axis=1)
    interval = np.quantile(boots, [.025, .975])
    historical = qc["primary_contrast"]
    if len(delta) != historical["matched_families"] or abs(delta.mean() - historical["mean_delta"]) > 1e-12 or not np.allclose(interval, historical["family_bootstrap_95pct"], atol=1e-12):
        raise ValueError("Phase-3A primary result failed independent reproduction")
    audit = {"schema_version": "1.0", "status": "REPRODUCED",
             "phase2b_acceptance_sha256": accepted_hashes["acceptance_sha256"],
             "phase2b_warehouse_manifest_sha256": accepted_hashes["manifest_sha256"],
             "phase3a_qc_sha256": sha(P3 / "PHASE3A_QC_REPORT.json"),
             "phase3a_results_sha256": sha(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet"),
             "phase3a_split_sha256": sha(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json"),
             "phase3a_protocol_sha256": qc["protocol_sha256"],
             "phase3a_artifact_sha256": {p.name: sha(p) for p in sorted(P3.iterdir())
                                         if p.is_file()},
             "phase3b_protocol_sha256": sha(P3B / "PHASE3B_PROTOCOL.md"),
             "accepted_files_verified": len(manifest["files"]),
             "family_disjoint_splits_verified": True,
             "static_training_only_orders_verified": True,
             "normalization_role": "Held-out family p90-p10 used only for evaluation; portfolio orders use training-family within-family ranks.",
             "matched_families": len(delta), "mean_profile_minus_static": float(delta.mean()),
             "family_bootstrap_95ci": list(map(float, interval)),
             "censored_families_without_labels": len(censored),
             "historical_phase3a_conclusion_preserved": qc["profile_signal"]}
    atomic_write(P3B / "PHASE3B_REPRODUCTION_AUDIT.json", audit)
    print(json.dumps({"status": audit["status"], "accepted_files_verified": audit["accepted_files_verified"],
                      "matched_families": len(delta), "mean_delta": float(delta.mean())}, sort_keys=True))
    return audit


if __name__ == "__main__":
    run()
