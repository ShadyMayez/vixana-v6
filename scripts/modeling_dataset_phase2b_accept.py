"""Freeze the human-approved Phase-2B scope without rewriting historical QC."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import digest, encoded, read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha, PHASE0_SHA, PHASE1_SHA, MANIFEST_SHA
from modeling_dataset_phase2b_supervised import BASE, validate_summary
from modeling_dataset_phase2b_supervised_warehouse import confirmation_selection, ConfirmationIneligible
from modeling_dataset_phase2b_unsupervised import DEST, suitable


def main():
    families, universes = authority()
    qc_path = OUT / "PHASE2B_QC_REPORT.json"
    qc = read(qc_path)
    if (qc["supervised_primary"]["receipt_count"], qc["supervised_primary"]["successful_oof_evaluations"],
        qc["supervised_confirmation"]["receipt_count"], qc["supervised_confirmation"]["successful_oof_evaluations"]) != (5408, 4883, 1384, 1382):
        raise ValueError("Historical supervised QC counts drift")
    if qc["profile_families"] != 184 or qc["landmark_families"] != 184 or qc["confirmatory_executions"]:
        raise ValueError("Historical coverage or firewall drift")
    reconciliation = read(OUT / "PHASE2B_FINAL_GAP_AUDIT.json")
    if reconciliation["historical_qc_sha256"] != sha(qc_path):
        raise ValueError("Reconciliation does not match preserved QC")
    file_hashes = {}
    def add(path):
        relative = str(path.relative_to(ROOT))
        if relative not in file_hashes:
            file_hashes[relative] = {"sha256": sha(path), "bytes": path.stat().st_size}
    for relative in (
        "SUPERVISED/EMPIRICAL_RESULTS.parquet", "SUPERVISED/PERFORMANCE_MATRIX.parquet",
        "SUPERVISED/CONFIRMATION_RESULTS.parquet", "DATASET_PROFILE.parquet",
        "DATASET_PROFILE_FOLDS.parquet", "LANDMARK_FEATURES.parquet",
        "LANDMARK_FEATURES_FOLDS.parquet", "PHASE2B_QC_REPORT.json",
        "PHASE2B_FINAL_GAP_AUDIT.json", "PHASE2B_CONFIRMATION_POLICY_REVIEW.json",
        "PHASE2B_FAMILY_COVERAGE_REPORT.json", "PHASE2B_SELECTION_SUPERVISION_ELIGIBILITY.json",
    ):
        add(OUT / relative)
    primary_count = confirm_count = success_count = full_confirm = partial_confirm = 0
    no_selection = []
    family_ids = set()
    for family in families:
        did = family["dataset_id"]
        family_ids.add(family["family_id"])
        universe = universes["regression" if family["task_type"] == "REGRESSION" else "classification"]
        split_path = BASE / "CV_SPLITS" / "PRIMARY" / (did.replace(":", "_") + ".json")
        add(split_path)
        split = read(split_path)
        successful = 0
        for candidate in universe["candidate_configs"]:
            path = BASE / "RECEIPTS" / "PRIMARY" / did.replace(":", "_") / (candidate["candidate_id"] + ".json")
            result = read(path)
            validate_summary(result, family, candidate, split)
            add(path)
            primary_count += 1
            if result["status"] == "COMPLETED":
                successful += 1
                success_count += 1
                add(ROOT / result["oof_path"])
        if successful == 0:
            no_selection.append({"dataset_id": did, "family_id": family["family_id"],
                                 "status": "CENSORED_NO_SUCCESSFUL_CANDIDATE"})
        try:
            selected = confirmation_selection(family, universe)
        except ConfirmationIneligible:
            continue
        csplit_path = BASE / "CV_SPLITS" / "CONFIRMATION" / (did.replace(":", "_") + ".json")
        add(csplit_path)
        csplit = read(csplit_path)
        csuccess = 0
        for candidate in selected:
            path = BASE / "RECEIPTS" / "CONFIRMATION" / did.replace(":", "_") / (candidate["candidate_id"] + ".json")
            result = read(path)
            validate_summary(result, family, candidate, csplit)
            add(path)
            confirm_count += 1
            if result["status"] == "COMPLETED":
                csuccess += 1
                add(ROOT / result["oof_path"])
        full_confirm += csuccess == 8
        partial_confirm += 0 < csuccess < 8
    if (primary_count, success_count, confirm_count, full_confirm, partial_confirm, len(no_selection)) != (5408, 4883, 1384, 172, 1, 10):
        raise ValueError("Scoped supervised acceptance counts drift")
    for task, folder in DEST.items():
        selected = [family for family in families if suitable(family, task)]
        for family in selected:
            for candidate in universes[task]["candidate_configs"]:
                path = OUT / folder / "RECEIPTS" / family["dataset_id"].replace(":", "_") / (candidate["candidate_id"] + ".json")
                result = read(path)
                if result["family_id"] != family["family_id"] or result["candidate_sha256"] != digest(encoded(candidate)):
                    raise ValueError("Unsupervised receipt identity drift")
                add(path)
        if len(selected) * len(universes[task]["candidate_configs"]) != qc["unsupervised"][task]["receipt_count"]:
            raise ValueError("Unsupervised count drift")
        add(OUT / folder / "FAMILY_SELECTION.json")
    for name in ("DATASET_PROFILE.parquet", "LANDMARK_FEATURES.parquet"):
        frame = pd.read_parquet(OUT / name)
        if set(frame["family_id"]) != family_ids or len(frame) != 184:
            raise ValueError("Profile or landmarker family coverage drift")
    primary = pd.read_parquet(BASE / "EMPIRICAL_RESULTS.parquet")
    confirmation = pd.read_parquet(BASE / "CONFIRMATION_RESULTS.parquet")
    matrix = pd.read_parquet(BASE / "PERFORMANCE_MATRIX.parquet")
    if len(primary) != 5408 or len(confirmation) != 1384 or len(matrix) != 184:
        raise ValueError("Warehouse table row count drift")
    for _, row in primary.iterrows():
        value = matrix.loc[matrix["family_id"] == row["family_id"], row["candidate_id"]].iloc[0]
        if row["status"] == "COMPLETED" and (pd.isna(value) or abs(value - row["canonical_loss"]) > 1e-10):
            raise ValueError("Primary outcome matrix drift")
    acceptance = {
        "schema_version": "1.0", "decision": "HUMAN_APPROVED_SCOPED_ACCEPTANCE",
        "status": "PASS_WITH_DOCUMENTED_LIMITATIONS",
        "approval_basis": "User-authorized Phase-2B scoped acceptance and Phase-3A step",
        "historical_qc_status": qc["warehouse_qc"], "historical_qc_sha256": sha(qc_path),
        "phase0_seal_sha256": PHASE0_SHA, "phase1_seal_sha256": PHASE1_SHA,
        "phase2a_manifest_sha256": MANIFEST_SHA,
        "supervised": {"certified_families": 184, "successful_primary_oof": 4883,
                       "families_with_selection_labels": 174, "families_without_selection_labels": 10,
                       "strict_eight_eligible": 173, "strict_eight_fully_confirmed": 172,
                       "strict_eight_partial": 1, "strict_eight_ineligible": 11,
                       "confirmation_successful_evaluations": 1382,
                       "zero_success_families": no_selection,
                       "strict_eight_policy_preserved": True,
                       "top_min_policy_adopted": False},
        "tracks": {"unknown_k_clustering": "PASS_WITH_DOCUMENTED_CENSORING",
                   "known_k_clustering": "NOT_STARTED_SEPARATE_STUDY",
                   "anomaly_detection": "PASS_WITH_DOCUMENTED_CENSORING",
                   "dimensionality_reduction": "PASS_WITH_DOCUMENTED_CENSORING"},
        "confirmatory_families_consumed": 0, "phase3a_authorized": True,
        "llm_training_authorized": False, "production_meta_ranker_authorized": False,
    }
    acceptance_path = OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json"
    atomic_write(acceptance_path, acceptance)
    manifest = {"schema_version": "1.0", "status": "FROZEN_FOR_PHASE3A",
                "acceptance_sha256": sha(acceptance_path),
                "files": dict(sorted(file_hashes.items())),
                "file_count": len(file_hashes),
                "note": "Each accepted evidence file is hashed; historical files are unchanged."}
    manifest_path = OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json"
    atomic_write(manifest_path, manifest)
    hash_record = {"schema_version": "1.0", "acceptance_sha256": sha(acceptance_path),
                   "manifest_sha256": sha(manifest_path),
                   "historical_qc_sha256": sha(qc_path),
                   "files_sha256": hashlib.sha256(encoded(manifest["files"])).hexdigest(),
                   "file_count": len(file_hashes)}
    atomic_write(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json", hash_record)
    (OUT / "PHASE2B_SCOPED_ACCEPTANCE_REPORT.md").write_text(
        "# Phase 2B scoped acceptance V1\n\n"
        "Human-approved scope: 184 certified families, 4,883 successful primary OOF evaluations, "
        "174 families with selection evidence, and ten retained as CENSORED_NO_SUCCESSFUL_CANDIDATE.\n\n"
        "Strict-eight confirmation remains the original policy: 173 eligible, 172 fully confirmed, "
        "one partial, and eleven ineligible. The seven-success family receives no additional confirmation.\n\n"
        "UNKNOWN_K clustering, anomaly detection, and dimensionality reduction are accepted as separate "
        "evidence tracks with documented censoring. KNOWN_K remains a separate future study.\n\n"
        "The original QC status and all historical evidence remain intact. Phase 3A may analyze this "
        "frozen evidence. No LLM or production meta-ranker training is authorized.\n")
    print(json.dumps({"acceptance_sha256": sha(acceptance_path), "manifest_sha256": sha(manifest_path),
                      "files": len(file_hashes), "primary_successes": success_count,
                      "confirmation_successes": 1382}, sort_keys=True))


if __name__ == "__main__":
    main()
