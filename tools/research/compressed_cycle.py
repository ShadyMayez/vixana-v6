"""Compressed accuracy cycle (docs/research/compressed_cycle_plan.md), RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

Amendment 1.1 reproducibility control. Both frozen arms are re-run on fold 0 of the 14 reserve tasks (28 cells) with
the unchanged final-evaluation runner (``final_eval.run_cells``: same gates, scopes, validity and AutoGluon-free
specs). If every score matches its final-evaluation receipt to within 1e-12, the receipts are the baseline. Otherwise
the full frozen baseline is re-run beside the new versions.

    python3.14 -m tools.research.compressed_cycle control    # run the 28 cells (serial, resumable)
    python3.14 -m tools.research.compressed_cycle compare    # compare with the final-evaluation receipts

Amendment 3: the interleaved cycle run (14 reserve tasks x folds 0-2 x 4 arms = 168 cells, CYCLE_ORDER_SEED):

    python3.14 -m tools.research.compressed_cycle options    # writes compressed_cycle_options.json
    python3.14 -m tools.research.compressed_cycle plan       # lists the 168 cells in run order
    python3.14 -m tools.research.compressed_cycle register-code  # records HEAD + backend/tools trees (once)
    python3.14 -m tools.research.compressed_cycle cycle      # runs them (serial, resumable, registered clean code only)
    python3.14 -m tools.research.compressed_cycle decide     # the owner's rule per line, time rule, noise floor
"""
from __future__ import annotations

import json
import sys

from tools.research import final_eval as fe

CONTROL_LABEL = "compressed_cycle_control"
FROZEN = ("vixana_g1_2@final", "vixana_core_v5_7_1")
TOL = 1e-12


def control_specs() -> list[dict]:
    return [s for s in fe.final_specs() if s["kind"] == "reserve" and s["fold"] == 0 and s["system"] in FROZEN]


def _receipt(label: str, spec: dict) -> dict | None:
    p = fe.REPO / "artifacts" / "research_runs" / label / f"dev_{spec['did']}" / "fold0" / spec["system"] / "receipt.json"
    return json.loads(p.read_text()) if p.exists() else None


def compare() -> dict:
    rows, out = [], {"tolerance": TOL}
    for spec in control_specs():
        rec = fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL / "cell_env" / f"dev_{spec['did']}_fold0__{spec['system']}.json"
        verdict = json.loads(rec.read_text())["verdict"] if rec.exists() else "missing"
        old, new = _receipt(fe.LABEL, spec), _receipt(CONTROL_LABEL, spec)
        a = (old or {}).get("independent_score", {}).get("value") if old and old.get("status") == "PASS" else None
        b = (new or {}).get("independent_score", {}).get("value") if new and new.get("status") == "PASS" else None
        same_preds = None
        if old and new:
            po = (fe.REPO / "artifacts" / "research_runs" / fe.LABEL / f"dev_{spec['did']}" / "fold0" / spec["system"] / "predictions.json")
            pn = (fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL / f"dev_{spec['did']}" / "fold0" / spec["system"] / "predictions.json")
            if po.exists() and pn.exists():
                same_preds = json.loads(po.read_text())["predictions"] == json.loads(pn.read_text())["predictions"]
        match = a is not None and b is not None and abs(a - b) <= TOL  # route/members are checked in summary
        rows.append({"did": spec["did"], "system": spec["system"], "control_verdict": verdict, "final_score": a,
                     "control_score": b, "abs_diff": None if a is None or b is None else abs(a - b),
                     "score_match": match, "predictions_identical": same_preds,
                     "final_wall_s": ((old or {}).get("resources") or {}).get("wall_seconds"),
                     "control_wall_s": ((new or {}).get("resources") or {}).get("wall_seconds"),
                     "same_members": None if not (old and new) else
                     sorted(((old.get("system_output") or {}).get("ensemble_weights") or {}).items()) ==
                     sorted(((new.get("system_output") or {}).get("ensemble_weights") or {}).items()),
                     "final_route": ((old or {}).get("system_output") or {}).get("route"),
                     "control_route": ((new or {}).get("system_output") or {}).get("route")})
    out["rows"] = rows
    done = [r for r in rows if r["control_verdict"] != "missing"]
    out["summary"] = {"cells": len(rows), "done": len(done), "valid": sum(r["control_verdict"] == "valid" for r in done),
                      "score_match": sum(r["score_match"] for r in done),
                      "predictions_identical": sum(bool(r["predictions_identical"]) for r in done),
                      "same_route": sum(r["final_route"] == r["control_route"] for r in done),
                      "same_members": sum(bool(r["same_members"]) for r in done),
                      # Amendment 2: any difference in score (> 1e-12), route or members -> full interleaved baseline
                      "baseline_reusable": len(done) == len(rows) and all(
                          r["score_match"] and r["final_route"] == r["control_route"] and r["same_members"] for r in done)}
    return out


CYCLE_LABEL = "compressed_cycle"
CYCLE_ORDER_SEED = 20261110
ARMS = ("vixana_g1_2@final", "vixana_core_v5_7_1", "vixana_next_g", "vixana_next_cpu")
LINES = (("vixana_next_g", "vixana_g1_2@final", "G-next vs G-final"),
         ("vixana_next_cpu", "vixana_core_v5_7_1", "CPU-next vs V5.7.1"))
OPTIONS_FILE = fe.DOCS / "compressed_cycle_options.json"
LARGE_GAIN = {"median": 0.01, "wins": 10}  # owner, 11-06: "+1% median, 10/14 wins"
TIME_MAX, TIME_MEDIAN = 1.2, 1.05  # Amendment 1.2: max wall <= 1.2 x budget, median <= 1.05 x; over 1.2 x is a loss


CODE_RECORD = fe.DOCS / "compressed_cycle_code.json"
CODE_DIRS = ("backend", "tools")
# Reviewer condition 2: groups for the descriptive split by lever coverage (compressed_cycle_levers.md §7)
GROUPS = {"P3a/P2 (>=10k train rows)": {44125, 1046, 45043, 45035, 23512, 45038},
          "A1 Kumo-Medium (G only)": {470, 1479, 23380, 45039, 60}}


def _git(*args: str) -> str:
    import subprocess
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def code_identity() -> dict:
    """HEAD, the tree ids of backend/ and tools/, and whether either has uncommitted or untracked changes."""
    return {"head": _git("rev-parse", "HEAD"), "trees": {d: _git("rev-parse", f"HEAD:{d}") for d in CODE_DIRS},
            "dirty": bool(_git("status", "--porcelain", "--", *CODE_DIRS))}


def register_code() -> None:
    """Reviewer condition 2: the code the cycle runs, registered once; the levers are frozen from here."""
    if CODE_RECORD.exists():
        raise SystemExit(f"{CODE_RECORD} exists: the cycle's code is registered once")
    ident = code_identity()
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    CODE_RECORD.write_text(json.dumps({**ident, "registered": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
                                       "rule": "every cell runs on these backend/ and tools/ trees, clean; the levers "
                                               "are frozen; any lever change after a reserve result is a new version "
                                               "that needs its own fresh benchmark"}, indent=1))
    print(json.dumps(ident))


def run_cycle() -> None:
    """The 168 cells one at a time (fe.run_cells, unchanged), each only on the registered, clean code; the code
    identity is written beside each cell's record."""
    reg = json.loads(CODE_RECORD.read_text())
    root = fe.REPO / "artifacts" / "research_runs" / CYCLE_LABEL
    ident_root = root / "code_identity"
    ident_root.mkdir(parents=True, exist_ok=True)
    for spec in cycle_specs():
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        ident = code_identity()
        if ident["dirty"] or ident["trees"] != reg["trees"]:
            raise SystemExit(f"code identity differs from the registered code: {ident}")
        (ident_root / name).write_text(json.dumps({**ident, "started": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], CYCLE_LABEL)


def write_options() -> None:
    from backend.vixana_engine.presets import PRESETS
    final = json.loads(fe.OPTIONS.read_text())
    out = {"_design": "compressed cycle (compressed_cycle_plan.md Amendment 3): the two frozen arms exactly as in "
                      "final_eval_options.json, and G-next / CPU-next as the engine presets next_gpu / next_cpu.",
           "framework_budget": final["framework_budget"],
           "vixana_g1_2@final": final["vixana_g1_2@final"], "vixana_core_v5_7_1": final["vixana_core_v5_7_1"],
           "vixana_next_g": PRESETS["next_gpu"], "vixana_next_cpu": PRESETS["next_cpu"]}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS_FILE}")


def cycle_specs() -> list[dict]:
    import numpy as np
    rng = np.random.default_rng(CYCLE_ORDER_SEED)
    budget = json.loads(OPTIONS_FILE.read_text())["framework_budget"]
    return [{"kind": "reserve", "did": t["did"], "fold": f, "system": s, "budget": budget, "memory_mb": 6144,
             "time_limit": 1800, "cap_gib": fe.CAP_GIB["reserve"], "options_file": str(OPTIONS_FILE)}
            for t in fe.tasks() if t["part"] == "reserve" for f in t["folds"] for s in rng.permutation(ARMS).tolist()]


def _wall(root, did: int, f: int, system: str) -> float | None:
    p = root / f"dev_{did}" / f"fold{f}" / system / "receipt.json"
    return ((json.loads(p.read_text()).get("resources") or {}).get("wall_seconds")) if p.exists() else None


def decide() -> dict:
    """Per line: per task the fold mean, final_eval's failure rule (a failed run takes the other's score worsened by
    10%), a cell over 1.2 x budget counts as a failed run (Amendment 1.2). Large gain = median >= +1% and >= 10 of 14
    tasks won. Noise floor: each frozen arm, final evaluation (run 1) vs this window (run 2), per task."""
    import numpy as np
    root = fe.REPO / "artifacts" / "research_runs" / CYCLE_LABEL
    run1 = fe.REPO / "artifacts" / "research_runs" / fe.LABEL
    budget = json.loads(OPTIONS_FILE.read_text())["framework_budget"]
    out = {"label": CYCLE_LABEL, "budget_s": budget, "rule": LARGE_GAIN, "lines": [], "noise_floor": {}}

    def score(base, did, f, system, time_rule):
        c = fe._cell(base, did, f, system)
        if c is None:
            return "unfinished"
        x, verdict = c
        if verdict != "valid":
            return "limited"
        w = _wall(base, did, f, system)
        if time_rule and x is not None and w is not None and w > TIME_MAX * budget:
            return None
        return x

    for new, old, title in LINES:
        rows, rel, walls, walls_old, fails, limited, unfinished = [], [], [], [], {new: 0, old: 0}, [], []
        for t in fe.tasks():
            if t["part"] != "reserve":
                continue
            hi = t["spec"][0] == "roc_auc"
            xs, ys = [], []
            for f in t["folds"]:
                x, y = score(root, t["did"], f, new, True), score(root, t["did"], f, old, True)
                walls.append(_wall(root, t["did"], f, new))
                walls_old.append(_wall(root, t["did"], f, old))
                if "unfinished" in (x, y):
                    unfinished.append((t["did"], f))
                    continue
                if "limited" in (x, y):
                    limited.append((t["did"], f))
                    continue
                if x is None and y is None:
                    continue
                if x is None:
                    fails[new] += 1
                    x = y * (0.9 if hi else 1.1)
                if y is None:
                    fails[old] += 1
                    y = x * (0.9 if hi else 1.1)
                xs.append(x)
                ys.append(y)
            if not xs:
                continue
            x, y = float(np.mean(xs)), float(np.mean(ys))
            d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
            rel.append(d)
            rows.append({"did": t["did"], "name": t["name"], "metric": t["spec"][0], new: x, old: y, "gain": d,
                         "folds": len(xs)})
        r_ = np.asarray(rel)
        won, lost = int((r_ > 1e-12).sum()), int((r_ < -1e-12).sum())
        med = float(np.median(r_)) if len(r_) else float("nan")
        w = [v for v in walls if v is not None]
        time_ok = bool(w) and max(w) <= TIME_MAX * budget and float(np.median(w)) <= TIME_MEDIAN * budget

        def tstats(ws):
            ws = [v for v in ws if v is not None]
            return {"max_s": max(ws) if ws else None, "median_s": float(np.median(ws)) if ws else None,
                    "over_1_05": sum(v > TIME_MEDIAN * budget for v in ws),
                    "over_1_2": sum(v > TIME_MAX * budget for v in ws),
                    "time_rule": bool(ws) and max(ws) <= TIME_MAX * budget and float(np.median(ws)) <= TIME_MEDIAN * budget}

        groups = {}
        for gname, ids in {**GROUPS, "rest": None}.items():
            sel = [r_row["gain"] for r_row in rows if (r_row["did"] in ids if ids is not None else
                                                       all(r_row["did"] not in g for g in GROUPS.values()))]
            groups[gname] = {"tasks": len(sel), "won": sum(v > 1e-12 for v in sel), "lost": sum(v < -1e-12 for v in sel),
                             "median_gain": float(np.median(sel)) if sel else None}
        out["lines"].append({
            "line": title, "new": new, "frozen": old, "tasks": len(r_), "won": won, "lost": lost,
            "tied": len(r_) - won - lost, "median_gain": med, "mean_gain": float(np.mean(r_)) if len(r_) else None,
            "failures": fails, "limited_cells": limited, "unfinished_cells": unfinished,
            "wall_max_s": max(w) if w else None, "wall_median_s": float(np.median(w)) if w else None,
            "over_1_05": sum(v > TIME_MEDIAN * budget for v in w), "time_rule": time_ok,
            "large_gain": len(r_) == 14 and not unfinished and med >= LARGE_GAIN["median"] and won >= LARGE_GAIN["wins"],
            "time_new": tstats(walls), "time_frozen": tstats(walls_old),
            "by_coverage_group_descriptive_only": groups, "rows": rows})
    for arm in ("vixana_g1_2@final", "vixana_core_v5_7_1"):
        per = []
        for t in fe.tasks():
            if t["part"] != "reserve":
                continue
            hi = t["spec"][0] == "roc_auc"
            a = [score(run1, t["did"], f, arm, False) for f in t["folds"]]
            b = [score(root, t["did"], f, arm, False) for f in t["folds"]]
            if any(v in ("unfinished", "limited", None) for v in a + b):
                continue
            x, y = float(np.mean(b)), float(np.mean(a))
            per.append({"did": t["did"], "run2_vs_run1": ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0})
        out["noise_floor"][arm] = {"tasks": len(per), "max_abs": max((abs(p["run2_vs_run1"]) for p in per), default=None),
                                   "rows": per}
    for ln in out["lines"]:  # reviewer condition 3: the gain beside the frozen arm's own run-to-run noise
        nf = out["noise_floor"][ln["frozen"]]
        floor = float(np.median([abs(r_["run2_vs_run1"]) for r_ in nf["rows"]])) if nf["rows"] else None
        ln["noise_floor_median_abs"] = floor
        ln["distinguishable_from_noise"] = floor is not None and ln["median_gain"] > floor
        ln["verdict"] = ("large gain" if ln["large_gain"] and ln["distinguishable_from_noise"] else
                         "passes +1%/10-of-14 but not distinguishable from noise" if ln["large_gain"] else
                         "not a large gain")
    return out


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "compare"
    if cmd == "control":
        fe.run_cells(control_specs(), CONTROL_LABEL)
        return 0
    if cmd == "options":
        write_options()
        return 0
    if cmd == "plan":
        specs = cycle_specs()
        for i, sp in enumerate(specs):
            print(f"{i:3d} {sp['did']:6d} fold{sp['fold']} {sp['system']}")
        print(f"{len(specs)} cells")
        return 0
    if cmd == "register-code":
        register_code()
        return 0
    if cmd == "cycle":
        run_cycle()
        return 0
    if cmd == "decide":
        res = decide()
        (fe.DOCS / "compressed_cycle_result.json").write_text(json.dumps(res, indent=1, default=str))
        for ln in res["lines"]:
            print(json.dumps({k: v for k, v in ln.items() if k != "rows"}, default=str))
        return 0
    res = compare()
    dest = fe.DOCS / "compressed_cycle_control.json"
    dest.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
