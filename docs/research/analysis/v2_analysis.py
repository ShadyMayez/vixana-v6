"""vs_autogluon_v2 analysis (registration §5 as amended by Amendments 1-4). Written and its sha256 registered BEFORE
any v2 cell; dry-run on the smoke and MLJAR dev cells.

    python3.14 docs/research/analysis/v2_analysis.py --root artifacts/research_runs/vs_autogluon_v2_run --out <json>
    python3.14 docs/research/analysis/v2_analysis.py --root <dev dir> --tasks design --out <json>   # dry run

Rules implemented:
- per task: mean over the 3 folds; a failed run takes the other system's score worsened by 10% (counted as a failure);
- task level: a task where any fold of either cell is machine-limited or a runner fault (after rerun) is limited for
  the pair and excluded; no fold is dropped on its own; a stratum is undecidable for a pair when more than 2 of its 10 tasks are limited;
- Vixana time rule (registration §4): a Vixana cell over 1.2 x 300 s wall is a failure (score None); median <= 1.05 x;
- per pair and stratum: won > lost and median > 0; overall Wilcoxon on non-limited, non-tied tasks (p < 0.05);
- pairs whose comparator is extreme_quality or one of the four added systems also need the per-pair rule on tasks that
  comparator completed, with >= 8 completed tasks;
- primary family: the two AutoGluon pairs, own tests; secondary: the four added pairs, Holm across the 4 per line;
- "all five systems": every one of the line's six pairs passes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
BUDGET = 300
FINALS = {"G": "vixana_g1_2@final", "CPU": "vixana_core_v5_7_1"}
AG = {"best_quality (CPU)": "autogluon163@raw", "extreme_quality (GPU)": "autogluon163gpu@raw"}
ADDED = {"FLAML 2.8.0": "flaml280", "H2O 3.46.0.12": "h2o", "LightAutoML 0.4.2": "lightautoml", "MLJAR 1.3.2": "mljar"}
EPS = 1e-12


def load_cell(root: Path, did: int, f: int, system: str, vixana: bool) -> dict | None:
    rec = root / "cell_env" / f"dev_{did}_fold{f}__{system}.json"
    if not rec.exists():
        return None
    j = json.loads(rec.read_text())
    last = j["attempts"][-1]
    out = {"verdict": j["verdict"], "score": None, "wall": None, "v2_class": last.get("v2_class")}
    rp = root / f"dev_{did}" / f"fold{f}" / system / "receipt.json"
    if j["verdict"] == "valid" and rp.exists():
        d = json.loads(rp.read_text())
        out["wall"] = d["resources"]["wall_seconds"]
        if d["status"] == "PASS":
            out["score"] = d["independent_score"]["value"]
            if vixana and out["wall"] > 1.2 * BUDGET:  # §4: a Vixana cell over 1.2 x budget counts as a loss
                out["score"], out["time_rule_failure"] = None, True
    return out


def pair(root: Path, rows: list[dict], a: str, b: str, stratum: str | None, completed_only: bool) -> dict:
    from scipy.stats import wilcoxon
    rel, out_rows, fails, limited, unfinished, by_failure = [], [], {a: 0, b: 0}, [], [], 0
    for r in rows:
        if stratum and r["stratum"] != stratum:
            continue
        hi = r["metric"] == "roc_auc"
        cells = [(load_cell(root, r["did"], f, a, True), load_cell(root, r["did"], f, b, False)) for f in r["split"]["folds"]]
        if any(x is None or y is None for x, y in cells):
            unfinished.append(r["did"])
            continue
        xs, ys, lim, used, tf = [], [], 0, [], 0
        bad = [f for f, (cx, cy) in zip(r["split"]["folds"], cells) if cx["verdict"] != "valid" or cy["verdict"] != "valid"]
        if bad:  # task level (reviewer 2026-11-12): any limited or runner-fault fold limits the whole task for the pair
            limited.append({"did": r["did"], "folds_limited": len(bad), "folds": bad})
            continue
        for f, (cx, cy) in zip(r["split"]["folds"], cells):
            x, y = cx["score"], cy["score"]
            if completed_only and y is None:
                continue
            if x is None and y is None:
                continue
            if x is None:
                fails[a] += 1
                x = y * (0.9 if hi else 1.1)
                tf += 1
            if y is None:
                fails[b] += 1
                y = x * (0.9 if hi else 1.1)
                tf += 1
            xs.append(x)
            ys.append(y)
            used.append(f)
        if not xs:
            continue
        x, y = float(np.mean(xs)), float(np.mean(ys))
        d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rel.append(d)
        by_failure += int(tf > 0 and abs(d) > EPS)
        out_rows.append({"did": r["did"], "name": r["name"], "stratum": r["stratum"], "metric": r["metric"], a: x, b: y,
                         "vixana_better": d, "folds_used": used, "failure_penalty_folds": tf})
    r_ = np.asarray(rel)
    won, lost = int((r_ > EPS).sum()), int((r_ < -EPS).sum())
    nz = r_[np.abs(r_) > EPS]
    med = float(np.median(r_)) if len(r_) else float("nan")
    no_fold_left = [x["did"] for x in limited if x["did"] not in {o["did"] for o in out_rows}]
    return {"a": a, "b": b, "stratum": stratum or "pooled", "completed_only": completed_only, "tasks": len(r_),
            "won": won, "lost": lost, "tied": len(r_) - won - lost, "median": med,
            "wilcoxon_p": float(wilcoxon(nz).pvalue) if len(nz) > 1 else None, "wilcoxon_n": int(len(nz)),
            "failures": fails, "tasks_decided_by_failure_penalty": by_failure, "limited_tasks": no_fold_left,
            "folds_limited": limited, "unfinished": unfinished,
            "rule": "PASS" if len(r_) and won > lost and med > 0 else "FAIL",
            "undecidable": len(no_fold_left) > 2, "rows": out_rows}


def holm(ps: list[float | None]) -> list[float | None]:
    idx = [i for i, p in enumerate(ps) if p is not None]
    order = sorted(idx, key=lambda i: ps[i])
    out: list[float | None] = [None] * len(ps)
    run = 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (len(order) - k) * ps[i]))
        out[i] = run
    return out


def evaluate(root: Path, rows: list[dict]) -> dict:
    res: dict = {"root": str(root), "pairs": []}
    acct0 = accounting(root, rows)
    for line, v in FINALS.items():
        line_pairs = []
        for fam, group in (("primary", AG), ("secondary", ADDED)):
            for title, comp in group.items():
                strata = {s: pair(root, rows, v, comp, s, False) for s in ("S", "M", "L")}
                pooled = pair(root, rows, v, comp, None, False)
                done = pair(root, rows, v, comp, None, True) if comp != "autogluon163@raw" else None
                completed_tasks = done["tasks"] if done else None
                comp_rule = None
                if done:
                    comp_rule = {"tasks": done["tasks"], "rule": done["rule"], "enough": done["tasks"] >= 8,
                                 "by_stratum": {s: pair(root, rows, v, comp, s, True)["rule"] for s in ("S", "M", "L")}}
                line_pairs.append({"line": line, "family": fam, "vs": title, "system": comp, "strata": strata,
                                   "pooled": pooled, "completed_rule": comp_rule})
        sec = [p for p in line_pairs if p["family"] == "secondary"]
        for p, hp in zip(sec, holm([p["pooled"]["wilcoxon_p"] for p in sec])):
            p["holm_p"] = hp
        for p in line_pairs:
            p["strata_pass"] = all(p["strata"][s]["rule"] == "PASS" and not p["strata"][s]["undecidable"] for s in p["strata"])
            pv = p.get("holm_p", p["pooled"]["wilcoxon_p"]) if p["family"] == "secondary" else p["pooled"]["wilcoxon_p"]
            comp_ok = True if p["completed_rule"] is None else (p["completed_rule"]["rule"] == "PASS"
                                                                  and p["completed_rule"]["enough"])
            p["claim_p_used"] = pv
            p["time_rule_pass"] = bool((acct0.get(v) or {}).get("time_rule_pass"))  # \u00a74, part of the claim
            p["beats"] = bool(p["strata_pass"] and pv is not None and pv < 0.05 and comp_ok and p["time_rule_pass"])
            p["unfinished_any"] = bool(p["pooled"]["unfinished"])
            if p["unfinished_any"]:
                p["beats"] = None  # no verdict on an incomplete run
        res["pairs"] += line_pairs
        res.setdefault("all_five_systems", {})[line] = None if any(p["beats"] is None for p in line_pairs) \
            else all(p["beats"] for p in line_pairs)
    res["accounting"] = acct0
    res["complete"] = not any(p["unfinished_any"] for p in res["pairs"])
    return res


def accounting(root: Path, rows: list[dict]) -> dict:
    """Per-system cell accounting (Amendment 4 addendum 1-3 and \u00a710 item 5)."""
    acct: dict = {}
    for r in rows:
        for f in r["split"]["folds"]:
            for s in [*FINALS.values(), *AG.values(), *ADDED.values()]:
                c = load_cell(root, r["did"], f, s, s in FINALS.values())
                if c is None:
                    continue
                a = acct.setdefault(s, {"cells": 0, "failed": 0, "machine_limited": 0, "runner_fault": 0,
                                        "oom_kill_ge1": 0, "oom_kill_ge1_finished_with_score": 0,
                                        "kill_record_missing": [], "h2o_heap_oom": 0, "time_rule_failures": 0,
                                        "walls": [], "limited_cells": []})
                a["cells"] += 1
                a["failed"] += int(c["verdict"] == "valid" and c["score"] is None)
                a["machine_limited"] += int(c["verdict"] == "machine-memory-limited")
                a["runner_fault"] += int(c["verdict"] == "runner-fault")
                a["time_rule_failures"] += int(bool(c.get("time_rule_failure")))
                if c["wall"] is not None:
                    a["walls"].append(c["wall"])
                vc = c.get("v2_class") or {}
                if c["verdict"] == "machine-memory-limited":
                    a["limited_cells"].append({"did": r["did"], "fold": f, "peak": vc.get("memory_peak_bytes"),
                                               "cap_mb": vc.get("cap_mb"), "h2o_heap_oom": vc.get("h2o_heap_oom")})
                    a["h2o_heap_oom"] += int(bool(vc.get("h2o_heap_oom")))
                if (vc.get("oom_kill") or 0) >= 1:
                    a["oom_kill_ge1"] += 1
                    a["oom_kill_ge1_finished_with_score"] += int(c["score"] is not None)
                if vc.get("kill_record_missing"):
                    a["kill_record_missing"].append(f"{r['did']}/fold{f}")
    for s, a in acct.items():
        w = np.asarray(a.pop("walls"))
        a["wall"] = ({"median": float(np.median(w)), "p90": float(np.percentile(w, 90)), "max": float(w.max()),
                      "share_over_1.2x_budget": float((w > 1.2 * BUDGET).mean())} if len(w) else None)
        if s in FINALS.values() and a["wall"]:
            a["time_rule_pass"] = a["wall"]["max"] <= 1.2 * BUDGET and a["wall"]["median"] <= 1.05 * BUDGET
    # runner-fault originals (policy: kept when the cell is rerun), listed with their paths per system
    orig = root / "runner_fault_originals"
    for rec in sorted(orig.glob("*.json")) if orig.exists() else []:
        j = json.loads(rec.read_text())
        acct.setdefault(j["system"], {}).setdefault("runner_fault_originals", []).append(
            {"did": j["did"], "fold": j["fold"], "record": str(rec)})
    return acct


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--tasks", choices=["v2", "design"], default="v2")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.tasks == "v2":
        from tools.research import vs_ag_v2
        rows = vs_ag_v2.v2_rows()
    else:
        from tools.research import v2_run
        rows = v2_run.design_rows()
    out = evaluate(Path(a.root), rows)
    Path(a.out).write_text(json.dumps(out, indent=1, default=str))
    for p in out["pairs"]:
        print(p["line"], p["vs"], "beats" if p["beats"] else "no", p["pooled"]["won"], p["pooled"]["lost"], p["pooled"]["tied"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
