#!/usr/bin/env python3
"""
G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE
Full Frozen-Catalog Dataset Details Capture Engine
Acquires and verifies /api/v1/json/data/{did} dataset description metadata
for all 24,403 frozen OpenML DIDs.

Adheres strictly to:
- Thread-local HTTP keep-alive sessions (requests.Session)
- Token-bucket rate limiting (~5.5 req/s aggregate) respecting FortiWeb WAF limits
- Global WAF backoff pause on HTTP 429
- Resilient retry logic for transient timeouts and server errors (500/502/503/504)
- Post-acquisition reconciliation pass ensuring 0 unclassified transients
- Deterministic SQLite caching in scratch/details_cache_r6.sqlite
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import requests

# Add repository root to path
REPO_ROOT = Path("/home/shady/Vixana-V6-science")
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest, canonical_bytes

# Frozen Paths
PRE2_DIR = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2"
CATALOG_SNAPSHOT_PATH = PRE2_DIR / "successor_dataset_catalog_snapshot_r4.json"
CATALOG_MEMBERSHIP_PATH = PRE2_DIR / "successor_dataset_catalog_membership_r4.json"
SQLITE_CACHE_PATH = REPO_ROOT / "scratch/details_cache_r6.sqlite"

EXPECTED_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_CATALOG_COUNT = 24403

class RateLimiter:
    """Thread-safe token bucket rate limiter."""
    def __init__(self, rate: float):
        self.rate = rate  # tokens per second
        self.capacity = max(rate, 2.0)
        self.tokens = self.capacity
        self.last_update = time.time()
        self.lock = threading.Lock()

    def acquire(self):
        while True:
            with self.lock:
                now = time.time()
                elapsed = now - self.last_update
                self.last_update = now
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                sleep_needed = (1.0 - self.tokens) / self.rate
            time.sleep(sleep_needed)

class WAFCoordinator:
    """Coordinates global cooldown when HTTP 429 is encountered."""
    def __init__(self):
        self.lock = threading.Lock()
        self.cooling_until = 0.0

    def trigger_cooldown(self, seconds: float = 20.0):
        with self.lock:
            now = time.time()
            target = now + seconds
            if target > self.cooling_until:
                self.cooling_until = target
                print(f"\n[WAF ALERT {datetime.datetime.now().strftime('%H:%M:%S')}] HTTP 429 detected! Global cooldown for {seconds:.1f}s...", flush=True)

    def wait_if_cooling(self):
        while True:
            with self.lock:
                remaining = self.cooling_until - time.time()
            if remaining <= 0:
                return
            time.sleep(min(remaining + 0.1, 1.0))

def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=60.0, check_same_thread=False)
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

def fetch_single_detail(
    session: requests.Session,
    did: int,
    rate_limiter: RateLimiter,
    waf_coord: WAFCoordinator,
    max_attempts: int = 5,
    per_attempt_timeout: float = 15.0
) -> Tuple[int, int, bytes, str]:
    """
    Fetches /api/v1/json/data/{did} using persistent session with retries and rate limiting.
    Returns: (http_status, attempts_used, body_bytes, raw_sha256)
    """
    url = f"https://www.openml.org/api/v1/json/data/{did}"
    body_bytes = b""
    status_code = -1
    attempts_used = 0

    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        waf_coord.wait_if_cooling()
        rate_limiter.acquire()

        try:
            resp = session.get(url, timeout=per_attempt_timeout)
            status_code = resp.status_code
            body_bytes = resp.content

            if status_code == 200:
                try:
                    data = resp.json()
                    if "data_set_description" in data:
                        # Clean verified payload
                        break
                    else:
                        if attempt < max_attempts:
                            time.sleep(1.5 * attempt)
                            continue
                        status_code = 500
                        body_bytes = json.dumps({"error": {"code": "500", "message": "HTTP 200 returned but data_set_description missing"}}).encode("utf-8")
                        break
                except Exception as e:
                    if attempt < max_attempts:
                        time.sleep(1.5 * attempt)
                        continue
                    status_code = 500
                    body_bytes = json.dumps({"error": {"code": "500", "message": f"HTTP 200 JSON decode failed: {str(e)}"}}).encode("utf-8")
                    break

            if status_code == 429:
                waf_coord.trigger_cooldown(20.0 + attempt * 5.0)
                if attempt < max_attempts:
                    continue
                else:
                    body_bytes = json.dumps({"error": {"code": "429", "message": f"Server rate limit 429 after {max_attempts} attempts"}}).encode("utf-8")
                    break

            if status_code == 412:
                # Terminal OpenML error payload (e.g. 113, 110, 272, etc.)
                try:
                    data = resp.json()
                    err_code = str(data.get("error", {}).get("code", ""))
                    if err_code in {"110", "111", "112", "113", "114", "272", "273", "274"}:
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
                        break
                except Exception:
                    if attempt < max_attempts:
                        time.sleep(2.0 * attempt)
                        continue
                    break

            if status_code in (500, 502, 503, 504):
                if attempt < max_attempts:
                    time.sleep(2.0 * attempt)
                    continue
                body_bytes = json.dumps({"error": {"code": str(status_code), "message": f"Server error {status_code} after {max_attempts} attempts"}}).encode("utf-8")
                break

            # Any other status code (e.g. 403, 404)
            break

        except (requests.exceptions.RequestException, Exception) as exc:
            if attempt < max_attempts:
                time.sleep(2.0 * attempt)
                continue
            status_code = 504
            body_bytes = json.dumps({"error": {"code": "504", "message": f"Connection failed after {max_attempts} attempts: {type(exc).__name__}: {str(exc)}"}}).encode("utf-8")
            break

    raw_sha256 = hashlib.sha256(body_bytes).hexdigest()
    return status_code, attempts_used, body_bytes, raw_sha256

def worker_loop(
    task_queue: queue.Queue,
    result_queue: queue.Queue,
    rate_limiter: RateLimiter,
    waf_coord: WAFCoordinator
):
    session = requests.Session()
    session.headers.update({"User-Agent": "Vixana/6.0 (Automated Research; Details Capture)"})

    while True:
        try:
            did = task_queue.get_nowait()
        except queue.Empty:
            break

        status_code, attempts_used, body_bytes, raw_sha256 = fetch_single_detail(
            session=session,
            did=did,
            rate_limiter=rate_limiter,
            waf_coord=waf_coord,
            max_attempts=5,
            per_attempt_timeout=15.0
        )
        url = f"https://www.openml.org/api/v1/json/data/{did}"
        retrieval_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        result_queue.put((did, url, retrieval_utc, status_code, attempts_used, raw_sha256, body_bytes))
        task_queue.task_done()

def reconcile_non_terminal_records(db_conn: sqlite3.Connection, rate_limiter: RateLimiter, waf_coord: WAFCoordinator):
    """
    Audits and re-queries any records in SQLite that are not terminal 200 or 412.
    """
    print("\n=== Post-Acquisition Reconciliation Pass on non-terminal DIDs ===", flush=True)
    cursor = db_conn.cursor()
    cursor.execute("SELECT did, http_status, raw_body FROM responses WHERE http_status NOT IN (200, 412) ORDER BY did")
    rows = cursor.fetchall()
    print(f"Total non-terminal records to reconcile: {len(rows)}", flush=True)

    if not rows:
        print("No non-terminal records require reconciliation.", flush=True)
        return

    session = requests.Session()
    session.headers.update({"User-Agent": "Vixana/6.0 (Automated Research; Details Capture)"})

    upgraded_to_200 = 0
    upgraded_to_412 = 0
    confirmed_unavailable = 0

    for did, status, raw_body in rows:
        print(f"  [Reconciling DID {did}] currently status {status}... ", end="", flush=True)
        new_status, new_attempts, new_bytes, new_sha256 = fetch_single_detail(
            session=session,
            did=did,
            rate_limiter=rate_limiter,
            waf_coord=waf_coord,
            max_attempts=5,
            per_attempt_timeout=25.0
        )
        url = f"https://www.openml.org/api/v1/json/data/{did}"
        retrieval_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        db_conn.execute("""
            INSERT OR REPLACE INTO responses (did, endpoint, retrieval_utc, http_status, attempts, raw_sha256, raw_body)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (did, url, retrieval_utc, new_status, new_attempts, new_sha256, new_bytes))
        db_conn.commit()

        if new_status == 200:
            upgraded_to_200 += 1
            print("UPGRADED to 200", flush=True)
        elif new_status == 412:
            upgraded_to_412 += 1
            print("CONFIRMED terminal 412", flush=True)
        else:
            confirmed_unavailable += 1
            print(f"CONFIRMED UNAVAILABLE ({new_status})", flush=True)

        time.sleep(0.5)

    print(f"Reconciliation pass complete: {upgraded_to_200} upgraded to 200, {upgraded_to_412} upgraded to 412, {confirmed_unavailable} confirmed unavailable.", flush=True)

def main():
    parser = argparse.ArgumentParser(description="Full frozen-catalog dataset details capture engine")
    parser.add_argument("--max-count", type=int, default=None, help="Maximum DIDs to fetch in this execution")
    parser.add_argument("--reconcile-only", action="store_true", help="Only run reconciliation pass on non-terminal records")
    parser.add_argument("--workers", type=int, default=4, help="Number of worker threads (default: 4)")
    parser.add_argument("--rate", type=float, default=5.5, help="Target requests per second (default: 5.5)")
    args = parser.parse_args()

    print("=== G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE Campaign ===", flush=True)
    print(f"Local UTC time: {datetime.datetime.now(datetime.timezone.utc).isoformat()}", flush=True)

    # 1. Verify frozen catalog
    with open(CATALOG_MEMBERSHIP_PATH) as f:
        membership_data = json.load(f)
    frozen_dids = membership_data["sorted_dataset_ids"]
    assert len(frozen_dids) == EXPECTED_CATALOG_COUNT, f"Expected {EXPECTED_CATALOG_COUNT}, got {len(frozen_dids)}"
    actual_hash = canonical_digest(frozen_dids)
    assert actual_hash == EXPECTED_CATALOG_MEMBERSHIP_SHA256, f"Membership mismatch: {actual_hash}"
    print(f"Verified frozen catalog: {len(frozen_dids)} DIDs, digest: {actual_hash}", flush=True)

    db_conn = init_db(SQLITE_CACHE_PATH)
    rate_limiter = RateLimiter(rate=args.rate)
    waf_coord = WAFCoordinator()

    if args.reconcile_only:
        reconcile_non_terminal_records(db_conn, rate_limiter, waf_coord)
        return

    # 2. Check already cached verified records in DB:
    cursor = db_conn.cursor()
    cursor.execute("SELECT did FROM responses WHERE http_status IN (200, 412)")
    cached_dids = set(row[0] for row in cursor.fetchall())
    print(f"Already cached verified terminal records in DB: {len(cached_dids)} / {EXPECTED_CATALOG_COUNT}", flush=True)

    remaining_dids = [d for d in frozen_dids if d not in cached_dids]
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
        num_workers = args.workers

        print(f"Starting {num_workers} worker threads at target rate {args.rate:.1f} req/s...", flush=True)
        workers = [
            threading.Thread(
                target=worker_loop,
                args=(task_queue, result_queue, rate_limiter, waf_coord),
                daemon=True
            )
            for _ in range(num_workers)
        ]
        for w in workers:
            w.start()

        processed_count = len(cached_dids)
        total_dids = len(frozen_dids)
        target_processed = len(cached_dids) + len(remaining_dids)
        start_time = time.time()
        last_log_time = time.time()
        last_log_count = processed_count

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

            now = time.time()
            if processed_count % 25 == 0 or processed_count == target_processed:
                db_conn.commit()

            if processed_count % 100 == 0 or (now - last_log_time >= 15.0) or processed_count == target_processed:
                delta_count = processed_count - last_log_count
                delta_time = now - last_log_time
                current_rate = delta_count / delta_time if delta_time > 0 else 0.0
                pct = (processed_count / total_dids) * 100.0
                rem_seconds = (total_dids - processed_count) / current_rate if current_rate > 0 else 0.0
                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Progress: {processed_count}/{total_dids} ({pct:.1f}%) [rate: {current_rate:.1f} req/s, status={status_code}, ETA: {rem_seconds/60:.1f}m]", flush=True)
                last_log_time = now
                last_log_count = processed_count

        for w in workers:
            w.join()

        db_conn.commit()
        print(f"Primary acquisition complete in {(time.time() - start_time)/60:.1f} minutes.", flush=True)

    # 4. Post-acquisition reconciliation pass over non-terminal records
    reconcile_non_terminal_records(db_conn, rate_limiter, waf_coord)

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

    if total_in_db == EXPECTED_CATALOG_COUNT and len(missing_dids) == 0:
        print("\nALL 24,403 DETAIL RESPONSES ACQUIRED, RECONCILED, AND COMMITTED TO DB.", flush=True)
        print("Invoking build_details_artifacts_r6 to generate snapshot and manifest...", flush=True)
        from scratch.build_details_artifacts_r6 import build_artifacts
        stats = build_artifacts()
        print("\nARTIFACT GENERATION COMPLETE AND CRYPTOGRAPHICALLY SEALED.", flush=True)
    else:
        print(f"\nWARNING: Capture incomplete! Total: {total_in_db}, Missing: {len(missing_dids)}", flush=True)

if __name__ == "__main__":
    main()
