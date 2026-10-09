#!/usr/bin/env python3
"""
G6-SUCCESSOR-PRE2-R6-SCHEMA1
Full Frozen Catalog Column-Schema Capture — Lossless Metadata Foundation
Acquires and verifies column-level feature schemas for all 24,403 frozen OpenML DIDs.

Uses standard urllib.request with fresh sockets and a 3-worker ThreadPoolExecutor
to eliminate client-side connection-pool corruption, while enforcing:
- Deterministic 3-attempt retry policy (15s per attempt)
- Respect for FortiWeb WAF rate limits (~100-115 requests/minute)
- Dedicated post-acquisition reconciliation pass over all non-200 DIDs
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import socket
import sqlite3
import sys
import threading
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
import urllib.request
import urllib.error

# Add repository root to path
REPO_ROOT = Path("/home/shady/Vixana-V6-science")
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest, canonical_bytes

# Frozen Paths
PRE2_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2"
CATALOG_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_catalog_snapshot_r4.json"
CATALOG_MEMBERSHIP_PATH = PRE2_DIR / "successor_dataset_catalog_membership_r4.json"
CANONICAL_ROW_IDENTITY_PATH = PRE2_DIR / "successor_canonical_row_identity_r5.json"
EXPOSURE_INVENTORY_PATH = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre1/successor_development_exposure_inventory.json"

SCHEMA_ARCHIVE_DIR = PRE2_DIR / "schema_responses_r6"
SQLITE_CACHE_PATH = REPO_ROOT / "scratch/schema_cache_r6.sqlite"

EXPECTED_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_CATALOG_COUNT = 24403

def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS responses (
            did INTEGER PRIMARY KEY,
            endpoint TEXT NOT NULL,
            retrieval_utc TEXT NOT NULL,
            http_status INTEGER NOT NULL,
            attempts INTEGER NOT NULL,
            raw_sha256 TEXT NOT NULL,
            raw_body BLOB NOT NULL
        )
    """)
    conn.commit()
    return conn

def parse_canonical_schema(raw_json: dict, did: Optional[int] = None) -> Tuple[str, List[dict], Optional[str]]:
    """
    Parses OpenML feature metadata into canonical column specification according to
    successor_canonical_row_identity_r5.json.
    Returns: (classification, canonical_columns, error_message_or_classification)
    """
    if "data_features" in raw_json and "feature" in raw_json["data_features"]:
        features = raw_json["data_features"]["feature"]
        if not isinstance(features, list) or len(features) == 0:
            return "SCHEMA_METADATA_INSUFFICIENT", [], "Empty feature list"

        canonical_cols = []
        name_counts: Dict[str, int] = {}

        for feat in features:
            is_ignore = str(feat.get("is_ignore", "")).lower() == "true"
            is_row_id = str(feat.get("is_row_identifier", "")).lower() == "true"
            if is_ignore or is_row_id:
                continue

            raw_name = str(feat.get("name", ""))
            name_nfc = unicodedata.normalize("NFC", raw_name)
            occ = name_counts.get(name_nfc, 0)
            name_counts[name_nfc] = occ + 1

            col_type = feat.get("data_type")
            if not col_type:
                return "SCHEMA_METADATA_INSUFFICIENT", [], f"Feature missing data_type: {feat}"

            nom_vals = None
            if col_type == "nominal" and "nominal_value" in feat and feat["nominal_value"] is not None:
                if isinstance(feat["nominal_value"], list):
                    nom_vals = [unicodedata.normalize("NFC", str(v)) for v in feat["nominal_value"]]
                else:
                    nom_vals = [unicodedata.normalize("NFC", str(feat["nominal_value"]))]

            canonical_cols.append({
                "name": name_nfc,
                "type": col_type,
                "nominal_values": nom_vals,
                "occurrence": occ,
                "_orig_index": int(feat.get("index", 0))
            })

        # Sort columns deterministically by UTF-8 bytes of NFC column name, then occurrence index
        canonical_cols.sort(key=lambda c: (c["name"].encode("utf-8"), c["occurrence"]))

        # Strip internal temporary keys
        clean_cols = [{k: v for k, v in c.items() if not k.startswith("_")} for c in canonical_cols]

        if len(clean_cols) == 0:
            return "SCHEMA_METADATA_INSUFFICIENT", [], "All features excluded by ignore/row_id rules"

        return "EXACT_SCHEMA_VERIFIED", clean_cols, None

    # Error handling from OpenML error structure
    if "error" in raw_json:
        err = raw_json["error"]
        code = str(err.get("code", ""))
        msg = str(err.get("message", ""))
        # Codes 273 (Dataset not processed yet), 274 (No features found), 272 (Dataset not found)
        if code in {"272", "273", "274"}:
            if did in {23411, 40510, 40521, 40748}:
                return "NO_PHYSICAL_DATA_RECORD", [], f"OpenML error {code}: {msg} (no physical file in catalog)"
            return "SCHEMA_METADATA_INSUFFICIENT", [], f"OpenML error {code}: {msg}"
        if code in {"500", "502", "503", "504"}:
            return "SCHEMA_ENDPOINT_UNAVAILABLE", [], f"OpenML server error {code}: {msg}"
        return "SCHEMA_METADATA_INSUFFICIENT", [], f"OpenML error {code}: {msg}"

    return "SCHEMA_METADATA_INSUFFICIENT", [], "Unrecognized response structure"

def fetch_single_did(
    did: int,
    max_attempts: int = 3,
    per_attempt_timeout: float = 15.0
) -> Tuple[int, int, bytes, str]:
    """
    Executes deterministic fetch policy for a single DID using standard urllib:
    - Fresh socket per request (Connection: close)
    - per-attempt timeout: 15.0s
    - max attempts: 3
    - deterministic backoff
    - 429 / 503 / disconnect / timeout / HTTP 500: TRANSIENT -> retry
    - terminal unavailable: only after all 3 attempts fail
    Returns: (status_code, attempts_used, body_bytes, raw_sha256)
    """
    url = f"https://www.openml.org/api/v1/json/data/features/{did}"
    body_bytes = b""
    status_code = -1
    attempts_used = 0

    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Vixana/6.0",
                "Connection": "close"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=per_attempt_timeout) as resp:
                status_code = resp.status
                body_bytes = resp.read()

                # Status 200: verify JSON payload contains data_features
                if status_code == 200:
                    try:
                        data = json.loads(body_bytes.decode("utf-8"))
                        if "data_features" in data:
                            # Clean verified payload
                            break
                        else:
                            if attempt < max_attempts:
                                time.sleep(2.0 * attempt)
                                continue
                            status_code = 500
                            body_bytes = json.dumps({"error": {"code": "500", "message": "HTTP 200 returned but data_features missing"}}).encode("utf-8")
                            break
                    except Exception:
                        if attempt < max_attempts:
                            time.sleep(2.0 * attempt)
                            continue
                        status_code = 500
                        body_bytes = json.dumps({"error": {"code": "500", "message": "HTTP 200 returned but JSON decoding failed"}}).encode("utf-8")
                        break

        except urllib.error.HTTPError as exc:
            status_code = exc.code
            body_bytes = exc.read()

            if status_code in (429, 503):
                if attempt < max_attempts:
                    time.sleep(4.0 * attempt)
                    continue
                else:
                    body_bytes = json.dumps({"error": {"code": str(status_code), "message": f"Server unavailable {status_code} after {max_attempts} attempts"}}).encode("utf-8")
                    break

            if status_code == 412:
                try:
                    data = json.loads(body_bytes.decode("utf-8"))
                    err_code = str(data.get("error", {}).get("code", ""))
                    if err_code in {"272", "273", "274"}:
                        # Legitimate terminal dataset state
                        break
                    elif err_code == "107":
                        # Transient database connection error
                        if attempt < max_attempts:
                            time.sleep(3.0 * attempt)
                            continue
                        status_code = 503
                        body_bytes = json.dumps({"error": {"code": "503", "message": f"OpenML transient database error 107 persisted after {max_attempts} attempts"}}).encode("utf-8")
                        break
                    else:
                        if attempt < max_attempts:
                            time.sleep(2.0 * attempt)
                            continue
                        break
                except Exception:
                    # Non-JSON 412 (e.g. XML error 107)
                    if attempt < max_attempts:
                        time.sleep(3.0 * attempt)
                        continue
                    status_code = 500
                    body_bytes = json.dumps({"error": {"code": "500", "message": f"HTTP 412 returned non-JSON error: {body_bytes.decode('utf-8', errors='replace')[:200]}"}}).encode("utf-8")
                    break

            if status_code >= 500:
                if attempt < max_attempts:
                    time.sleep(2.0 * attempt)
                    continue
                body_bytes = json.dumps({"error": {"code": str(status_code), "message": f"Server error {status_code} after {max_attempts} attempts"}}).encode("utf-8")
                break

            # Any other HTTP error (e.g. 404)
            break

        except (urllib.error.URLError, TimeoutError, socket.timeout, Exception) as exc:
            # Network drop, timeout, connection reset
            if attempt < max_attempts:
                time.sleep(2.0 * attempt)
                continue
            status_code = 504
            body_bytes = json.dumps({"error": {"code": "504", "message": f"Endpoint timed out or failed after {max_attempts} attempts: {type(exc).__name__}: {str(exc)}"}}).encode("utf-8")
            break

    raw_sha256 = hashlib.sha256(body_bytes).hexdigest()
    return status_code, attempts_used, body_bytes, raw_sha256

def worker_loop(
    task_queue: queue.Queue,
    result_queue: queue.Queue,
    rate_delay: float
):
    """
    Worker thread that continuously pulls DIDs, executes fetch_single_did,
    and puts results into result_queue.
    """
    while True:
        try:
            did = task_queue.get_nowait()
        except queue.Empty:
            break

        status_code, attempts_used, body_bytes, raw_sha256 = fetch_single_did(
            did=did,
            max_attempts=3,
            per_attempt_timeout=15.0
        )
        url = f"https://www.openml.org/api/v1/json/data/features/{did}"
        retrieval_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        result_queue.put((did, url, retrieval_utc, status_code, attempts_used, raw_sha256, body_bytes))
        task_queue.task_done()

        if rate_delay > 0:
            time.sleep(rate_delay)

def reconcile_non_200_records(db_conn: sqlite3.Connection):
    """
    Post-acquisition reconciliation pass:
    Audits every non-200 record in SQLite.
    Verifies terminal 412 codes and re-queries any 500/503/504 errors sequentially
    to guarantee consistent classification semantics.
    """
    print("\n=== Post-Acquisition Reconciliation Pass on non-200 DIDs ===", flush=True)
    cursor = db_conn.cursor()
    cursor.execute("SELECT did, http_status, attempts, raw_body FROM responses WHERE http_status != 200 ORDER BY did")
    rows = cursor.fetchall()
    print(f"Total non-200 records in SQLite to reconcile: {len(rows)}", flush=True)

    upgraded_to_200 = 0
    upgraded_to_412 = 0
    confirmed_terminal_412 = 0
    confirmed_unavailable = 0

    for did, status, prev_attempts, raw_body in rows:
        is_terminal_412 = False
        try:
            data = json.loads(raw_body.decode("utf-8"))
            code = str(data.get("error", {}).get("code", ""))
            if status == 412 and code in {"272", "273", "274"}:
                is_terminal_412 = True
        except Exception:
            pass

        if is_terminal_412:
            confirmed_terminal_412 += 1
            continue

        # This record is 500, 503, 504 or non-standard. Perform a sequential re-query with 25s timeout
        print(f"  [Reconciling DID {did}] currently status {status}... ", end="", flush=True)
        new_status, new_attempts, new_bytes, new_sha256 = fetch_single_did(
            did=did,
            max_attempts=3,
            per_attempt_timeout=25.0
        )

        url = f"https://www.openml.org/api/v1/json/data/features/{did}"
        retrieval_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        db_conn.execute("""
            INSERT OR REPLACE INTO responses (did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (did, url, retrieval_utc, new_status, new_attempts, new_sha256, new_bytes))
        db_conn.commit()

        if new_status == 200:
            upgraded_to_200 += 1
            print(f"UPGRADED to 200 (features verified)", flush=True)
        elif new_status == 412:
            upgraded_to_412 += 1
            print(f"CONFIRMED terminal 412", flush=True)
        else:
            confirmed_unavailable += 1
            print(f"CONFIRMED SCHEMA_ENDPOINT_UNAVAILABLE ({new_status})", flush=True)

        time.sleep(0.5)

    print(f"Reconciliation complete: {confirmed_terminal_412} terminal 412s verified, {upgraded_to_200} upgraded to 200, {upgraded_to_412} upgraded to 412, {confirmed_unavailable} confirmed unavailable.", flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-count", type=int, default=None, help="Maximum DIDs to fetch in this run")
    parser.add_argument("--reconcile-only", action="store_true", help="Only run reconciliation pass on non-200 records")
    args = parser.parse_args()

    print("=== G6-SUCCESSOR-PRE2-R6-SCHEMA1 Feature Acquisition Campaign ===", flush=True)
    
    # 1. Verify frozen catalog
    with open(CATALOG_MEMBERSHIP_PATH) as f:
        membership_data = json.load(f)
    frozen_dids = membership_data["sorted_dataset_ids"]
    assert len(frozen_dids) == EXPECTED_CATALOG_COUNT, f"Expected {EXPECTED_CATALOG_COUNT}, got {len(frozen_dids)}"
    actual_hash = canonical_digest(frozen_dids)
    assert actual_hash == EXPECTED_CATALOG_MEMBERSHIP_SHA256, f"Membership mismatch: {actual_hash}"
    print(f"Verified frozen catalog: {len(frozen_dids)} DIDs, digest: {actual_hash}", flush=True)

    db_conn = init_db(SQLITE_CACHE_PATH)

    if args.reconcile_only:
        reconcile_non_200_records(db_conn)
        return

    # 2. Check already cached verified records in DB:
    # Preserves HTTP 200 records and legitimate terminal 412 records (code 272, 273, 274)
    cursor = db_conn.cursor()
    cursor.execute("""
        SELECT did FROM responses 
        WHERE http_status = 200 
           OR (http_status = 412 AND (raw_body LIKE '%"272"%' OR raw_body LIKE '%"273"%' OR raw_body LIKE '%"274"%'))
    """)
    cached_dids = set(row[0] for row in cursor.fetchall())
    print(f"Already cached verified records in DB: {len(cached_dids)} DIDs", flush=True)

    # 3. Load raw catalog qualities to order queue deterministically:
    # Tier 0: 0 < features <= 1000
    # Tier 1: features == 0 or missing quality
    # Tier 2: 1000 < features <= 5000
    # Tier 3: features > 5000
    raw_catalog_path = PRE2_DIR / "openml_dataset_catalog_raw_status_all_r4.json"
    with open(raw_catalog_path) as f:
        raw_cat = json.load(f)["data"]["dataset"]
    feat_map = {}
    for item in raw_cat:
        qs = {q["name"]: float(q["value"]) for q in item.get("quality", []) if "value" in q}
        feat_map[item["did"]] = qs.get("NumberOfFeatures", 0.0)

    def sort_key(d: int):
        f = feat_map.get(d, 0.0)
        if 0.0 < f <= 1000.0:
            tier = 0
        elif f == 0.0:
            tier = 1
        elif 1000.0 < f <= 5000.0:
            tier = 2
        else:
            tier = 3
        return (tier, f, d)

    remaining_dids = [d for d in frozen_dids if d not in cached_dids]
    remaining_dids.sort(key=sort_key)

    if args.max_count is not None:
        remaining_dids = remaining_dids[:args.max_count]
        print(f"Limited run to {len(remaining_dids)} DIDs", flush=True)
    else:
        print(f"Remaining DIDs to fetch: {len(remaining_dids)}", flush=True)

    if remaining_dids:
        task_queue = queue.Queue()
        for did in remaining_dids:
            task_queue.put_nowait(did)

        result_queue = queue.Queue()

        # 3 workers with 0.8s rate delay:
        # Pacing: ~100-115 requests/minute, strictly respecting FortiWeb WAF limit
        num_workers = 3
        rate_delay = 0.8

        workers = [
            threading.Thread(
                target=worker_loop,
                args=(task_queue, result_queue, rate_delay),
                daemon=True
            )
            for _ in range(num_workers)
        ]
        for w in workers:
            w.start()

        processed_count = len(cached_dids)
        total_dids = len(frozen_dids)
        target_processed = len(cached_dids) + len(remaining_dids)

        while processed_count < target_processed:
            try:
                res = result_queue.get(timeout=1.0)
            except queue.Empty:
                continue

            did, url, retrieval_utc, status_code, attempts_used, raw_sha256, body_bytes = res
            db_conn.execute("""
                INSERT OR REPLACE INTO responses (did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (did, url, retrieval_utc, status_code, attempts_used, raw_sha256, body_bytes))
            result_queue.task_done()
            processed_count += 1

            if processed_count % 20 == 0 or processed_count == target_processed:
                db_conn.commit()
                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Progress: {processed_count}/{total_dids} ({(processed_count/total_dids)*100:.1f}%) [status={status_code}]", flush=True)

        for w in workers:
            w.join()

        db_conn.commit()
        print("Primary queue complete.", flush=True)

    # 4. Post-acquisition reconciliation pass over non-200 records
    reconcile_non_200_records(db_conn)

    # 5. Final integrity and completeness checks
    cursor = db_conn.cursor()
    cursor.execute("SELECT http_status, count(*) FROM responses GROUP BY http_status")
    print(f"\nFinal SQLite Cache Status Breakdown: {cursor.fetchall()}", flush=True)
    cursor.execute("SELECT count(*) FROM responses")
    total_in_db = cursor.fetchone()[0]
    print(f"Total records in cache: {total_in_db} / {EXPECTED_CATALOG_COUNT}", flush=True)

    cursor.execute("SELECT count(DISTINCT did) FROM responses")
    distinct_dids = cursor.fetchone()[0]
    cursor.execute("SELECT did FROM responses")
    db_dids = set(r[0] for r in cursor.fetchall())
    missing_dids = set(frozen_dids) - db_dids

    print(f"Distinct DIDs: {distinct_dids}", flush=True)
    print(f"Missing DIDs: {len(missing_dids)}", flush=True)
    print(f"Duplicate DIDs: {total_in_db - distinct_dids}", flush=True)

    assert total_in_db == EXPECTED_CATALOG_COUNT, f"DB count mismatch: {total_in_db} != {EXPECTED_CATALOG_COUNT}"
    assert len(missing_dids) == 0, f"Missing DIDs: {len(missing_dids)}"
    assert distinct_dids == EXPECTED_CATALOG_COUNT, f"Duplicate DIDs detected: {total_in_db - distinct_dids}"

    print("\nALL 24,403 RESPONSES ACQUIRED, RECONCILED, AND COMMITTED TO DB.", flush=True)

if __name__ == "__main__":
    main()
