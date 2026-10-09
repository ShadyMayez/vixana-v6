#!/usr/bin/env python3
"""
build_remediation_artifact.py - Constructs the subordinate remediation artifact
for G6-SUCCESSOR-PRE2-R6-SCHEMA-CLOSURE1-REM1.
"""

import json
import hashlib
from pathlib import Path
from backend.automl.v6.canonical import canonical_digest, canonical_bytes

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")
OUT_PATH = PRE2_DIR / "successor_schema_uncertainty_remediation_r6.json"

def main():
    print("=== Constructing Subordinate Schema Remediation Artifact ===")

    # 1. 48-DID Partition
    provably_non_tabular = [
        {"did": 1243, "name": "2deck_BlackJack_Decisions", "format": "Rimage", "file_id": 535864, "normative_reason": "Serialized R binary object (.RData/.rds); requires external R runtime; non-tabular under frozen contract."},
        {"did": 1947, "name": "GAMeta72", "format": "CSV, MAT", "file_id": 1673741, "normative_reason": "ZIP archive containing 250+ TSPLIB graph files (.tsp), matlab scripts, and documentation; not a 2D tabular matrix."},
        {"did": 35983, "name": "ICAO", "format": "ARFF", "file_id": 3574353, "normative_reason": "Binary RIFF WAVE audio stream (WAVEfmt); acoustic waveform data; provably non-tabular under frozen contract."},
        {"did": 40629, "name": "conference_2017", "format": "ARFF", "file_id": 4655006, "normative_reason": "Microsoft Office OpenXML workbook container (.xlsx with multiple worksheets, media images); container archive."},
        {"did": 40720, "name": "heart_disease", "format": "ARFF", "file_id": 5094568, "normative_reason": "Tar gzip archive wrapping MATLAB workspace binary (heart_disease.mat); non-tabular container."},
        {"did": 40746, "name": "Ottol", "format": "ARFF", "file_id": 5366736, "normative_reason": "Microsoft Office OpenXML workbook container (.xlsx with XML worksheets and drawings); container archive."},
        {"did": 42250, "name": "SuperRugbyData", "format": "Sparse_ARFF", "file_id": 21799718, "normative_reason": "Raw HTML document (web scraping error response); not a tabular dataset."}
    ]
    non_tabular_dids = sorted([d["did"] for d in provably_non_tabular])
    non_tabular_digest = canonical_digest(non_tabular_dids)

    payload_inaccessible = [
        {"did": 42226, "name": "SUSY", "format": "ARFF", "file_id": 21793227, "http_status": 404, "failure_reason": "HTTP 404 Not Found on physical ARFF and Parquet downloads; OpenML feature/quality APIs return 412; zero schema constraints in catalog."},
        {"did": 43036, "name": "randombotng_svm", "format": "ARFF", "file_id": 22045748, "http_status": 403, "failure_reason": "HTTP 403 Forbidden on physical ARFF download; Parquet 404; OpenML feature/quality APIs return 412; zero schema constraints in catalog."},
        {"did": 43086, "name": "Happy1", "format": "ARFF", "file_id": 22047528, "http_status": 403, "failure_reason": "HTTP 403 Forbidden on physical ARFF download; Parquet 404; OpenML feature/quality APIs return 412; zero schema constraints in catalog."}
    ]
    inaccessible_dids = sorted([d["did"] for d in payload_inaccessible])
    inaccessible_digest = canonical_digest(inaccessible_dids)

    # 38 Tabular Unresolved
    tabular_unresolved_dids = sorted([
        1231, 1244, 4536, 4539, 4545, 4546, 4670, 6333, 6334, 6335, 6336,
        23383, 23455, 23501, 40471, 40500, 40508, 40533, 40534, 40599,
        40716, 40717, 40718, 40719, 40721, 40722, 40731, 40737, 40750,
        40757, 40758, 41170, 42341, 42342, 42634, 42777, 43107, 46238
    ])
    tabular_unresolved_digest = canonical_digest(tabular_unresolved_dids)

    # Global 48 check
    all_48 = sorted(non_tabular_dids + inaccessible_dids + tabular_unresolved_dids)
    global_48_digest = canonical_digest(all_48)
    assert global_48_digest == "242936d34164fc132a8c4d55114446acd8e6cf333fdc75b8449d44a3312a7d1d"

    # PredictIt Cluster Evidence
    predictit_cluster = {
        "cluster_name": "PredictIt",
        "cluster_dids": [40721, 40722, 40723, 40724, 40725],
        "cluster_dids_canonical_digest": canonical_digest([40721, 40722, 40723, 40724, 40725]),
        "column_names": ["date", "hour", "minute", "ticker", "buy_yes", "but_no", "val"],
        "records": [
            {
                "did": 40721,
                "name": "Test",
                "file_id": 5119173,
                "format": "CSV",
                "raw_file_size_bytes": 63778,
                "raw_file_sha256": "8fc102e82f3c3a9aa777d3ed605a1b90e2859981051c6df768b5e58ea420ac7f",
                "e2_byte_identical_partner_did": 40722,
                "exact_schema_recovered": False,
                "reason": "Raw CSV without declared nominal vocabularies or column types; OpenML features API returns 412."
            },
            {
                "did": 40722,
                "name": "PredictIT",
                "file_id": 5119192,
                "format": "CSV",
                "raw_file_size_bytes": 63778,
                "raw_file_sha256": "8fc102e82f3c3a9aa777d3ed605a1b90e2859981051c6df768b5e58ea420ac7f",
                "e2_byte_identical_partner_did": 40721,
                "exact_schema_recovered": False,
                "reason": "Raw CSV byte-identical to DID 40721; OpenML features API returns 412."
            },
            {
                "did": 40723,
                "name": "PredictIt",
                "file_id": 5119211,
                "format": "ARFF",
                "raw_file_size_bytes": 66044,
                "raw_file_sha256": "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0",
                "e2_byte_identical_partner_did": 40724,
                "exact_schema_recovered": True,
                "canonical_schema_sha256": "4553ba912f5cc592b690a624aa2a52459e85ec6b83856e700c1feeeb08a9444a"
            },
            {
                "did": 40724,
                "name": "PredictItTest",
                "file_id": 5119212,
                "format": "ARFF",
                "raw_file_size_bytes": 66044,
                "raw_file_sha256": "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0",
                "e2_byte_identical_partner_did": 40723,
                "exact_schema_recovered": True,
                "canonical_schema_sha256": "4553ba912f5cc592b690a624aa2a52459e85ec6b83856e700c1feeeb08a9444a"
            },
            {
                "did": 40725,
                "name": "PredictItTesting",
                "file_id": 5119269,
                "format": "ARFF",
                "raw_file_size_bytes": 59247,
                "raw_file_sha256": "7b27344fb133e0657157af4d396b227b16f2e3e8e0eb02c7a5e6131f33656f15",
                "e2_byte_identical_partner_did": None,
                "exact_schema_recovered": True,
                "canonical_schema_sha256": "5f3bacf61f9575a41b5f26f1e491fa247786470f448c920e122ee1798786f82f"
            }
        ],
        "catalog_isolation_proof": "Across all 24,403 datasets in the OpenML catalog, exactly these 5 datasets possess the 7 PredictIt columns. Zero other datasets in OpenML share these columns. Containing {40721, 40722, 40723, 40724, 40725} fully isolates the cluster."
    }

    # E2 Premise Proof Audit
    e2_premise_audit = {
        "premise_statement": "raw_bytes(A) == raw_bytes(B) => canonical_schema(A) == canonical_schema(B)",
        "canonical_schema_pure_function_of_raw_bytes": False,
        "e2_raw_bytes_implies_schema_equality": False,
        "proof_of_invalidity": (
            "Under the frozen specification successor_canonical_row_identity_r5.json (line 8) and "
            "fetch_full_catalog_features_r6.py (lines 86-90), attributes explicitly declared in OpenML metadata "
            "as is_ignore=true or is_row_identifier=true are excluded from core canonical schema identity. "
            "Because is_ignore and is_row_identifier are external relational metadata fields provided by OpenML's API "
            "(present on 18,566 catalog datasets) and are not embedded in physical raw ARFF/CSV bytes, two datasets A and B "
            "with identical raw bytes can possess different OpenML ignore/row_id declarations. If dataset A has an ignored "
            "attribute while dataset B does not, canonical_schema(A) != canonical_schema(B) despite raw_bytes(A) == raw_bytes(B). "
            "Therefore, exact schema equality cannot serve as a necessary bounding condition for exact byte equality (E2)."
        )
    }

    # Construct complete remediation artifact dictionary
    artifact = {
        "schema_version": "vixana.v6.successor-schema-uncertainty-remediation/1.0",
        "artifact_classification": "SUCCESSOR_SCHEMA_UNCERTAINTY_REMEDIATION_RECORD",
        "step_id": "G6-SUCCESSOR-PRE2-R6-SCHEMA-CLOSURE1-REM1",
        "generated_timestamp_utc": "2026-10-01T04:20:00.000000+00:00",
        "parent_evidence_bases": {
            "parent_schema_snapshot_canonical_sha256": "9d302d2fef2e3ccc4225b30c632520643585ce189b1fc2c343978c26f40d1e8c",
            "parent_schema_manifest_root": "8ed8d6a0cbe2d3decc8ce49e8dbe2778713e418708c9a6a965c4a51d2f62b8bd",
            "unresolved_48_dids_canonical_digest": "242936d34164fc132a8c4d55114446acd8e6cf333fdc75b8449d44a3312a7d1d"
        },
        "phase1_e2_premise_audit": e2_premise_audit,
        "phase2_48_did_partition": {
            "provably_non_tabular_count": len(non_tabular_dids),
            "provably_non_tabular_dids": non_tabular_dids,
            "provably_non_tabular_digest": non_tabular_digest,
            "payload_inaccessible_count": len(inaccessible_dids),
            "payload_inaccessible_dids": inaccessible_dids,
            "payload_inaccessible_digest": inaccessible_digest,
            "tabular_but_schema_unresolved_count": len(tabular_unresolved_dids),
            "tabular_but_schema_unresolved_dids": tabular_unresolved_dids,
            "tabular_but_schema_unresolved_digest": tabular_unresolved_digest
        },
        "phase5_provably_non_tabular_evidence": provably_non_tabular,
        "phase6_predictit_cluster_evidence": predictit_cluster,
        "phase7_and_8_inaccessible_dids_audit": {
            "evaluated_dids": [42226, 43036, 43086],
            "records": payload_inaccessible,
            "local_frozen_evidence_search_result": "NEGATIVE. Zero prior schema-bearing downloads, caches, or manifests exist locally.",
            "unbounded_assessment": "GENUINELY UNBOUNDED. Zero column constraints exist in frozen catalog metadata. Candidate verified same-schema neighbors cannot be restricted by any necessary condition, encompassing up to 23,822 verified datasets."
        },
        "remediation_status": {
            "readiness_gate_passed": False,
            "final_classification": "R6_SCHEMA_UNCERTAINTY_REMEDIATION_INCOMPLETE",
            "blocking_reasons": [
                "E2_RAW_BYTES_IMPLIES_SCHEMA_EQUALITY is False (canonical schema depends on external OpenML ignore/row_id metadata).",
                "Three physical datasets (DIDs 42226, 43036, 43086) are payload-inaccessible with unbounded candidate same-schema neighbors.",
                "Tabular headless/malformed datasets (e.g. 1231, 42341, 42342, 43107) lack declared attribute schemas."
            ]
        }
    }

    # Write artifact
    raw_json = json.dumps(artifact, indent=2, sort_keys=True)
    OUT_PATH.write_text(raw_json, encoding="utf-8")
    
    # Calculate canonical RFC 8785 SHA256
    rem_sha256 = canonical_digest(artifact)
    print(f"Artifact written to: {OUT_PATH}")
    print(f"File size: {OUT_PATH.stat().st_size} bytes")
    print(f"SCHEMA_UNCERTAINTY_REMEDIATION_SHA256: {rem_sha256}")

if __name__ == "__main__":
    main()
