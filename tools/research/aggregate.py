"""Aggregate fold receipts into a per-task results table with paired comparisons.

Failed or timed-out cells are reported, never dropped. Paired statistics use only
folds where both systems produced a score; the count of such folds is shown.

    python3 -m tools.research.aggregate --label b0_v1 --reference vixana_core --out docs/research/b0_results.md
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO, TASKS


def load(label: str) -> dict:
    cells: dict = defaultdict(dict)
    for path in sorted((REPO / "artifacts" / "research_runs" / label).glob("*/fold*/*/receipt.json")):
        if "quarantine" in str(path):
            continue
        r = json.loads(path.read_text())
        cells[(r["task"]["name"], r["system"])][r["official_fold"]["fold"]] = r
    return cells


def wilcoxon_p(diffs: list[float]) -> float | None:
    try:
        from scipy.stats import wilcoxon
        nz = [d for d in diffs if d != 0]
        return float(wilcoxon(nz).pvalue) if len(nz) >= 5 else None
    except Exception:
        return None


def summarize(label: str, reference: str) -> tuple[str, dict]:
    cells = load(label)
    order = list(TASKS)
    tasks = sorted({t for t, _ in cells}, key=lambda t: (order.index(t) if t in order else len(order), t))
    lines = [f"# Benchmark results — `{label}`", "",
             "Execution class: `RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED`. Scores are recomputed by the independent "
             "scorer from saved held-out predictions. Failed cells count as missing and are listed.", ""]
    summary: dict = {}
    for task in tasks:
        metric_id = next(iter(next(c for (tt, _), c in cells.items() if tt == task).values()))["task"]["metric_id"]
        higher = metric_id == "roc_auc"
        systems = sorted(s for tt, s in cells if tt == task)
        lines += [f"## {task} — {metric_id} ({'higher' if higher else 'lower'} is better)", "",
                  "| System | Folds scored | Mean | Std | Mean wall s | Max peak RSS MiB | Failures |",
                  "|---|---:|---:|---:|---:|---:|---|"]
        scores = {}
        for s in systems:
            folds = cells[(task, s)]
            vals = {f: r["independent_score"]["value"] for f, r in folds.items() if r["independent_score"]}
            fails = {f: r["status"] for f, r in folds.items() if not r["independent_score"]}
            walls = [r["resources"]["wall_seconds"] for r in folds.values()]
            rss = [r["resources"]["child_peak_rss_bytes"] or 0 for r in folds.values()]
            scores[s] = vals
            v = list(vals.values())
            lines.append(f"| {s} | {len(v)}/{len(folds)} | {np.mean(v):.4f} | {np.std(v, ddof=1) if len(v) > 1 else float('nan'):.4f} "
                         f"| {np.mean(walls):.1f} | {max(rss) / 2**20:.0f} | {fails or '—'} |" if v else
                         f"| {s} | 0/{len(folds)} | — | — | {np.mean(walls):.1f} | — | {fails} |")
            summary[(task, s)] = {"n": len(v), "mean": float(np.mean(v)) if v else None, "higher": higher,
                                  "wall": float(np.mean(walls)), "scores": vals}
        lines += ["", "Fold-level scores:", "", "| System | " + " | ".join(f"f{f}" for f in range(10)
                  if any(f in cells[(task, x)] for x in systems)) + " |"]
        fold_ids = [f for f in range(10) if any(f in cells[(task, x)] for x in systems)]
        lines.append("|---|" + "---:|" * len(fold_ids))
        for x in systems:
            row = []
            for f in fold_ids:
                r = cells[(task, x)].get(f)
                row.append("—" if r is None else (f"{r['independent_score']['value']:.4g}" if r["independent_score"] else r["status"]))
            lines.append(f"| {x} | " + " | ".join(row) + " |")
        lines += ["", "Budget, cost and model counts:", "",
                  "| System | Framework budget s | Max wall s | Wall ceiling s | Over ceiling | Mean CPU s | Models / fits |",
                  "|---|---:|---:|---:|---:|---:|---|"]
        for x in systems:
            rs = list(cells[(task, x)].values())
            budget = rs[0].get("framework_budget_seconds")
            ceil_ = rs[0]["isolation"]["wall_deadline_seconds"]
            walls_ = [r["resources"]["wall_seconds"] for r in rs]
            cpu = [r["resources"]["child_user_cpu_seconds"] + r["resources"]["child_sys_cpu_seconds"] for r in rs
                   if "source_sha256" in r.get("environment", {})]  # earlier receipts had cumulative CPU counters
            counts = []
            for r in rs:
                o = r["system_output"]
                cfg = o.get("config") or {}
                counts.append(o.get("physical_fit_count") or cfg.get("n_models") or
                              (len(o.get("ensemble_weights") or {}) or None) or cfg.get("best_estimator") or
                              cfg.get("final_n_estimators"))
            c = sorted({str(v) for v in counts if v is not None})
            lines.append(f"| {x} | {budget or '—'} | {max(walls_):.1f} | {ceil_} | {sum(w > ceil_ for w in walls_)} "
                         f"| {np.mean(cpu) if cpu else float('nan'):.1f} | {', '.join(c[:4])}{' …' if len(c) > 4 else ''} |")
        if reference in scores:
            lines += ["", f"Paired vs `{reference}` (positive Δ = system better than {reference}). Primary interval: "
                      "Nadeau–Bengio corrected resampled t (accounts for overlapping CV training sets); the naive t "
                      "interval and Wilcoxon p assume independent folds and are shown for reference only.", "",
                      "| System | Paired folds | Mean Δ | 95% CI corrected | 95% CI naive | Wins/Losses | Wilcoxon p (naive) |",
                      "|---|---:|---:|---:|---:|---:|---:|"]
            ref = scores[reference]
            from scipy.stats import t as tdist
            for s in systems:
                if s == reference:
                    continue
                common = sorted(set(ref) & set(scores[s]))
                if len(common) < 2:
                    continue
                d = [(scores[s][f] - ref[f]) * (1 if higher else -1) for f in common]
                m, sd, k = float(np.mean(d)), float(np.std(d, ddof=1)), len(d)
                r0 = cells[(task, reference)][common[0]]
                of = r0.get("official_fold") or {}
                ratio = (of["test_count"] / of["train_count"]) if "test_count" in of else 1 / (5 - 1)
                q = tdist.ppf(0.975, k - 1)
                h_naive = q * sd / math.sqrt(k)
                h_corr = q * sd * math.sqrt(1 / k + ratio)
                p = wilcoxon_p(d)
                lines.append(f"| {s} | {k} | {m:+.4g} | [{m - h_corr:+.4g}, {m + h_corr:+.4g}] | "
                             f"[{m - h_naive:+.4g}, {m + h_naive:+.4g}] | {sum(x > 0 for x in d)}/{sum(x < 0 for x in d)} | "
                             f"{'n/a' if p is None else f'{p:.3f}'} |")
        lines.append("")
    systems_all = sorted({s for _, s in summary})
    if len(tasks) > 1:
        lines += ["## Across tasks", "",
                  "Average rank per task (1 = best), computed on the folds every system scored in that task,"
                  " and per-task relative improvement of the mean over the reference.", "",
                  "| System | Tasks ranked | Mean rank | Tasks better than ref (mean) | Median rel. gain vs ref | Mean wall s |",
                  "|---|---:|---:|---:|---:|---:|"]
        ranks, gains, walls = {s: [] for s in systems_all}, {s: [] for s in systems_all}, {s: [] for s in systems_all}
        for task in tasks:
            present = {s: summary[(task, s)] for s in systems_all if (task, s) in summary and summary[(task, s)]["mean"] is not None}
            if len(present) != len(systems_all):
                continue
            common = set.intersection(*(set(v["scores"]) for v in present.values()))
            if len(common) < 2:
                continue
            present = {s: {**v, "mean": float(np.mean([v["scores"][f] for f in common]))} for s, v in present.items()}
            higher = next(iter(present.values()))["higher"]
            ordered = sorted(present, key=lambda s: -present[s]["mean"] if higher else present[s]["mean"])
            for r, s in enumerate(ordered, 1):
                ranks[s].append(r)
                walls[s].append(present[s]["wall"])
            if reference in present:
                ref = present[reference]["mean"]
                for s in present:
                    g = (present[s]["mean"] - ref) / abs(ref) if higher else (ref - present[s]["mean"]) / abs(ref)
                    gains[s].append(g)
        for s in systems_all:
            if ranks[s]:
                lines.append(f"| {s} | {len(ranks[s])} | {np.mean(ranks[s]):.2f} | {sum(g > 0 for g in gains[s])}/{len(gains[s])} "
                             f"| {np.median(gains[s]) * 100:+.2f}% | {np.mean(walls[s]):.1f} |")
        lines.append("")
    return "\n".join(lines), summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--reference", default="vixana_core")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    text, _ = summarize(a.label, a.reference)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
