"""Development suite for architecture decisions — disjoint from the B0 benchmark tasks.

Design choices for Core variants are made here, never on B0 held-out folds. Data
come from the local OpenML parquet cache; folds are a seeded 5-fold (stratified
for classification) split of each dataset. Same isolation and independent scorer
as the benchmark.

    python3 -m tools.research.dev_suite --systems vixana_core vixana_core_v2 --label dev_v1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from tools.research.datasets import REPO
from tools.research.run_fold import COMPARATOR_NAMES, EXECUTION_CLASS, derive_slot_seed, environment, execute_isolated, score_output

CACHE = Path.home() / ".cache" / "openml" / "org" / "openml" / "www" / "datasets"
DEV_SEED_RULE = "vixana-dev/slot-seed/1"
FOLD_SEED = 20261029
# OpenML dataset id → (metric, positive class or None). None of these overlap the B0 tasks.
DEV_DATASETS: dict[int, tuple[str, str | None]] = {
    1464: ("roc_auc", "2"),    # blood-transfusion, 748 x 4
    1494: ("roc_auc", "2"),    # qsar-biodeg, 1055 x 41
    1067: ("roc_auc", "True"),  # kc1, 2109 x 21
    1489: ("roc_auc", "2"),    # phoneme, 5404 x 5
    23: ("log_loss", None),    # cmc, 1473 x 9 (mostly categorical)
    188: ("log_loss", None),   # eucalyptus, 736 x 19 (categorical + missing)
    1497: ("log_loss", None),  # wall-robot-navigation, 5456 x 24
    182: ("log_loss", None),   # satimage, 6430 x 36
    44957: ("mae", None),      # airfoil_self_noise, 1503 x 5
    44959: ("mae", None),      # concrete_compressive_strength, 1030 x 8
    46931: ("mae", None),      # healthcare_insurance_expenses, 1338 x 6 (categorical)
    44964: ("mae", None),      # superconductivity, 21263 x 81
    44979: ("mae", None),      # diamonds, 53940 x 9 (categorical)
    41150: ("roc_auc", "True"),  # MiniBooNE, 130064 x 50 — scaling probe
}


def load_dev(did: int, spec: tuple[str, str | None] | None = None) -> dict:
    desc = (CACHE / str(did) / "description.xml").read_text()
    name = re.search(r"<oml:name>(.*?)</oml:name>", desc).group(1)
    target = re.search(r"<oml:default_target_attribute>(.*?)</oml:default_target_attribute>", desc).group(1)
    path = CACHE / str(did) / f"dataset_{did}.pq"
    df = pd.read_parquet(path)
    ignore = re.findall(r"<oml:ignore_attribute>(.*?)</oml:ignore_attribute>", desc)
    row_id = re.findall(r"<oml:row_id_attribute>(.*?)</oml:row_id_attribute>", desc)
    df = df.drop(columns=[c for c in ignore + row_id if c in df.columns])
    y = df.pop(target)
    metric, positive = spec or DEV_DATASETS[did]
    y = y.astype(str) if metric != "mae" else y.astype(float)
    class_order = sorted(y.unique().tolist()) if metric != "mae" else []
    if positive is None and metric == "roc_auc" and len(class_order) == 2:
        positive = class_order[1]  # gen sets register no positive class; AUC is symmetric, keep column 1 (11-05 fix)
    if positive is not None:  # positive class in probability column 1
        class_order = [c for c in class_order if c != positive] + [positive]
    feats = {}
    for c in df.columns:
        col = df[c]
        key = re.sub(r"[^A-Za-z0-9_.-]", "_", str(c))
        key = key if key[:1].isalpha() else f"f_{key}"
        if isinstance(col.dtype, pd.CategoricalDtype) or col.dtype == object or col.dtype == bool:
            feats[key] = [None if pd.isna(v) else str(v) for v in col]
        else:
            feats[key] = [None if pd.isna(v) else float(v) for v in col.astype(float)]
    task_type = "REGRESSION" if metric == "mae" else ("BINARY" if len(class_order) == 2 else "MULTICLASS")
    return {"did": did, "name": name, "target": target, "features": feats, "targets": y.tolist(),
            "class_order": class_order, "positive": positive, "metric": metric, "task_type": task_type,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def folds(data: dict, k: int = 5) -> list[tuple[np.ndarray, np.ndarray]]:
    from sklearn.model_selection import KFold, StratifiedKFold
    n = len(data["targets"])
    if data["task_type"] == "REGRESSION":
        return list(KFold(k, shuffle=True, random_state=FOLD_SEED).split(np.zeros(n)))
    return list(StratifiedKFold(k, shuffle=True, random_state=FOLD_SEED).split(np.zeros(n), data["targets"]))


def run(systems: list[str], label: str, datasets: list[int], options: dict, cpus: int, cpu_offset: int,
        memory_mb: int, time_limit: int, specs: dict[int, tuple[str, str | None]] | None = None,
        k: int = 5, split_fn: Callable[[dict], list[tuple[np.ndarray, np.ndarray]]] | None = None) -> None:
    out_root = REPO / "artifacts" / "research_runs" / label
    for did in datasets:
        data = load_dev(did, (specs or {}).get(did))
        for f, (tr, te) in enumerate(split_fn(data) if split_fn else folds(data, k)):
            for system in systems:
                run_dir = out_root / f"dev_{did}" / f"fold{f}" / system
                if (run_dir / "receipt.json").exists():
                    continue
                run_dir.mkdir(parents=True, exist_ok=True)
                base = system.split("@")[0]
                seed = derive_slot_seed(DEV_SEED_RULE, did, COMPARATOR_NAMES.get(base, base.upper()), 0, f, 42)
                ids = [str(i) for i in range(len(data["targets"]))]
                bundle = {
                    "execution_class": EXECUTION_CLASS, "openml_task_id": did, "task_type": data["task_type"],
                    "target": data["target"], "metric_id": data["metric"], "class_order": data["class_order"],
                    "positive_class": data["positive"], "seed": seed, "threads": cpus,
                    "dataset_sha256": data["sha256"], "train_row_ids": [ids[i] for i in tr],
                    "eval_row_ids": [ids[i] for i in te],
                    "train_features": {c: [v[i] for i in tr] for c, v in data["features"].items()},
                    "train_targets": [data["targets"][i] for i in tr],
                    "eval_features": {c: [v[i] for i in te] for c, v in data["features"].items()},
                    "framework_budget_seconds": options.get("framework_budget"), "scratch_dir": str(run_dir),
                    **options.get(system, {}),
                }
                semantic = None
                if bundle.get("semantic_arm"):
                    from tools.research.semantic import proposals_for
                    kind = {"BINARY": "binary classification", "MULTICLASS": "multiclass classification",
                            "REGRESSION": "regression"}[data["task_type"]]
                    bundle["feature_proposals"], semantic = proposals_for(
                        bundle["semantic_arm"], dataset=data["name"], target=data["target"], task=kind,
                        train_features=bundle["train_features"], seed=seed,
                        cache_dir=REPO / "artifacts" / "research_llm_cache")
                ex = execute_isolated(bundle, system, run_dir, cpus=cpus, memory_mb=memory_mb, time_limit=time_limit,
                                      cpu_offset=cpu_offset)
                truth = [data["targets"][i] for i in te]
                scored, err = score_output(ex["output"], bundle["eval_row_ids"], truth, data["metric"],
                                           data["class_order"], data["positive"], run_dir)
                receipt = {"schema": "vixana.research.dev-cell-receipt/1", "execution_class": EXECUTION_CLASS,
                           "status": "PASS" if scored else ("TIMEOUT" if ex["timed_out"] else "FAILED"),
                           "task": {"name": f"dev_{did}", "dataset_id": did, "dataset_name": data["name"],
                                    "metric_id": data["metric"], "task_type": data["task_type"]},
                           "official_fold": {"fold": f}, "system": system, "seed": seed,
                           "bundle_options": options.get(system, {}), "independent_score": scored,
                           "score_error": err, "semantic": semantic, "resources": ex["resources"], "isolation": ex["isolation"],
                           "system_output": ex["output"], "stderr_tail": ex["stderr_tail"][-1500:],
                           "environment": environment()}
                (run_dir / "receipt.json").write_text(json.dumps(receipt, indent=2, default=str))
                print(f"dev_{did} fold{f} {system}: {receipt['status']} {scored['value'] if scored else err} "
                      f"{ex['resources']['wall_seconds']:.1f}s", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", nargs="+", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--datasets", nargs="+", type=int, default=list(DEV_DATASETS))
    ap.add_argument("--options", type=Path, help="JSON: {system: bundle_options, 'framework_budget': s}")
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--cpu-offset", type=int, default=6)
    ap.add_argument("--memory-mb", type=int, default=4096)
    ap.add_argument("--time-limit", type=int, default=900)
    a = ap.parse_args()
    options = json.loads(a.options.read_text()) if a.options else {}
    run(a.systems, a.label, a.datasets, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
