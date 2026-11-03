import sys
import logging
from pathlib import Path
import pandas as pd

# Set up logging to print to console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

# Add parent directory to path to ensure backend imports work
sys.path.append(str(Path(__file__).resolve().parents[2]))  # moved from backend/ to scripts/legacy/

from backend.main import resolve_ollama_model
from backend.agents.target_guard import TargetGuard
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.runtime_paths import load_operational_paths

def main():
    paths = load_operational_paths()
    csv_path = paths.classification_dataset
    target_col = "Drafted"
    goal_metric = 0.85
    
    print(f"Reading dataset from {csv_path}...")
    df_raw = pd.read_csv(csv_path)
    print(f"Initial shape: {df_raw.shape}")
    
    target_guard = TargetGuard()
    target_guard_result = target_guard.inspect(df_raw[target_col], target_col, len(df_raw))
    print(f"TargetGuard status: {target_guard_result['target_status']}")
    print(f"TargetGuard risk: {target_guard_result.get('risk')}")
    
    if target_guard_result["target_status"] == "suspicious":
        df_raw, repaired, repair_msg = target_guard.auto_repair_target(df_raw, target_col)
        print(f"Repaired: {repaired}, Message: {repair_msg}")
        print(f"Shape after target repair: {df_raw.shape}")
    
    resolved_model = resolve_ollama_model()
    print(f"Resolved Ollama Model: {resolved_model}")
    
    brain_client = OllamaBrain(
        ollama_url="http://127.0.0.1:11434/api/generate",
        model_name=resolved_model,
    )
    
    # Use a temporary run directory for testing
    run_dir = paths.output_for("scratch_run_v5_test")
    if run_dir.exists():
        import shutil
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    
    pipeline = V5Pipeline(
        brain=brain_client,
        run_dir=str(run_dir),
        target_metric=goal_metric,
    )
    
    print("Starting V5 Pipeline run...")
    result = pipeline.run(df_raw, target_col)
    
    print("\n" + "="*50)
    print("V5 PIPELINE RUN COMPLETE")
    print(f"Best Score (Val Score): {result.get('val_score')}")
    print(f"Best Model Family: {result.get('model')}")
    print(f"Parameters: {result.get('params')}")
    print("="*50)

if __name__ == "__main__":
    main()
