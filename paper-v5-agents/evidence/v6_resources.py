"""Wall time and cgroup memory peak of the frozen V6 engines from the existing v2 receipts (300 s, 90 cells each) and
the v2_budget_3600 receipts (1 h, 10 cells each). Uses the receipt reader of the withdrawn v5_agents_v1 analysis
(receipts_lib.py, a copy), which reproduces the V6 paper's G-final vs V5.7.1 row.

    cd .local-worktrees/agents-v1 && PYTHONPATH=$PWD python3.14 ../../paper-v5-agents/evidence/v6_resources.py
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import receipts_lib as A
out = {}
for budget, subset in ((300, False), (3600, True)):
    rows, rt = A.rows_for(False, subset), A.roots(budget, False)
    acc = A.accounting(rt, rows, budget, [A.G, A.CPU])
    out[str(budget)] = {k: {"cells": v["cells"], "scored": v["scored"], "not_valid": v["not_valid"],
                            "fail_by_type": v["fail_by_type"], "over_1.2B": v["over_1.2B"], "wall_s": v["wall"],
                            "peak_gib": {x: round(y / 2 ** 30, 2) for x, y in (v["peak_bytes"] or {}).items()}}
                        for k, v in acc.items()}
    # resident peak of the child process (receipt resources.child_peak_rss_bytes), beside the cgroup peak
    import numpy as np
    for sysname in (A.G, A.CPU):
        rss = []
        for r in rows:
            for f in r["split"]["folds"]:
                rp = rt[sysname] / f"dev_{r['did']}" / f"fold{f}" / sysname / "receipt.json"
                if rp.exists():
                    v = json.loads(rp.read_text())["resources"].get("child_peak_rss_bytes")
                    if v:
                        rss.append(v / 2 ** 30)
        out[str(budget)][sysname]["child_rss_gib"] = {"n": len(rss), "median": round(float(np.median(rss)), 2),
                                                     "max": round(float(max(rss)), 2)}
    if budget == 300:
        p = A.pair(rt, rows, A.G, A.CPU, None, 300)
        out["G_vs_CPU_300"] = {k: p[k] for k in ("won", "lost", "tied", "median", "wilcoxon_p")}
Path(__file__).with_name("v6_resources.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
