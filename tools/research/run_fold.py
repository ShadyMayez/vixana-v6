"""Run one (task, official fold, system) cell as a RESEARCH_ONLY experiment.

The parent is the held-out custodian: it loads the verified dataset and official
fold, writes a bundle with outer-train rows and *unlabeled* outer-eval features,
launches the system in an isolated child (cgroup memory ceiling with swap off,
CPU affinity, private network namespace, wall deadline), then scores the saved
predictions with the independent scorer. This path never touches Gate 6
production authority and its outputs do not qualify the production runtime.

Example:
    python3 -m tools.research.run_fold --task credit-g --fold 0 --system vixana_core
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import platform
import resource
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from tools.research.datasets import REPO, TASKS, load_dataset, load_fold, sha256_file
from tools.research.independent_scorer import score

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
COMPARATOR_NAMES = {"vixana_core": "VIXANA_CORE", "tuned_rf": "TUNED_RANDOM_FOREST", "flaml": "FLAML",
                    "autogluon": "AUTOGLUON", "autogluon163": "AUTOGLUON", "vixana_core_v2": "VIXANA_CORE_V2",
                    "vixana_core_v3": "VIXANA_CORE_V3", "vixana_core_v4": "VIXANA_CORE_V4",
                    "vixana_core_v5": "VIXANA_CORE_V5",
                    # V5.1 shares V5's slot seeds so its ablations pair with the V5 receipts
                    "vixana_core_v5_1": "VIXANA_CORE_V5", "vixana_core_v5_2": "VIXANA_CORE_V5", "vixana_core_v5_3": "VIXANA_CORE_V5", "vixana_core_v5_4": "VIXANA_CORE_V5", "vixana_core_v5_5": "VIXANA_CORE_V5", "vixana_core_v5_5_1": "VIXANA_CORE_V5", "vixana_core_v5_6": "VIXANA_CORE_V5",
                    "flaml270": "FLAML", "flaml280": "FLAML", "h2o": "H2O_AUTOML", "lightautoml": "LIGHTAUTOML", "mljar": "MLJAR",
                    # G1 pairs with V5.7: same slot seeds, so G1 vs V5.7 compares like with like
                    "vixana_g1": "VIXANA_CORE_V5_7", "vixana_core_v5_7_1": "VIXANA_CORE_V5_7", "vixana_core_v5_7_2": "VIXANA_CORE_V5_7", "vixana_core_v5_7_3": "VIXANA_CORE_V5_7", "vixana_core_v5_7_4": "VIXANA_CORE_V5_7", "vixana_core_v5_7_5": "VIXANA_CORE_V5_7", "vixana_core_v5_7_6": "VIXANA_CORE_V5_7", "vixana_core_v5_8": "VIXANA_CORE_V5_7", "vixana_t12": "VIXANA_CORE_V5_7", "vixana_g1_1": "VIXANA_CORE_V5_7", "vixana_g1_2": "VIXANA_CORE_V5_7", "vixana_core_v5_7_1k": "VIXANA_CORE_V5_7", "vixana_g1_3": "VIXANA_CORE_V5_7", "autogluon163gpu": "AUTOGLUON",
                    "vixana_next_g": "VIXANA_CORE_V5_7", "vixana_next_cpu": "VIXANA_CORE_V5_7",  # compressed cycle: frozen arms' slot seeds
                    **{s_: "VIXANA_CORE_V5_7" for s_ in ("vixana_stack_r", "vixana_stack_l", "vixana_stack_la",
                                                         "vixana_stack_cpu2", "vixana_stack_g2")},  # stacking cycle
                    "vixana_fill_cpu": "VIXANA_CORE_V5_7",
                    **{k: "VIXANA_CORE_V5_7" for k in ("v6_0_cpu_on", "v6_0_cpu_off", "v6_0_gpu_on", "v6_0_gpu_off",
                                                        "v6_0_gpu_prior")},  # V6.0: the frozen arms' slot seeds  # budget_fill_v1: frozen V5.7.1's slot seeds
                    "vixana_agents_v5": "VIXANA_AGENTS_V5"}  # v5_agents_v1: own slot seeds (both arms share them)
INTERPRETERS = {"autogluon": REPO / "artifacts" / "venvs" / "autogluon" / "bin" / "python",
                "autogluon163": REPO / "artifacts" / "venvs" / "autogluon163" / "bin" / "python",
                **{s: REPO / "artifacts" / "venvs" / s / "bin" / "python" for s in ("flaml270", "flaml280", "h2o", "lightautoml", "mljar")},
                "vixana_g1": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",
                "vixana_g1_1": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",
                "vixana_g1_2": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",
                "vixana_core_v5_7_1k": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",
                "vixana_next_g": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",  # compressed cycle
                "vixana_stack_g2": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",  # stacking cycle
                "vixana_g1_3": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python",
                "autogluon163gpu": REPO / "artifacts" / "venvs" / "autogluon163gpu" / "bin" / "python",
                "kumo_only": REPO / "artifacts" / "venvs" / "gpu" / "bin" / "python"}  # v2_fair_v1
# H2O talks to its own JVM over loopback: root-mapped namespace so lo can be brought up (still no outside network).
# V6.0 (vixana_core_v6_0_spec.md §6 step 1): the fresh lock-built venvs; the frozen arms' seeds (VIXANA_CORE_V5_7)
INTERPRETERS.update({**{k: REPO / "artifacts" / "venvs" / "v6cpu" / "bin" / "python" for k in ("v6_0_cpu_on", "v6_0_cpu_off")},
                     **{k: REPO / "artifacts" / "venvs" / "v6gpu" / "bin" / "python"
                        for k in ("v6_0_gpu_on", "v6_0_gpu_off", "v6_0_gpu_prior")}})
NEEDS_LOOPBACK = {"h2o"}
# v5_agents_v1: the V5 multi-agent pipeline reaches the host Ollama service through pasta, which forwards loopback port
# 11434 only (no other network).
NEEDS_OLLAMA = {"vixana_agents_v5"}
OLLAMA_NS = ["pasta", "--quiet", "-t", "none", "-u", "none", "-U", "none", "-T", "11434", "--"]
CREDIT_G_SEED_RULE = "vixana-b0/credit-g-slot-seed/1"
GENERIC_SEED_RULE = "vixana-b0/slot-seed/1"
SOURCE_FILES = (
    "backend/automl/v6/research_core.py", "backend/automl/v6/research_core_v2.py", "backend/automl/v6/research_core_v3.py", "backend/automl/v6/research_core_v4.py", "backend/automl/v6/research_core_v5.py", "backend/automl/v6/research_core_v5_1.py", "backend/automl/v6/research_core_v5_2.py", "backend/automl/v6/research_core_v5_3.py", "backend/automl/v6/research_core_v5_4.py", "backend/automl/v6/research_core_v5_5.py", "backend/automl/v6/research_core_v5_5_1.py", "backend/automl/v6/research_core_v5_6.py", "backend/automl/v6/research_prep_v5_6.py",
    "backend/automl/v6/v6_mainline.py", "backend/automl/v6/learner_adapters.py",
    "backend/automl/v6/v6_deterministic_feature_search.py", "backend/automl/v6/v6_mainline_selection.py",
    "tools/research/systems.py", "tools/research/child.py", "tools/research/run_fold.py",
    "tools/research/datasets.py", "tools/research/independent_scorer.py", "tools/research/portfolio.py",
)


def derive_slot_seed(rule: str, task_id: int, comparator: str, repeat: int, fold: int, root_seed: int) -> int:
    payload = json.dumps([rule, task_id, comparator, repeat, fold, root_seed], separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(payload.encode("ascii")).digest()[:4], "big")


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return ""


def _versions() -> dict[str, str]:
    out = {"python": platform.python_version()}
    for mod in ("numpy", "scipy", "sklearn", "pandas", "catboost", "lightgbm", "xgboost", "flaml"):
        try:
            out[mod] = __import__(mod).__version__
        except Exception:
            out[mod] = "unavailable"
    return out


def environment() -> dict:
    return {"versions": _versions(), "platform": platform.platform(), "git_head": _git("rev-parse", "HEAD"),
            "git_dirty_paths": len(_git("status", "--porcelain").splitlines()),
            "source_sha256": {f: sha256_file(REPO / f) for f in SOURCE_FILES if (REPO / f).exists()}}


def execute_isolated(bundle: dict, system: str, run_dir: Path, *, cpus: int, memory_mb: int, time_limit: int,
                     cpu_offset: int = 0, network_isolation: bool = True) -> dict:
    """Run ``system`` on a label-free bundle in an isolated child; return output + resource evidence."""
    if "eval_targets" in bundle:
        raise RuntimeError("held-out targets must not be written into a child bundle")
    base_system = system.split("@")[0]
    bundle_path = run_dir / "input_bundle.pkl"
    with bundle_path.open("wb") as fh:
        pickle.dump(bundle, fh, protocol=pickle.HIGHEST_PROTOCOL)
    bundle_sha = sha256_file(bundle_path)
    child_out = run_dir / "child_output.json"
    child_out.unlink(missing_ok=True)
    cpu_set = sorted(os.sched_getaffinity(0))[cpu_offset:cpu_offset + cpus]
    if len(cpu_set) != cpus:
        raise RuntimeError("requested CPU range is not available")
    env = {**os.environ, "OMP_NUM_THREADS": str(cpus), "OPENBLAS_NUM_THREADS": str(cpus), "MKL_NUM_THREADS": str(cpus),
           "PYTHONHASHSEED": "0", "PYTHONPATH": str(REPO), "VIXANA_EXECUTION_CLASS": EXECUTION_CLASS}
    cmd = [str(INTERPRETERS.get(base_system, sys.executable)), "-m", "tools.research.child", base_system,
           str(bundle_path), str(child_out)]
    if network_isolation and base_system in NEEDS_LOOPBACK:
        cmd = ["unshare", "--net", "--map-root-user", "sh", "-c", 'ip link set lo up && exec "$@"', "sh", *cmd]
    elif network_isolation:
        cmd = ["unshare", "--net", "--map-current-user", *cmd]
    # cgroup v2 user scope: RSS ceiling with swap disabled (RLIMIT_AS wrongly caps virtual memory).
    cmd = ["systemd-run", "--user", "--scope", "--quiet", "-p", f"MemoryMax={memory_mb}M", "-p", "MemorySwapMax=0",
           "-p", "TasksMax=1024", "--", *cmd]

    def limit() -> None:
        os.sched_setaffinity(0, cpu_set)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.perf_counter()
    timed_out = False
    try:
        proc = subprocess.run(cmd, cwd=REPO, env=env, preexec_fn=limit, capture_output=True, text=True,
                              timeout=time_limit)
        exit_code, stderr_tail = proc.returncode, proc.stderr[-4000:]
    except subprocess.TimeoutExpired as exc:
        timed_out, exit_code = True, None
        stderr_tail = (exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or ""))[-4000:]
    wall = time.perf_counter() - t0
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    bundle_path.unlink(missing_ok=True)  # derived copy of source data; identity kept via bundle_sha
    output = json.loads(child_out.read_text()) if child_out.exists() else {"child_status": "NO_OUTPUT"}
    return {
        "output": output, "bundle_sha256": bundle_sha, "stderr_tail": stderr_tail, "timed_out": timed_out,
        "isolation": {"network_namespace": network_isolation, "uid": os.getuid(), "cpu_affinity": cpu_set,
                      "cgroup_memory_max_mb": memory_mb, "cgroup_swap_max": 0, "wall_deadline_seconds": time_limit},
        "resources": {"wall_seconds": wall, "child_user_cpu_seconds": after.ru_utime - before.ru_utime,
                      "child_sys_cpu_seconds": after.ru_stime - before.ru_stime,
                      "child_peak_rss_bytes": output.get("child_peak_rss_bytes"), "timed_out": timed_out,
                      "exit_code": exit_code},
    }


def score_output(output: dict, eval_row_ids: list[str], eval_truth: list, metric_id: str, class_order: list[str],
                 positive_class: str | None, run_dir: Path) -> tuple[dict | None, str | None]:
    preds = output.pop("predictions", None)
    if preds is None:
        return None, None
    (run_dir / "predictions.json").write_text(json.dumps(
        {"row_ids": eval_row_ids, "class_order": class_order, "predictions": preds}))
    if list(output.get("eval_row_ids", eval_row_ids)) != list(eval_row_ids):
        return None, "prediction row IDs differ from the held-out fold"
    try:
        return score(metric_id, eval_truth, preds, class_order, positive_class), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def run_cell(task_name: str, fold: int, system: str, *, cpus: int, memory_mb: int, time_limit: int,
             root_seed: int, out_root: Path, label: str, network_isolation: bool = True,
             framework_budget: int | None = None, extra: dict | None = None, cpu_offset: int = 0) -> dict:
    task = TASKS[task_name]
    base_system = system.split("@")[0]  # "vixana_core_v2@variant" keeps the base system's seed lineage
    comparator = COMPARATOR_NAMES.get(base_system, base_system.upper())
    rule = CREDIT_G_SEED_RULE if task_name == "credit-g" else GENERIC_SEED_RULE
    seed = derive_slot_seed(rule, task.openml_task_id, comparator, 0, fold, root_seed)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_root / label / task_name / f"fold{fold}" / system
    run_dir.mkdir(parents=True, exist_ok=True)

    features, targets, class_order, data_ev = load_dataset(task)
    train_ids, test_ids, fold_ev = load_fold(task, fold)
    if data_ev["row_count"] != len(train_ids) + len(test_ids):
        raise RuntimeError("dataset rows do not correspond to the official fold row population")
    if task.positive_class is not None and class_order[1] != task.positive_class:
        raise RuntimeError("positive class must be probability column 1 of the source class order")
    tr = [int(r) for r in train_ids]
    te = [int(r) for r in test_ids]
    bundle = {
        "execution_class": EXECUTION_CLASS, "openml_task_id": task.openml_task_id, "task_type": task.task_type,
        "target": task.target, "metric_id": task.metric_id, "class_order": class_order, "seed": seed,
        "positive_class": task.positive_class, "threads": cpus, "time_limit": time_limit, "memory_mb": memory_mb,
        "dataset_sha256": data_ev["dataset_sha256"], "train_row_ids": train_ids, "eval_row_ids": test_ids,
        "train_features": {c: [v[i] for i in tr] for c, v in features.items()},
        "train_targets": [targets[i] for i in tr],
        "eval_features": {c: [v[i] for i in te] for c, v in features.items()},
        "framework_budget_seconds": framework_budget, "scratch_dir": str(run_dir), **(extra or {}),
    }
    eval_truth = [targets[i] for i in te]  # stays with the parent custodian
    del features
    semantic = None
    if bundle.get("semantic_arm"):  # metadata-only LLM call happens here, outside the offline child
        from tools.research.semantic import proposals_for
        task_kind = {"BINARY": "binary classification", "MULTICLASS": "multiclass classification",
                     "REGRESSION": "regression"}[task.task_type]
        bundle["feature_proposals"], semantic = proposals_for(
            bundle["semantic_arm"], dataset=task.name, target=task.target, task=task_kind,
            train_features=bundle["train_features"], seed=seed, cache_dir=REPO / "artifacts" / "research_llm_cache")
    ex = execute_isolated(bundle, system, run_dir, cpus=cpus, memory_mb=memory_mb, time_limit=time_limit,
                          cpu_offset=cpu_offset, network_isolation=network_isolation)
    del bundle
    output = ex["output"]
    scored, score_error = score_output(output, test_ids, eval_truth, task.metric_id, class_order,
                                       task.positive_class, run_dir)
    status = ("PASS" if scored is not None else "FAILED") if not ex["timed_out"] else "TIMEOUT"
    receipt = {
        "schema": "vixana.research.fold-cell-receipt/1", "execution_class": EXECUTION_CLASS,
        "production_gate6_qualified": False, "status": status, "label": label, "started_utc": stamp,
        "task": {"name": task_name, "openml_task_id": task.openml_task_id, "dataset_id": task.dataset_id,
                 "dataset_version": task.dataset_version, "target": task.target, "task_type": task.task_type,
                 "metric_id": task.metric_id, "class_order": class_order, "positive_class": task.positive_class},
        "system": system, "comparator": comparator, "framework_budget_seconds": framework_budget,
        "bundle_options": extra or {},
        "seed_lineage": {"rule": rule, "root_seed": root_seed, "repeat": 0, "fold": fold, "derived_slot_seed": seed},
        "dataset": data_ev, "official_fold": fold_ev, "input_bundle_sha256": ex["bundle_sha256"],
        "isolation": ex["isolation"], "resources": ex["resources"],
        "independent_score": scored, "score_error": score_error, "semantic": semantic,
        "system_output": output, "stderr_tail": ex["stderr_tail"] if status != "PASS" else ex["stderr_tail"][-800:],
        "environment": environment(),
    }
    (run_dir / "receipt.json").write_text(json.dumps(receipt, indent=2, default=str))
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--task", required=True, choices=sorted(TASKS))
    ap.add_argument("--fold", type=int, required=True)
    ap.add_argument("--system", required=True)
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--memory-mb", type=int, default=4096)
    ap.add_argument("--time-limit", type=int, default=300)
    ap.add_argument("--root-seed", type=int, default=42)
    ap.add_argument("--label", default="adhoc")
    ap.add_argument("--framework-budget", type=int, default=None)
    ap.add_argument("--cpu-offset", type=int, default=0)
    ap.add_argument("--out-root", type=Path, default=REPO / "artifacts" / "research_runs")
    a = ap.parse_args()
    r = run_cell(a.task, a.fold, a.system, cpus=a.cpus, memory_mb=a.memory_mb, time_limit=a.time_limit,
                 root_seed=a.root_seed, out_root=a.out_root, label=a.label, framework_budget=a.framework_budget,
                 cpu_offset=a.cpu_offset)
    s = r["independent_score"]
    print(json.dumps({"status": r["status"], "score": s, "wall_seconds": round(r["resources"]["wall_seconds"], 2),
                      "peak_rss_mb": (r["resources"]["child_peak_rss_bytes"] or 0) / 2**20,
                      "system_status": r["system_output"].get("status"),
                      "finalist": r["system_output"].get("finalist"), "error": r["system_output"].get("error"),
                      "score_error": r["score_error"]}, indent=2))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
