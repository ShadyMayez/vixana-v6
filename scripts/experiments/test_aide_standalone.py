"""
H1 Standalone execution verification script for AIDE Agent.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from backend.agents.aide_agent import AIDEAgent

def main():
    print("[H1 Standalone] Initializing AIDEAgent...")
    agent = AIDEAgent(brain=None)
    
    n = 200
    df = pd.DataFrame({
        "feature_1": np.random.randn(n),
        "feature_2": np.random.randn(n),
        "target": np.random.choice([0, 1], size=n),
        "_row_id": [f"row_{i}" for i in range(n)],
        "_exclude_from_oof": [False] * n
    })
    
    print("[H1 Standalone] Executing solve()...")
    result = agent.solve(df, target_col="target", task_type="binary", time_limit_secs=10)
    print("[H1 Standalone] Solution Result:")
    print("  Model:", result.get("model"))
    print("  Val Score:", result.get("val_score"))
    print("  OOF Predictions Count:", len(result.get("oof_predictions", {})))
    print("  Source:", result.get("source"))
    print("[H1 Standalone] Execution verified successfully.")

if __name__ == "__main__":
    main()
