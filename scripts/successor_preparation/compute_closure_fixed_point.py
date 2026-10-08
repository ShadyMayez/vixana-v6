#!/usr/bin/env python3
"""
compute_closure_fixed_point.py - Exact Fixed-Point Schema Closure Algorithm
for Vixana V6 prospective validation (G6-SUCCESSOR-PRE2-R6-SCHEMA-CLOSURE1).
"""

import json
import sqlite3
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")
PRE1_DIR = Path("backend/outputs/successor_preparation/successor_pre1")
SCRATCH_DIR = Path("scratch")

def normalize_nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)

def normalize_e5_url(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    try:
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            return None
        netloc = parsed.netloc.lower()
        if not netloc:
            return None
        path = parsed.path.rstrip("/")
        # Dataset-specific check: exclude domain root or generic landing pages
        if not path or path == "":
            return None
        query = parsed.query
        normalized = f"{scheme}://{netloc}{path}"
        if query:
            normalized += f"?{query}"
        return normalized
    except Exception:
        return None

def main():
    print("=" * 60)
    print("COMPUTING LOSSLESS EXACT-SCHEMA FIXED-POINT CLOSURE")
    print("=" * 60)

    # 1. Load frozen catalog
    with open(PRE2_DIR / "successor_dataset_catalog_snapshot_r4.json") as f:
        cat = json.load(f)["canonical_dataset_catalog"]
    print(f"Loaded frozen catalog: {len(cat)} DIDs")
    cat_by_did = {d["did"]: d for d in cat}

    # 2. Phase 1: Initial Seed Set
    with open(PRE2_DIR / "successor_task_catalog_snapshot_r3.json") as f:
        tasks = json.load(f)["canonical_task_catalog"]
    task_dids = set(t["did"] for t in tasks)
    print(f"Task-linked unique OpenML DIDs: {len(task_dids)}")

    with open(PRE1_DIR / "successor_development_exposure_inventory.json") as f:
        exp_inv = json.load(f)
    exp_dids = set(t["underlying_dataset_id"] for t in exp_inv["tasks"])
    print(f"Development exposure dataset IDs: {len(exp_dids)} (includes {exp_dids - task_dids})")

    seed_set = task_dids.union(exp_dids)
    print(f"Combined initial seed set (including local did=0): {len(seed_set)}")
    assert len(task_dids) == 2940, f"Expected 2940 task DIDs, got {len(task_dids)}"
    assert len(seed_set) == 2947, f"Expected 2947 seed DIDs, got {len(seed_set)}"

    # 3. Load Schemas
    # From manifest (23,822 verified)
    with open(PRE2_DIR / "successor_dataset_schema_manifest_r6.json") as f:
        man = json.load(f)
    
    schema_by_did = {}
    did_by_schema = {}
    verified_dids = set()
    unresolved_manifest_dids = set()

    for e in man["entries"]:
        did = e["did"]
        sha = e.get("canonical_schema_sha256")
        if e.get("classification") == "EXACT_SCHEMA_VERIFIED" and sha:
            schema_by_did[did] = sha
            did_by_schema.setdefault(sha, set()).add(did)
            verified_dids.add(did)
        else:
            unresolved_manifest_dids.add(did)

    print(f"Loaded verified schemas from manifest: {len(schema_by_did)} DIDs across {len(did_by_schema)} unique schemas")
    print(f"Unresolved manifest DIDs: {len(unresolved_manifest_dids)}")

    # Load Recovered Schemas from SQLite
    conn = sqlite3.connect(SCRATCH_DIR / "recovered_schemas.sqlite")
    cur = conn.cursor()
    cur.execute("SELECT did, status, canonical_schema_sha256 FROM recovered_schemas WHERE status = 'EXACT_SCHEMA_RECOVERED'")
    recovered_rows = cur.fetchall()
    conn.close()

    recovered_dids = set()
    for did, status, sha in recovered_rows:
        schema_by_did[did] = sha
        did_by_schema.setdefault(sha, set()).add(did)
        recovered_dids.add(did)

    print(f"Loaded recovered schemas: {len(recovered_dids)} DIDs")
    print(f"Total known schemas: {len(schema_by_did)} DIDs across {len(did_by_schema)} unique schemas")

    # 4. Build E1 and E5 index over entire catalog
    dids_by_nfc_name = {}
    dids_by_e5_url = {}
    for d in cat:
        did = d["did"]
        norm_name = normalize_nfc(d["name"])
        dids_by_nfc_name.setdefault(norm_name, set()).add(did)

        e5_url = normalize_e5_url(d.get("original_data_url"))
        if e5_url:
            dids_by_e5_url.setdefault(e5_url, set()).add(did)

    # 5. Phase 2: Lineage Rules Expansion (E1 + E5 + E6)
    print("\n--- PHASE 2: LINEAGE RULES EXPANSION (E1, E5, E6) ---")
    lineage_closure = set(seed_set)
    e1_added = set()
    e5_added = set()
    e6_added = set() # E6 overrides are empty

    changed = True
    it = 0
    while changed:
        it += 1
        cur_len = len(lineage_closure)
        # E1 expansion
        for did in list(lineage_closure):
            info = cat_by_did.get(did)
            if info:
                norm_name = normalize_nfc(info["name"])
                for other_did in dids_by_nfc_name.get(norm_name, set()):
                    if other_did not in lineage_closure:
                        e1_added.add(other_did)
                        lineage_closure.add(other_did)

        # E5 expansion (only if schemas match or metadata-only lineage)
        for did in list(lineage_closure):
            info = cat_by_did.get(did)
            if info:
                e5_url = normalize_e5_url(info.get("original_data_url"))
                if e5_url:
                    for other_did in dids_by_e5_url.get(e5_url, set()):
                        if other_did not in lineage_closure:
                            # E5 requires schema match if schemas known
                            s1 = schema_by_did.get(did)
                            s2 = schema_by_did.get(other_did)
                            if s1 and s2 and s1 != s2:
                                continue
                            e5_added.add(other_did)
                            lineage_closure.add(other_did)

        changed = (len(lineage_closure) > cur_len)

    print(f"E1 net additions: {len(e1_added)}")
    print(f"E5 net additions: {len(e5_added)}")
    print(f"E6 net additions: {len(e6_added)}")
    print(f"CLOSURE_AFTER_LINEAGE_RULES: {len(lineage_closure)}")

    # 6. Phase 3 & Phase 6: Exact-Schema Fixed Point Closure
    print("\n--- PHASE 3 & 6: EXACT-SCHEMA FIXED-POINT EXPANSION ---")
    full_closure = set(lineage_closure)
    changed = True
    round_num = 0
    schema_additions_total = set()

    while changed:
        round_num += 1
        prev_len = len(full_closure)
        
        # Exact Schema Expansion
        new_schema_dids = set()
        for did in list(full_closure):
            sha = schema_by_did.get(did)
            if sha:
                for same_schema_did in did_by_schema.get(sha, set()):
                    if same_schema_did not in full_closure:
                        new_schema_dids.add(same_schema_did)
                        full_closure.add(same_schema_did)
        schema_additions_total.update(new_schema_dids)

        # Lineage expansion around newly added members
        for did in list(full_closure):
            info = cat_by_did.get(did)
            if info:
                norm_name = normalize_nfc(info["name"])
                for other_did in dids_by_nfc_name.get(norm_name, set()):
                    if other_did not in full_closure:
                        full_closure.add(other_did)
                        e1_added.add(other_did)

                e5_url = normalize_e5_url(info.get("original_data_url"))
                if e5_url:
                    for other_did in dids_by_e5_url.get(e5_url, set()):
                        if other_did not in full_closure:
                            s1 = schema_by_did.get(did)
                            s2 = schema_by_did.get(other_did)
                            if s1 and s2 and s1 != s2:
                                continue
                            full_closure.add(other_did)
                            e5_added.add(other_did)

        changed = (len(full_closure) > prev_len)
        print(f"Iteration {round_num}: size = {len(full_closure)} (+{len(full_closure) - prev_len})")

    print(f"\nFinal exact-schema fixed-point closure count: {len(full_closure)}")
    print(f"Total schema-driven net additions: {len(schema_additions_total)}")
    print(f"Fixed point iterations: {round_num}")

if __name__ == "__main__":
    main()
