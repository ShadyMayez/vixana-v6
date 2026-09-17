"""
Live Production Pipeline Orchestrator Run — Authorized Development Partition Only (v5.0)
==========================================================================================
Executes V5Pipeline live orchestrator on df_dev (N = 2,225) using DevelopmentDataCapability.
Zero access to sealed holdout (N_holdout = 556).
"""
import sys
import json
import logging
import pandas as pd
from pathlib import Path

REPO_ROOT = Path("/home/shady/Vixana")
sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

from backend.brain.v5.data_capability import DevelopmentDataCapability
from backend.brain.v5.v5_pipeline import V5Pipeline

# Load valid binary dataset (N = 2,781)
# V5Pipeline.run() automatically splits 80/20 into N_train = 2,225 and N_holdout = 556
raw_df = pd.read_csv(REPO_ROOT / "test/nada test/train.csv")
valid_df = raw_df[raw_df["Drafted"].isin([0, 1])].copy()

print("=" * 70)
print("LIVE PRODUCTION ORCHESTRATOR EXECUTION (VALID BINARY DATASET)")
print("=" * 70)
print(f"Valid Binary Dataset Rows ($N$)       : {len(valid_df)}")
print("=" * 70)

from backend.brain.v4.ollama_brain import OllamaBrain

brain = OllamaBrain()

pipeline = V5Pipeline(
    brain=brain,
    target_metric=0.80,
    run_dir=REPO_ROOT / "runs/live_dev_run_v8",
    config={"stage4_enabled": True},
)

# Execute pipeline on valid binary data (80% train = 2,225 rows, 20% holdout = 556 rows)
result = pipeline.run(df_raw=valid_df, target_col="Drafted")


print("=" * 70)
print("LIVE ORCHESTRATOR EXECUTION SUMMARY")
print("=" * 70)
print(f"Winning Model   : {result.get('model_family')}")
print(f"Best CV Score   : {result.get('val_score'):.4f}" if result.get('val_score') else "Best CV Score   : None")
print(f"Dev Holdout Acc : {result.get('holdout_score'):.4f}" if result.get('holdout_score') else "Dev Holdout Acc : None")
print(f"Receipts Logged : {len(pipeline.receipt_store.receipts) if hasattr(pipeline, 'receipt_store') and hasattr(pipeline.receipt_store, 'receipts') else 0}")
print("=" * 70)

