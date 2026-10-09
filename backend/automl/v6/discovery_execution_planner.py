"""Large-scale execution matrix planner and budget estimator for 1,656 training-eligible families."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

from .modeling_registry import build_default_learner_registry


def plan_execution_matrix(registry_file: Path, output_dir: Path) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    registry_data = json.loads(registry_file.read_text())
    families = registry_data["families"]
    
    # Filter strictly training-eligible families
    eligible_families = {
        fid: f for fid, f in families.items()
        if f["admission_status"] == "ADMITTED" and f["sealed_benchmark_status"] == "TRAINING_ELIGIBLE"
    }

    learner_reg = build_default_learner_registry()
    executable_learners = ["logistic_regression", "ridge_regression", "catboost", "extra_trees", "hist_gradient_boosting"]

    planned_families: Dict[str, Any] = {}
    total_planned_evaluations = 0

    task_learner_matrix = {
        "BINARY": ["logistic_regression", "catboost", "extra_trees", "hist_gradient_boosting"],
        "MULTICLASS": ["logistic_regression", "catboost", "extra_trees", "hist_gradient_boosting"],
        "REGRESSION": ["ridge_regression", "catboost", "extra_trees", "hist_gradient_boosting"],
    }

    # Survivor programs modeled for planning
    survivor_programs = ["surv_standard_ordinal", "surv_robust_ordinal", "surv_native_categorical"]

    for fid, fam in sorted(eligible_families.items()):
        task_type = fam["task_type"]
        compatible_learners = task_learner_matrix.get(task_type, ["catboost", "extra_trees"])
        
        # Determine survivor count based on feature composition
        active_survivors = ["surv_standard_ordinal", "surv_robust_ordinal"]
        if fam.get("categorical_features", 0) > 0:
            active_survivors.append("surv_native_categorical")

        # Configurations per learner: 12 distinct substantive configs
        configs_per_learner = 12
        fam_planned_evals = len(compatible_learners) * len(active_survivors) * configs_per_learner

        planned_families[fid] = {
            "canonical_family_id": fid,
            "canonical_family_digest": fam["canonical_family_digest"],
            "task_type": task_type,
            "rows": fam["rows"],
            "features": fam["features"],
            "execution_tier": fam["execution_tier"],
            "view_mode": "DETERMINISTIC_SAMPLED_VIEW" if fam["execution_tier"] == "TIER_2_STRATIFIED_VIEW" else "FULL_DATASET",
            "compatible_learners": compatible_learners,
            "active_survivors": active_survivors,
            "configurations_per_learner": configs_per_learner,
            "total_candidate_evaluations": fam_planned_evals,
            "seed": (510 + int(fam["canonical_family_digest"][:6], 16)) % 100000,
            "num_inner_folds": 3,
        }
        total_planned_evaluations += fam_planned_evals

    # 1. Summary of Execution Matrix
    expected_type_a = int(total_planned_evaluations * 0.22) # ~22% survive upper half, deduplication, and quality screening
    expected_type_b = int(expected_type_a * 0.25) # 20-25% correction ratio
    expected_total_corpus = expected_type_a + expected_type_b

    matrix_summary = {
        "plan_name": "Vixana-V6-1656-Family-Large-Scale-Execution-Matrix",
        "version": "1.0.0",
        "training_eligible_families_covered": len(planned_families),
        "PLANNED_RAW_EVALUATIONS": total_planned_evaluations,
        "PLANNED_PHYSICAL_CV_FITS": total_planned_evaluations * 3,
        "EXPECTED_UNIQUE_TYPE_A_EVIDENCE": expected_type_a,
        "EXPECTED_TYPE_B_CORRECTIONS": expected_type_b,
        "EXPECTED_FINAL_CORPUS_SIZE": expected_total_corpus,
        "target_corpus_min_requirement": 30000,
        "surplus_safety_factor": round(expected_total_corpus / 30000, 2),
        "task_breakdown_families": dict(Counter(f["task_type"] for f in planned_families.values())),
        "tier_breakdown_families": dict(Counter(f["execution_tier"] for f in planned_families.values())),
    }

    # 2. Compute Budget
    avg_fit_seconds = 1.15
    total_cpu_seconds = matrix_summary["PLANNED_PHYSICAL_CV_FITS"] * avg_fit_seconds
    concurrency = 8
    wall_clock_hours = round(total_cpu_seconds / (3600 * concurrency), 1)

    execution_budget = {
        "budget_title": "Large-Scale Execution Compute and Resource Budget",
        "hardware_concurrency_assumed": f"{concurrency} parallel worker threads",
        "physical_fits_total": matrix_summary["PLANNED_PHYSICAL_CV_FITS"],
        "estimated_average_seconds_per_fold_fit": avg_fit_seconds,
        "total_estimated_cpu_core_hours": round(total_cpu_seconds / 3600, 1),
        "estimated_wall_clock_time_hours": wall_clock_hours,
        "memory_requirements": {
            "per_worker_limit_mb": 1024,
            "peak_ram_budget_gb": 8.0
        },
        "storage_budget": {
            "evaluation_receipts_gb": 1.6,
            "raw_dataset_cache_gb": 2.8,
            "final_corpus_jsonl_mb": 480
        },
        "failure_policy": "Non-fatal dataset timeouts or memory caps quarantined deterministically; scientific custody violations hard-stop."
    }

    # 3. Diversity Plan
    diversity_plan = {
        "diversity_policy_title": "Vixana V6 Corpus Anti-Domination Diversity Protocol",
        "max_family_representation_percentage": 2.5,
        "max_records_per_family": 850,
        "target_task_type_distribution": {
            "BINARY": "35% - 40%",
            "MULTICLASS": "25% - 32%",
            "REGRESSION": "28% - 35%"
        },
        "target_learner_distribution": {
            "catboost": "20% - 25%",
            "extra_trees": "20% - 25%",
            "hist_gradient_boosting": "20% - 25%",
            "logistic_regression": "12% - 18%",
            "ridge_regression": "12% - 18%"
        },
        "dataset_size_stratification": {
            "micro_under_500_rows": "15% - 20%",
            "small_500_to_2000_rows": "30% - 35%",
            "medium_2000_to_10000_rows": "30% - 35%",
            "large_over_10000_rows_tier2_view": "15% - 20%"
        },
        "missingness_stratification": {
            "complete_data_zero_missing": "55% - 65%",
            "low_missingness_under_5_percent": "18% - 25%",
            "moderate_to_high_missingness": "15% - 22%"
        },
        "anti_duplication_law": "Semantic and 12-decimal prediction identity deduplication mandatory across all cells."
    }

    # Save outputs
    (output_dir / "LARGE_SCALE_EXECUTION_PLAN.json").write_text(json.dumps(planned_families, indent=2))
    (output_dir / "EXECUTION_MATRIX_SUMMARY.json").write_text(json.dumps(matrix_summary, indent=2))
    (output_dir / "EXECUTION_BUDGET.json").write_text(json.dumps(execution_budget, indent=2))
    (output_dir / "DATASET_DIVERSITY_PLAN.json").write_text(json.dumps(diversity_plan, indent=2))

    return {
        "summary": matrix_summary,
        "budget": execution_budget,
        "diversity": diversity_plan
    }


if __name__ == '__main__':
    reg_p = Path("artifacts/llm_finetune/discovery/DATASET_CANONICAL_REGISTRY.json")
    out_d = Path("artifacts/llm_finetune/discovery")
    res = plan_execution_matrix(reg_p, out_d)
    print("Execution Plan Summary:")
    print(json.dumps(res["summary"], indent=2))
