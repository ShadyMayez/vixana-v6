"""Stacking cycle round 1: the report that spec Amendment 1 (stacking_cycle_levers.md §9) adds beside the registered
futility and keep rules. Kept outside tools/ and backend/ so the registered code identity is untouched; it only reads
receipts through tools.research.stacking_cycle.

    /usr/bin/python3.14 docs/research/analysis/stacking_r1_report.py A      # stage A (fold 0), with the futility file
    /usr/bin/python3.14 docs/research/analysis/stacking_r1_report.py final  # after stage B (2-fold means)

Per unit: firing count; firing-subset and all-task won / lost / tied and median; the harm check on the non-fired tasks
(every |gain| > 1e-6 with its cause; not kept if their median < 0 or any breaks the size-dependent limit); for R, every
task where lightgbm~rsfc did not run (rows, columns, classes) and whether the motivating shapes are covered.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import numpy as np  # noqa: E402

from tools.research import final_eval as fe  # noqa: E402
from tools.research import stacking_cycle as sc  # noqa: E402

TIE = sc.KEEP["tie"]
MOTIVATING = {"mozilla4": (15545, 5), "nafld1": (12588, 6), "open_payments": (73558, 5)}


def _stats(gains: list[float]) -> dict:
    g = np.asarray(gains)
    nontied = g[np.abs(g) > TIE]
    return {"tasks": int(len(g)), "won": int((g > TIE).sum()), "lost": int((g < -TIE).sum()),
            "tied": int((np.abs(g) <= TIE).sum()), "median": float(np.median(g)) if len(g) else None,
            "median_non_tied": float(np.median(nontied)) if len(nontied) else None}


def _limit(n: int) -> float:
    return sc.KEEP["worst_ge_1000_rows"] if n >= 1000 else sc.KEEP["worst_lt_1000_rows"]


def _manifest() -> dict[int, dict]:
    from tools.research import corpus
    return {r["did"]: r for r in json.loads(corpus.MANIFEST.read_text())["datasets"]}


def _cause(arm: str, did: int, folds: tuple[int, ...]) -> str:
    root = fe.REPO / "artifacts" / "research_runs" / sc.R1_LABEL
    out = []
    for f in folds:
        child = sc._child(root, did, f, arm) or {}
        cands = {c["learner"]: c for c in child.get("candidates", [])}
        if arm == "vixana_stack_r":
            c = cands.get("lightgbm~rsfc")
            out.append(f"fold{f}: rsfc {c['status']} {c.get('failure') or ''}".strip() if c else f"fold{f}: no rsfc candidate")
        else:
            out.append(f"fold{f}: scheme {child.get('selection_scheme')}, no l2 inputs note")
    return "; ".join(out) + " (the member did not run, so any gain comes from the run's other timing-dependent parts)"


def report(stage: str) -> dict:
    man = _manifest()
    surv = json.loads(sc.FUTILITY_FILE.read_text())["survivors"] if stage == "final" and sc.FUTILITY_FILE.exists() else None
    out = {"stage": stage, "amendment": "stacking_cycle_levers.md §9", "units": {}}
    for arm, ttype in sc._units():
        stopped = surv is not None and not (arm in surv and ttype in surv[arm])
        folds = (0,) if stage == "A" or stopped else sc.FOLDS
        tab = sc._table(arm, ttype, folds)
        rows = tab["rows"]
        fired = [r for r in rows if r["fired"]]
        non = [r for r in rows if not r["fired"]]
        harm = [{"did": r["did"], "name": r["name"], "n": r["n"], "gain": r["gain"],
                 "beyond_limit": r["gain"] < _limit(r["n"]), "cause": _cause(arm, r["did"], folds)}
                for r in non if abs(r["gain"]) > TIE]
        non_med = float(np.median([r["gain"] for r in non])) if non else None
        # reviewer 11-11 (stage-A corrections 1-2): failures per arm, and the unit's numbers without the time-rule
        # penalty beside the registered ones (registered = with it); per-task rows in the committed file
        saved = sc.TIME_MAX
        sc.TIME_MAX = float("inf")
        try:
            raw = sc._table(arm, ttype, folds)["rows"]
        finally:
            sc.TIME_MAX = saved
        raw_fired = [r["gain"] for r in raw if r["fired"]]
        unit = {"folds": list(folds), "stopped_at_stage_A": stopped, "firing_count": len(fired),
                "failures": tab["fails"], "limited_cells": tab["limited"],
                "firing_subset_without_time_penalty": _stats(raw_fired),
                "rows": [{k: v for k, v in r.items()} for r in rows],
                "firing_subset": _stats([r["gain"] for r in fired]), "all_tasks": _stats([r["gain"] for r in rows]),
                "non_fired": {"tasks": len(non), "median": non_med, "non_tied": harm,
                              "harm_check_fails": (non_med is not None and non_med < 0) or any(h["beyond_limit"] for h in harm)}}
        if arm == "vixana_stack_r":
            not_run = []
            for r in non:
                m = man[r["did"]]
                not_run.append({"did": r["did"], "name": r["name"], "rows": m["n"], "columns": m["p"],
                                "classes": m.get("k"), "cause": _cause(arm, r["did"], folds)})
            unit["rsfc_not_run"] = not_run
            fired_shapes = [(man[r["did"]]["n"], man[r["did"]]["p"]) for r in fired]
            unit["motivating_shapes_inside_firing_subset"] = {
                name: [s for s in fired_shapes if 0.5 * n0 <= s[0] <= 2 * n0 and s[1] <= p0 + 3]
                for name, (n0, p0) in MOTIVATING.items()}
            unit["firing_subset_rows"] = sorted(s[0] for s in fired_shapes)
            unit["test_key_seen_share"] = {r["name"]: r.get("rsfc_test_key_seen_share") for r in fired}
        out["units"][f"{arm}:{ttype}"] = unit
    return out


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "A"
    res = report(stage)
    dest = fe.DOCS / ("stacking_cycle_r1_report_A.json" if stage == "A" else "stacking_cycle_r1_report_final.json")
    dest.write_text(json.dumps(res, indent=1, default=str))
    for u, v in res["units"].items():
        print(u, json.dumps({k: v[k] for k in ("firing_count", "firing_subset", "all_tasks")}, default=str))
        print("   non-fired:", v["non_fired"]["tasks"], "median", v["non_fired"]["median"],
              "harm fails" if v["non_fired"]["harm_check_fails"] else "harm ok", len(v["non_fired"]["non_tied"]), "non-tied")
    print("wrote", dest)
