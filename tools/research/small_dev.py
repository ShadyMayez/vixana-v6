"""RESEARCH_ONLY small-data development check (owner report 2026-11-03: Iris, 40 training rows, V5.7 last on log
loss). The dev suite's classification datasets with the training rows of folds 0-1 cut to a seeded stratified
sample of 50 and 200 rows; the test rows stay whole, so every score uses hundreds of rows.

    python3 -m tools.research.small_dev --systems vixana_core_v5_7 vixana_core_v5_7_1@p1 --cpu-offset 2

Cell "fold" index: 0-1 = 50 rows (folds 0, 1), 2-3 = 200 rows (folds 0, 1). ``--sizes`` changes the cuts
(cell index = size position × 2 + fold) and ``--with-regression`` adds the regression datasets (random cut):

    python3 -m tools.research.small_dev --label small_dev_v2 --sizes 300 1500 --with-regression ...
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, run

SIZES, FOLDS, SEED = (50, 200), (0, 1), 20261103
CLASSIFICATION = [d for d, (metric, _) in DEV_DATASETS.items() if metric != "mae" and d != 41150]
REGRESSION = [d for d, (metric, _) in DEV_DATASETS.items() if metric == "mae"]


def _cut(y: list, tr: np.ndarray, size: int, seed: int) -> np.ndarray:
    """Stratified sample of ``size`` training rows with at least one row per class."""
    from sklearn.model_selection import train_test_split
    if size >= len(tr):
        return tr
    if not isinstance(y[0], str):  # regression: a seeded random cut
        return np.sort(np.random.default_rng(seed).choice(tr, size, replace=False))
    labels = np.asarray([str(y[i]) for i in tr])
    keep, _ = train_test_split(tr, train_size=size, stratify=labels, random_state=seed)
    missing = [c for c in set(labels) if c not in {str(y[i]) for i in keep}]
    extra = [tr[labels == c][0] for c in missing]
    return np.sort(np.concatenate([keep, np.asarray(extra, dtype=tr.dtype)]) if extra else keep)


def splits(data: dict, sizes: tuple[int, ...] = SIZES) -> list[tuple[np.ndarray, np.ndarray]]:
    base = folds(data)
    return [(_cut(data["targets"], base[f][0], size, SEED + f), base[f][1]) for size in sizes for f in FOLDS]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", nargs="+", required=True)
    ap.add_argument("--label", default="small_dev_v1")
    ap.add_argument("--datasets", nargs="+", type=int, default=CLASSIFICATION)
    ap.add_argument("--options", type=Path, default=REPO / "docs" / "research" / "small_dev_options.json")
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--cpu-offset", type=int, default=2)
    ap.add_argument("--memory-mb", type=int, default=4096)
    ap.add_argument("--time-limit", type=int, default=900)
    ap.add_argument("--sizes", nargs="+", type=int, default=list(SIZES))
    ap.add_argument("--with-regression", action="store_true")
    a = ap.parse_args()
    datasets = a.datasets + (REGRESSION if a.with_regression else [])
    run(a.systems, a.label, datasets, json.loads(a.options.read_text()), a.cpus, a.cpu_offset, a.memory_mb,
        a.time_limit, split_fn=lambda data: splits(data, tuple(a.sizes)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
