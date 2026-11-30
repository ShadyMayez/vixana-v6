"""cpu_screen_v1 B1 correction (post-hoc, written AFTER the B1 result c778ff8; the first result file is kept as is).

The runner's kill detection returned {} for every cell, so cells killed by the cgroup at the 3.5 GiB cap were scored as
candidate failures. This rerun applies the registered cap-kill rule (§3 amendment 4) with the cap kills read from the
systemd journal (artifacts/research_runs/cpu_screen_v1/correction/journal_cell_lines.txt):
- every unit with a journal cap kill in any candidate is removed for all four candidates;
- unregistered case: a cell still swap-invalid after the one retry excludes that unit for that candidate only
  (C0 swap-invalid -> unit excluded for all, as "C0 failed");
- every other rule is unchanged from docs/research/analysis/cpu_screen_analysis.py (sha 4e2a6bc6), which is imported.
Reported in addition (descriptive, not part of the registered rule): the non-tied median, and results by type and band.

    python3.14 docs/research/analysis/cpu_screen_b1_correction.py --out docs/research/cpu_screen_v1_b1_correction.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpu_screen_analysis as A  # noqa: E402

ROOT = A.REPO / "artifacts/research_runs/cpu_screen_v1"
JOURNAL = ROOT / "correction/journal_cell_lines.txt"
SYS2C = {v: k for k, v in A.ARMS.items()}


def journal_kills() -> dict[int, dict]:
    out: dict[int, dict] = {}
    for line in JOURNAL.read_text().splitlines():
        if "Failed with result 'oom-kill'" not in line:
            continue
        m = re.search(r"(vixana-cell-dev_(\d+)-fold0-(vixana_core_[a-z0-9_]+)-\d+\.scope)", line)
        did, c = int(m.group(2)), SYS2C[m.group(3)]
        out.setdefault(did, {"scopes": [], "killed": set()})
        out[did]["scopes"].append(m.group(1))
        out[did]["killed"].add(c)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cands = ["C0", "C1", "C2", "C3k"]
    ts = A.tasks(None)
    kills = journal_kills()
    removed, c0_excl, swap_excl, units = [], [], {c: [] for c in cands}, {}
    for t in ts:
        cs = {c: A.cell(ROOT, t["did"], A.ARMS[c]) for c in cands}
        if t["did"] in kills:
            k = kills[t["did"]]
            removed.append({"did": t["did"], "name": t["name"], "n": t["n"], "killed": sorted(k["killed"]),
                            "scopes": k["scopes"]})
            continue
        if cs["C0"]["score"] is None:
            c0_excl.append({"did": t["did"], "name": t["name"], "verdict": cs["C0"]["verdict"]})
            continue
        units[t["did"]] = (t, cs)
    res = {"note": "post-hoc correction of cpu_screen_v1_b1_result.json; registered rules, journal cap kills",
           "cap_limited_units": removed,
           "cap_kills": {c: sum(c in r["killed"] for r in removed) for c in cands},
           "c0_excluded_units": c0_excl, "swap_invalid_excluded": swap_excl, "pairs": {}}
    for c in cands[1:]:
        rows, fails = [], 0
        for did, (t, cs) in units.items():
            v = cs[c]
            if v["verdict"] == "invalid-swap":
                swap_excl[c].append(did)
                continue
            c0, x = cs["C0"]["score"], v["score"]
            failed = x is None
            if failed:
                fails += 1
                x = c0 * (0.9 if t["metric"] == "roc_auc" else 1.1)
            rows.append({"did": did, "name": t["name"], "n": t["n"], "stratum": t["stratum"], "group": t["group"],
                         "metric": t["metric"], "C0": c0, c: x, "failed": failed, "rel": A.rel(x, c0, t["metric"])})
        r = np.array([x["rel"] for x in rows])
        won, lost = int((r > A.EPS).sum()), int((r < -A.EPS).sum())
        nz = r[np.abs(r) > A.EPS]
        from scipy.stats import wilcoxon
        p = float(wilcoxon(nz).pvalue) if len(nz) >= 2 else None
        worst = [x for x in rows if x["rel"] < (-0.03 if x["n"] < 1000 else -0.01)]

        def group(sel, rows=rows) -> dict:
            g = np.array([x["rel"] for x in rows if sel(x)])
            gnz = g[np.abs(g) > A.EPS]
            d = {"tasks": len(g), "won": int((g > A.EPS).sum()), "lost": int((g < -A.EPS).sum()),
                 "median": float(np.median(g)) if len(g) else None,
                 "nontied_median": float(np.median(gnz)) if len(gnz) else None}
            d["rule"] = "untested" if len(g) < 5 else ("PASS" if d["median"] >= 0 else "FAIL")
            return d
        groups = {"classification": group(lambda x: A.TYPES[x["group"]] == "classification"),
                  "regression": group(lambda x: A.TYPES[x["group"]] == "regression"),
                  "M+L": group(lambda x: x["stratum"] in ("M", "L"))}
        by_type = {g: group(lambda x, g=g: x["group"] == g) for g in ("binary", "multiclass", "regression")}
        by_band = {s: group(lambda x, s=s: x["stratum"] == s) for s in ("S", "M", "L")}
        med = float(np.median(r))
        mem_blocker = c == "C3k" and res["cap_kills"]["C3k"] > res["cap_kills"]["C0"] + 1
        checks = {"median_gt_0": med > 0, "wins_ge_2x_losses": won >= 2 * lost and won > 0,
                  "no_task_below_limit": not worst, "no_failures": fails == 0,
                  "groups_ge_0": all(v["rule"] != "FAIL" for v in groups.values()), "no_memory_blocker": not mem_blocker}
        res["pairs"][c] = {"tasks": len(rows), "won": won, "lost": lost, "tied": len(rows) - won - lost,
                           "median": med, "nontied_median": float(np.median(nz)) if len(nz) else None,
                           "mean": float(r.mean()), "wilcoxon_p": p, "failures": fails,
                           "worst_tasks": [{k: x[k] for k in ("did", "name", "n", "metric", "C0", c, "rel")} for x in worst],
                           "groups": groups, "by_type": by_type, "by_band": by_band, "checks": checks,
                           "kept": all(checks.values()), "rows": rows}
    kept = [c for c, v in res["pairs"].items() if v["kept"]]
    res["c_star"] = max(kept, key=lambda c: res["pairs"][c]["median"]) if kept else "C0"
    Path(a.out).write_text(json.dumps(res, indent=1, default=float))
    print("removed", [(u["did"], u["killed"]) for u in removed], "kills", res["cap_kills"])
    print("c0 excluded", [u["did"] for u in c0_excl], "swap excluded", swap_excl)
    for c, v in res["pairs"].items():
        print(c, v["tasks"], f"{v['won']}/{v['lost']}/{v['tied']}", "med %.4f nt %.4f mean %.4f p %.4f fails %d" % (
            v["median"], v["nontied_median"], v["mean"], v["wilcoxon_p"], v["failures"]),
            "kept", v["kept"], [k for k, ok in v["checks"].items() if not ok])
        print("   type", {g: (d["won"], d["lost"], round(d["median"], 4)) for g, d in v["by_type"].items()},
              "band", {s: (d["tasks"], round(d["median"], 4) if d["median"] is not None else None)
                       for s, d in v["by_band"].items()})
        print("   worst", [(w["did"], w["name"], round(w["rel"], 4), w["C0"], w[c]) for w in v["worst_tasks"]])
    print("C* =", res["c_star"])


if __name__ == "__main__":
    main()
