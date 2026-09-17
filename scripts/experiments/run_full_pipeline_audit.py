"""
Full V5 Pipeline Forensic Audit Runner
======================================
Executes V5Pipeline on 2,085 development rows with all features enabled:
  • Stage 1 Data Council (Sherlock, DomainPhysics, QualityAuditor)
  • Iterative Feature Research Orchestrator (Browser research triggers)
  • Stage 2 Model Council (Candidate queue, AdapterRegistry, Optuna HPO)
  • Stage 3 Advanced Deep Lab (Neural Tabular Transformers, PyTorch NNs)
  • Stage 4 Code Escalation Lab (Sandboxed Code Executor)
  • VRAM Resource Locking & HARDCORE_MODE Agent Kernel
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
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/home/shady/Vixana/scratch/pipeline_audit_run.log", mode="w")
    ]
)

sys.path.insert(0, "/home/shady/Vixana")

from backend.main import resolve_ollama_model
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.brain.v5.execution_receipts import ExecutionReceiptStore


def run_full_pipeline_audit():
    csv_path = Path("/home/shady/Vixana/test/nada test/train.csv")
    target_col = "Drafted"
    df_raw = pd.read_csv(csv_path)

    print("=" * 60)
    print("VIXANA FULL PIPELINE FORENSIC AUDIT RUN — DEV PARTITION")
    print("=" * 60)

    resolved_model = resolve_ollama_model()
    brain_client = OllamaBrain(
        ollama_url="http://127.0.0.1:11434/api/generate",
        model_name=resolved_model,
    )

    out_audit = Path("/home/shady/Vixana/backend/outputs/pipeline_audit_run")
    if out_audit.exists():
        import shutil
        shutil.rmtree(out_audit)
    out_audit.mkdir(parents=True, exist_ok=True)

    pipeline = V5Pipeline(
        brain=brain_client,
        run_dir=str(out_audit),
        target_metric=0.90,
        config={
            "stage4_enabled": True,
            "iterative_browser_research_enabled": True,
            "max_iterations": 3,
        },
    )

    t0 = time.time()
    summary = pipeline.run(df_raw, target_col)
    elapsed = time.time() - t0

    receipt_store = ExecutionReceiptStore(str(out_audit))
    receipts = receipt_store.load_all()

    print("\n" + "=" * 60)
    print("FULL PIPELINE AUDIT SUMMARY")
    print("=" * 60)
    print(f"Total Wall Time: {elapsed:.2f} seconds")
    print(f"Best OOF Val Score: {summary.get('val_score', 0.0):.6f}")
    print(f"Promoted Model / Winner: {summary.get('model')}")
    print(f"Execution Receipts Recorded: {len(receipts)}")
    print("Receipt Highlights:")
    for r in receipts:
        print(f"  • [{r.get('stage')}] {r.get('component_name')}: status={r.get('status')}, reason={r.get('reason')}")
    print("=" * 60)


if __name__ == "__main__":
    run_full_pipeline_audit()
