from __future__ import annotations

import json
import logging
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Set up paths
backend_dir = Path(__file__).resolve().parents[2] / "backend"  # moved from backend/ to scripts/legacy/
sys.path.insert(0, str(backend_dir.parent))

from backend.brain import BrainV2Controller, BrainV2ControllerServices
from backend.llm import get_default_reasoning_model
from backend.obsidian_memory import ObsidianMemory

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("CollaborationSimulation")

def main():
    logger.info("Initializing collaboration simulation...")

    # Create dummy directories in workspace
    temp_run_dir = backend_dir / "temp_sim_run"
    temp_run_dir.mkdir(parents=True, exist_ok=True)
    
    # Pre-create dummy Obsidian memory directory structure
    obsidian_dir = temp_run_dir / "Obsidian"
    memory_dir = obsidian_dir / "Memory"
    memory_dir.mkdir(parents=True, exist_ok=True)

    # 1. Create a fake dataset with missing values, high cardinality categoricals, and target
    # We want it to be slightly complex so it triggers stuck signals / plateaus (low accuracy)
    np.random.seed(42)
    n_rows = 150
    data = {
        "id": [f"ID_{i}" for i in range(n_rows)],
        "skewed_income": np.random.exponential(scale=1000.0, size=n_rows),
        "missing_age": [np.random.choice([float(x), None], p=[0.8, 0.2]) for x in np.random.randint(18, 70, size=n_rows)],
        "cardinal_city": np.random.choice(["New York", "Los Angeles", "Chicago", "Houston", "Phoenix", "Philadelphia", "San Antonio", "San Diego"], size=n_rows),
        "target": np.random.choice([0, 1], p=[0.7, 0.3], size=n_rows)  # unbalanced target
    }
    df = pd.DataFrame(data)
    csv_path = temp_run_dir / "fake_data.csv"
    df.to_csv(csv_path, index=False)
    logger.info("Created fake dataset at %s with shape %s", csv_path, df.shape)

    # State dict mock
    state = {
        "artifacts": {},
        "stage_1_pass_count": 1,
        "stage_1_loop_count": 0,
        "stage_2_loop_count": 0,
        "stage_3_triggered": False,
        "started_at": pd.Timestamp.now().timestamp(),
        "god_supervisor_decisions": [],
        "plateau_events": [],
    }

    # Helper function mocks
    def save_json(path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, default=str, indent=2)

    services = BrainV2ControllerServices(
        get_state=lambda run_id: state,
        set_stage=lambda run_id, stage, active_agents: logger.info("SET STAGE: %s, active_agents=%s", stage, active_agents),
        push_message=lambda run_id, sender, msg: logger.info("MSG [%s]: %s", sender, msg),
        sync_run_fields=lambda run_id, **fields: state.update(fields),
        append_trace_event=lambda run_id, run_dir, event, **kwargs: logger.info("TRACE EVENT [%s]: %s", event, list(kwargs.keys())),
        promote_best_result=lambda run_id, *, score, model_name, evaluated_finalists=None: logger.info("PROMOTE BEST: %s at %s", model_name, score),
        output_dir=temp_run_dir,
        data_dir=temp_run_dir,
        skills_dir=backend_dir / "skills",
        save_json=save_json,
        create_results_bundle=lambda run_dir: run_dir / "bundle.zip",
        write_run_markdown=lambda run_dir, state_dict, profile, config, metrics: str(run_dir / "run_summary.md"),
        register_run=lambda **kwargs: {"model_id": "sim_model_id"},
        obsidian_memory=ObsidianMemory(vault_dir=temp_run_dir / "Obsidian"),
    )

    # Initialize Controller
    controller = BrainV2Controller(services)

    # Try running the pipeline
    try:
        controller.run(
            run_id="sim_run_123",
            csv_path=csv_path,
            target_col="target",
            goal_metric=0.98,  # Intentionally high to trigger stuck/plateau and Stage 2 collab
            max_minutes=2,
            brain_model=get_default_reasoning_model(),
        )
        logger.info("Simulation execution finished successfully.")
    except Exception as e:
        logger.exception("Simulation run failed with exception:")
    finally:
        # Clean up temp run directory
        # shutil.rmtree(temp_run_dir, ignore_errors=True)
        pass

if __name__ == "__main__":
    main()
