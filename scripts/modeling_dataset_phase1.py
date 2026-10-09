"""Phase-1 metadata design and bounded CPU cost smoke; never reads Phase-0 outcomes."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PHASE0 = ROOT / "artifacts/modeling_dataset_v2/phase0"
PHASE1 = ROOT / "artifacts/modeling_dataset_v2/phase1"
SEAL_SHA = "a84bfdbb4c75beadef4a1f87ca61999430068097f8f44810b7dd1bdbf0ab4b14"
DATA_ROOTS = (
    ROOT / "artifacts/llm_finetune/foundation_5_10b_full_preflight/datasets",
    ROOT / "artifacts/llm_finetune/foundation_5_10b_scout/datasets",
)
SEED = 61051
COUNTS = {"catboost": 60, "hist_gradient_boosting": 60, "extra_trees": 50,
          "logistic_regression": 40, "ridge_regression": 25}
PREP = "surv_standard_ordinal"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(doc: object) -> bytes:
    return (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def read(path: Path):
    return json.loads(path.read_text())


def write(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = encoded(doc)
    if path.exists() and path.read_bytes() != data:
        raise ValueError(f"Existing Phase-1 artifact differs: {path}")
    path.write_bytes(data)


def verify_phase0():
    if digest((PHASE0 / "PHASE0_SEAL_MANIFEST.json").read_bytes()) != SEAL_SHA:
        raise ValueError("Phase-0 authority seal changed")
    result = subprocess.run([sys.executable, str(ROOT / "scripts/modeling_dataset_phase0.py"),
                             "--validate", "--verify-sources"], cwd=ROOT,
                            capture_output=True, text=True, check=True)
    if read_text_json(result.stdout).get("validation_errors"):
        raise ValueError("Phase-0 source or seal validation failed")


def read_text_json(s: str):
    return json.loads(s.strip().splitlines()[-1])


def data_path(dataset_id: str):
    if not dataset_id.startswith("openml:"):
        return None
    for root in DATA_ROOTS:
        path = root / (dataset_id.partition(":")[2] + ".json")
        if path.is_file():
            return path
    return None


def pilot_manifest():
    registry = read(PHASE0 / "DATASET_REGISTRY.json")
    reserve = read(PHASE0 / "CONFIRMATORY_50_FAMILY_MANIFEST.json")
    reserve_clusters = {f["alias_cluster_id"] for f in reserve["families"]}
    dev_ids = set(registry["development_pool_representative_ids"])
    entries = []
    for rec in registry["datasets"]:
        did = rec["canonical_dataset_id"]
        path = data_path(did) if did in dev_ids else None
        if path is None:
            continue
        cluster = rec["alias_cluster_id"]
        if cluster in reserve_clusters:
            raise ValueError("PILOT_CONFIRMATORY_INTERSECTION:" + did)
        entries.append({"dataset_id": did, "alias_cluster_id": cluster,
                        "task_type": rec["task_type"], "target_column": rec["target_column"],
                        "rows_metadata": rec["rows"], "columns_metadata": rec["columns"],
                        "numeric_feature_count": rec["numeric_feature_count"],
                        "categorical_feature_count": rec["categorical_feature_count"],
                        "license_status": rec["license_status"],
                        "source": rec["source"], "domain": rec.get("domain"),
                        "local_data_path": str(path.relative_to(ROOT)),
                        "local_data_sha256": digest(path.read_bytes())})
    entries.sort(key=lambda x: x["dataset_id"])
    if len(entries) < 28 or len({x["alias_cluster_id"] for x in entries}) != len(entries):
        raise ValueError("Fewer than ~30 independent materialized development clusters")
    if len(entries) != 30:
        raise ValueError(f"Expected 30 currently materialized development clusters, got {len(entries)}")
    return {"schema_version": "1.0", "phase0_seal_sha256": SEAL_SHA,
            "selection_seed": SEED, "selection_rule": "All Phase-0 clean development representatives with existing local materialization in the two frozen preflight caches; sorted by canonical dataset ID. No outcome scores used.",
            "families": entries, "task_distribution": dict(sorted(Counter(x["task_type"] for x in entries).items())),
            "confirmatory_intersection": 0,
            "multiclass_constraint": "Only five materialized multiclass development clusters currently meet this selection rule."}


def radical_inverse(index: int, base: int):
    result = 0.0
    fraction = 1.0 / base
    while index:
        result += fraction * (index % base)
        index //= base
        fraction /= base
    return result


def value_at(param, fraction):
    from backend.automl.v6.modeling_programs import IntegerParameter, FloatParameter, CategoricalParameter
    if isinstance(param, CategoricalParameter):
        return param.allowed_values[min(len(param.allowed_values) - 1, int(fraction * len(param.allowed_values)))]
    if isinstance(param, IntegerParameter):
        choices = list(range(param.min_val, param.max_val + 1, param.step))
        if choices[-1] != param.max_val:
            choices.append(param.max_val)
        return choices[min(len(choices) - 1, int(fraction * len(choices)))]
    if isinstance(param, FloatParameter):
        if param.log_scale:
            return round(math.exp(math.log(param.min_val) + fraction * (math.log(param.max_val) - math.log(param.min_val))), 9)
        return round(param.min_val + fraction * (param.max_val - param.min_val), 9)
    raise TypeError(type(param))


def config_design(space, n: int):
    params = space.parameters
    proposals = [("DEFAULT", space.default_parameters()),
                 ("BOUNDARY_LOW", {p.name: value_at(p, 0.0) for p in params}),
                 ("BOUNDARY_HIGH", {p.name: value_at(p, 0.999999) for p in params}),
                 ("HAND_STRONG", {p.name: value_at(p, 0.32 if i % 2 == 0 else 0.68) for i, p in enumerate(params)}),
                 ("HAND_STRONG", {p.name: value_at(p, 0.68 if i % 2 == 0 else 0.32) for i, p in enumerate(params)})]
    seen = set()
    answer = []
    for index in range(1, n * 20 + 1):
        primes = (2, 3, 5, 7, 11, 13, 17)
        values = {p.name: value_at(p, radical_inverse(index + SEED, primes[j])) for j, p in enumerate(params)}
        proposals.append(("HALTON_SPACE_FILLING", values))
    for origin, values in proposals:
        validated = space.validate_parameters(values)
        key = digest(encoded(validated))
        if key not in seen:
            answer.append((origin, validated))
            seen.add(key)
            if len(answer) == n:
                return answer
    raise ValueError("Bounded Vixana parameter space exhausted")


def candidate_registry():
    from backend.automl.v6.modeling_registry import build_default_learner_registry
    from backend.automl.v6.modeling_compiler import ModelingCompatibilityCompiler
    from backend.automl.v6.modeling_programs import ModelingProgram
    from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
    registry = build_default_learner_registry()
    compiler = ModelingCompatibilityCompiler(registry)
    entries = []
    for learner, n in COUNTS.items():
        descriptor = registry.get(learner)
        space = registry.get_hyperparameter_space(learner)
        if not descriptor.is_runtime_capable:
            raise ValueError("Learner unavailable: " + learner)
        for origin, params in config_design(space, n):
            entries.append((learner, PREP, origin, params, descriptor, space))
    # Small explicit preprocessing sweep, tied to default/strong configurations.
    controls = [("catboost", "surv_robust_ordinal", 3), ("catboost", "surv_native_categorical", 2),
                ("hist_gradient_boosting", "surv_robust_ordinal", 3),
                ("hist_gradient_boosting", "surv_native_categorical", 2),
                ("extra_trees", "surv_robust_ordinal", 2),
                ("logistic_regression", "surv_robust_ordinal", 2),
                ("ridge_regression", "surv_robust_ordinal", 1)]
    for learner, prep, n in controls:
        descriptor = registry.get(learner)
        space = registry.get_hyperparameter_space(learner)
        for origin, params in config_design(space, n):
            entries.append((learner, prep, "PREPROCESSING_CONTROL_" + origin, params, descriptor, space))
    output = []
    for learner, prep, origin, params, desc, space in entries:
        tasks = [task.value for task in desc.supported_task_types]
        if prep == "surv_native_categorical" and learner not in {"catboost", "hist_gradient_boosting"}:
            raise ValueError("Illegal native categorical pairing")
        # Vixana's deterministic typed program and bounded space validate every
        # applicable task contract before any candidate reaches the executor.
        space.validate_parameters(params)
        candidate_id = "p1_" + digest(encoded([learner, prep, params]))[:18]
        for task in desc.supported_task_types:
            metric = "rmse" if task.value == "REGRESSION" else "roc_auc" if task.value == "BINARY" else "log_loss"
            program = ModelingProgram(program_id=candidate_id, learner_id=learner,
                                      preprocessing_program_digest="a" * 64,
                                      hyperparameters=params, seed=SEED, task_type=TaskType(task.value),
                                      metric_contract=metric)
            spec = TaskSpec(task_id="phase1_static_" + task.value, task_type=TaskType(task.value),
                            target_column="target", metric=MetricSpec(metric_id=metric,
                            direction=MetricDirection.MAXIMIZE if metric == "roc_auc" else MetricDirection.MINIMIZE,
                            objective_id=metric, reporting_name=metric),
                            class_labels=("0", "1") if task.value == "BINARY" else
                                         ("0", "1", "2") if task.value == "MULTICLASS" else ())
            compilation = compiler.compile_and_validate(program, None, spec)
            if not compilation.admitted:
                raise ValueError(f"Vixana compiler rejected {candidate_id}/{task.value}: {compilation.rejection_codes}")
        output.append({"candidate_id": candidate_id, "learner_id": learner,
                       "preprocessing_program_id": prep, "hyperparameters": params,
                       "applicable_tasks": tasks, "origin": origin,
                       "hyperparameter_space_digest": space.digest,
                       "learner_descriptor_digest": desc.digest, "validated": True})
    if len(output) != 250 or len({x["candidate_id"] for x in output}) != len(output):
        raise ValueError("Exploratory count/identity mismatch")
    return {"schema_version": "1.0", "generator_seed": SEED,
            "design": "Default, hand-designed, boundary, then deterministic Halton low-discrepancy configurations within Vixana bounded parameter spaces.",
            "phase0_seal_sha256": SEAL_SHA, "candidates": output,
            "counts": dict(sorted(Counter(x["learner_id"] for x in output if not x["origin"].startswith("PREPROCESSING_CONTROL")).items())),
            "preprocessing_controls": 15}


def build():
    verify_phase0()
    import psutil
    info = {"logical_cpus": os.cpu_count(), "physical_cores": psutil.cpu_count(logical=False),
            "available_ram_bytes": psutil.virtual_memory().available,
            "worker_count": 1, "threads_per_worker": 1,
            "candidate_timeout_seconds": 120, "full_pilot_max_core_hours": 8,
            "python": platform.python_version(), "repository_commit_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "packages": {p: importlib.metadata.version(p) for p in ("scikit-learn", "catboost", "numpy", "pandas", "psutil")},
            "cuda_visible_devices": "", "candidate_seed": SEED, "family_selection_seed": SEED, "cv_seed": SEED}
    write(PHASE1 / "PHASE1_PILOT_FAMILY_MANIFEST.json", pilot_manifest())
    write(PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json", candidate_registry())
    write(PHASE1 / "PHASE1_RESOURCE_LIMITS.json", info)


def smoke():
    verify_phase0()
    import numpy as np
    import pandas as pd
    import psutil
    from sklearn.model_selection import KFold, StratifiedKFold
    from backend.automl.v6.candidate_timeout_executor import CandidateTimeoutExecutor, preprocess_features
    pilot = read(PHASE1 / "PHASE1_PILOT_FAMILY_MANIFEST.json")
    registry = read(PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json")
    by_id = {x["dataset_id"]: x for x in pilot["families"]}
    # Metadata-only smoke sizes: small regression, medium multiclass, expensive binary.
    smoke_ids = ("openml:42370", "openml:46959", "openml:46910")
    selected = []
    report_rows = []
    total_seconds = 0.0
    peak_rss = 0
    for did in smoke_ids:
        family = by_id[did]
        path = ROOT / family["local_data_path"]
        if digest(path.read_bytes()) != family["local_data_sha256"]:
            raise ValueError("Development materialization changed: " + did)
        payload = read(path)
        task = family["task_type"]
        if payload["task_type"] != task:
            raise ValueError("Task mismatch: " + did)
        frame = pd.DataFrame(payload["data"])
        targets = np.asarray(payload["targets"])
        if len(frame) != len(targets):
            raise ValueError("Feature/target row mismatch: " + did)
        if task == "REGRESSION":
            splitter = KFold(n_splits=5, shuffle=True, random_state=SEED)
            splits = [(a.tolist(), b.tolist()) for a, b in splitter.split(frame)]
            metric = "rmse"
        else:
            if min(Counter(map(str, targets)).values()) < 5:
                raise ValueError("Insufficient class count for five folds: " + did)
            splitter = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
            splits = [(a.tolist(), b.tolist()) for a, b in splitter.split(frame, targets)]
            metric = "roc_auc" if task == "BINARY" else "log_loss"
        fold_doc = {"family_id": family["alias_cluster_id"], "dataset_id": did,
                    "source_sha256": family["local_data_sha256"], "seed": SEED,
                    "metric": metric, "row_count": len(targets),
                    "folds": [{"train": a, "validation": b} for a, b in splits]}
        fold_doc["split_sha256"] = digest(encoded(fold_doc))
        write(PHASE1 / "smoke_splits" / (did.replace(":", "_") + ".json"), fold_doc)
        learners = ("ridge_regression", "extra_trees", "catboost", "hist_gradient_boosting") if task == "REGRESSION" else ("logistic_regression", "extra_trees", "catboost", "hist_gradient_boosting")
        for learner in learners:
            cand = next(x for x in registry["candidates"] if x["learner_id"] == learner and x["origin"] == "DEFAULT")
            if task not in cand["applicable_tasks"] or not cand["validated"]:
                raise ValueError("Invalid smoke candidate")
            prep_started = time.monotonic()
            preprocess_features(frame.iloc[splits[0][0]], frame.iloc[splits[0][1]], PREP)
            prep_seconds = time.monotonic() - prep_started
            before = psutil.Process().memory_info().rss
            score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
                frame, targets, [(np.asarray(a), np.asarray(b)) for a, b in splits],
                {"learner_id": learner, "preprocessing_program_id": PREP,
                 "hyperparameters": cand["hyperparameters"], "deterministic_seed": SEED},
                task, metric, timeout_seconds=120, thread_limit=1)
            peak_rss = max(peak_rss, before, psutil.Process().memory_info().rss)
            total_seconds += elapsed
            row = {"dataset_id": did, "family_id": family["alias_cluster_id"],
                   "candidate_id": cand["candidate_id"], "learner_id": learner,
                   "status": receipt.status, "reason": receipt.error_message,
                   "elapsed_seconds": round(elapsed, 3), "preprocessing_sample_first_fold_seconds": round(prep_seconds, 3),
                   "folds_started": receipt.folds_started, "folds_completed": receipt.folds_completed,
                   "mean_fold_wall_seconds_estimate": round(elapsed / 5, 3),
                   "original_metric": score if receipt.status == "COMPLETED" else None,
                   "canonical_loss": (-score if metric == "roc_auc" else score) if receipt.status == "COMPLETED" else None,
                   "metric": metric, "fold_split_sha256": fold_doc["split_sha256"]}
            report_rows.append(row)
            print(json.dumps(row, sort_keys=True), flush=True)
        selected.append(fold_doc)
    # This estimate is a lower bound if larger configurations and all large pilot
    # families cost more than the default smoke. Stop when even this is unsafe.
    observed_eval_mean = total_seconds / len(report_rows)
    projected = observed_eval_mean * 250 * len(pilot["families"])
    limit_seconds = 8 * 3600  # one worker, one thread: eight core-hours
    # Defaults under-sample large legal iteration/tree/depth settings. Require
    # a twofold margin before committing to the multi-hour full study.
    healthy = 2 * projected <= limit_seconds and all(x["status"] == "COMPLETED" for x in report_rows)
    report = {"status": "HEALTHY" if healthy else "STOP_PROJECTED_COMPUTE_UNREASONABLE",
              "phase0_seal_sha256": SEAL_SHA, "families": list(smoke_ids), "evaluations": report_rows,
              "complete_oof_evaluations": sum(x["status"] == "COMPLETED" for x in report_rows),
              "physical_fits_started": sum(x["folds_started"] for x in report_rows),
              "physical_fits_completed": sum(x["folds_completed"] for x in report_rows),
              "failures": sum(x["status"] not in {"COMPLETED", "TIMEOUT_EXCEEDED"} for x in report_rows),
              "timeouts": sum(x["status"] == "TIMEOUT_EXCEEDED" for x in report_rows),
              "total_cpu_wall_seconds": round(total_seconds, 3),
              "projected_full_pilot_wall_seconds": round(projected),
              "guarded_projection_seconds": round(2 * projected),
              "projection_safety_factor": 2,
              "projection_method": "12 default candidates on three metadata-selected size/task strata; mean elapsed times 250 candidates x 30 families. Lower bound for heavier exploratory configurations.",
              "safe_full_pilot_limit_seconds": limit_seconds, "worker_count": 1,
              "threads_per_worker": 1, "observed_parent_rss_bytes_lower_bound": peak_rss,
              "peak_memory_note": "Parent RSS sampled before/after each fit; child peak not measured by this receipt.",
              "next_action": "FULL_PILOT_ALLOWED" if healthy else "STOP_AND_REVIEW_REDUCED_SAFE_PLAN"}
    write(PHASE1 / "PHASE1_COST_SMOKE_REPORT.json", report)
    return report


def reassess_existing_smoke():
    """Apply the declared guard to completed receipts without any repeat fits."""
    verify_phase0()
    path = PHASE1 / "PHASE1_COST_SMOKE_REPORT.json"
    report = read(path)
    preliminary = PHASE1 / "PHASE1_COST_SMOKE_PRELIMINARY.json"
    if not preliminary.exists():
        preliminary.write_bytes(path.read_bytes())
    pilot = read(PHASE1 / "PHASE1_PILOT_FAMILY_MANIFEST.json")
    candidates = read(PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json")["candidates"]
    by_id = {x["dataset_id"]: x for x in pilot["families"]}
    rates = {(row["learner_id"], by_id[row["dataset_id"]]["task_type"]): row["elapsed_seconds"]
             for row in report["evaluations"]}
    applicable = [(cand, family) for cand in candidates for family in pilot["families"]
                  if family["task_type"] in cand["applicable_tasks"]]
    weighted_seconds = sum(rates[(cand["learner_id"], family["task_type"])]
                           for cand, family in applicable)
    report["smoke_source_vs_materialized_rows"] = {
        did: {"source_metadata_rows": by_id[did]["rows_metadata"],
              "materialized_rows": read(PHASE1 / "smoke_splits" / (did.replace(":", "_") + ".json"))["row_count"]}
        for did in report["families"]}
    report["projection_safety_factor"] = 2
    report["task_applicable_evaluation_pairs"] = len(applicable)
    report["task_weighted_default_projection_seconds"] = round(weighted_seconds)
    report["guarded_projection_seconds"] = round(2 * weighted_seconds)
    report["projection_method"] = "Per-learner, per-task default smoke elapsed time applied to all task-compatible pilot-family/candidate pairs; no outcomes influence scheduling. High-cost legal configurations remain unsampled."
    report["status"] = "STOP_PROJECTED_COMPUTE_UNREASONABLE"
    report["next_action"] = "STOP_AND_REVIEW_REDUCED_SAFE_PLAN"
    report["stop_reason"] = "The task-weighted default projection plus a twofold guard exceeds the eight-core-hour limit; legal exploratory configurations reach up to three times default iterations/tree counts. The largest smoke source was capped from 45,211 to 2,000 rows."
    report["reduced_safe_plan"] = {
        "proposal_only": True, "families": 30, "exploratory_candidates_target": 80,
        "candidate_allocation": {"catboost": 20, "hist_gradient_boosting": 20,
                                 "extra_trees": 16, "logistic_regression": 10,
                                 "ridge_regression": 6, "preprocessing_controls": 8},
        "estimated_default_lower_bound_core_hours": round(weighted_seconds / 3600 * 80 / 250, 2),
        "guarded_core_hours": round(2 * weighted_seconds / 3600 * 80 / 250, 2),
        "execution_conditions": "New versioned design and cost smoke across low/default/high configurations, strict per-family shared five-fold manifest, 2,000-row cap policy, compiler admission before every fit, at most one CPU worker, 120-second candidate timeout, cumulative eight-core-hour hard stop."
    }
    path.write_bytes(encoded(report))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "smoke", "reassess"))
    args = parser.parse_args()
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    if args.action == "build":
        build()
    elif args.action == "smoke":
        report = smoke()
        print(json.dumps({k: report[k] for k in ("status", "complete_oof_evaluations", "projected_full_pilot_wall_seconds", "next_action")}, sort_keys=True))
    else:
        report = reassess_existing_smoke()
        print(json.dumps({k: report[k] for k in ("status", "complete_oof_evaluations", "projected_full_pilot_wall_seconds", "guarded_projection_seconds", "next_action")}, sort_keys=True))


if __name__ == "__main__":
    main()
