"""v5_agents_v1 analysis (registration docs/research/v5_agents_v1_registration.md, §6-§7). Written and its sha256
recorded BEFORE the first counted V5 cell; dry-run on the smoke cells.

    python3.14 docs/research/analysis/v5_agents_v1_analysis.py --out <json>
    python3.14 docs/research/analysis/v5_agents_v1_analysis.py --smoke --out <json>      # dry run on design tables

Rules (v2's pair rule, with the symmetric time rule of fd1b):
- per task: mean over folds; a failed run takes the other system's score worsened by 10%; both failing: the fold is
  dropped for the pair (a tie on that fold);
- a run fails if it has no score (no predictions, memory kill, wall limit) or its wall time is over 1.2 x budget, on
  either side;
- a task where any fold of either cell is not "valid" (machine-limited, runner fault after rerun) is excluded for the
  pair (G-final's 46026); P1 is also given with such cells counted as failures;
- P1 G-final vs V5-Agents, P2 V5.7.1 vs V5-Agents: won/lost/tied, median, per stratum, Wilcoxon over non-tied tasks,
  Holm over P1 and P2; "beats" needs every stratum won > lost with median > 0, Holm p < 0.05, and the V6 engine's own
  v2 time rule (max <= 1.2B, median <= 1.05B over its 90 v2 cells);
- P3 V5-Agents vs V5-Agents-off: same statistics, two-sided, no "beats";
- resources and liveness per system; 1 h: P1 and P2 on the subset, counts and medians only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
HOME = Path("/home/shady/Vixana-V6-automl")
V2_ROOT = HOME / ".claude/worktrees/vixana-v6-ml-handoff-8698ec/artifacts/research_runs/vs_autogluon_v2_run"
V2_1H = HOME / ".local-worktrees/v2-harness/artifacts/research_runs/v2_budget_3600"
RUNS = REPO / "artifacts" / "research_runs"
G, CPU, AG, OFF = "vixana_g1_2@final", "vixana_core_v5_7_1", "vixana_agents_v5", "vixana_agents_v5@off"
SUBSET = [42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078]
EPS = 1e-12


def roots(budget: int, smoke: bool) -> dict[str, Path]:
    if smoke:
        r = RUNS / "v5_agents_v1_smoke"
        return {AG: r, OFF: r, G: r, CPU: r}
    mine = RUNS / ("v5_agents_v1_300" if budget == 300 else "v5_agents_v1_3600")
    ref = V2_ROOT if budget == 300 else V2_1H
    return {AG: mine, OFF: mine, G: ref, CPU: ref}


def load_cell(root: Path, did: int, f: int, system: str, budget: int) -> dict | None:
    rec = root / "cell_env" / f"dev_{did}_fold{f}__{system}.json"
    if not rec.exists():
        return None
    j = json.loads(rec.read_text())
    last = j["attempts"][-1]
    out = {"verdict": j["verdict"], "score": None, "raw_score": None, "wall": None, "peak": None, "oom_kill": 0, "fail": None,
           "v2_class": last.get("v2_class")}
    rp = root / f"dev_{did}" / f"fold{f}" / system / "receipt.json"
    if j["verdict"] == "valid" and rp.exists():
        d = json.loads(rp.read_text())
        out["wall"] = d["resources"]["wall_seconds"]
        kr = d.get("cgroup_kill_record") or {}
        out["peak"], out["oom_kill"] = kr.get("memory_peak_bytes"), int(kr.get("oom_kill") or 0)
        if d["status"] == "PASS":
            out["score"] = out["raw_score"] = d["independent_score"]["value"]
        else:
            out["fail"] = "timeout" if d["status"] == "TIMEOUT" else ("memory" if out["oom_kill"] else "no_predictions")
        if out["score"] is not None and out["wall"] > 1.2 * budget:  # symmetric time rule
            out["score"], out["fail"] = None, "time_rule"
        tele = root / f"dev_{did}" / f"fold{f}" / system / "agents_telemetry.json"
        if tele.exists():
            out["agents"] = json.loads(tele.read_text())
    return out


def rows_for(smoke: bool, subset: bool) -> list[dict]:
    if smoke:
        from tools.research import v2_run
        return [dict(r, split={**r["split"], "folds": [0]}) for r in v2_run.design_rows()]
    from tools.research import vs_ag_v2
    rows = vs_ag_v2.v2_rows()
    if subset:
        rows = [dict(r, split={**r["split"], "folds": [0]}) for r in rows if r["did"] in SUBSET]
    return rows


def pair(rt: dict, rows: list[dict], a: str, b: str, stratum: str | None, budget: int,
         limited_as_failure: bool = False, raw: bool = False) -> dict:
    """raw=True is the sensitivity row (reviewer item a): every run that returned predictions keeps its real score, no
    time rule, and a fold where either side has no score is dropped (no imputation); a task with no fold left is
    dropped."""
    from scipy.stats import wilcoxon
    rel, out_rows, fails, limited, unfinished, by_failure = [], [], {a: 0, b: 0}, [], [], 0
    for r in rows:
        if stratum and r["stratum"] != stratum:
            continue
        hi = r["metric"] == "roc_auc"
        cells = [(load_cell(rt[a], r["did"], f, a, budget), load_cell(rt[b], r["did"], f, b, budget))
                 for f in r["split"]["folds"]]
        if any(x is None or y is None for x, y in cells):
            unfinished.append(r["did"])
            continue
        bad = [f for f, (cx, cy) in zip(r["split"]["folds"], cells) if cx["verdict"] != "valid" or cy["verdict"] != "valid"]
        if bad and not limited_as_failure:
            limited.append({"did": r["did"], "folds": bad})
            continue
        xs, ys, used, tf = [], [], [], 0
        for f, (cx, cy) in zip(r["split"]["folds"], cells):
            x, y = (cx["raw_score"], cy["raw_score"]) if raw else (cx["score"], cy["score"])
            if raw and (x is None or y is None):
                continue
            if x is None and y is None:
                continue
            if x is None:
                fails[a] += 1
                x, tf = y * (0.9 if hi else 1.1), tf + 1
            if y is None:
                fails[b] += 1
                y, tf = x * (0.9 if hi else 1.1), tf + 1
            xs.append(x)
            ys.append(y)
            used.append(f)
        if not xs and raw:
            continue
        if not xs:
            rel.append(0.0)  # every fold failed on both sides: a tie
            out_rows.append({"did": r["did"], "name": r["name"], "stratum": r["stratum"], "metric": r["metric"],
                             a: None, b: None, "first_better": 0.0, "folds_used": [], "failure_penalty_folds": 0,
                             "both_failed": True})
            continue
        x, y = float(np.mean(xs)), float(np.mean(ys))
        d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rel.append(d)
        by_failure += int(tf > 0 and abs(d) > EPS)
        out_rows.append({"did": r["did"], "name": r["name"], "stratum": r["stratum"], "metric": r["metric"], a: x, b: y,
                         "first_better": d, "folds_used": used, "failure_penalty_folds": tf})
    r_ = np.asarray(rel)
    won, lost = int((r_ > EPS).sum()), int((r_ < -EPS).sum())
    nz = r_[np.abs(r_) > EPS]
    med = float(np.median(r_)) if len(r_) else float("nan")
    return {"a": a, "b": b, "stratum": stratum or "pooled", "raw": raw, "tasks": len(r_), "won": won, "lost": lost,
            "tied": len(r_) - won - lost, "median": med,
            "wilcoxon_p": float(wilcoxon(nz).pvalue) if len(nz) > 1 else None, "wilcoxon_n": int(len(nz)),
            "failures": fails, "tasks_decided_by_failure_penalty": by_failure, "limited": limited,
            "unfinished": unfinished, "rule": "PASS" if len(r_) and won > lost and med > 0 else "FAIL", "rows": out_rows}


def holm(ps: list[float | None]) -> list[float | None]:
    idx = [i for i, p in enumerate(ps) if p is not None]
    order = sorted(idx, key=lambda i: ps[i])
    out: list[float | None] = [None] * len(ps)
    run = 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (len(order) - k) * ps[i]))
        out[i] = run
    return out


def accounting(rt: dict, rows: list[dict], budget: int, systems: list[str]) -> dict:
    acct: dict = {}
    for s in systems:
        a = {"cells": 0, "scored": 0, "fail_by_type": {}, "not_valid": 0, "oom_kill_ge1": 0, "walls": [], "peaks": []}
        ag = {"calls": 0, "model": 0, "by_provenance": {}, "requests": 0, "by_outcome": {}, "llm_seconds": [],
              "ollama_peak": [], "gpu_peak": [], "ollama_cpu": [], "runs_with_zero_model_calls": 0, "runs": 0}
        for r in rows:
            for f in r["split"]["folds"]:
                c = load_cell(rt[s], r["did"], f, s, budget)
                if c is None:
                    continue
                a["cells"] += 1
                if c["verdict"] != "valid":
                    a["not_valid"] += 1
                    continue
                a["scored"] += int(c["score"] is not None)
                if c["fail"]:
                    a["fail_by_type"][c["fail"]] = a["fail_by_type"].get(c["fail"], 0) + 1
                a["oom_kill_ge1"] += int(c["oom_kill"] >= 1)
                if c["wall"] is not None:
                    a["walls"].append(c["wall"])
                if c["peak"] is not None:
                    a["peaks"].append(c["peak"])
                t = c.get("agents")
                if t:
                    ag["runs"] += 1
                    ag["calls"] += t["agent_calls"]
                    ag["model"] += t["agent_calls_model"]
                    ag["runs_with_zero_model_calls"] += int(t["agent_calls_model"] == 0)
                    for k, v in t["agent_calls_by_provenance"].items():
                        ag["by_provenance"][k] = ag["by_provenance"].get(k, 0) + v
                    ag["requests"] += t["llm_requests"]
                    for k, v in t["llm_requests_by_outcome"].items():
                        ag["by_outcome"][k] = ag["by_outcome"].get(k, 0) + v
                    ag["llm_seconds"].append(t["llm_seconds"])
                    ag["ollama_peak"].append(t["ollama_service_peak_mem_bytes"])
                    ag["gpu_peak"].append(t["gpu_peak_used_mib"])
                    if t.get("ollama_service_cpu_seconds") is not None:
                        ag["ollama_cpu"].append(t["ollama_service_cpu_seconds"])

        def q(v: list) -> dict | None:
            v = np.asarray(v, dtype=float)
            return {"median": float(np.median(v)), "p90": float(np.percentile(v, 90)), "max": float(v.max())} if len(v) else None
        walls = a.pop("walls")
        a["over_1.2B"] = int(sum(w > 1.2 * budget for w in walls))
        a["wall"], a["peak_bytes"] = q(walls), q(a.pop("peaks"))
        if ag["runs"]:
            ag["liveness"] = ag["model"] / ag["calls"] if ag["calls"] else None
            for k in ("llm_seconds", "ollama_peak", "gpu_peak", "ollama_cpu"):
                ag[k] = q(ag[k])
            a["agents"] = ag
        acct[s] = a
    return acct


def evaluate(budget: int, smoke: bool) -> dict:
    subset = budget == 3600
    rows, rt = rows_for(smoke, subset), roots(budget, smoke)
    res: dict = {"budget": budget, "roots": {k: str(v) for k, v in rt.items()}, "pairs": {}}
    p1 = {s: pair(rt, rows, G, AG, s, budget) for s in ("S", "M", "L")}
    p2 = {s: pair(rt, rows, CPU, AG, s, budget) for s in ("S", "M", "L")}
    def sens(a: str, b: str) -> dict:
        return {"pooled": pair(rt, rows, a, b, None, budget, raw=True),
                "strata": {s: pair(rt, rows, a, b, s, budget, raw=True) for s in ("S", "M", "L")}}
    res["pairs"]["P1"] = {"strata": p1, "pooled": pair(rt, rows, G, AG, None, budget),
                          "pooled_limited_as_failure": pair(rt, rows, G, AG, None, budget, True),
                          "sensitivity": sens(G, AG)}
    res["pairs"]["P2"] = {"strata": p2, "pooled": pair(rt, rows, CPU, AG, None, budget), "sensitivity": sens(CPU, AG)}
    if not subset:
        res["pairs"]["P3"] = {"strata": {s: pair(rt, rows, AG, OFF, s, budget) for s in ("S", "M", "L")},
                              "pooled": pair(rt, rows, AG, OFF, None, budget), "sensitivity": sens(AG, OFF)}
    for p in res["pairs"].values():  # reviewer items a, b: a claim needs both rows to agree in sign
        m, r = p["pooled"]["median"], p["sensitivity"]["pooled"]["median"]
        p["rows_agree_in_sign"] = bool(m == m and r == r and abs(m) > EPS and abs(r) > EPS and (m > 0) == (r > 0))
    systems = [AG, G, CPU] + ([] if subset else [OFF])
    res["accounting"] = accounting(rt, rows, budget, systems)
    if not subset:
        hp = holm([res["pairs"]["P1"]["pooled"]["wilcoxon_p"], res["pairs"]["P2"]["pooled"]["wilcoxon_p"]])
        own = {G: res["accounting"][G]["wall"], CPU: res["accounting"][CPU]["wall"]}
        for k, eng, h in (("P1", G, hp[0]), ("P2", CPU, hp[1])):
            p = res["pairs"][k]
            p["holm_p"] = h
            w = own[eng]
            p["engine_time_rule_pass"] = bool(w and w["max"] <= 1.2 * budget and w["median"] <= 1.05 * budget)
            p["strata_pass"] = all(p["strata"][s]["rule"] == "PASS" for s in p["strata"])
            p["unfinished"] = bool(p["pooled"]["unfinished"])
            p["beats"] = None if p["unfinished"] else bool(p["strata_pass"] and h is not None and h < 0.05
                                                            and p["engine_time_rule_pass"] and p["rows_agree_in_sign"])
        p3 = res["pairs"]["P3"]
        q = p3["pooled"]
        p3["agents_effect"] = ("none detectable" if q["wilcoxon_p"] is None or q["wilcoxon_p"] >= 0.05
                               or not p3["rows_agree_in_sign"] else ("add" if q["median"] > 0 else "remove"))
    res["complete"] = not any(p["pooled"]["unfinished"] for p in res["pairs"].values())
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    out = {"300": evaluate(300, a.smoke)}
    if not a.smoke:
        out["3600"] = evaluate(3600, False)
    Path(a.out).write_text(json.dumps(out, indent=1, default=str))
    for b, r in out.items():
        for k, p in r["pairs"].items():
            q = p["pooled"]
            print(b, k, q["a"], "vs", q["b"], f"{q['won']}/{q['lost']}/{q['tied']}", f"median {q['median']:+.4f}",
                  "p", q["wilcoxon_p"], "beats" if p.get("beats") else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
