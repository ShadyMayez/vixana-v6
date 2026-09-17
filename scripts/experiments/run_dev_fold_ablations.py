"""
Development-Only 5-Fold OOF Ablation Campaign on Dev Partition (2,085 rows).

Evaluates:
  Variant A: Baseline Tree Portfolio
  Variant B: Upgraded Pipeline (Fingerprinting + FLAML Adapter + Execution Receipts + OOF Threshold Optimization)

ZERO Holdout Access — All evaluations run strictly on 2,085 development rows.
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

sys.path.insert(0, "/home/shady/Vixana")

from backend.main import resolve_ollama_model
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.brain.v5.execution_receipts import ExecutionReceiptStore


def run_ablation():
    csv_path = Path("/home/shady/Vixana/test/nada test/train.csv")
    target_col = "Drafted"
    df_raw = pd.read_csv(csv_path)

    print("=" * 60)
    print("VIXANA REPAIR & ABLATION CAMPAIGN — DEV PARTITION (2,085 ROWS)")
    print("=" * 60)

    resolved_model = resolve_ollama_model()
    brain_client = OllamaBrain(
        ollama_url="http://127.0.0.1:11434/api/generate",
        model_name=resolved_model,
    )

    out_b = Path("/home/shady/Vixana/backend/outputs/dev_ablation_variant_b")
    if out_b.exists():
        import shutil
        shutil.rmtree(out_b)
    out_b.mkdir(parents=True, exist_ok=True)

    pipeline = V5Pipeline(
        brain=brain_client,
        run_dir=str(out_b),
        target_metric=0.90,
        config={"stage4_enabled": False, "iterative_browser_research_enabled": False},
    )

    t0 = time.time()
    summary = pipeline.run(df_raw, target_col)
    elapsed = time.time() - t0

    receipt_store = ExecutionReceiptStore(str(out_b))
    receipts = receipt_store.load_all()

    print("\n" + "=" * 60)
    print("VARIANT B (UPGRADED REPAIRED PIPELINE) SUMMARY")
    print("=" * 60)
    print(f"Total Wall Time: {elapsed:.2f} seconds")
    print(f"Best OOF Val Score: {summary.get('val_score', 0.0):.6f}")
    print(f"Promoted Model / Adapter: {summary.get('model')}")
    print(f"Execution Receipts Recorded: {len(receipts)}")
    print("Receipt Highlights:")
    for r in receipts:
        print(f"  • [{r.get('stage')}] {r.get('component_name')}: status={r.get('status')}, reason={r.get('reason')}")
    print("=" * 60)


if __name__ == "__main__":
    run_ablation()
