"""Forced cgroup-kill test of the cell runner (cpu_screen_v1 correction, reviewer item 3). Not a benchmark: one
design table (dev_12 mfeat-factors, fold 0), whose C3k cell was cap-killed in B1 after 15 s.

    python3.14 -m tools.research.forced_kill_test   # writes artifacts/research_runs/kill_test/result.json

Cases (all with the kill record on):
  A  C3k, 3.5 GiB, OOMPolicy=stop      -> the B1 setting: expect FAILED, kill found (journal), victim role reported
  B  C3k, 3.5 GiB, OOMPolicy=continue  -> if the victim is the lane worker, the core should finish without the lane
  C  C0, 700 MiB, OOMPolicy=continue   -> the main process is the victim: FAILED, kill from memory.events
  D  C0, 3.5 GiB, OOMPolicy=continue   -> no kill: oom_kill 0, PASS
"""

from __future__ import annotations

import json
import shutil

from tools.research import final_eval as fe
from tools.research import stacking_cycle

LABEL = "kill_test"
OPTIONS = fe.REPO / "docs/research/cpu_screen_v1_options.json"
CASES = [("A", "vixana_core_v5_7_1k", 3584, "stop"), ("B", "vixana_core_v5_7_1k", 3584, "continue"),
         ("C", "vixana_core_v5_7_1", 700, "continue"), ("D", "vixana_core_v5_7_1", 3584, "continue")]


def main() -> None:
    t = next(x for x in stacking_cycle.design_tasks() if x["did"] == 12)
    root = fe.REPO / "artifacts/research_runs" / LABEL
    out = {}
    for case, system, mb, policy in CASES:
        shutil.rmtree(root / "dev_12", ignore_errors=True)
        spec = {"label": LABEL, "kind": "corpus", "did": 12, "fold": 0, "dspec": t["dspec"], "system": system,
                "budget": 300, "memory_mb": mb, "time_limit": 1800, "cap_gib": mb / 1024, "options_file": str(OPTIONS),
                "bundle_extra": {}, "cpu_set": [1, 5], "kill_record": True, "oom_policy": policy, "min_disk_gb": 15.0}
        r = fe._one_cell(spec)["receipt"]
        so = r["system_output"] or {}
        w = so.get("ensemble_weights") or {}
        out[case] = {"system": system, "cap_mb": mb, "oom_policy": r["oom_policy"], "status": r["status"],
                     "score": (r["independent_score"] or {}).get("value"), "exit_code": r["resources"]["exit_code"],
                     "wall": round(r["resources"]["wall_seconds"], 1), "kill_record": r["cgroup_kill_record"],
                     "journal_kill": r["journal_kill"], "lane_weight": {k: v for k, v in w.items() if k.startswith("gpu~")},
                     "lane_notes": [n for n in so.get("notes", []) if "gpu" in str(n)][-4:]}
        print(case, json.dumps(out[case], default=str), flush=True)
        shutil.copytree(root / "dev_12", root / f"case_{case}", dirs_exist_ok=True)
    (root / "result.json").write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
