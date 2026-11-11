"""Stacking cycle (docs/research/stacking_cycle_levers.md), RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

Design round 1 on the corpus_v1 design split: frozen V5.7.1 (F) and the arms R (A2b RSFC), L (S4 + S2 "ag" + S3 + S5)
and La (L with S2 "all"), folds 0-1 of dev_suite's seeded 3-fold split, 300 s, interleaved in a seeded order, one cell
at a time through final_eval.run_cells (memory / disk / GPU / power gates, two attempts), only on the registered clean
code. Two stages (spec §5.3, reviewer 11-11): stage A = fold 0, every arm; an arm unit (R; L and La per task type)
whose stage-A median gain on its firing subset is <= 0 stops (futility). Stage B = fold 1 for the surviving units and F.
The keep rule is applied to the 2-fold means.

    python3.14 -m tools.research.stacking_cycle options        # writes stacking_cycle_options.json
    python3.14 -m tools.research.stacking_cycle plan           # lists the round-1 cells in run order
    python3.14 -m tools.research.stacking_cycle register-code  # records HEAD + backend/tools trees (once)
    python3.14 -m tools.research.stacking_cycle round1 A       # stage A: fold 0, all arms (serial, resumable)
    python3.14 -m tools.research.stacking_cycle futility       # stage-A survivors -> stacking_cycle_r1_futility.json
    python3.14 -m tools.research.stacking_cycle round1 B       # stage B: fold 1, survivors and F
    python3.14 -m tools.research.stacking_cycle decide1        # the registered keep rule per unit (spec §5.3)
"""
from __future__ import annotations

import json
import sys

from tools.research import final_eval as fe
from tools.research.compressed_cycle import CODE_DIRS, TIME_MAX, TIME_MEDIAN, _git, code_identity

R1_LABEL = "stacking_cycle_r1"
ORDER_SEED = 20261111
FROZEN = "vixana_core_v5_7_1"
R1_ARMS = (FROZEN, "vixana_stack_r", "vixana_stack_l", "vixana_stack_la")
ARM_PRESET = {"vixana_stack_r": "stack_r_cpu", "vixana_stack_l": "stack_l_cpu", "vixana_stack_la": "stack_la_cpu"}
FOLDS = (0, 1)
OPTIONS_FILE = fe.DOCS / "stacking_cycle_options.json"
CODE_RECORD = fe.DOCS / "stacking_cycle_code.json"
KEEP = {"median_gt": 0.0, "wins_per_loss": 2.0, "worst_ge_1000_rows": -0.01, "worst_lt_1000_rows": -0.03,
        "tie": 1e-6, "min_tasks": 5}  # spec §5.3 (amended 11-11 before the code identity)
FUTILITY_FILE = fe.DOCS / "stacking_cycle_r1_futility.json"
TYPES = {"classification": ("binary", "multiclass"), "regression": ("regression",)}
PER_TYPE = ("vixana_stack_l", "vixana_stack_la")  # reviewer item 1: L and La are kept per task type


def design_tasks() -> list[dict]:
    """The 58 corpus_v1 design tables: did, name, rows, group, (metric, positive class)."""
    from tools.research import corpus
    specs = corpus.specs("design")
    rows = {r["did"]: r for r in json.loads(corpus.MANIFEST.read_text())["datasets"]}
    return [{"did": d, "name": rows[d]["name"], "n": rows[d]["n"], "group": rows[d]["group"], "dspec": list(sp)}
            for d, sp in sorted(specs.items())]


def write_options() -> None:
    from backend.vixana_engine.presets import PRESETS
    final = json.loads(fe.OPTIONS.read_text())
    out = {"_design": "stacking cycle round 1 (stacking_cycle_levers.md §4): F exactly as in final_eval_options.json; "
                      "R / L / La as the engine presets stack_r_cpu / stack_l_cpu / stack_la_cpu (best_cpu + levers).",
           "framework_budget": final["framework_budget"], FROZEN: final[FROZEN],
           **{arm: PRESETS[preset] for arm, preset in ARM_PRESET.items()}}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS_FILE}")


def _ttype(group: str) -> str:
    return next(k for k, v in TYPES.items() if group in v)


def r1_specs(stage: str = "A") -> list[dict]:
    """Stage A: fold 0, all four arms. Stage B: fold 1, F plus each surviving unit's arm on its task type (R on every
    task). The seeded order is drawn for all 464 cells once, so a cell's position never depends on stage A's result."""
    import numpy as np
    rng = np.random.default_rng(ORDER_SEED)
    budget = json.loads(OPTIONS_FILE.read_text())["framework_budget"]
    full = [{"kind": "corpus", "did": t["did"], "fold": f, "system": s, "budget": budget, "memory_mb": 6144,
             "time_limit": 1800, "cap_gib": fe.CAP_GIB["reserve"], "options_file": str(OPTIONS_FILE),
             "dspec": t["dspec"], "ttype": _ttype(t["group"])}
            for t in design_tasks() for f in FOLDS for s in rng.permutation(R1_ARMS).tolist()]
    if stage == "A":
        return [c for c in full if c["fold"] == 0]
    surv = json.loads(FUTILITY_FILE.read_text())["survivors"]  # {"vixana_stack_r": ["all"], "vixana_stack_l": [...]}
    keep = lambda c: c["system"] == FROZEN or (c["system"] in surv and (
        "all" in surv[c["system"]] or c["ttype"] in surv[c["system"]]))
    out = [c for c in full if c["fold"] == 1 and keep(c)]
    needed = {c["did"] for c in out if c["system"] != FROZEN}
    return [c for c in out if c["system"] != FROZEN or c["did"] in needed]


def register_code() -> None:
    if CODE_RECORD.exists():
        raise SystemExit(f"{CODE_RECORD} exists: the cycle's code is registered once")
    ident = code_identity()
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    import hashlib
    spec = {str(p.relative_to(fe.REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (fe.DOCS / "stacking_cycle_levers.md", OPTIONS_FILE,
                      # git-ignored package data (.gitignore data/): its bytes, beside the tracked copy's
                      fe.REPO / "backend" / "vixana_engine" / "data" / "v5_2_portfolio.json",
                      fe.DOCS / "v5_2_portfolio.json")}
    CODE_RECORD.write_text(json.dumps({**ident, "registered": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
                                       "spec_and_options_sha256": spec,
                                       "rule": "every round-1 cell runs on these backend/ and tools/ trees, clean; "
                                               "levers and keep rule are fixed (stacking_cycle_levers.md)"}, indent=1))
    print(json.dumps(ident))


def run_round1(stage: str) -> None:
    reg = json.loads(CODE_RECORD.read_text())
    root = fe.REPO / "artifacts" / "research_runs" / R1_LABEL
    ident_root = root / "code_identity"
    ident_root.mkdir(parents=True, exist_ok=True)
    for spec in r1_specs(stage):
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        ident = code_identity()
        if ident["dirty"] or ident["trees"] != reg["trees"]:
            raise SystemExit(f"code identity differs from the registered code: {ident}")
        (ident_root / name).write_text(json.dumps({**ident, "started": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], R1_LABEL)


def _child(root, did: int, f: int, system: str) -> dict | None:
    p = root / f"dev_{did}" / f"fold{f}" / system / "child_output.json"
    return json.loads(p.read_text()) if p.exists() else None


def _fires(arm: str, out: dict | None) -> bool:
    """Firing, read from the arm's own receipt notes (spec §4)."""
    notes = " | ".join((out or {}).get("notes") or [])
    if arm == "vixana_stack_r":
        return "lightgbm~rsfc rsfc:" in notes and "skipped" not in notes.split("lightgbm~rsfc rsfc:")[1][:40]
    return "l2 inputs:" in notes


def _units() -> list[tuple[str, str]]:
    """Keep-rule units: R on every task; L and La per task type (reviewer item 1)."""
    return [("vixana_stack_r", "all")] + [(a, t) for a in PER_TYPE for t in TYPES]


def _table(arm: str, ttype: str, folds: tuple[int, ...]) -> dict:
    """Per task of the unit: fold-mean score of the arm and F (a failed run takes the other arm's score worsened by 10%;
    over 1.2 x budget counts as failed), relative gain, firing (from the arm's own receipt notes, any fold)."""
    import numpy as np
    from tools.research.compressed_cycle import _wall
    root = fe.REPO / "artifacts" / "research_runs" / R1_LABEL
    budget = json.loads(OPTIONS_FILE.read_text())["framework_budget"]

    def score(did, f, system):
        c = fe._cell(root, did, f, system)
        if c is None:
            return "unfinished"
        x, verdict = c
        if verdict != "valid":
            return "limited"
        w = _wall(root, did, f, system)
        return None if (x is not None and w is not None and w > TIME_MAX * budget) else x

    rows, walls, unfinished, limited, fails, s4 = [], [], [], [], {arm: 0, FROZEN: 0}, []
    for t in design_tasks():
        if ttype != "all" and _ttype(t["group"]) != ttype:
            continue
        hi = t["dspec"][0] == "roc_auc"
        xs, ys, fired, seen = [], [], False, []
        for f in folds:
            x, y = score(t["did"], f, arm), score(t["did"], f, FROZEN)
            walls.append(_wall(root, t["did"], f, arm))
            child = _child(root, t["did"], f, arm)
            fired = fired or _fires(arm, child)
            for n_ in (child or {}).get("notes") or []:
                if n_.startswith("l3: pick"):
                    s4.append({"did": t["did"], "fold": f, "note": n_})
                if n_.startswith("lightgbm~rsfc final rsfc:") and "seen share" in n_:
                    seen.append(float(n_.rsplit(" ", 1)[1]))
            if "unfinished" in (x, y):
                unfinished.append((t["did"], f))
                continue
            if "limited" in (x, y):
                limited.append((t["did"], f))
                continue
            if x is None and y is None:
                continue
            if x is None:
                fails[arm] += 1
                x = y * (0.9 if hi else 1.1)
            if y is None:
                fails[FROZEN] += 1
                y = x * (0.9 if hi else 1.1)
            xs.append(x)
            ys.append(y)
        if not xs:
            continue
        x, y = float(np.mean(xs)), float(np.mean(ys))
        gain = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rows.append({"did": t["did"], "name": t["name"], "group": t["group"], "n": t["n"], "metric": t["dspec"][0],
                     "fired": fired, arm: x, FROZEN: y, "gain": gain, "folds": len(xs),
                     "rsfc_test_key_seen_share": float(np.mean(seen)) if seen else None})
    w = [v for v in walls if v is not None]
    return {"rows": rows, "walls": w, "unfinished": unfinished, "limited": limited, "fails": fails, "s4": s4,
            "budget": budget}


def futility() -> dict:
    """Stage A (fold 0): a unit whose median gain on its firing subset is <= 0 stops; the rest go to stage B."""
    import numpy as np
    out = {"stage": "A", "rule": "median gain on the firing subset (fold 0) <= 0 -> stop", "units": {}, "survivors": {}}
    for arm, ttype in _units():
        tab = _table(arm, ttype, (0,))
        sub = [r["gain"] for r in tab["rows"] if r["fired"]]
        med = float(np.median(sub)) if sub else None
        go = med is not None and med > 0 and not tab["unfinished"]
        out["units"][f"{arm}:{ttype}"] = {"firing_tasks": len(sub), "median_gain_fold0": med,
                                          "unfinished": tab["unfinished"], "continues": go}
        if go:
            out["survivors"].setdefault(arm, []).append(ttype)
    return out


def decide_round1() -> dict:
    """Spec §5.3 per unit on its firing subset, 2-fold means (stage-A stops are reported on fold 0, never kept):
    median gain > 0; wins >= 2 x losses (tie |gain| <= 1e-6); no task worse than -1% (>= 1,000 rows) or -3% (< 1,000
    rows); time rule; a firing subset under 5 tasks is untested and not kept. L vs La per type: higher median, L on
    equality."""
    import numpy as np
    surv = json.loads(FUTILITY_FILE.read_text())["survivors"] if FUTILITY_FILE.exists() else {}
    out = {"label": R1_LABEL, "keep_rule": KEEP, "units": {}}
    for arm, ttype in _units():
        stopped = not (arm in surv and ttype in surv[arm])
        tab = _table(arm, ttype, (0,) if stopped else FOLDS)
        fired = [r for r in tab["rows"] if r["fired"]]
        sub = np.asarray([r["gain"] for r in fired])
        won, lost = int((sub > KEEP["tie"]).sum()), int((sub < -KEEP["tie"]).sum())
        med = float(np.median(sub)) if len(sub) else None
        worst_ok = all(r["gain"] >= (KEEP["worst_ge_1000_rows"] if r["n"] >= 1000 else KEEP["worst_lt_1000_rows"])
                       for r in fired)
        w, b = tab["walls"], tab["budget"]
        time_ok = bool(w) and max(w) <= TIME_MAX * b and float(np.median(w)) <= TIME_MEDIAN * b
        untested = len(sub) < KEEP["min_tasks"]
        keep = (not stopped and not untested and not tab["unfinished"] and med is not None and med > KEEP["median_gt"]
                and won >= KEEP["wins_per_loss"] * lost and worst_ok and time_ok)
        out["units"][f"{arm}:{ttype}"] = {
            "stopped_at_stage_A": stopped, "folds": [0] if stopped else list(FOLDS), "firing_tasks": int(len(sub)),
            "won": won, "lost": lost, "tied": int(len(sub)) - won - lost, "median_gain": med,
            "worst_gain": float(sub.min()) if len(sub) else None, "worst_rule_ok": worst_ok,
            "wall_max_s": max(w) if w else None, "wall_median_s": float(np.median(w)) if w else None,
            "time_rule": time_ok, "failures": tab["fails"], "limited_cells": tab["limited"],
            "unfinished_cells": tab["unfinished"], "untested": untested, "keep": keep, "s4_notes": tab["s4"],
            "rows": tab["rows"]}
    for ttype in TYPES:  # L vs La within a type
        a, b = out["units"][f"vixana_stack_l:{ttype}"], out["units"][f"vixana_stack_la:{ttype}"]
        if a["keep"] and b["keep"]:
            loser = b if b["median_gain"] <= a["median_gain"] else a
            loser["keep"], loser["dropped_for"] = False, "the other S2 rule has the higher median gain (L on equality)"
    out["kept"] = [u for u, v in out["units"].items() if v["keep"]]
    return out


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "options":
        write_options()
    elif cmd == "plan":
        stage = sys.argv[2] if len(sys.argv) > 2 else "A"
        specs = r1_specs(stage)
        for i, sp in enumerate(specs):
            print(f"{i:3d} {sp['did']:6d} fold{sp['fold']} {sp['system']}")
        print(f"{len(specs)} cells (stage {stage})")
    elif cmd == "register-code":
        register_code()
    elif cmd == "round1":
        run_round1(sys.argv[2])
    elif cmd == "futility":
        res = futility()
        FUTILITY_FILE.write_text(json.dumps(res, indent=1, default=str))
        print(json.dumps(res, indent=1, default=str))
    elif cmd == "decide1":
        res = decide_round1()
        (fe.DOCS / "stacking_cycle_r1_result.json").write_text(json.dumps(res, indent=1, default=str))
        for u, v in res["units"].items():
            print(u, json.dumps({k: v[k] for k in v if k not in ("rows", "s4_notes")}, default=str))
        print("kept:", res["kept"])
    else:
        raise SystemExit(f"unknown command {cmd!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
