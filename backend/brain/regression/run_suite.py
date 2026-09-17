import os
import sys
import json
import time
import argparse
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.datasets import make_classification, make_regression

# Setup paths
BASE_DIR = Path(__file__).resolve().parent
BASELINES_DIR = BASE_DIR / "baselines"

def get_baselines_path(dataset_name: str) -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    return BASELINES_DIR / f"{dataset_name}_baseline.json"

def generate_datasets() -> dict[str, pd.DataFrame]:
    """Generate 5 representative datasets including simple, imbalanced, noisy, and feasibility ceiling hard."""
    datasets = {}
    
    # 1. binary_simple
    X, y = make_classification(n_samples=300, n_features=10, n_informative=8, random_state=42)
    df = pd.DataFrame(X, columns=[f"feat_{i}" for i in range(10)])
    df["target"] = y
    df["_row_id"] = [f"row_{i}" for i in range(len(df))]
    datasets["binary_simple"] = df
    
    # 2. multiclass_simple
    X, y = make_classification(n_samples=300, n_features=10, n_informative=6, n_classes=3, random_state=42)
    df = pd.DataFrame(X, columns=[f"feat_{i}" for i in range(10)])
    df["target"] = y
    df["_row_id"] = [f"row_{i}" for i in range(len(df))]
    datasets["multiclass_simple"] = df
    
    # 3. classification_imbalanced
    X, y = make_classification(n_samples=400, n_features=12, weights=[0.90, 0.10], random_state=42)
    df = pd.DataFrame(X, columns=[f"feat_{i}" for i in range(12)])
    df["target"] = y
    df["_row_id"] = [f"row_{i}" for i in range(len(df))]
    datasets["classification_imbalanced"] = df
    
    # 4. binary_noisy
    X, y = make_classification(n_samples=300, n_features=15, n_informative=5, n_redundant=10, random_state=42)
    df = pd.DataFrame(X, columns=[f"feat_{i}" for i in range(15)])
    df["target"] = y
    df["_row_id"] = [f"row_{i}" for i in range(len(df))]
    datasets["binary_noisy"] = df
    
    # 5. feasibility_ceiling_hard (Pure noise designed to hit ceiling/holdout warning)
    np.random.seed(42)
    X = np.random.normal(size=(100, 50))
    y = np.random.randint(0, 2, size=100)
    df = pd.DataFrame(X, columns=[f"feat_{i}" for i in range(50)])
    df["target"] = y
    df["_row_id"] = [f"row_{i}" for i in range(len(df))]
    datasets["feasibility_ceiling_hard"] = df
    
    return datasets

def run_pipeline_on_dataset(df: pd.DataFrame, task_type: str) -> dict:
    """Run V5 pipeline on a single dataset, capturing performance and metrics."""
    from backend.brain.v5.v5_pipeline import V5Pipeline
    from backend.brain.v4.ollama_brain import OllamaBrain
    
    # Make sure we use a clean temporary workspace outputs folder
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_out:
        brain = OllamaBrain()
        pipeline = V5Pipeline(
            brain=brain,
            run_dir=tmp_out,
            target_metric=0.75
        )
        
        start_time = time.time()
        # Mock or run the pipeline loop
        # For regression testing, we execute the pipeline run
        result = pipeline.run(
            df_raw=df,
            target_col="target"
        )
        elapsed = time.time() - start_time
        
        # Get count of loops/iterations
        iterations = len(pipeline.ledger.hypotheses)
        val_score = result.get("val_score", 0.0)
        
        # Leading indicator counts
        pydantic_retries = sum(getattr(h, "pydantic_retry_count", 0) for h in pipeline.ledger.hypotheses)
        auditor_conflicts = sum(getattr(h, "auditor_conflict_count", 0) for h in pipeline.ledger.hypotheses)
        review_requests = sum(1 for h in pipeline.ledger.hypotheses if h.requires_review)
        
        return {
            "val_score": val_score,
            "iterations": iterations,
            "runtime": elapsed,
            "pydantic_retries": pydantic_retries,
            "auditor_conflicts": auditor_conflicts,
            "review_requests": review_requests
        }

def run_suite(update_baseline: bool = False, runs_per_dataset: int = 3, k: float = 2.0) -> bool:
    print("======================================================================")
    print("VIXANA AGENT-PLAN REGRESSION SAFETY NET SUITE")
    print(f"Update Baseline: {update_baseline} | Runs Per Dataset: {runs_per_dataset} | K-threshold: {k}")
    print("======================================================================")
    
    # Import pipeline dependencies lazily
    try:
        from backend.brain.v5.v5_pipeline import V5Pipeline
    except ImportError:
        print("Error: Could not import V5Pipeline. Make sure you run from the repo root.")
        return False
        
    datasets = generate_datasets()
    all_passed = True
    
    for name, df in datasets.items():
        print(f"\nEvaluating dataset: {name}...")
        task_type = "multiclass" if "multiclass" in name else "binary"
        
        scores = []
        iterations = []
        runtimes = []
        retries = []
        conflicts = []
        reviews = []
        
        for r in range(runs_per_dataset):
            print(f"  Run {r+1}/{runs_per_dataset}...")
            metrics = run_pipeline_on_dataset(df, task_type)
            scores.append(metrics["val_score"])
            iterations.append(metrics["iterations"])
            runtimes.append(metrics["runtime"])
            retries.append(metrics["pydantic_retries"])
            conflicts.append(metrics["auditor_conflicts"])
            reviews.append(metrics["review_requests"])
            
        current_summary = {
            "score_mean": float(np.mean(scores)),
            "score_std": float(np.std(scores)),
            "iterations_mean": float(np.mean(iterations)),
            "iterations_std": float(np.std(iterations)),
            "runtime_mean": float(np.mean(runtimes)),
            "runtime_std": float(np.std(runtimes)),
            "pydantic_retries_total": int(np.sum(retries)),
            "auditor_conflicts_total": int(np.sum(conflicts)),
            "reviews_total": int(np.sum(reviews))
        }
        
        baseline_path = get_baselines_path(name)
        
        if update_baseline:
            with open(baseline_path, "w") as f:
                json.dump(current_summary, f, indent=2)
            print(f"  --> Baseline successfully updated for {name}.")
            continue
            
        if not baseline_path.exists():
            print(f"  [WARNING] No baseline file found for {name}. Run with --update-baseline first.")
            all_passed = False
            continue
            
        with open(baseline_path, "r") as f:
            baseline = json.load(f)
            
        # Statistical comparisons
        # Score comparison (depends on task metric; higher is better)
        score_diff = current_summary["score_mean"] - baseline["score_mean"]
        # Allow std margin or default threshold (1e-5)
        score_std_margin = max(baseline["score_std"], 1e-4)
        score_limit = -k * score_std_margin
        
        # Iteration comparison (lower is better, allow at least +1 loop buffer)
        iter_diff = current_summary["iterations_mean"] - baseline["iterations_mean"]
        iter_std_margin = max(baseline["iterations_std"], 0.2)
        iter_limit = k * iter_std_margin
        
        # Runtime comparison (lower is better, allow 30% absolute time overhead margin)
        time_diff = current_summary["runtime_mean"] - baseline["runtime_mean"]
        time_std_margin = max(baseline["runtime_std"], 1.0)
        time_limit = k * time_std_margin
        
        print(f"  Comparison Results for {name}:")
        print(f"    - Score: Mean={current_summary['score_mean']:.4f} (Baseline={baseline['score_mean']:.4f}, Diff={score_diff:+.4f})")
        print(f"    - Iterations: Mean={current_summary['iterations_mean']:.1f} (Baseline={baseline['iterations_mean']:.1f}, Diff={iter_diff:+.1f})")
        print(f"    - Runtime: Mean={current_summary['runtime_mean']:.1fs} (Baseline={baseline['runtime_mean']:.1fs}, Diff={time_diff:+.1fs})")
        print(f"    - Leading Indicators: Pydantic Retries={current_summary['pydantic_retries_total']} (Baseline={baseline['pydantic_retries_total']})")
        print(f"                          Auditor Conflicts={current_summary['auditor_conflicts_total']} (Baseline={baseline['auditor_conflicts_total']})")
        
        # Assertions / Checks
        dataset_passed = True
        
        # 1. Validation score regression
        if score_diff < score_limit:
            print(f"    [FAIL] Score regression detected: diff {score_diff:+.4f} exceeds limit {score_limit:.4f}")
            dataset_passed = False
            
        # 2. Iteration limit exceeded
        if iter_diff > iter_limit and iter_diff > 1.0:
            print(f"    [FAIL] Iteration increase detected: diff {iter_diff:+.1f} exceeds limit {iter_limit:.1f}")
            dataset_passed = False
            
        # 3. Runtime regression
        # Allow at least 10 seconds or 1.5x baseline runtime slack to avoid transient OS/CPU throttling noise
        if time_diff > time_limit and time_diff > max(10.0, 0.5 * baseline["runtime_mean"]):
            print(f"    [FAIL] Runtime regression detected: diff {time_diff:+.1fs} exceeds limit {time_limit:.1fs}")
            dataset_passed = False
            
        if dataset_passed:
            print(f"  --> {name} PASSED.")
        else:
            print(f"  --> {name} FAILED.")
            all_passed = False
            
    # Query and display global leading indicators from memory database
    try:
        from backend.memory.memory_manager import VixanaMemoryManager
        manager = VixanaMemoryManager()
        indicators = manager.get_leading_indicators(window_size=20)
        print("\n======================================================================")
        print("GLOBAL LEADING INDICATORS REPORT (Rolling Last 20 Runs)")
        print("======================================================================")
        print(f"  - Pydantic Retries:  {indicators.get('avg_pydantic_retries', 0.0):.2f} average per run")
        print(f"  - Auditor Conflicts: {indicators.get('avg_auditor_conflicts', 0.0):.2f} average per run")
        print(f"  - Review Requests:   {indicators.get('review_rate', 0.0):.2f} average per run")
        print(f"  - Holdout Mismatches: {indicators.get('holdout_mismatch_rate', 0.0):.2f} average per run")
    except Exception as e:
        print(f"\n[WARNING] Could not retrieve leading indicators: {e}")

    print("\n======================================================================")
    if update_baseline:
        print("Baselines update complete.")
        return True
    elif all_passed:
        print("ALL REGRESSION TESTS PASSED.")
        return True
    else:
        print("REGRESSION SUITE DETECTED FAILURES.")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Vixana Agent-Plan Regression Suite")
    parser.add_argument("--update-baseline", action="store_true", help="Update the historical baseline snapshots.")
    parser.add_argument("--runs", type=int, default=3, help="Number of runs per dataset to establish/compare distributions.")
    parser.add_argument("--threshold", type=float, default=2.0, help="K standard deviation limit to flag anomalies.")
    args = parser.parse_args()
    
    success = run_suite(update_baseline=args.update_baseline, runs_per_dataset=args.runs, k=args.threshold)
    sys.exit(0 if success else 1)
