"""RESEARCH_ONLY G1 development ablation (``docs/research/gpu_tier_g1_plan.md`` M2) on the dev suite (seen data).

The dev suite's first ``--folds`` folds per dataset; arms from ``docs/research/g1_dev_options.json``. Arms that use
the GPU must run one at a time (one GPU), so run them in one process; the GPU-free ``@off`` arm can run alongside
on other CPUs.

    python3 -m tools.research.g1_dev --systems vixana_g1@full --label g1_dev_v1 --cpu-offset 0 --memory-mb 8192
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, run

SCALING_PROBE = 41150  # MiniBooNE: left out of the ablation (130k rows; one cell would take most of the GPU time)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", nargs="+", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--folds", type=int, default=2)
    ap.add_argument("--datasets", nargs="+", type=int, default=[d for d in DEV_DATASETS if d != SCALING_PROBE])
    ap.add_argument("--options", type=Path, default=REPO / "docs" / "research" / "g1_dev_options.json")
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--cpu-offset", type=int, default=0)
    ap.add_argument("--memory-mb", type=int, default=8192)
    ap.add_argument("--time-limit", type=int, default=900)
    a = ap.parse_args()
    options = json.loads(a.options.read_text())
    run(a.systems, a.label, a.datasets, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit,
        split_fn=lambda data: folds(data)[: a.folds])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
