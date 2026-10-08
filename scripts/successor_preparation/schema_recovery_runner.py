#!/usr/bin/env python3
"""
schema_recovery_runner.py - Deterministic schema recovery from raw physical ARFF headers
for unresolved OpenML datasets in Vixana V6 prospective validation.
"""

import sys
import json
import time
import sqlite3
import unicodedata
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from backend.automl.v6.canonical import canonical_digest

DB_PATH = Path("scratch/recovered_schemas.sqlite")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS recovered_schemas (
            did INTEGER PRIMARY KEY,
            status TEXT,
            file_id INTEGER,
            column_count INTEGER,
            canonical_schema_sha256 TEXT,
            raw_cols_json TEXT,
            error_message TEXT,
            duration_sec REAL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def get_already_recovered():
    if not DB_PATH.exists():
        return {}
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT did, status, canonical_schema_sha256, column_count FROM recovered_schemas")
    rows = cur.fetchall()
    conn.close()
    return {r[0]: {"status": r[1], "sha": r[2], "cols": r[3]} for r in rows}

def save_recovery_result(did: int, status: str, file_id: int | None, column_count: int | None,
                         sha: str | None, cols: list | None, err: str | None, duration: float):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    raw_json = json.dumps(cols) if cols is not None else None
    cur.execute("""
        INSERT OR REPLACE INTO recovered_schemas 
        (did, status, file_id, column_count, canonical_schema_sha256, raw_cols_json, error_message, duration_sec)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (did, status, file_id, column_count, sha, raw_json, err, duration))
    conn.commit()
    conn.close()

def parse_arff_header_stream(url: str, max_bytes: int = 20 * 1024 * 1024, timeout: float = 30.0):
    req = urllib.request.Request(url, headers={"User-Agent": "Vixana/6.0"})
    attributes = []
    name_counts = {}
    
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        buffer = ""
        bytes_read = 0
        while bytes_read < max_bytes:
            chunk = resp.read(65536)
            if not chunk:
                break
            bytes_read += len(chunk)
            buffer += chunk.decode("utf-8", errors="replace")
            
            lines = buffer.split("\n")
            buffer = lines[-1]
            
            for line in lines[:-1]:
                s = line.strip()
                if not s or s.startswith("%"):
                    continue
                if s.lower().startswith("@data"):
                    return attributes
                if s.lower().startswith("@attribute"):
                    parts = s.split(maxsplit=2)
                    if len(parts) >= 2:
                        raw_name = parts[1].strip("'\"")
                        name_nfc = unicodedata.normalize("NFC", raw_name)
                        occ = name_counts.get(name_nfc, 0)
                        name_counts[name_nfc] = occ + 1
                        
                        type_str = parts[2].strip() if len(parts) > 2 else "numeric"
                        if type_str.startswith("{") and type_str.endswith("}"):
                            c_type = "nominal"
                            inner = type_str[1:-1]
                            raw_vals = [v.strip().strip("'\"") for v in inner.split(",")]
                            nom_vals = sorted([
                                v if v.isascii() else unicodedata.normalize("NFC", v)
                                for v in raw_vals
                            ])
                        elif type_str.lower() in ("numeric", "real", "integer"):
                            c_type = "numeric"
                            nom_vals = None
                        elif type_str.lower() == "string":
                            c_type = "string"
                            nom_vals = None
                        else:
                            c_type = "nominal"
                            nom_vals = None
                            
                        attributes.append({
                            "name": name_nfc,
                            "type": c_type,
                            "nominal_values": nom_vals,
                            "occurrence": occ,
                        })

            if bytes_read >= 262144 and len(attributes) == 0:
                # 256KB read without finding a single @attribute -> non-ARFF / unparseable
                return []

    return attributes

def recover_did_schema(did: int, file_id: int | None, fmt: str | None = None):
    t0 = time.time()
    if not file_id:
        return did, "NO_PHYSICAL_DATA_RECORD", None, None, None, "file_id is None", time.time() - t0
    
    if fmt and fmt.lower() not in ("arff", "sparse_arff"):
        return did, "STILL_UNRESOLVED", None, None, None, f"Non-ARFF format: {fmt}", time.time() - t0

    url = f"https://www.openml.org/data/v1/download/{file_id}"
    try:
        cols = parse_arff_header_stream(url)
        dur = time.time() - t0
        if cols:
            cols.sort(key=lambda c: (c["name"].encode("utf-8"), c["occurrence"]))
            sha = canonical_digest(cols)
            return did, "EXACT_SCHEMA_RECOVERED", len(cols), sha, cols, None, dur
        else:
            return did, "STILL_UNRESOLVED", 0, None, None, "Zero attributes parsed before @data/EOF", dur
    except Exception as e:
        dur = time.time() - t0
        return did, "STILL_UNRESOLVED", None, None, None, f"{type(e).__name__}: {str(e)}", dur


def process_dids(dids: list[int], max_workers: int = 4):
    init_db()
    already = get_already_recovered()
    
    with open("backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json") as f:
        cat = json.load(f)["canonical_dataset_catalog"]
    cat_by_did = {d["did"]: d for d in cat}
    
    to_fetch = [d for d in dids if d not in already or already[d]["status"] == "STILL_UNRESOLVED"]
    print(f"Total DIDs to process: {len(dids)}, Already completed: {len(dids) - len(to_fetch)}, Remaining: {len(to_fetch)}")
    
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {}
        for d in to_fetch:
            info = cat_by_did.get(d, {})
            fid = info.get("file_id")
            fmt = info.get("format")
            future_map[pool.submit(recover_did_schema, d, fid, fmt)] = d

            
        for future in as_completed(future_map):
            did, status, col_count, sha, cols, err, dur = future.result()
            save_recovery_result(did, status, cat_by_did.get(did, {}).get("file_id"), col_count, sha, cols, err, dur)
            results[did] = (status, col_count, sha)
            if status == "EXACT_SCHEMA_RECOVERED":
                print(f"[RECOVERED] DID {did}: {col_count} cols, SHA={sha[:12]}... ({dur:.1f}s)")
            else:
                print(f"[{status}] DID {did}: {err} ({dur:.1f}s)")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dids", nargs="+", type=int, help="Specific DIDs to process")
    parser.add_argument("--workers", type=int, default=4, help="Worker threads")
    args = parser.parse_args()
    
    if args.dids:
        process_dids(args.dids, max_workers=args.workers)

