"""cpu_screen_v1 stage B1 analysis (registration docs/research/cpu_screen_v1_registration.md §3, §4, §6). Written and
its sha256 registered BEFORE any B1 cell; dry-run on the C3k smoke cells.

    python3.14 docs/research/analysis/cpu_screen_analysis.py --root artifacts/research_runs/cpu_screen_v1 --out <json>
    python3.14 docs/research/analysis/cpu_screen_analysis.py --root artifacts/research_runs/cpu_c3k_smoke \
        --dids 1049,40984,44958 --candidates C0,C3k --out <json>                                    # dry run

Rules implemented (ranking only; no claim, no time rule):
- unit = (task, fold 0); per task = its one unit;
- a cell killed at the cap (cell_env verdict "cap-limited": oom_kill >= 1 and no score) makes the unit cap-limited and
  removes it for all four candidates; units and per-candidate kill counts are reported;
- a cell with oom_kill >= 1 that still scored stays valid and is counted in a separate column;
- a unit where C0 failed (no score, not cap-limited) is excluded and reported;
- any other candidate failure (timeout, crash, invalid) is a failure: score = C0's worsened by 10%;
- relative difference vs C0, positive = better: AUC (x - c0) / |c0|; log loss and MAE (c0 - x) / |c0|;
- keep rule per candidate vs C0: median > 0, wins >= 2 x losses, no task worse than -1% (-3% below 1,000 rows),
  0 failures, median >= 0 within classification, within regression and within M+L (a group under 5 tasks is
  "untested" for that group only); C3k: at most 1 more cap kill than C0, else "memory blocker";
- C* = the passing candidate with the highest median; none passes -> C* = C0.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
ARMS = {"C0": "vixana_core_v5_7_1", "C1": "vixana_core_v5_7_5", "C2": "vixana_core_v5_8", "C3k": "vixana_core_v5_7_1k"}
EPS = 1e-12
TYPES = {"binary": "classification", "multiclass": "classification", "regression": "regression"}


def band(n: int) -> str:
    return "S" if n < 1000 else "M" if n < 10000 else "L"


def tasks(dids: list[int] | None) -> list[dict]:
    from tools.research import stacking_cycle
    out = []
    for t in stacking_cycle.design_tasks():
        if dids is None or t["did"] in dids:
            out.append({"did": t["did"], "name": t["name"], "n": t["n"], "group": t["group"], "metric": t["dspec"][0],
                        "stratum": band(t["n"])})
    return out


def cell(root: Path, did: int, system: str, fold: int = 0) -> dict | None:
    env = root / "cell_env" / f"dev_{did}_fold{fold}__{system}.json"
    if not env.exists():
        return None
    j = json.loads(env.read_text())
    last = j["attempts"][-1]
    kill = last.get("kill_record") or (last.get("v2_class") or {}).get("kill_record") or {}
    out = {"verdict": j["verdict"], "score": None, "wall": last.get("wall_seconds"),
           "oom_scored": bool(last.get("oom_kill_scored") or (kill.get("oom_kill", 0) >= 1 and j.get("status") == "PASS")),
           "cap_kill": j["verdict"] == "cap-limited" or bool(last.get("cap_kill"))}
    rp = root / f"dev_{did}" / f"fold{fold}" / system / "receipt.json"
    if j["verdict"] == "valid" and rp.exists():
        d = json.loads(rp.read_text())
        out["wall"] = d["resources"]["wall_seconds"]
        if d["status"] == "PASS":
            out["score"] = d["independent_score"]["value"]
    return out


def rel(x: float, c0: float, metric: str) -> float:
    if abs(c0) < EPS:
        return 0.0 if abs(x - c0) < EPS else (1.0 if (x > c0) == (metric == "roc_auc") else -1.0)
    return (x - c0) / abs(c0) if metric == "roc_auc" else (c0 - x) / abs(c0)


def analyse(root: Path, ts: list[dict], cands: list[str]) -> dict:
    from scipy.stats import wilcoxon
    units, removed, c0_failed, unfinished = {}, [], [], []
    kills = {c: 0 for c in cands}
    oom_scored = {c: 0 for c in cands}
    for t in ts:
        cs = {c: cell(root, t["did"], ARMS[c]) for c in cands}
        if any(v is None for v in cs.values()):
            unfinished.append(t["did"])
            continue
        for c, v in cs.items():
            kills[c] += int(v["cap_kill"])
            oom_scored[c] += int(v["oom_scored"])
        if any(v["cap_kill"] for v in cs.values()):
            removed.append({"did": t["did"], "name": t["name"], "killed": [c for c, v in cs.items() if v["cap_kill"]]})
            continue
        if cs["C0"]["score"] is None:
            c0_failed.append({"did": t["did"], "name": t["name"], "verdict": cs["C0"]["verdict"]})
            continue
        units[t["did"]] = (t, cs)
    out = {"root": str(root), "candidates": cands, "tasks_total": len(ts), "unfinished": unfinished,
           "complete": not unfinished, "cap_limited_units": removed, "cap_kills": kills,
           "oom_kill_scored_cells": oom_scored, "c0_failed_units": c0_failed, "pairs": {}}
    for c in [x for x in cands if x != "C0"]:
        rows, fails = [], 0
        for did, (t, cs) in units.items():
            c0 = cs["C0"]["score"]
            x = cs[c]["score"]
            failed = x is None
            if failed:
                fails += 1
                x = c0 * (0.9 if t["metric"] == "roc_auc" else 1.1)
            rows.append({"did": did, "name": t["name"], "n": t["n"], "stratum": t["stratum"], "group": t["group"],
                         "metric": t["metric"], "C0": c0, c: x, "failed": failed, "rel": rel(x, c0, t["metric"]),
                         "wall": cs[c]["wall"], "wall_C0": cs["C0"]["wall"]})
        r = np.array([x["rel"] for x in rows]) if rows else np.array([])
        won, lost = int((r > EPS).sum()), int((r < -EPS).sum())
        nz = r[np.abs(r) > EPS]
        p = float(wilcoxon(nz).pvalue) if len(nz) >= 2 else None
        worst = [x for x in rows if x["rel"] < (-0.03 if x["n"] < 1000 else -0.01)]

        def group(sel) -> dict:
            g = [x["rel"] for x in rows if sel(x)]
            if len(g) < 5:
                return {"tasks": len(g), "median": float(np.median(g)) if g else None, "rule": "untested"}
            return {"tasks": len(g), "median": float(np.median(g)), "rule": "PASS" if np.median(g) >= 0 else "FAIL"}
        groups = {"classification": group(lambda x: TYPES[x["group"]] == "classification"),
                  "regression": group(lambda x: TYPES[x["group"]] == "regression"),
                  "M+L": group(lambda x: x["stratum"] in ("M", "L"))}
        by = {f"{s}/{g}": group(lambda x, s=s, g=g: x["stratum"] == s and x["group"] == g)
              for s in ("S", "M", "L") for g in ("binary", "multiclass", "regression")}
        med = float(np.median(r)) if len(r) else None
        mem_blocker = c == "C3k" and kills.get("C3k", 0) > kills.get("C0", 0) + 1
        checks = {"median_gt_0": med is not None and med > 0, "wins_ge_2x_losses": won >= 2 * lost and won > 0,
                  "no_task_below_limit": not worst, "no_failures": fails == 0,
                  "groups_ge_0": all(v["rule"] != "FAIL" for v in groups.values()), "no_memory_blocker": not mem_blocker}
        out["pairs"][c] = {"tasks": len(rows), "won": won, "lost": lost, "tied": len(rows) - won - lost,
                           "median": med, "mean": float(r.mean()) if len(r) else None, "wilcoxon_p": p,
                           "wilcoxon_n": int(len(nz)), "failures": fails,
                           "worst_tasks": [{k: x[k] for k in ("did", "name", "n", "rel")} for x in worst],
                           "groups": groups, "by_stratum_type": by, "checks": checks, "kept": all(checks.values()),
                           "rows": rows}
    kept = [c for c, v in out["pairs"].items() if v["kept"]]
    out["c_star"] = max(kept, key=lambda c: out["pairs"][c]["median"]) if kept else "C0"
    out["c_star_rule"] = "highest median among kept" if kept else "none kept: C* = C0, the screen stops"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dids")
    ap.add_argument("--candidates", default="C0,C1,C2,C3k")
    a = ap.parse_args()
    dids = [int(x) for x in a.dids.split(",")] if a.dids else None
    res = analyse(Path(a.root), tasks(dids), a.candidates.split(","))
    Path(a.out).write_text(json.dumps(res, indent=1, default=float))
    for c, v in res["pairs"].items():
        print(c, f"{v['won']}/{v['lost']}/{v['tied']}", "median", v["median"], "p", v["wilcoxon_p"], "fails", v["failures"],
              "kept", v["kept"], {k: g["rule"] for k, g in v["groups"].items()})
    print("cap kills", res["cap_kills"], "removed units", len(res["cap_limited_units"]), "C* =", res["c_star"],
          "complete", res["complete"])


if __name__ == "__main__":
    main()
