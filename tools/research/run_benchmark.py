"""Run a frozen benchmark protocol cell by cell; completed cells are skipped on resume.

    python3 -m tools.research.run_benchmark --protocol docs/research/b0_protocol.json \
        --tasks credit-g california_housing --systems vixana_core tuned_rf flaml autogluon
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.research.datasets import REPO
from tools.research.run_fold import run_cell


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", type=Path, required=True)
    ap.add_argument("--tasks", nargs="+", required=True)
    ap.add_argument("--systems", nargs="+", required=True)
    ap.add_argument("--folds", nargs="+", type=int, default=None)
    ap.add_argument("--cpu-offset", type=int, default=0)
    a = ap.parse_args()
    protocol = json.loads(a.protocol.read_bytes())
    label = protocol["label"]
    out_root = REPO / "artifacts" / "research_runs"
    for task in a.tasks:
        res = protocol["resources"][task]
        for fold in a.folds if a.folds is not None else protocol["folds"]:
            for system in a.systems:
                sysdef = protocol["systems"][system]
                # Identity of everything that determines this cell; resume skips only identical cells.
                cell = {"label": label, "task": task, "fold": fold, "resources": res, "system": sysdef,
                        "root_seed": protocol["root_seed"], "task_def": protocol["tasks"][task]}
                protocol_sha = hashlib.sha256(json.dumps(cell, sort_keys=True).encode()).hexdigest()
                receipt = out_root / label / task / f"fold{fold}" / system / "receipt.json"
                if receipt.exists() and json.loads(receipt.read_text()).get("protocol_sha256") == protocol_sha:
                    continue  # one attempt per cell; a recorded failure is not retried
                budget = res["framework_budget_seconds"] if sysdef.get("time_budgeted") else None
                r = run_cell(task, fold, system, cpus=res["cpus"], memory_mb=res["memory_mb"],
                             time_limit=res["wall_ceiling_seconds"], root_seed=protocol["root_seed"],
                             out_root=out_root, label=label, framework_budget=budget,
                             extra=sysdef.get("bundle_options"), cpu_offset=a.cpu_offset)
                r["protocol_sha256"] = protocol_sha
                receipt.write_text(json.dumps(r, indent=2, default=str))
                s = r["independent_score"]
                print(f"{task} fold{fold} {system}: {r['status']} "
                      f"{s['value'] if s else r['score_error'] or r['system_output'].get('error')} "
                      f"{r['resources']['wall_seconds']:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
