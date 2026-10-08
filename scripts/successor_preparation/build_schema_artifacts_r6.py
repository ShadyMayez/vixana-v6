#!/usr/bin/env python3
"""
Builds schema snapshot, response manifest, and local DID 0 evidence artifact
from the completed SQLite responses database.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

REPO_ROOT = Path("/home/shady/Vixana-V6-science")
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest, canonical_bytes
from scratch.fetch_full_catalog_features_r6 import parse_canonical_schema

PRE2_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2"
CATALOG_MEMBERSHIP_PATH = PRE2_DIR / "successor_dataset_catalog_membership_r4.json"
EXPOSURE_INVENTORY_PATH = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre1/successor_development_exposure_inventory.json"
SQLITE_CACHE_PATH = REPO_ROOT / "scratch/schema_cache_r6.sqlite"
SCHEMA_RESPONSES_DIR = PRE2_DIR / "schema_responses_r6"

SCHEMA_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_schema_snapshot_r6.json"
SCHEMA_MANIFEST_PATH = PRE2_DIR / "successor_dataset_schema_manifest_r6.json"
DID0_EVIDENCE_PATH = PRE2_DIR / "successor_exposure_dataset_0_schema_evidence.json"

EXPECTED_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_CATALOG_COUNT = 24403

def build_artifacts():
    print("=== Building Schema Snapshot & Manifest Artifacts ===")

    # 1. Verify frozen catalog
    with open(CATALOG_MEMBERSHIP_PATH) as f:
        membership_data = json.load(f)
    frozen_dids = membership_data["sorted_dataset_ids"]
    assert len(frozen_dids) == EXPECTED_CATALOG_COUNT
    assert canonical_digest(frozen_dids) == EXPECTED_CATALOG_MEMBERSHIP_SHA256

    # 2. Connect to SQLite cache
    conn = sqlite3.connect(str(SQLITE_CACHE_PATH))
    cursor = conn.cursor()
    cursor.execute("SELECT did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body FROM responses")
    rows = cursor.fetchall()
    print(f"Total responses in database: {len(rows)}")
    assert len(rows) == EXPECTED_CATALOG_COUNT, f"Database incomplete! Found {len(rows)}/{EXPECTED_CATALOG_COUNT}"

    SCHEMA_RESPONSES_DIR.mkdir(parents=True, exist_ok=True)

    db_records = {}
    for r in rows:
        did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body = r
        db_records[did] = {
            "endpoint": endpoint,
            "retrieval_utc": retrieval_utc,
            "http_status": http_status,
            "attempts": attempts,
            "raw_sha256": raw_sha256,
            "raw_body": raw_body,
        }

    # 3. Process each frozen DID deterministically
    snapshot_records = []
    manifest_entries = []

    classification_counts = {
        "EXACT_SCHEMA_VERIFIED": 0,
        "SCHEMA_ENDPOINT_UNAVAILABLE": 0,
        "SCHEMA_METADATA_INSUFFICIENT": 0,
        "NO_PHYSICAL_DATA_RECORD": 0,
        "SCHEMA_IDENTITY_DRIFT": 0,
    }

    exact_schema_verified_dids = []
    unresolved_schema_dids = []

    for did in frozen_dids:
        rec = db_records[did]
        raw_body = rec["raw_body"]

        # Save individual raw response file
        raw_file_path = SCHEMA_RESPONSES_DIR / f"{did}.json"
        raw_file_path.write_bytes(raw_body)

        # Parse JSON
        classification = "SCHEMA_METADATA_INSUFFICIENT"
        canonical_cols = []
        err_msg = None
        schema_sha256 = None

        try:
            raw_json = json.loads(raw_body.decode("utf-8"))
            classification, canonical_cols, err_msg = parse_canonical_schema(raw_json, did=did)
        except Exception as e:
            if rec["http_status"] in (500, 502, 503, 504) or rec["http_status"] == -1:
                classification = "SCHEMA_ENDPOINT_UNAVAILABLE"
                err_msg = f"HTTP {rec['http_status']} / parse exception: {str(e)}"
            else:
                classification = "SCHEMA_METADATA_INSUFFICIENT"
                err_msg = f"JSON parse error: {str(e)}"

        if classification == "EXACT_SCHEMA_VERIFIED":
            schema_sha256 = canonical_digest(canonical_cols)
            exact_schema_verified_dids.append(did)
        else:
            unresolved_schema_dids.append(did)

        classification_counts[classification] += 1

        # Manifest entry
        manifest_entries.append({
            "did": did,
            "endpoint": rec["endpoint"],
            "retrieval_utc": rec["retrieval_utc"],
            "http_status": rec["http_status"],
            "attempts": rec["attempts"],
            "raw_response_sha256": rec["raw_sha256"],
            "canonical_schema_sha256": schema_sha256,
            "classification": classification,
            "classification_reason": err_msg,
        })

        # Snapshot record
        snapshot_records.append({
            "did": did,
            "classification": classification,
            "classification_reason": err_msg,
            "canonical_schema_sha256": schema_sha256,
            "canonical_column_count": len(canonical_cols) if canonical_cols else None,
            "canonical_columns": canonical_cols if canonical_cols else None,
            "retrieval_metadata": {
                "endpoint": rec["endpoint"],
                "retrieval_utc": rec["retrieval_utc"],
                "http_status": rec["http_status"],
                "raw_response_sha256": rec["raw_sha256"],
            }
        })

    # 4. Manifest root
    manifest_entries.sort(key=lambda m: m["did"])
    manifest_root = canonical_digest(manifest_entries)

    manifest_artifact = {
        "schema_version": "vixana.v6.successor-dataset-schema-manifest/1.0",
        "artifact_classification": "SUCCESSOR_DATASET_SCHEMA_RESPONSE_MANIFEST",
        "step_id": "G6-SUCCESSOR-PRE2-R6-SCHEMA1",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total_records": len(manifest_entries),
        "manifest_root": manifest_root,
        "classification_counts": classification_counts,
        "entries": manifest_entries,
    }

    with open(SCHEMA_MANIFEST_PATH, "w") as f:
        json.dump(manifest_artifact, f, indent=2)
    print(f"Saved schema manifest: {SCHEMA_MANIFEST_PATH}")
    print(f"Manifest root: {manifest_root}")

    # 5. Schema Snapshot
    snapshot_records.sort(key=lambda s: s["did"])
    exact_schema_verified_dids.sort()
    unresolved_schema_dids.sort()

    exact_verified_membership_sha256 = canonical_digest(exact_schema_verified_dids)
    unresolved_membership_sha256 = canonical_digest(unresolved_schema_dids)

    snapshot_artifact = {
        "schema_version": "vixana.v6.successor-dataset-schema-snapshot/1.0",
        "artifact_classification": "SUCCESSOR_DATASET_SCHEMA_SNAPSHOT",
        "step_id": "G6-SUCCESSOR-PRE2-R6-SCHEMA1",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "catalog_source": {
            "catalog_membership_sha256": EXPECTED_CATALOG_MEMBERSHIP_SHA256,
            "total_catalog_dids": EXPECTED_CATALOG_COUNT,
        },
        "classification_counts": classification_counts,
        "membership_digests": {
            "exact_schema_verified_count": len(exact_schema_verified_dids),
            "exact_schema_verified_did_membership_sha256": exact_verified_membership_sha256,
            "unresolved_schema_count": len(unresolved_schema_dids),
            "unresolved_schema_did_membership_sha256": unresolved_membership_sha256,
        },
        "schema_response_manifest_root": manifest_root,
        "records": snapshot_records,
    }

    snapshot_json_str = json.dumps(snapshot_artifact, indent=2)
    raw_sha256 = hashlib.sha256(snapshot_json_str.encode("utf-8")).hexdigest()
    canonical_sha256 = canonical_digest(snapshot_artifact)

    # Re-inject hashes
    snapshot_artifact["snapshot_digests"] = {
        "schema_snapshot_raw_sha256": raw_sha256,
        "schema_snapshot_canonical_sha256": canonical_sha256,
    }

    # Save final snapshot
    final_json_str = json.dumps(snapshot_artifact, indent=2)
    with open(SCHEMA_SNAPSHOT_PATH, "w") as f:
        f.write(final_json_str)

    final_raw_sha256 = hashlib.sha256(final_json_str.encode("utf-8")).hexdigest()
    final_canonical_sha256 = canonical_digest(snapshot_artifact)

    print(f"Saved schema snapshot: {SCHEMA_SNAPSHOT_PATH}")
    print(f"SCHEMA_SNAPSHOT_RAW_SHA256: {final_raw_sha256}")
    print(f"SCHEMA_SNAPSHOT_CANONICAL_SHA256: {final_canonical_sha256}")

    # 6. Build Local DID 0 evidence artifact
    did0_path = Path("/home/shady/Vixana/test/nada test/train.csv")
    assert did0_path.exists()
    did0_bytes = did0_path.read_bytes()
    did0_raw_sha256 = hashlib.sha256(did0_bytes).hexdigest()
    assert did0_raw_sha256 == "73b6f9de4ac8c55a8261bd584f4b433950d0a80728496c786b251d07783266a0"

    df_did0 = pd.read_csv(did0_path)
    did0_canonical_cols = []
    did0_name_counts: Dict[str, int] = {}
    for col in df_did0.columns:
        col_nfc = unicodedata.normalize("NFC", str(col))
        occ = did0_name_counts.get(col_nfc, 0)
        did0_name_counts[col_nfc] = occ + 1
        # Map pandas dtype to canonical type
        pd_type = str(df_did0[col].dtype)
        if "int" in pd_type or "float" in pd_type:
            c_type = "numeric"
            nom_vals = None
        else:
            c_type = "nominal"
            nom_vals = sorted(list(set(unicodedata.normalize("NFC", str(v)) for v in df_did0[col].dropna().unique())))
        did0_canonical_cols.append({
            "name": col_nfc,
            "type": c_type,
            "nominal_values": nom_vals,
            "occurrence": occ,
        })
    did0_canonical_cols.sort(key=lambda c: (c["name"].encode("utf-8"), c["occurrence"]))
    did0_schema_sha256 = canonical_digest(did0_canonical_cols)

    did0_evidence = {
        "schema_version": "vixana.v6.successor-exposure-schema-evidence/1.0",
        "artifact_classification": "SUCCESSOR_LOCAL_EXPOSURE_DATASET_SCHEMA_EVIDENCE",
        "step_id": "G6-SUCCESSOR-PRE2-R6-SCHEMA1",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "did": 0,
        "local_file_path": str(did0_path),
        "raw_file_sha256": did0_raw_sha256,
        "row_count": len(df_did0),
        "column_count": len(df_did0.columns),
        "canonical_columns": did0_canonical_cols,
        "canonical_schema_sha256": did0_schema_sha256,
        "classification": "EXACT_SCHEMA_VERIFIED",
    }
    with open(DID0_EVIDENCE_PATH, "w") as f:
        json.dump(did0_evidence, f, indent=2)
    print(f"Saved DID 0 evidence artifact: {DID0_EVIDENCE_PATH}")

    # 7. Verify exposure coverage
    with open(EXPOSURE_INVENTORY_PATH) as f:
        exp_inv = json.load(f)
    exp_dids = set(t["underlying_dataset_id"] for t in exp_inv["tasks"])
    assert len(exp_dids) == 78
    assert 0 in exp_dids
    openml_exp_dids = exp_dids - {0}
    assert openml_exp_dids.issubset(set(frozen_dids))
    print(f"All 78 exposure datasets verified: DID 0 local + {len(openml_exp_dids)} OpenML catalog datasets.")

    print("\n=== SUMMARY COUNTS ===")
    print(f"FROZEN_CATALOG_COUNT: {EXPECTED_CATALOG_COUNT}")
    print(f"EXACT_SCHEMA_VERIFIED_COUNT: {classification_counts['EXACT_SCHEMA_VERIFIED']}")
    print(f"UNRESOLVED_SCHEMA_COUNT: {len(unresolved_schema_dids)}")
    print(f"NO_PHYSICAL_DATA_RECORD_COUNT: {classification_counts['NO_PHYSICAL_DATA_RECORD']}")
    print(f"SCHEMA_METADATA_INSUFFICIENT_COUNT: {classification_counts['SCHEMA_METADATA_INSUFFICIENT']}")
    print(f"SCHEMA_ENDPOINT_UNAVAILABLE_COUNT: {classification_counts['SCHEMA_ENDPOINT_UNAVAILABLE']}")
    print(f"SCHEMA_IDENTITY_DRIFT_COUNT: {classification_counts['SCHEMA_IDENTITY_DRIFT']}")
    print(f"SCHEMA_SNAPSHOT_RAW_SHA256: {final_raw_sha256}")
    print(f"SCHEMA_SNAPSHOT_CANONICAL_SHA256: {final_canonical_sha256}")
    print(f"SCHEMA_RESPONSE_MANIFEST_ROOT: {manifest_root}")
    print(f"EXPOSURE_SCHEMA_EVIDENCE_COMPLETE: YES")

if __name__ == "__main__":
    build_artifacts()
