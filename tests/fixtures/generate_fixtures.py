"""
Fixture Generator for Composable Stage-Testing Framework.

Generates versioned boundary fixtures (v1, v2, etc.) from a small real-data subset (200 rows).
Regenerated ONLY as a deliberate, reviewed action. Never automatically or silently.
"""

import sys
import os
import json
import pickle
import argparse
from pathlib import Path
import pandas as pd

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.hypothesis.hypothesis_ledger import HypothesisLedger
from backend.hypothesis.hypothesis import DataHypothesis
from backend.brain.v5.god_supervisor import GodSupervisor


class DummyBrain:
    """Mock OllamaBrain for fast, deterministic fixture generation."""
    def __init__(self):
        self.model_name = "qwen3:4b-q4_K_M"

    def reason(self, system: str = "", prompt: str = "", response_schema: dict = None, model_override: str = None) -> dict:
        return {
            "analysis": "Fixture mock analysis",
            "recommendations": ["physics_features", "power5"],
            "confidence": 0.9,
            "hypothesis": "Fixture hypothesis",
            "decision": "proceed",
            "proposed_transforms": ["physics_features", "power5"],
            "suggested_models": ["LightGBM", "RandomForest"],
            "code": "def custom_feature(df):\n    return df['Height'] + df['Weight']\n",
            "verification": {"passed": True, "reason": "Passed mock verification"}
        }

    def ask_agent(self, agent_name: str, prompt: str) -> dict:
        return self.reason(prompt=prompt)

    def generate_json(self, prompt: str, schema: dict = None) -> dict:
        return self.reason(prompt=prompt, response_schema=schema)


def generate_boundary_fixtures(version: str = "v1", n_rows: int = 200) -> None:
    root_dir = Path(__file__).resolve().parents[2]
    out_dir = root_dir / "tests" / "fixtures" / "stage_boundaries"
    out_dir.mkdir(parents=True, exist_ok=True)

    source_csv = root_dir / "backend" / "outputs" / "run_61643f3f7661" / "train.csv"
    if not source_csv.exists():
        raise FileNotFoundError(f"Source dataset not found at {source_csv}")

    # 1. Carve Tier B real-data slice (200 rows)
    df_raw = pd.read_csv(source_csv).iloc[:n_rows].copy()
    tier_b_path = out_dir / "tier_b_slice.csv"
    df_raw.to_csv(tier_b_path, index=False)
    print(f"[Fixture Generator] Created Tier B real-data slice ({len(df_raw)} rows) at {tier_b_path}")

    # Prepare temporary run context
    tmp_run_dir = out_dir / f"tmp_{version}"
    tmp_run_dir.mkdir(parents=True, exist_ok=True)

    brain = DummyBrain()
    ledger = HypothesisLedger(str(tmp_run_dir / "ledger.json"))
    supervisor = GodSupervisor(brain, ledger)

    # 2. Stage 1 Boundary Fixture
    stage1 = Stage1DataCouncil(brain=brain, ledger=ledger, run_dir=str(tmp_run_dir))
    df_processed, h1 = stage1.run(df_raw, target_col="Drafted")

    # Save Stage 1 boundary output
    s1_parquet = out_dir / f"stage1_output_{version}.parquet"
    s1_holdout_parquet = out_dir / f"stage1_holdout_{version}.parquet"
    s1_hypo_json = out_dir / f"stage1_output_{version}_hypothesis.json"

    # Carve holdout
    df_train = df_processed.iloc[:160].copy()
    df_holdout = df_processed.iloc[160:].copy()

    df_train.to_parquet(s1_parquet, index=False)
    df_holdout.to_parquet(s1_holdout_parquet, index=False)

    h1_dict = h1.__dict__.copy()
    h1_dict["target_col"] = "Drafted"
    h1_dict["fold_assignments"] = {rid: i % 5 for i, rid in enumerate(df_train["_row_id"] if "_row_id" in df_train.columns else df_train.index)}
    s1_hypo_json.write_text(json.dumps(h1_dict, indent=2, default=str), encoding="utf-8")
    print(f"[Fixture Generator] Saved Stage 1 boundary fixture version {version}")

    # 3. Stage 2 Boundary Fixture (limit Optuna to 2 trials for fast fixture generation)
    import optuna
    original_optimize = optuna.Study.optimize
    optuna.Study.optimize = lambda self, func, n_trials=None, **kwargs: original_optimize(self, func, n_trials=2, **kwargs)

    stage2 = Stage2ModelCouncil(brain=brain, ledger=ledger, supervisor=supervisor, run_dir=str(tmp_run_dir))
    s2_res = stage2.run(
        df=df_train,
        target_col="Drafted",
        hypothesis=h1,
        target_metric=0.85,
        fold_assignments=h1_dict["fold_assignments"],
        n_folds=5
    )
    optuna.Study.optimize = original_optimize

    s2_pkl = out_dir / f"stage2_output_{version}.pkl"
    with open(s2_pkl, "wb") as f:
        pickle.dump(s2_res, f)
    print(f"[Fixture Generator] Saved Stage 2 boundary fixture version {version}")

    # Clean up temp dir
    import shutil
    shutil.rmtree(tmp_run_dir, ignore_errors=True)
    print(f"[Fixture Generator] Version {version} boundary fixtures successfully generated!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate versioned stage boundary fixtures.")
    parser.add_argument("--version", type=str, default="v1", help="Fixture version string (e.g. v1)")
    parser.add_argument("--rows", type=int, default=200, help="Number of real data rows to carve")
    args = parser.parse_args()

    generate_boundary_fixtures(version=args.version, n_rows=args.rows)
