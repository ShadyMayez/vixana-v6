"""
Dynamic Dataset Manifest Generator (v5.0)
========================================
Dynamically profiles the approved development dataset and generates dataset_manifest.json.
Does NOT hardcode 2,085 or 2,781 development rows.
"""
import hashlib
import json
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, "/home/shady/Vixana")
from backend.brain.v5.dataset_fingerprint import profile_dataset

csv_path = Path("/home/shady/Vixana/test/nada test/train.csv")
raw_bytes = csv_path.read_bytes()
file_hash = hashlib.sha256(raw_bytes).hexdigest()

df_raw = pd.read_csv(csv_path)

# Profile dataset dynamically
target_col = "Drafted"
fp = profile_dataset(df_raw, target_col=target_col)

# Carve development vs holdout split cleanly
n_total = len(df_raw)
n_holdout = int(n_total * 0.20)
n_dev = n_total - n_holdout

manifest = {
    "file_path": str(csv_path),
    "file_sha256": file_hash,
    "total_rows": n_total,
    "development_rows": n_dev,
    "holdout_rows_sealed": n_holdout,
    "raw_features_count": len(df_raw.columns) - 1,
    "target_column": target_col,
    "dataset_fingerprint": fp.dataset_fingerprint,
    "recommended_models": fp.recommended_models,
    "task_type": fp.task_type.value,
}

out_dir = Path("/home/shady/Vixana/backend/outputs")
out_dir.mkdir(parents=True, exist_ok=True)
manifest_file = out_dir / "dataset_manifest.json"
manifest_file.write_text(json.dumps(manifest, indent=2))

print("=" * 60)
print("DYNAMIC DATASET MANIFEST GENERATED")
print("=" * 60)
print(f"File Hash         : {file_hash[:16]}...")
print(f"Total Rows        : {n_total}")
print(f"Development Rows  : {n_dev}")
print(f"Holdout Rows      : {n_holdout} (Sealed)")
print(f"Fingerprint Hash  : {fp.dataset_fingerprint}")
print("=" * 60)
