"""Fairness re-analysis of vs_autogluon_v2 receipts (paper review 2026-12-03, items R9-R12, R16-R18).

Post hoc and descriptive. Reads the per-cell receipts; never changes them.
Policies are symmetric: the same rule is applied to every system, Vixana or not.

    python3 fair_analysis.py --root <run dir> [--root2 name=<run dir> ...] --manifest <vs_autogluon_v2.json> --out x.json
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
from scipy import stats

BUDGET = 300.0


def load(root: Path, did: int, f: int, system: str, run_system: str | None = None) -> dict | None:
    run_system = run_system or system
    rec = root / "cell_env" / f"dev_{did}_fold{f}__{run_system}.json"
    if not rec.exists():
        return None
    j = json.loads(rec.read_text())
    out = {"verdict": j["verdict"], "score": None, "wall": None, "status": None}
    rp = root / f"dev_{did}" / f"fold{f}" / run_system / "receipt.json"
    if j["verdict"] == "valid" and rp.exists():
        d = json.loads(rp.read_text())
        out["wall"] = d["resources"]["wall_seconds"]
        out["status"] = d["status"]
        if d["status"] == "PASS" and d.get("independent_score"):
            out["score"] = d["independent_score"]["value"]
    return out


def outcome(c: dict | None, time_rule: float | None) -> tuple[str, float | None]:
    """'ok' with score, or 'fail' (no score: error, memory kill, machine-limited, runner fault, over time)."""
    if c is None:
        return "missing", None
    if c["score"] is None:
        return "fail", None
    if time_rule is not None and c["wall"] is not None and c["wall"] > time_rule * BUDGET:
        return "fail", None
    return "ok", c["score"]


def rel(x: float, y: float, hi: bool) -> float:
    """Relative difference, positive when x (system a) is better than y."""
    if y == 0:
        return 0.0
    return (x - y) / abs(y) if hi else (y - x) / abs(y)


def pair(cells, rows, a, b, policy, pen, time_rule, folds_of):
    """policy: 'impute' (failed fold -> other's score worsened by pen), 'exclude' (drop task if any fold of either
    failed: complete-case). Both-failed folds are dropped in both policies."""
    out = []
    for r in rows:
        hi = r["metric"] == "roc_auc"
        xs, ys, imputed, failed = [], [], 0, False
        for f in folds_of(r):
            ca, cb = cells.get((r["did"], f, a)), cells.get((r["did"], f, b))
            if ca is None or cb is None:
                failed = True
                continue
            oa, x = outcome(ca, time_rule)
            ob, y = outcome(cb, time_rule)
            if oa == "missing" or ob == "missing":
                failed = True
                continue
            if x is None and y is None:
                failed = True
                continue
            if x is None or y is None:
                failed = True
                if policy == "exclude":
                    continue
                imputed += 1
                if x is None:
                    x = y * ((1 - pen) if hi else (1 + pen))
                else:
                    y = x * ((1 - pen) if hi else (1 + pen))
            xs.append(x)
            ys.append(y)
        if policy == "exclude" and failed:
            continue
        if not xs:
            continue
        out.append({"did": r["did"], "stratum": r["stratum"], "metric": r["metric"],
                    "d": rel(float(np.mean(xs)), float(np.mean(ys)), hi), "imputed_folds": imputed,
                    "fold_d": [rel(x, y, hi) for x, y in zip(xs, ys)]})
    return out


def summarise(prs, margin, rng):
    d = np.array([p["d"] for p in prs])
    if not len(d):
        return {"tasks": 0}
    won, lost = int((d > margin).sum()), int((d < -margin).sum())
    nz = d[np.abs(d) > 1e-12]
    p = float(stats.wilcoxon(nz).pvalue) if len(nz) > 1 else None
    boots = np.median(rng.choice(d, size=(10000, len(d)), replace=True), axis=1)
    strata = {}
    for s in ("S", "M", "L"):
        ds = np.array([x["d"] for x in prs if x["stratum"] == s])
        if len(ds):
            strata[s] = {"won": int((ds > margin).sum()), "lost": int((ds < -margin).sum()), "n": len(ds),
                         "median": float(np.median(ds))}
    fold_sd = [float(np.std(x["fold_d"], ddof=1)) for x in prs if len(x["fold_d"]) > 1]
    return {"tasks": len(d), "won": won, "lost": lost, "tied": len(d) - won - lost,
            "median": float(np.median(d)), "ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
            "wilcoxon_p": p, "decided_by_imputation": int(sum(1 for x in prs if x["imputed_folds"] and abs(x["d"]) > margin)),
            "strata": strata, "median_within_task_fold_sd": float(np.median(fold_sd)) if fold_sd else None}


def holm(ps):
    idx = [i for i, p in enumerate(ps) if p is not None]
    order = sorted(idx, key=lambda i: ps[i])
    out, run = [None] * len(ps), 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (len(order) - k) * ps[i]))
        out[i] = run
    return out


NEMENYI_Q05 = {2: 1.960, 3: 2.343, 4: 2.569, 5: 2.728, 6: 2.850, 7: 2.949, 8: 3.031, 9: 3.102, 10: 3.164,
               11: 3.219, 12: 3.268, 13: 3.313, 14: 3.354}


def friedman(cells, rows, systems, time_rule, folds_of):
    """Complete-case Friedman over tables (mean score over folds; every system valid on every fold), then the
    Nemenyi critical difference. Also a failure-as-worst-rank variant on all tables."""
    out = {}
    for variant in ("complete_case", "fail_ranks_last"):
        ranks, used = [], []
        for r in rows:
            hi = r["metric"] == "roc_auc"
            vals, ok = [], True
            for s in systems:
                sc = []
                for f in folds_of(r):
                    o, v = outcome(cells.get((r["did"], f, s)), time_rule)
                    if v is None:
                        ok = False
                    else:
                        sc.append(v)
                if variant == "complete_case":
                    vals.append(np.mean(sc) if len(sc) == len(folds_of(r)) else np.nan)
                else:  # per fold rank, failure ranked last, then averaged over folds
                    vals.append(None)
            if variant == "complete_case":
                if not ok:
                    continue
                v = np.array(vals) * (-1 if hi else 1)  # lower is better after sign flip
                ranks.append(stats.rankdata(v))
                used.append(r["did"])
            else:
                fr = []
                for f in folds_of(r):
                    v = []
                    for s in systems:
                        o, x = outcome(cells.get((r["did"], f, s)), time_rule)
                        v.append(np.inf if x is None else (-x if hi else x))
                    fr.append(stats.rankdata(v))
                ranks.append(np.mean(fr, axis=0))
                used.append(r["did"])
        R = np.array(ranks)
        n, k = R.shape
        chi = stats.friedmanchisquare(*R.T)
        cd = NEMENYI_Q05[k] * np.sqrt(k * (k + 1) / (6.0 * n))
        out[variant] = {"tables": n, "k": k, "friedman_chi2": float(chi.statistic), "friedman_p": float(chi.pvalue),
                        "nemenyi_cd": float(cd), "mean_rank": dict(zip(systems, map(float, R.mean(axis=0))))}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--extra", action="append", default=[], help="label=system@root (cells of another run dir)")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--systems", default="vixana_g1_2@final,vixana_core_v5_7_1,autogluon163@raw,autogluon163gpu@raw,flaml280,h2o,lightautoml,mljar")
    ap.add_argument("--vixana", default="vixana_g1_2@final,vixana_core_v5_7_1")
    ap.add_argument("--folds", default="0,1,2")
    a = ap.parse_args()
    rows = [t for m in a.manifest.split(",") for t in json.loads(Path(m).read_text())["tasks"]]
    folds = [int(x) for x in a.folds.split(",")]
    folds_of = lambda r: [f for f in r["split"]["folds"] if f in folds] if "split" in r else folds
    systems = a.systems.split(",")
    cells = {}
    root = Path(a.root)
    for r in rows:
        for f in folds:
            for s in systems:
                c = load(root, r["did"], f, s)
                if c is not None:
                    cells[(r["did"], f, s)] = c
    for spec in a.extra:  # label=run_system@root
        label, rest = spec.split("=", 1)
        run_system, rroot = rest.split("@", 1) if rest.count("@") == 1 else rest.rsplit("@", 1)
        for r in rows:
            for f in folds:
                c = load(Path(rroot), r["did"], f, label, run_system)
                if c is not None:
                    cells[(r["did"], f, label)] = c
        systems.append(label)
    vix = [s for s in a.vixana.split(",") if s in systems]
    rng = np.random.default_rng(20261203)
    res = {"systems": systems, "accounting": {}, "pairs": {}}
    for s in systems:
        cs = [c for (d, f, ss), c in cells.items() if ss == s]
        walls = [c["wall"] for c in cs if c["wall"] is not None]
        res["accounting"][s] = {"cells": len(cs), "no_score": sum(1 for c in cs if c["score"] is None),
                                "not_valid_verdict": sum(1 for c in cs if c["verdict"] != "valid"),
                                "over_B": sum(1 for w in walls if w > BUDGET), "over_1.2B": sum(1 for w in walls if w > 1.2 * BUDGET),
                                "median_wall": float(np.median(walls)) if walls else None,
                                "max_wall": float(max(walls)) if walls else None}
    configs = {"impute10_timeNone": ("impute", 0.10, None), "impute0": ("impute", 0.0, None),
               "impute5": ("impute", 0.05, None), "impute20": ("impute", 0.20, None),
               "exclude": ("exclude", 0.0, None), "impute10_time1.2_all": ("impute", 0.10, 1.2),
               "exclude_time1.2_all": ("exclude", 0.0, 1.2)}
    for cname, (pol, pen, tr) in configs.items():
        block, ps = {}, []
        keys = [(v, c) for v in vix for c in systems if c != v]
        for v, c in keys:
            prs = pair(cells, rows, v, c, pol, pen, tr, folds_of)
            block[f"{v} vs {c}"] = {m: summarise(prs, m, rng) for m in (1e-12, 1e-3, 5e-3)}
            ps.append(block[f"{v} vs {c}"][1e-12]["wilcoxon_p"])
        for (k, _), hp in zip(block.items(), holm(ps)):
            block[k]["holm_p_all_pairs"] = hp
        res["pairs"][cname] = block
    res["friedman"] = {"no_time_rule": friedman(cells, rows, systems, None, folds_of),
                       "time1.2_all": friedman(cells, rows, systems, 1.2, folds_of)}
    Path(a.out).write_text(json.dumps(res, indent=1, default=str))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
