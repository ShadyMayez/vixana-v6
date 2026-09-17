"""
Overnight 2-Loop Campaign Runner (v5.0)
=======================================
Executes 2 full consecutive pipeline iterations to target 90.00%+ accuracy.
Logs all receipts and final summary without polling.
"""

import sys
import json
import logging
import pandas as pd
from pathlib import Path

REPO_ROOT = Path("/home/shady/Vixana")
sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.v5_pipeline import V5Pipeline

def run_overnight_campaign():
    csv_path = REPO_ROOT / "test/nada test/train.csv"
    target_col = "Drafted"
    raw_df = pd.read_csv(csv_path)
    valid_df = raw_df[raw_df[target_col].isin([0, 1])].copy()

    print("=" * 70)
    print("OVERNIGHT 2-LOOP CAMPAIGN RUNNER (TARGET: 90.00%+)")
    print("=" * 70)
    print(f"Total Valid Dataset Rows: {len(valid_df)}")
    print("=" * 70)

    run_dir = REPO_ROOT / "runs/overnight_2loop_run"
    if run_dir.exists():
        import shutil
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    brain = OllamaBrain()
    pipeline = V5Pipeline(
        brain=brain,
        target_metric=0.90,
        run_dir=run_dir,
        config={
            "stage4_enabled": False,
            "iterative_browser_research_enabled": True,
            "max_rounds": 2,
        },
    )

    result = pipeline.run(df_raw=valid_df, target_col=target_col)

    print("\n" + "=" * 70)
    print("OVERNIGHT 2-LOOP CAMPAIGN EXECUTION SUMMARY")
    print("=" * 70)
    print(f"Winning Model       : {result.get('model_family') or result.get('model')}")
    print(f"Best CV Score (acc) : {result.get('val_score', 0.0):.4f}")
    print(f"Dev Holdout Score   : {result.get('holdout_score', 0.0):.4f}")

    receipts_file = run_dir / "execution_receipts.jsonl"
    if receipts_file.exists():
        receipts = [json.loads(line) for line in receipts_file.read_text().splitlines() if line.strip()]
        print(f"Receipts Logged     : {len(receipts)}")
        for r in receipts:
            print(f"  • [{r.get('stage')}] {r.get('component_name')}: status={r.get('status')}")
    print("=" * 70)

if __name__ == "__main__":
    run_overnight_campaign()
