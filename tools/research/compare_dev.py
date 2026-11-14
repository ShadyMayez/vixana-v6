"""RESEARCH_ONLY paired comparison of two systems on the dev suite (receipts only, no process markers).

    python3 -m tools.research.compare_dev A B [--label dev_v1] [--budget 120] [--tolerance 0.10] [--json out.json]

For every dataset: coverage, mean score, paired per-fold difference (B - A, oriented so
positive = B better) with a Nadeau-Bengio corrected 95% interval, runtime, peak RSS,
candidate counts, ensemble composition, selection stability and budget compliance.
A failed cell scores the worst valid value any system recorded in that fold (never
dropped). Under the strict rule a cell whose recorded wall time exceeds
budget * (1 + tolerance) is also scored as a failure. Classification and regression are summarised separately.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import statistics as st
from pathlib import Path

from scipy import stats

ROOT = Path("artifacts/research_runs")


def _cells(label: str, system: str) -> dict[tuple[str, int], dict]:
    out = {}
    for rec in (ROOT / label).glob(f"dev_*/fold*/{system}/receipt.json"):
        r = json.loads(rec.read_text())
        out[(r["task"]["name"], int(r["official_fold"]["fold"]))] = r
    return out


def _output(r: dict) -> dict:
    so = r.get("system_output")
    if isinstance(so, dict):
        return so
    try:
        return json.loads(so) if so else {}
    except (TypeError, ValueError):
        return {}


def _summary(r: dict) -> dict:
    out = _output(r)
    cands = out.get("candidates") or []
    status = collections.Counter(c.get("status") for c in cands)
    weights = out.get("ensemble_weights") or {}
    return {
        "score": (r.get("independent_score") or {}).get("value"),
        "wall": r["resources"]["wall_seconds"],
        "rss_mb": (r["resources"]["child_peak_rss_bytes"] or 0) / 2**20,
        "timed_out": bool(r["resources"].get("timed_out")),
        "completed": status.get("COMPLETED", 0),
        "failed": status.get("FAILED", 0),
        "not_run": status.get("NOT_RUN", 0),
        "members": tuple(sorted(weights)),
        "best_single": out.get("best_single"),
        "final_modes": tuple(sorted({c.get("final_mode") for c in cands if c.get("final_mode")})),
    }


def _nb_interval(diffs: list[float], k: int = 5) -> tuple[float, float, float]:
    """Nadeau-Bengio corrected t interval for k-fold CV differences (test/train = 1/(k-1))."""
    n = len(diffs)
    mean = st.mean(diffs)
    if n < 2:
        return mean, -math.inf, math.inf
    var = st.variance(diffs) * (1.0 / n + 1.0 / (k - 1))
    half = stats.t.ppf(0.975, n - 1) * math.sqrt(var)
    return mean, mean - half, mean + half


def _fold_worst(label: str, limit: float) -> dict[tuple[str, int], float]:
    """Worst in-budget score any system recorded per (task, fold): the failure imputation."""
    vals: dict[tuple[str, int], list[float]] = collections.defaultdict(list)
    higher: dict[tuple[str, int], bool] = {}
    for rec in (ROOT / label).glob("dev_*/fold*/*/receipt.json"):
        r = json.loads(rec.read_text())
        v = (r.get("independent_score") or {}).get("value")
        key = (r["task"]["name"], int(r["official_fold"]["fold"]))
        higher[key] = r["task"]["metric_id"] == "roc_auc"
        if v is not None and r["resources"]["wall_seconds"] <= limit:
            vals[key].append(v)
    return {k: (min if higher[k] else max)(v) for k, v in vals.items()}


def compare(a: str, b: str, label: str, budget: float, tolerance: float) -> dict:
    ca, cb = _cells(label, a), _cells(label, b)
    limit = budget * (1.0 + tolerance)
    fold_worst = _fold_worst(label, limit)
    datasets: dict[str, dict] = {}
    for task in sorted({t for t, _ in ca} | {t for t, _ in cb}):
        folds = sorted({f for t, f in ca if t == task} & {f for t, f in cb if t == task})
        missing = sorted(({f for t, f in ca if t == task} | {f for t, f in cb if t == task}) - set(folds))
        if not folds:
            datasets[task] = {"coverage": 0, "missing_folds": missing}
            continue
        r0 = ca[(task, folds[0])]
        higher = r0["task"]["metric_id"] == "roc_auc"
        rows = {"lenient": [], "strict": []}
        sa = [_summary(ca[(task, f)]) for f in folds]
        sb = [_summary(cb[(task, f)]) for f in folds]
        for f, x, y in zip(folds, sa, sb):
            worst = fold_worst.get((task, f))
            for mode in rows:
                def eff(v):
                    bad = v["score"] is None or (mode == "strict" and v["wall"] > limit)
                    return worst if bad else v["score"]
                rows[mode].append((eff(x), eff(y)))
        res = {"metric": r0["task"]["metric_id"], "task_type": r0["task"]["task_type"],
               "coverage": len(folds), "missing_folds": missing}
        for mode, pairs in rows.items():
            if any(p is None for pr in pairs for p in pr):
                res[mode] = None
                continue
            sign = 1.0 if higher else -1.0
            diffs = [sign * (y - x) for x, y in pairs]
            m, lo, hi = _nb_interval(diffs)
            scale = abs(st.mean(p[0] for p in pairs)) or 1.0
            res[mode] = {"mean_a": st.mean(p[0] for p in pairs), "mean_b": st.mean(p[1] for p in pairs),
                         "diff_b_better": m, "ci95": [lo, hi], "rel_diff": m / scale,
                         "b_wins_folds": sum(d > 0 for d in diffs)}
        for name, s in (("a", sa), ("b", sb)):
            res[name] = {
                "wall_mean": st.mean(v["wall"] for v in s), "wall_max": max(v["wall"] for v in s),
                "over_budget": sum(v["wall"] > limit for v in s), "timeouts": sum(v["timed_out"] for v in s),
                "failed_cells": sum(v["score"] is None for v in s),
                "rss_max_mb": max(v["rss_mb"] for v in s),
                "fits_completed": sum(v["completed"] for v in s), "fits_failed": sum(v["failed"] for v in s),
                "fits_not_run": sum(v["not_run"] for v in s),
                "ensembles": dict(collections.Counter("+".join(v["members"]) for v in s)),
                "best_single": dict(collections.Counter(v["best_single"] for v in s)),
                "final_modes": dict(collections.Counter("+".join(v["final_modes"]) for v in s if v["final_modes"])),
            }
        datasets[task] = res
    groups = {}
    for group in ("classification", "regression"):
        for mode in ("lenient", "strict"):
            rel = [d[mode]["rel_diff"] for d in datasets.values()
                   if d.get("coverage") and d.get(mode)
                   and (d["task_type"] == "REGRESSION") == (group == "regression")]
            if not rel:
                continue
            w = stats.wilcoxon(rel).pvalue if len(rel) >= 3 and any(rel) else None
            groups[f"{group}/{mode}"] = {"datasets": len(rel), "b_better": sum(r > 0 for r in rel),
                                         "mean_rel_diff": st.mean(rel), "median_rel_diff": st.median(rel),
                                         "wilcoxon_p": w}
    return {"a": a, "b": b, "label": label, "budget_seconds": budget, "wall_limit_seconds": limit,
            "datasets": datasets, "groups": groups}


def _print(res: dict) -> None:
    print(f"A={res['a']}  B={res['b']}  (positive diff = B better; strict wall limit {res['wall_limit_seconds']:.0f}s)")
    print(f"{'task':10s} {'n':>2s} {'metric':8s} {'mean A':>10s} {'mean B':>10s} {'diff(B)':>10s} "
          f"{'NB 95% CI':>22s} {'Bwin':>4s} {'wallA':>6s} {'wallB':>6s} {'>lim A/B':>8s} {'rssA':>6s} {'rssB':>6s}")
    for t, d in res["datasets"].items():
        if not d.get("coverage"):
            print(f"{t:10s}  0  missing {d['missing_folds']}")
            continue
        s = d["strict"] or d["lenient"]
        if s is None:
            print(f"{t:10s} {d['coverage']:2d} no comparable score")
            continue
        print(f"{t:10s} {d['coverage']:2d} {d['metric']:8s} {s['mean_a']:10.5g} {s['mean_b']:10.5g} "
              f"{s['diff_b_better']:+10.4g} [{s['ci95'][0]:+9.3g},{s['ci95'][1]:+9.3g}] {s['b_wins_folds']:4d} "
              f"{d['a']['wall_mean']:6.0f} {d['b']['wall_mean']:6.0f} {d['a']['over_budget']:3d}/{d['b']['over_budget']:<3d}  "
              f"{d['a']['rss_max_mb']:6.0f} {d['b']['rss_max_mb']:6.0f}")
    for g, v in res["groups"].items():
        p = "n/a" if v["wilcoxon_p"] is None else f"{v['wilcoxon_p']:.3f}"
        print(f"{g:24s} B better on {v['b_better']}/{v['datasets']} datasets, mean rel diff {v['mean_rel_diff']:+.4f}, "
              f"median {v['median_rel_diff']:+.4f}, Wilcoxon p={p}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--label", default="dev_v1")
    ap.add_argument("--budget", type=float, default=120.0)
    ap.add_argument("--tolerance", type=float, default=0.10)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    res = compare(a.a, a.b, a.label, a.budget, a.tolerance)
    _print(res)
    if a.json:
        a.json.write_text(json.dumps(res, indent=2) + "\n")


if __name__ == "__main__":
    main()
