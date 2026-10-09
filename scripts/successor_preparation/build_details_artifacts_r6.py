#!/usr/bin/env python3
"""
G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE
Artifact Generation & Cryptographic Sealing Engine
Builds successor_dataset_details_snapshot_r6.json and successor_dataset_details_manifest_r6.json
from the completed SQLite responses database.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

# Add repository root to path
REPO_ROOT = Path("/home/shady/Vixana-V6-science")
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest, canonical_bytes

# Frozen Paths
PRE2_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2"
CATALOG_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_catalog_snapshot_r4.json"
CATALOG_MEMBERSHIP_PATH = PRE2_DIR / "successor_dataset_catalog_membership_r4.json"
SQLITE_CACHE_PATH = REPO_ROOT / "scratch/details_cache_r6.sqlite"

DETAILS_RESPONSES_DIR = PRE2_DIR / "details_responses_r6"
DETAILS_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_details_snapshot_r6.json"
DETAILS_MANIFEST_PATH = PRE2_DIR / "successor_dataset_details_manifest_r6.json"

EXPECTED_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_CATALOG_COUNT = 24403

KNOWN_UNMATERIALIZABLE_EVIDENCE = {
    23411: "HTTP 412 code 113 on description API: Could not find data file record",
    40510: "HTTP 412 code 113 on description API: Could not find data file record",
    40521: "HTTP 412 code 113 on description API: Could not find data file record (shares name with DID 1493)",
    40748: "HTTP 412 code 113 on description API: Could not find data file record (referenced by Task 146246)",
    42226: "Description API 200, reports MD5 820afd63... but ARFF/Parquet payload download returns HTTP 404",
    43036: "Description API 200, reports degenerate MD5 '0', ARFF payload download returns HTTP 403",
    43086: "Description API 200, reports degenerate MD5 '0', ARFF payload download returns HTTP 403"
}

def is_valid_md5(val: Optional[str]) -> bool:
    if not val or not isinstance(val, str):
        return False
    clean = val.strip().lower()
    if len(clean) != 32:
        return False
    if clean == "0" * 32:
        return False
    return all(c in "0123456789abcdef" for c in clean)

def build_artifacts():
    print("=== G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE: Artifact Builder ===", flush=True)

    # 1. Verify frozen catalog
    with open(CATALOG_MEMBERSHIP_PATH) as f:
        membership_data = json.load(f)
    frozen_dids = membership_data["sorted_dataset_ids"]
    assert len(frozen_dids) == EXPECTED_CATALOG_COUNT, f"Catalog count mismatch: {len(frozen_dids)}"
    actual_catalog_digest = canonical_digest(frozen_dids)
    assert actual_catalog_digest == EXPECTED_CATALOG_MEMBERSHIP_SHA256, f"Catalog digest mismatch: {actual_catalog_digest}"
    print(f"Verified frozen catalog: {len(frozen_dids)} DIDs, digest: {actual_catalog_digest}", flush=True)

    # 2. Connect to SQLite cache
    if not SQLITE_CACHE_PATH.exists():
        raise FileNotFoundError(f"SQLite database not found: {SQLITE_CACHE_PATH}")

    conn = sqlite3.connect(str(SQLITE_CACHE_PATH))
    cursor = conn.cursor()
    cursor.execute("SELECT did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body FROM responses")
    rows = cursor.fetchall()
    print(f"Total responses loaded from SQLite: {len(rows)}", flush=True)
    assert len(rows) == EXPECTED_CATALOG_COUNT, f"SQLite cache incomplete! Found {len(rows)} / {EXPECTED_CATALOG_COUNT}"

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

    DETAILS_RESPONSES_DIR.mkdir(parents=True, exist_ok=True)

    # 3. Process records deterministically in DID order
    manifest_entries = []
    snapshot_records = []

    valid_md5_dids = []
    unknown_md5_dids = []

    unknown_md5_breakdown = {
        "empty_or_missing": 0,
        "literal_zero": 0,
        "malformed": 0,
        "http_412_error": 0,
        "endpoint_unavailable_or_other": 0
    }

    md5_to_dids: Dict[str, List[int]] = {}

    http_status_counts: Dict[str, int] = {}

    for did in frozen_dids:
        rec = db_records[did]
        raw_body = rec["raw_body"]
        http_status = rec["http_status"]
        http_status_counts[str(http_status)] = http_status_counts.get(str(http_status), 0) + 1

        # Write individual raw response file
        raw_file_path = DETAILS_RESPONSES_DIR / f"{did}.json"
        raw_file_path.write_bytes(raw_body)

        # Parse JSON
        name = None
        version = None
        status_val = None
        format_val = None
        file_id = None
        download_url = None
        raw_md5_str = None
        clean_md5 = None
        md5_classification = "UNKNOWN_MD5"
        unknown_reason = None
        err_code = None
        err_msg = None

        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except Exception as e:
            parsed = {"parse_error": str(e)}

        if http_status == 200 and "data_set_description" in parsed:
            desc = parsed["data_set_description"]
            name = desc.get("name")
            version = desc.get("version")
            status_val = desc.get("status")
            format_val = desc.get("format")
            file_id = desc.get("file_id")
            download_url = desc.get("url")
            raw_md5 = desc.get("md5_checksum")
            if raw_md5 is not None:
                raw_md5_str = str(raw_md5)

            if is_valid_md5(raw_md5_str):
                md5_classification = "VALID_MD5"
                clean_md5 = raw_md5_str.strip().lower()
            else:
                md5_classification = "UNKNOWN_MD5"
                if not raw_md5_str or raw_md5_str.strip() == "":
                    unknown_reason = "EMPTY_OR_MISSING_MD5"
                    unknown_md5_breakdown["empty_or_missing"] += 1
                elif raw_md5_str.strip() == "0" or raw_md5_str.strip() == "0" * 32:
                    unknown_reason = "LITERAL_ZERO_MD5"
                    unknown_md5_breakdown["literal_zero"] += 1
                else:
                    unknown_reason = f"MALFORMED_MD5: {raw_md5_str}"
                    unknown_md5_breakdown["malformed"] += 1

        elif http_status == 412:
            md5_classification = "UNKNOWN_MD5"
            err = parsed.get("error", {})
            err_code = str(err.get("code", ""))
            err_msg = str(err.get("message", ""))
            unknown_reason = f"HTTP_412_CODE_{err_code}: {err_msg}"
            unknown_md5_breakdown["http_412_error"] += 1

        else:
            md5_classification = "UNKNOWN_MD5"
            unknown_reason = f"HTTP_STATUS_{http_status}"
            unknown_md5_breakdown["endpoint_unavailable_or_other"] += 1

        # Materializability classification
        if did in KNOWN_UNMATERIALIZABLE_EVIDENCE:
            materializability_classification = "KNOWN_UNMATERIALIZABLE_FROM_PRIOR_EVIDENCE"
        else:
            materializability_classification = "MATERIALIZABILITY_NOT_YET_PROVEN"

        # Record tracking
        if md5_classification == "VALID_MD5":
            valid_md5_dids.append(did)
            assert clean_md5 is not None
            if clean_md5 not in md5_to_dids:
                md5_to_dids[clean_md5] = []
            md5_to_dids[clean_md5].append(did)
        else:
            unknown_md5_dids.append(did)

        detail_record = {
            "did": did,
            "name": name,
            "version": version,
            "status": status_val,
            "format": format_val,
            "file_id": str(file_id) if file_id is not None else None,
            "download_url": download_url,
            "md5_checksum": clean_md5,
            "raw_md5_string": raw_md5_str,
            "md5_classification": md5_classification,
            "unknown_md5_reason": unknown_reason,
            "materializability_classification": materializability_classification,
            "http_status": http_status,
            "openml_error_code": err_code,
            "openml_error_message": err_msg,
            "retrieval_metadata": {
                "endpoint": rec["endpoint"],
                "retrieval_utc": rec["retrieval_utc"],
                "attempts": rec["attempts"],
                "raw_response_sha256": rec["raw_sha256"]
            }
        }
        canonical_detail_sha256 = canonical_digest(detail_record)

        snapshot_records.append(detail_record)

        manifest_entries.append({
            "did": did,
            "endpoint": rec["endpoint"],
            "retrieval_utc": rec["retrieval_utc"],
            "http_status": http_status,
            "attempts": rec["attempts"],
            "raw_response_sha256": rec["raw_sha256"],
            "canonical_detail_record_sha256": canonical_detail_sha256,
            "md5_classification": md5_classification,
            "md5_checksum": clean_md5,
            "materializability_classification": materializability_classification
        })

    # 4. Collision Groups
    collision_groups = []
    singleton_groups_count = 0

    for md5_val, group_dids in sorted(md5_to_dids.items()):
        group_dids_sorted = sorted(group_dids)
        if len(group_dids_sorted) == 1:
            singleton_groups_count += 1
        else:
            collision_groups.append({
                "md5": md5_val,
                "dids": group_dids_sorted,
                "group_size": len(group_dids_sorted),
                "group_membership_sha256": canonical_digest(group_dids_sorted)
            })

    collision_groups.sort(key=lambda g: g["md5"])
    dids_in_collision_groups = sum(g["group_size"] for g in collision_groups)
    max_collision_size = max((g["group_size"] for g in collision_groups), default=0)
    md5_collision_groups_canonical_sha256 = canonical_digest(collision_groups)

    # 5. Digests
    valid_md5_dids.sort()
    unknown_md5_dids.sort()
    valid_md5_membership_sha256 = canonical_digest(valid_md5_dids)
    unknown_md5_membership_sha256 = canonical_digest(unknown_md5_dids)

    manifest_entries.sort(key=lambda m: m["did"])
    details_response_manifest_root = canonical_digest(manifest_entries)

    snapshot_records.sort(key=lambda s: s["did"])
    details_snapshot_canonical_sha256 = canonical_digest(snapshot_records)

    # 6. Known unmaterializable reconciliation
    known_unmat_summary = []
    for unmat_did in sorted(KNOWN_UNMATERIALIZABLE_EVIDENCE.keys()):
        matching_rec = next(r for r in snapshot_records if r["did"] == unmat_did)
        known_unmat_summary.append({
            "did": unmat_did,
            "detail_status": matching_rec["http_status"],
            "file_id": matching_rec["file_id"],
            "md5_checksum": matching_rec["md5_checksum"],
            "raw_md5_string": matching_rec["raw_md5_string"],
            "md5_status": matching_rec["md5_classification"],
            "current_materializability_class": matching_rec["materializability_classification"],
            "prior_evidence_basis": KNOWN_UNMATERIALIZABLE_EVIDENCE[unmat_did]
        })

    # 7. Write Manifest Artifact
    manifest_artifact = {
        "schema_version": "vixana.v6.successor-dataset-details-manifest/1.0",
        "artifact_classification": "SUCCESSOR_DATASET_DETAILS_RESPONSE_MANIFEST",
        "step_id": "G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "catalog_source": {
            "path": "backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json",
            "dataset_catalog_membership_sha256": actual_catalog_digest,
            "total_datasets": EXPECTED_CATALOG_COUNT
        },
        "total_records": len(manifest_entries),
        "manifest_root": details_response_manifest_root,
        "md5_classification_counts": {
            "VALID_MD5": len(valid_md5_dids),
            "UNKNOWN_MD5": len(unknown_md5_dids)
        },
        "http_status_counts": http_status_counts,
        "entries": manifest_entries
    }

    with open(DETAILS_MANIFEST_PATH, "w") as f:
        json.dump(manifest_artifact, f, indent=2)
    print(f"Saved details manifest: {DETAILS_MANIFEST_PATH}")
    print(f"DETAILS_RESPONSE_MANIFEST_ROOT: {details_response_manifest_root}")

    # 8. Write Snapshot Artifact
    snapshot_artifact = {
        "schema_version": "vixana.v6.successor-dataset-details-snapshot/1.0",
        "artifact_classification": "SUCCESSOR_DATASET_DETAILS_SNAPSHOT",
        "step_id": "G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "catalog_source": {
            "path": "backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json",
            "dataset_catalog_membership_sha256": actual_catalog_digest,
            "total_datasets": EXPECTED_CATALOG_COUNT
        },
        "total_records": len(snapshot_records),
        "details_response_manifest_root": details_response_manifest_root,
        "details_snapshot_canonical_sha256": details_snapshot_canonical_sha256,
        "scientific_governance": {
            "e2_prefilter_metadata_available": True,
            "raw_payload_materializability_proven": False,
            "exact_e2_sha256_verified": False,
            "openml_md5_exact_e2_object_semantics": "EMPIRICALLY_SUPPORTED_ONLY",
            "unknown_md5_e2_policy": "CONSERVATIVE",
            "metadata_only_vertex_policy_preserved": True,
            "exposure_propagation_policy_preserved": True,
            "r6_preregistration_allowed": False,
            "r6_created": False,
            "pre3_allowed": False
        },
        "md5_coverage_summary": {
            "valid_md5_count": len(valid_md5_dids),
            "unknown_md5_count": len(unknown_md5_dids),
            "unknown_md5_breakdown": unknown_md5_breakdown,
            "valid_md5_did_membership_sha256": valid_md5_membership_sha256,
            "unknown_md5_did_membership_sha256": unknown_md5_membership_sha256,
            "unknown_md5_dids": unknown_md5_dids
        },
        "md5_collision_summary": {
            "unique_valid_md5_count": len(md5_to_dids),
            "md5_singleton_group_count": singleton_groups_count,
            "md5_collision_group_count": len(collision_groups),
            "dids_in_collision_groups_count": dids_in_collision_groups,
            "max_collision_group_size": max_collision_size,
            "md5_collision_groups_canonical_sha256": md5_collision_groups_canonical_sha256,
            "collision_groups": collision_groups
        },
        "known_unmaterializable_records": known_unmat_summary,
        "dataset_details": snapshot_records
    }

    raw_snapshot_bytes = json.dumps(snapshot_artifact, indent=2).encode("utf-8")
    raw_snapshot_sha256 = hashlib.sha256(raw_snapshot_bytes).hexdigest()
    with open(DETAILS_SNAPSHOT_PATH, "wb") as f:
        f.write(raw_snapshot_bytes)

    print(f"Saved details snapshot: {DETAILS_SNAPSHOT_PATH}")
    print(f"DETAILS_SNAPSHOT_RAW_SHA256: {raw_snapshot_sha256}")
    print(f"DETAILS_SNAPSHOT_CANONICAL_SHA256: {details_snapshot_canonical_sha256}")
    print(f"VALID_MD5_DID_MEMBERSHIP_SHA256: {valid_md5_membership_sha256}")
    print(f"UNKNOWN_MD5_DID_MEMBERSHIP_SHA256: {unknown_md5_membership_sha256}")
    print(f"MD5_COLLISION_GROUPS_CANONICAL_SHA256: {md5_collision_groups_canonical_sha256}")

    # 9. Return summary stats for reporting
    return {
        "total_records": len(snapshot_records),
        "valid_md5_count": len(valid_md5_dids),
        "unknown_md5_count": len(unknown_md5_dids),
        "unknown_md5_breakdown": unknown_md5_breakdown,
        "unique_valid_md5_count": len(md5_to_dids),
        "singleton_groups_count": singleton_groups_count,
        "collision_group_count": len(collision_groups),
        "dids_in_collision_groups": dids_in_collision_groups,
        "max_collision_size": max_collision_size,
        "details_snapshot_raw_sha256": raw_snapshot_sha256,
        "details_snapshot_canonical_sha256": details_snapshot_canonical_sha256,
        "details_response_manifest_root": details_response_manifest_root,
        "valid_md5_membership_sha256": valid_md5_membership_sha256,
        "unknown_md5_membership_sha256": unknown_md5_membership_sha256,
        "md5_collision_groups_canonical_sha256": md5_collision_groups_canonical_sha256,
        "known_unmat_summary": known_unmat_summary
    }

if __name__ == "__main__":
    build_artifacts()
