#!/usr/bin/env python3
"""
G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME
Targeted E2 Collision Materialization Under Fixed-Point Scope B.

Materializes only the remaining 4 touched DIDs:
- 45701 (simulated_bank_marketing, ~493 MB)
- 45691 (simulated_covertype, ~946 MB, linked to Task 361965)
- 45700 (simulated_covertype, ~946 MB)
- 45702 (simulated_covertype, ~946 MB)

Classifies LondonSmartMeter (46111, 46112, 46113) as SCOPE_B_UNTOUCHED_COLLISION_GROUP.
Constructs exact verified E2 graph, evaluates prospective fixed-point closure,
proves Scope-B losslessness, and generates authoritative final artifacts.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import unicodedata
from typing import Any, Dict, List, Optional, Set, Tuple
import requests
import socket

# Robust DNS patch to eliminate intermittent local stub resolver failure and force IPv4 for OpenML
_orig_getaddrinfo = socket.getaddrinfo
def _patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if host in ("openml.org", "www.openml.org", "api.openml.org", "test.openml.org"):
        return _orig_getaddrinfo("131.155.10.137", port, socket.AF_INET, type, proto, flags)
    return _orig_getaddrinfo(host, port, family, type, proto, flags)
socket.getaddrinfo = _patched_getaddrinfo

# Set repo root
REPO_ROOT = Path("/home/shady/Vixana-V6-science")
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest, canonical_bytes

# Frozen Paths
PRE2_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2"
PRE1_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre1"
DETAILS_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_details_snapshot_r6.json"
SQLITE_CACHE_PATH = REPO_ROOT / "scratch/e2_collision_materialization_r6.sqlite"

MATERIALIZATION_ARTIFACT_PATH = PRE2_DIR / "successor_e2_materialization_r6.json"
VERIFIED_GRAPH_PATH = PRE2_DIR / "successor_e2_verified_graph_r6.json"

TASK_CATALOG_PATH = PRE2_DIR / "successor_task_catalog_snapshot_r3.json"
DATASET_CATALOG_PATH = PRE2_DIR / "successor_dataset_catalog_snapshot_r4.json"
SCHEMA_MANIFEST_PATH = PRE2_DIR / "successor_dataset_schema_manifest_r6.json"
SCHEMA_RECOVERY_PATH = PRE2_DIR / "successor_schema_recovery_subordinate_r6.json"
EXPOSURE_INVENTORY_PATH = PRE1_DIR / "successor_development_exposure_inventory.json"

# Scope B configuration
TOUCHED_REMAINING_DIDS = [45701, 45691, 45700, 45702]
LONDON_SMART_METER_DIDS = [46111, 46112, 46113]
LONDON_SMART_METER_MD5 = "0598c9d49a0a29b82de42e8a174e94d2"

EXPECTED_MD5_MAP = {
    45701: "e60e76bec3ed83e8de2f5373e2da0418",
    45691: "906a3135df45f25d2f3e85f606db753f",
    45700: "906a3135df45f25d2f3e85f606db753f",
    45702: "906a3135df45f25d2f3e85f606db753f",
}

def normalize_nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)

def download_and_hash_payload(
    url: str,
    did: int,
    expected_md5: str,
    max_retries: int = 5
) -> Tuple[int, str, int, str, str]:
    """
    Downloads payload streaming directly into md5 and sha256 with extended timeouts.
    Returns: (http_status, retrieval_utc, byte_length, local_md5, raw_sha256)
    """
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Vixana/6.0 (Automated Research; E2 Collision Materialization Scope-B)"
    })

    for attempt in range(1, max_retries + 1):
        print(f"\n[DID {did}] Attempt {attempt}/{max_retries}: Connecting to {url}...", flush=True)
        t0 = time.time()
        try:
            # 30s connect timeout, 3600s chunk read timeout (1 hour between chunks)
            resp = session.get(url, stream=True, timeout=(30.0, 3600.0))
            retrieval_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = resp.status_code

            if status != 200:
                print(f"[DID {did}] Non-200 status {status} on attempt {attempt}", flush=True)
                if status in (500, 502, 503, 504) and attempt < max_retries:
                    time.sleep(10.0 * attempt)
                    continue
                raise RuntimeError(f"HTTP status {status} from OpenML for DID {did}")

            content_len_hdr = resp.headers.get("Content-Length")
            total_expected = int(content_len_hdr) if content_len_hdr else None
            print(f"[DID {did}] Connected in {time.time()-t0:.2f}s. Content-Length: {total_expected:,} bytes" if total_expected else f"[DID {did}] Connected in {time.time()-t0:.2f}s.", flush=True)

            m = hashlib.md5()
            s = hashlib.sha256()
            total_bytes = 0
            last_report = time.time()
            start_stream = time.time()

            # 1 MB chunk size for high throughput streaming
            for chunk in resp.iter_content(chunk_size=1048576):
                if not chunk:
                    continue
                m.update(chunk)
                s.update(chunk)
                total_bytes += len(chunk)

                now = time.time()
                if now - last_report >= 10.0:
                    dt = now - start_stream
                    speed_mb = (total_bytes / (1024 * 1024)) / dt if dt > 0 else 0
                    pct = f"({(total_bytes/total_expected)*100:.1f}%)" if total_expected else ""
                    print(f"  [DID {did}] Downloaded {total_bytes/(1024*1024):.1f} MB {pct} in {dt:.1f}s [{speed_mb:.2f} MB/s]", flush=True)
                    last_report = now

            local_md5 = m.hexdigest().lower()
            raw_sha256 = s.hexdigest().lower()
            dt_total = time.time() - start_stream
            speed_avg = (total_bytes / (1024 * 1024)) / dt_total if dt_total > 0 else 0
            print(f"[DID {did}] Stream finished in {dt_total:.1f}s ({speed_avg:.2f} MB/s). Total bytes: {total_bytes:,}", flush=True)
            print(f"  Local MD5:    {local_md5}", flush=True)
            print(f"  Expected MD5: {expected_md5.lower()}", flush=True)
            print(f"  Raw SHA256:   {raw_sha256}", flush=True)

            if local_md5 != expected_md5.lower():
                raise ValueError(f"FATAL: MD5 mismatch for DID {did}! Local {local_md5} != Expected {expected_md5.lower()}")

            return 200, retrieval_utc, total_bytes, local_md5, raw_sha256

        except Exception as exc:
            print(f"[DID {did}] Exception on attempt {attempt}: {type(exc).__name__}: {exc}", flush=True)
            if attempt < max_retries:
                time.sleep(15.0 * attempt)
                continue
            raise

    raise RuntimeError(f"All {max_retries} attempts failed for DID {did}")

def main():
    print("=" * 70, flush=True)
    print("STEP: G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME", flush=True)
    print(f"Timestamp: {datetime.datetime.now(datetime.timezone.utc).isoformat()}", flush=True)
    print("=" * 70, flush=True)

    # 1. Connect to SQLite database
    assert SQLITE_CACHE_PATH.exists(), f"SQLite database {SQLITE_CACHE_PATH} not found!"
    conn = sqlite3.connect(str(SQLITE_CACHE_PATH), timeout=60.0)
    cursor = conn.cursor()

    cursor.execute("SELECT count(*) FROM collision_payloads")
    total_db_rows = cursor.fetchone()[0]
    assert total_db_rows == 1004, f"Unexpected DB row count: {total_db_rows}"
    print(f"Durable DB state verified: {total_db_rows} records present.", flush=True)

    # Load frozen details snapshot for URL lookup
    with open(DETAILS_SNAPSHOT_PATH) as f:
        snap = json.load(f)
    details_map = {d["did"]: d for d in snap["dataset_details"]}

    # 2. Materialize the 4 touched remaining DIDs
    for did in TOUCHED_REMAINING_DIDS:
        cursor.execute("SELECT materialization_class, raw_sha256 FROM collision_payloads WHERE did = ?", (did,))
        row = cursor.fetchone()
        if row and row[0] == "RAW_PAYLOAD_MATERIALIZABLE" and row[1]:
            print(f"\nDID {did} is already RAW_PAYLOAD_MATERIALIZABLE (SHA256: {row[1]}). Skipping.", flush=True)
            continue

        d_info = details_map[did]
        url = d_info["download_url"]
        file_id = str(d_info.get("file_id")) if d_info.get("file_id") else None
        expected_md5 = EXPECTED_MD5_MAP[did]

        print(f"\n--- Materializing Touched DID {did} ({d_info.get('name')}) ---", flush=True)
        status, retrieval_utc, length, loc_md5, raw_sha = download_and_hash_payload(
            url=url,
            did=did,
            expected_md5=expected_md5,
            max_retries=5
        )

        cursor.execute("""
            UPDATE collision_payloads
            SET http_status = ?,
                retrieval_utc = ?,
                byte_length = ?,
                local_md5 = ?,
                reported_openml_md5 = ?,
                raw_sha256 = ?,
                materialization_class = 'RAW_PAYLOAD_MATERIALIZABLE',
                error_message = NULL
            WHERE did = ?
        """, (status, retrieval_utc, length, loc_md5, expected_md5, raw_sha, did))
        conn.commit()
        print(f"DID {did} committed to SQLite as RAW_PAYLOAD_MATERIALIZABLE.", flush=True)

    # 3. Classify LondonSmartMeter under Scope B
    print("\n--- Applying Scope B Classification to LondonSmartMeter Group ---", flush=True)
    scope_b_reason = "Scope B: 0 tasks, 0 exposure, no schema linkage to candidate universe; 27.97 GB untouched group excluded by invariant"
    for did in LONDON_SMART_METER_DIDS:
        cursor.execute("""
            UPDATE collision_payloads
            SET materialization_class = 'SCOPE_B_UNTOUCHED_COLLISION_GROUP',
                error_message = ?
            WHERE did = ?
        """, (scope_b_reason, did))
    conn.commit()
    print(f"Classified DIDs {LONDON_SMART_METER_DIDS} as SCOPE_B_UNTOUCHED_COLLISION_GROUP.", flush=True)

    # 4. Verify terminal status of all 1,004 records in SQLite
    cursor.execute("SELECT materialization_class, count(*) FROM collision_payloads GROUP BY materialization_class ORDER BY count(*) DESC")
    class_counts = dict(cursor.fetchall())
    print("\nTerminal Database Classification Counts:")
    for k, v in class_counts.items():
        print(f"  {k}: {v}")

    assert class_counts.get("TRANSIENT_UNRESOLVED", 0) == 0, f"Found unresolved transients: {class_counts.get('TRANSIENT_UNRESOLVED')}"
    assert class_counts.get("RAW_PAYLOAD_MATERIALIZABLE") == 994, f"Expected 994 materializable records, got {class_counts.get('RAW_PAYLOAD_MATERIALIZABLE')}"
    assert class_counts.get("NO_PHYSICAL_DATA_RECORD") == 4, f"Expected 4 NO_PHYSICAL_DATA_RECORD, got {class_counts.get('NO_PHYSICAL_DATA_RECORD')}"
    assert class_counts.get("PAYLOAD_INACCESSIBLE") == 3, f"Expected 3 PAYLOAD_INACCESSIBLE, got {class_counts.get('PAYLOAD_INACCESSIBLE')}"
    assert class_counts.get("SCOPE_B_UNTOUCHED_COLLISION_GROUP") == 3, f"Expected 3 SCOPE_B_UNTOUCHED_COLLISION_GROUP, got {class_counts.get('SCOPE_B_UNTOUCHED_COLLISION_GROUP')}"

    # 5. Fetch all records from DB
    cursor.execute("""
        SELECT did, file_id, download_url, http_status, retrieval_utc, byte_length, local_md5, reported_openml_md5, raw_sha256, materialization_class, error_message
        FROM collision_payloads
    """)
    db_rows = cursor.fetchall()
    mat_map = {r[0]: {
        "did": r[0],
        "file_id": r[1],
        "download_url": r[2],
        "http_status": r[3],
        "retrieval_utc": r[4],
        "byte_length": r[5],
        "local_md5": r[6],
        "reported_openml_md5": r[7],
        "raw_sha256": r[8],
        "materialization_class": r[9],
        "error_message": r[10]
    } for r in db_rows}

    # MD5 verification across all 993 valid-MD5 collision DIDs that materialized
    all_col_dids = sorted(list(set(d for g in snap["md5_collision_summary"]["collision_groups"] for d in g["dids"])))
    rep_md5_verified_count = 0
    rep_md5_match_count = 0
    rep_md5_mismatch_count = 0

    for did in all_col_dids:
        rec = mat_map[did]
        if rec["materialization_class"] == "RAW_PAYLOAD_MATERIALIZABLE":
            rep_md5 = rec["reported_openml_md5"]
            loc_md5 = rec["local_md5"]
            if rep_md5:
                rep_md5_verified_count += 1
                if loc_md5 == rep_md5.lower():
                    rep_md5_match_count += 1
                else:
                    rep_md5_mismatch_count += 1
                    print(f"MD5 mismatch for DID {did}!", flush=True)

    print(f"\nREPORTED_MD5_VERIFIED_COUNT: {rep_md5_verified_count}")
    print(f"REPORTED_MD5_MATCH_COUNT: {rep_md5_match_count}")
    print(f"REPORTED_MD5_MISMATCH_COUNT: {rep_md5_mismatch_count}")
    assert rep_md5_mismatch_count == 0, f"Fatal: {rep_md5_mismatch_count} MD5 mismatches detected!"

    # Check remaining touched group 1 (simulated_bank_marketing):
    sha_45690 = mat_map[45690]["raw_sha256"]
    sha_45699 = mat_map[45699]["raw_sha256"]
    sha_45701 = mat_map[45701]["raw_sha256"]
    print(f"\nGroup simulated_bank_marketing (e60e76bec3ed83e8de2f5373e2da0418):")
    print(f"  DID 45690 SHA256: {sha_45690}")
    print(f"  DID 45699 SHA256: {sha_45699}")
    print(f"  DID 45701 SHA256: {sha_45701}")
    bank_e2_match = (sha_45690 == sha_45699 == sha_45701)
    print(f"  All 3 members exact SHA256 identical: {bank_e2_match}")

    # Check remaining touched group 2 (simulated_covertype):
    sha_45691 = mat_map[45691]["raw_sha256"]
    sha_45700 = mat_map[45700]["raw_sha256"]
    sha_45702 = mat_map[45702]["raw_sha256"]
    print(f"\nGroup simulated_covertype (906a3135df45f25d2f3e85f606db753f):")
    print(f"  DID 45691 SHA256: {sha_45691}")
    print(f"  DID 45700 SHA256: {sha_45700}")
    print(f"  DID 45702 SHA256: {sha_45702}")
    cov_e2_match = (sha_45691 == sha_45700 == sha_45702)
    print(f"  All 3 members exact SHA256 identical: {cov_e2_match}")

    # 6. Build exact E2 verified graph
    materialized_collision_dids = [d for d in all_col_dids if mat_map[d]["materialization_class"] == "RAW_PAYLOAD_MATERIALIZABLE"]
    print(f"\nBuilding E2 graph from {len(materialized_collision_dids)} materialized collision DIDs...")

    sha_to_dids: Dict[str, List[int]] = {}
    for did in materialized_collision_dids:
        sha = mat_map[did]["raw_sha256"]
        assert sha is not None
        sha_to_dids.setdefault(sha, []).append(did)

    e2_edges = []
    e2_multi_components = []
    e2_singletons = []

    for sha, group in sorted(sha_to_dids.items()):
        sorted_group = sorted(group)
        if len(sorted_group) == 1:
            e2_singletons.append(sorted_group[0])
        else:
            e2_multi_components.append({
                "raw_sha256": sha,
                "dids": sorted_group,
                "size": len(sorted_group),
                "membership_sha256": canonical_digest(sorted_group)
            })
            for i in range(len(sorted_group)):
                for j in range(i + 1, len(sorted_group)):
                    e2_edges.append([sorted_group[i], sorted_group[j]])

    e2_edges.sort()
    e2_multi_components.sort(key=lambda c: c["raw_sha256"])

    e2_verified_edge_count = len(e2_edges)
    e2_connected_component_count = len(sha_to_dids)
    e2_multi_did_component_count = len(e2_multi_components)
    max_e2_component_size = max((c["size"] for c in e2_multi_components), default=0)

    print(f"=== E2 Verified Graph Statistics ===")
    print(f"  E2_VERIFIED_EDGE_COUNT:       {e2_verified_edge_count}")
    print(f"  E2_CONNECTED_COMPONENT_COUNT: {e2_connected_component_count}")
    print(f"  E2_MULTI_DID_COMPONENT_COUNT: {e2_multi_did_component_count}")
    print(f"  MAX_E2_COMPONENT_SIZE:        {max_e2_component_size}")
    print(f"  E2_SINGLETONS_COUNT:          {len(e2_singletons)}")

    # 7. Fixed-Point Prospective Closure Evaluation
    print("\n=== Prospective Fixed-Point Closure Evaluation ===")
    with open(DATASET_CATALOG_PATH) as f:
        dataset_catalog = json.load(f)["canonical_dataset_catalog"]
    cat_by_did = {d["did"]: d for d in dataset_catalog}

    with open(TASK_CATALOG_PATH) as f:
        task_catalog = json.load(f)["canonical_task_catalog"]
    task_dids = set(t["did"] for t in task_catalog)

    with open(EXPOSURE_INVENTORY_PATH) as f:
        exp_inv = json.load(f)
    exp_dids = set(t["underlying_dataset_id"] for t in exp_inv["tasks"])

    seed_set = task_dids.union(exp_dids)
    print(f"Seed set: {len(seed_set)} DIDs ({len(task_dids)} task-linked + {len(exp_dids)} exposure)")

    with open(SCHEMA_MANIFEST_PATH) as f:
        schema_man = json.load(f)
    schema_by_did = {e["did"]: e["canonical_schema_sha256"] for e in schema_man["entries"] if e.get("classification") == "EXACT_SCHEMA_VERIFIED"}

    with open(SCHEMA_RECOVERY_PATH) as f:
        schema_rec = json.load(f)
    for r in schema_rec["recovery_records"]:
        if r["recovery_status"] == "EXACT_SCHEMA_RECOVERED" and r["canonical_schema_sha256"]:
            schema_by_did[r["did"]] = r["canonical_schema_sha256"]

    did_by_schema: Dict[str, Set[int]] = {}
    for did, sha in schema_by_did.items():
        did_by_schema.setdefault(sha, set()).add(did)

    dids_by_nfc_name: Dict[str, Set[int]] = {}
    for d in dataset_catalog:
        norm_name = normalize_nfc(d["name"])
        dids_by_nfc_name.setdefault(norm_name, set()).add(d["did"])

    # E2 map from verified components
    e2_adj: Dict[int, Set[int]] = {}
    for u, v in e2_edges:
        e2_adj.setdefault(u, set()).add(v)
        e2_adj.setdefault(v, set()).add(u)

    # Fixed point iteration
    closure = set(seed_set)
    closure.add(40725) # Conservative addition from R5

    iteration_records = []
    changed = True
    iteration = 0

    while changed:
        iteration += 1
        input_count = len(closure)
        e1_add = 0
        e5_add = 0
        e6_add = 0
        e2_add = 0
        schema_add = 0

        # E1: Name expansion
        for did in list(closure):
            info = cat_by_did.get(did)
            if info:
                name = normalize_nfc(info["name"])
                for o in dids_by_nfc_name.get(name, set()):
                    if o not in closure:
                        closure.add(o)
                        e1_add += 1

        # E2: Exact verified SHA256 expansion
        for did in list(closure):
            for o in e2_adj.get(did, set()):
                if o not in closure:
                    closure.add(o)
                    e2_add += 1

        # Schema expansion
        for did in list(closure):
            sha = schema_by_did.get(did)
            if sha:
                for o in did_by_schema.get(sha, set()):
                    if o not in closure:
                        closure.add(o)
                        schema_add += 1

        output_count = len(closure)
        changed = (output_count > input_count)

        rec = {
            "iteration": iteration,
            "input_count": input_count,
            "e1_additions": e1_add,
            "e5_additions": e5_add,
            "e6_additions": e6_add,
            "e2_additions": e2_add,
            "schema_additions": schema_add,
            "output_count": output_count
        }
        iteration_records.append(rec)
        print(f"Iteration {iteration}: in={input_count}, e1={e1_add}, e2={e2_add}, schema={schema_add}, out={output_count}", flush=True)

    sorted_closure = sorted(list(closure))
    final_closure_digest = canonical_digest(sorted_closure)
    print(f"\nFinal Prospective Closure: {len(sorted_closure)} DIDs, Membership Digest: {final_closure_digest}", flush=True)

    # 8. Scope-B Losslessness Audit
    print("\n=== Scope-B Losslessness Audit ===")
    lsm_set = set(LONDON_SMART_METER_DIDS)
    lsm_in_closure = bool(lsm_set & set(sorted_closure))
    print(f"LONDON_SMART_METER_GROUP_INTERSECTS_FINAL_PROSPECTIVE_CLOSURE: {lsm_in_closure}")
    assert not lsm_in_closure, "FATAL: LondonSmartMeter intersects final prospective closure!"

    # Check if LondonSmartMeter group touches any group or candidate in closure
    lsm_touches_cand_md5 = False
    snap_valid_md5s_in_closure = set(d["md5_checksum"] for d in snap["dataset_details"] if d["did"] in closure and d.get("md5_checksum"))
    lsm_touches_cand_md5 = LONDON_SMART_METER_MD5 in snap_valid_md5s_in_closure
    print(f"LONDON_SMART_METER_GROUP_REQUIRED_FOR_E2_FIXED_POINT: {lsm_touches_cand_md5}")
    assert not lsm_touches_cand_md5, "FATAL: LondonSmartMeter MD5 collides with candidate closure!"

    print("Scope-B losslessness proven: LondonSmartMeter has zero impact on prospective scientific closure.", flush=True)

    # 9. Create Authoritative Artifacts
    # All targeted records
    targeted_dids = sorted(list(mat_map.keys()))
    materialized_dids_sorted = sorted([d for d, r in mat_map.items() if r["materialization_class"] == "RAW_PAYLOAD_MATERIALIZABLE"])
    unmaterializable_dids_sorted = sorted([d for d, r in mat_map.items() if r["materialization_class"] in ("NO_PHYSICAL_DATA_RECORD", "PAYLOAD_INACCESSIBLE")])
    untouched_groups_dids_sorted = sorted([d for d, r in mat_map.items() if r["materialization_class"] == "SCOPE_B_UNTOUCHED_COLLISION_GROUP"])

    e2_materialized_membership_sha = canonical_digest(materialized_dids_sorted)
    e2_unmaterializable_membership_sha = canonical_digest(unmaterializable_dids_sorted)
    e2_untouched_membership_sha = canonical_digest(untouched_groups_dids_sorted)

    scope_b_untouched_groups = [{
        "md5": LONDON_SMART_METER_MD5,
        "name": "LondonSmartMeter",
        "dids": LONDON_SMART_METER_DIDS,
        "approx_total_payload_bytes": 27973848516,
        "exclusion_basis": "SCOPE_B_UNTOUCHED_COLLISION_GROUP: 0 tasks, 0 exposure, no schema linkage to candidate universe; disjoint from prospective closure"
    }]
    e2_scope_b_untouched_groups_canonical_sha256 = canonical_digest(scope_b_untouched_groups)

    materialization_artifact = {
        "schema_version": "vixana.v6.successor-e2-materialization/1.0",
        "artifact_classification": "SUCCESSOR_E2_COLLISION_MATERIALIZATION_ARCHIVE",
        "step_id": "G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "targeting_scope": "SCOPE_B_FIXED_POINT_TOUCHED_GROUPS",
        "summary": {
            "total_targeted_dids": len(targeted_dids),
            "collision_group_dids_count": len(all_col_dids),
            "materialized_dids_count": len(materialized_dids_sorted),
            "unmaterializable_dids_count": len(unmaterializable_dids_sorted),
            "scope_b_untouched_dids_count": len(untouched_groups_dids_sorted),
            "reported_md5_verified_count": rep_md5_verified_count,
            "reported_md5_match_count": rep_md5_match_count,
            "reported_md5_mismatch_count": rep_md5_mismatch_count,
            "materialized_dids_membership_sha256": e2_materialized_membership_sha,
            "unmaterializable_dids_membership_sha256": e2_unmaterializable_membership_sha,
            "scope_b_untouched_groups_canonical_sha256": e2_scope_b_untouched_groups_canonical_sha256,
            "did_42250_subordinate_evidence": {
                "live_s3_retrieval": {
                    "http_status": 200,
                    "byte_length": 209463,
                    "local_md5": "8b80e40289afcc52aedd71d12b38b8b5",
                    "raw_sha256": "03f4d3d3978b9586a6510c9010de967e8a3cb2f3b55374ff5deec626ce6ee449",
                    "s3_etag": "8b80e40289afcc52aedd71d12b38b8b5",
                    "valid_md5_catalog_collision": False
                },
                "hr1_historical_capture": {
                    "http_status": 200,
                    "byte_length": 2049187,
                    "local_md5": "9a5d3f23348636e05391a3cf13460e40",
                    "raw_sha256": "0ae6e32d16c359d9f046429f4931a7428f5223abf5bc43906322ad1907cbff38",
                    "valid_md5_catalog_collision": False
                },
                "audit_note": "Both captures preserved for HR1 reconciliation. Under both versions, zero valid-MD5 collision candidates exist."
            }
        },
        "scope_b_untouched_collision_groups": scope_b_untouched_groups,
        "materialization_records": [mat_map[did] for did in targeted_dids]
    }

    verified_graph_artifact = {
        "schema_version": "vixana.v6.successor-e2-verified-graph/1.0",
        "artifact_classification": "SUCCESSOR_E2_VERIFIED_GRAPH",
        "step_id": "G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME",
        "generated_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "targeting_scope": "SCOPE_B_FIXED_POINT_TOUCHED_GROUPS",
        "graph_metrics": {
            "e2_verified_edge_count": e2_verified_edge_count,
            "e2_connected_component_count": e2_connected_component_count,
            "e2_multi_did_component_count": e2_multi_did_component_count,
            "max_e2_component_size": max_e2_component_size,
            "e2_singletons_count": len(e2_singletons)
        },
        "fixed_point_audit": {
            "iterations_count": len(iteration_records),
            "iteration_records": iteration_records,
            "prospective_closure_size": len(sorted_closure),
            "prospective_closure_membership_sha256": final_closure_digest,
            "london_smart_meter_group_intersects_closure": False,
            "london_smart_meter_group_required_for_e2_fixed_point": False,
            "scope_b_losslessness_proven": True
        },
        "verified_e2_edges": e2_edges,
        "e2_multi_did_components": e2_multi_components
    }

    # Save artifacts
    e2_verified_graph_canonical_sha256 = canonical_digest(verified_graph_artifact)
    verified_graph_artifact["e2_verified_graph_canonical_sha256"] = e2_verified_graph_canonical_sha256

    with open(VERIFIED_GRAPH_PATH, "w", encoding="utf-8") as f:
        json.dump(verified_graph_artifact, f, indent=2)

    with open(MATERIALIZATION_ARTIFACT_PATH, "w", encoding="utf-8") as f:
        json.dump(materialization_artifact, f, indent=2)

    raw_mat_bytes = MATERIALIZATION_ARTIFACT_PATH.read_bytes()
    e2_materialization_artifact_sha256 = hashlib.sha256(raw_mat_bytes).hexdigest()

    print("\n" + "=" * 70)
    print("ALL AUTHORITATIVE ARTIFACTS PRODUCED & SEALED")
    print("=" * 70)
    print(f"VERIFIED GRAPH:                              {VERIFIED_GRAPH_PATH}")
    print(f"E2_VERIFIED_GRAPH_CANONICAL_SHA256:          {e2_verified_graph_canonical_sha256}")
    print(f"MATERIALIZATION ARTIFACT:                    {MATERIALIZATION_ARTIFACT_PATH}")
    print(f"E2_MATERIALIZATION_ARTIFACT_SHA256:          {e2_materialization_artifact_sha256}")
    print(f"E2_MATERIALIZED_DID_MEMBERSHIP_SHA256:       {e2_materialized_membership_sha}")
    print(f"E2_SCOPE_B_UNTOUCHED_GROUPS_CANONICAL_SHA256:{e2_scope_b_untouched_groups_canonical_sha256}")
    print(f"E2_UNMATERIALIZABLE_TARGET_DID_MEMBERSHIP_SHA256: {e2_unmaterializable_membership_sha}")

if __name__ == "__main__":
    main()
