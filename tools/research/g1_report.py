"""RESEARCH_ONLY: write ``docs/research/G1_V5_7_1_RESULTS.md`` from the run receipts — every G1 and V5.7.1 cell, its
score, and every pairwise win/loss. Re-run it to refresh the document; nothing is typed in by hand except the
fixed notes at the end.

    python3 -m tools.research.g1_report
"""

from __future__ import annotations

import glob
import json
from collections import defaultdict

import numpy as np
from scipy.stats import wilcoxon

from tools.research.datasets import REPO

RUNS = REPO / "artifacts" / "research_runs"
OUT = REPO / "docs" / "research" / "G1_V5_7_1_RESULTS.md"
EPS = 1e-12


def cells(*labels: str) -> dict[tuple, dict[str, dict]]:
    """{(dataset id, name, fold, metric): {system: receipt summary}} over the given run labels."""
    out: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for label in labels:
        for f in glob.glob(str(RUNS / label / "dev_*" / "fold*" / "*" / "receipt.json")):
            d = json.load(open(f))
            key = (d["task"]["dataset_id"], d["task"].get("dataset_name") or "", d["official_fold"]["fold"],
                   d["task"]["metric_id"])
            out[key][d["system"]] = {"status": d["status"], "wall": d["resources"]["wall_seconds"],
                                     "score": d["independent_score"]["value"] if d["status"] == "PASS" else None}
    return out


def rel(a: float, b: float, metric: str) -> float:
    """Relative difference, positive = ``a`` better."""
    if metric == "roc_auc":
        return (a - b) / abs(b) if b else 0.0
    return (b - a) / abs(b) if b else 0.0


def pair(data: dict, a: str, b: str, keys: list | None = None) -> str:
    rs, fa, fb = [], 0, 0
    for k in keys or sorted(data):
        x, y = data[k].get(a), data[k].get(b)
        if x is None or y is None:
            continue
        xs, ys, hi = x["score"], y["score"], k[3] == "roc_auc"
        if xs is None and ys is None:
            continue
        if xs is None:
            fa, xs = fa + 1, ys * (0.9 if hi else 1.1)
        if ys is None:
            fb, ys = fb + 1, xs * (0.9 if hi else 1.1)
        rs.append(rel(xs, ys, k[3]))
    if not rs:
        return f"| {a} | {b} | 0 | – | – | – | – | – | – |"
    r = np.asarray(rs)
    nz = r[np.abs(r) > EPS]
    p = wilcoxon(nz).pvalue if len(nz) > 1 else float("nan")
    return (f"| {a} | {b} | {len(r)} | {int((r > EPS).sum())} | {int((r < -EPS).sum())} | {int((np.abs(r) <= EPS).sum())} "
            f"| {np.median(r) * 100:+.2f}% | {np.mean(r) * 100:+.2f}% | {p:.3f} | {fa}/{fb} |")


PAIR_HEAD = ("| A | B | cells | A won | A lost | tied | median (A better +) | mean | Wilcoxon p | failures A/B |\n"
             "|---|---|---|---|---|---|---|---|---|---|")


def table(data: dict, systems: list[str], fold_label=None) -> str:
    head = "| dataset | fold | metric | " + " | ".join(s.split("@")[-1] if "@" in s else s for s in systems) + " |"
    rows = [head, "|" + "---|" * (3 + len(systems))]
    for k in sorted(data, key=lambda k: (k[0], k[2])):
        vals = []
        for s in systems:
            c = data[k].get(s)
            vals.append("–" if c is None else ("**" + c["status"] + "**" if c["score"] is None else f"{c['score']:.5g}"))
        fold = fold_label(k[2]) if fold_label else str(k[2])
        rows.append(f"| {k[0]} {k[1][:24]} | {fold} | {k[3]} | " + " | ".join(vals) + " |")
    return "\n".join(rows)


def walls(data: dict, systems: list[str]) -> str:
    parts = []
    for s in systems:
        w = [c[s]["wall"] for c in data.values() if s in c]
        if w:
            parts.append(f"{s} {np.mean(w):.0f} s")
    return "Mean wall time per cell: " + ", ".join(parts) + "."


def section_dev() -> str:
    d = cells("g1_dev_v1")
    arms = ["vixana_g1@off", "vixana_g1@full", "vixana_g1@kumo", "vixana_g1@nokumo"]
    return "\n".join([
        "## 1. G1 settings test — `g1_dev_v1` (development data)",
        "",
        "13 development datasets × folds 0–1, 600 s, 2 CPUs, GTX 1650 4 GB. `off` = GPU off (identical to V5.7); "
        "`full` = Kumo + TabICL + TabDPT; `kumo` = Kumo only (chosen, frozen as G1); `nokumo` = TabICL + TabDPT "
        "(dropped after 17 cells, owner decision). Scores: ROC AUC (higher better), log loss and MAE (lower better).",
        "", PAIR_HEAD, pair(d, "vixana_g1@full", "vixana_g1@off"), pair(d, "vixana_g1@kumo", "vixana_g1@off"),
        pair(d, "vixana_g1@nokumo", "vixana_g1@off"), pair(d, "vixana_g1@kumo", "vixana_g1@full"), "",
        walls(d, arms), "", table(d, arms), ""])


def section_fast() -> str:
    d = cells("g1_dev_v1", "g1_dev_fast")
    arms = ["vixana_g1@off", "vixana_g1@kumo", "vixana_g1@fast_off", "vixana_g1@fast_kumo", "vixana_g1@lite_kumo",
            "vixana_g1@fast", "vixana_g1@lite"]
    d = {k: v for k, v in d.items() if any(a in v for a in arms[2:])}
    return "\n".join([
        "## 2. Fast versions — `g1_dev_fast` (development data, 150 s budget)",
        "",
        "Same cells as section 1 at a 150 s budget. `fast_off` = V5.7 at 150 s; `fast_kumo` = G1 at 150 s; "
        "`lite_kumo` = Kumo + one LightGBM + stacking (no CPU portfolio); `fast`/`lite` = the same with all three "
        "FMs (stopped after 9 cells when Kumo-only was chosen). **May be incomplete while the run is going.**",
        "", PAIR_HEAD, pair(d, "vixana_g1@fast_kumo", "vixana_g1@kumo"), pair(d, "vixana_g1@lite_kumo", "vixana_g1@kumo"),
        pair(d, "vixana_g1@fast_kumo", "vixana_g1@fast_off"), pair(d, "vixana_g1@lite_kumo", "vixana_g1@fast_off"),
        pair(d, "vixana_g1@fast_off", "vixana_g1@off"), "", walls(d, arms), "", table(d, arms), ""])


def section_small() -> str:
    d = cells("small_dev_v1")
    arms = ["vixana_core_v5_7", "vixana_core_v5_7_1@p0", "vixana_core_v5_7_1@p1", "vixana_core_v5_7_1@p5", "autogluon163"]
    label = lambda f: ("50 rows" if f < 2 else "200 rows") + f", fold {f % 2}"
    return "\n".join([
        "## 3. Small-data test for V5.7.1 — `small_dev_v1` (development data)",
        "",
        "8 development classification datasets; training rows cut to a seeded stratified 50 or 200 (folds 0–1); "
        "the full test fold is scored. 60 s, 2 CPUs. `p1` (calibration off below 400 rows, 1 pseudo-row prior) "
        "is frozen as V5.7.1; `p0` and `p5` were the alternatives. AutoGluon 1.6.3 best_quality.",
        "", PAIR_HEAD] + [pair(d, a, "vixana_core_v5_7") for a in arms[1:]] +
        [pair(d, a, "autogluon163") for a in arms[:4]] + ["", walls(d, arms), "", table(d, arms, label), ""])


def section_local() -> str:
    tasks = {t["did"] for t in json.loads((REPO / "docs/research/gpu_local_v1.json").read_text())["tasks"]}
    d = {k: v for k, v in cells("gpu_unseen_v1").items() if k[0] in tasks and k[2] == 0}
    arms = ["vixana_g1", "vixana_core_v5_7_1", "autogluon163", "autogluon163gpu"]
    return "\n".join([
        "## 4. Unseen tasks on this machine — `gpu_local_v1`",
        "",
        "12 tasks no Vixana version had seen (seeded draw from `gpu_unseen_v1`), fold 0, 300 s, 2 CPUs, 8 GiB, "
        "GTX 1650, no network, one system on the GPU at a time. Pre-registered: G1 vs AutoGluon 1.6.3 "
        "`extreme_quality` (`autogluon163gpu`). Post-hoc (amendment 2, after that result was seen): V5.7.1 and "
        "AutoGluon `best_quality` (`autogluon163`, CPU).",
        "", PAIR_HEAD, pair(d, "vixana_g1", "autogluon163gpu"), pair(d, "vixana_g1", "autogluon163"),
        pair(d, "vixana_core_v5_7_1", "autogluon163"), pair(d, "vixana_g1", "vixana_core_v5_7_1"),
        pair(d, "autogluon163", "autogluon163gpu"), "", walls(d, arms), "", table(d, arms), ""])


NOTES = """## 5. Other checks

- **Iris (owner's file, app split seed 42, 40 train / 10 test)** — post-hoc check of the fix, not used to choose
  it: V5.7 log loss 1.60 (temperature 0.25), V5.7.1 0.478; accuracy 0.80 for both. In the app: 1.85 → 0.478.
- **App = research, exactly:** the app's V5.7.1 model and `run_vixana_core_v5_7_1` on the same data, seed 42, no
  time budget: max prediction difference 0.0 on Iris (40 rows, guard), 200-row multiclass (guard), 480-row binary
  and 480-row regression (plain V5.7). The app's own tests: 9 passed.
- **GPU off = V5.7 exactly** (G1 with no GPU member): max difference 0.0 on binary, regression and multiclass.

## 6. Failures and set-aside runs

- `g1_dev_v1` dev_1067 fold 1 `@off`: failed because my own unpinned GPU test starved the machine; set aside
  and re-run (PASS). dev_1464 fold 0 `@full`: run before the LightGBM name fix (':' in column names); set aside
  and re-run (PASS). One `@nokumo` cell cut off when that arm was dropped.
- `g1_dev_fast` dev_1067 fold 0 `@lite`: cut off when the full-FM fast arms were stopped.
- `gpu_local_v1`: AutoGluon extreme trained no model on eeg-eye-state in 300 s (counted as a failure, by the
  pre-registered rule). No Vixana failures.

## 7. Limits

Development tests (1–3) are on data used to build Vixana; only section 4 is unseen, and it is 12 tasks, one fold,
one 4 GB GPU. The large multi-angle comparison is `vs_autogluon_v1_plan.md`.
"""


def main() -> int:
    OUT.write_text("\n".join([
        "# G1 and V5.7.1 — every test, every win and loss (2026-11-03)", "",
        "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Generated by `python3 -m tools.research.g1_report` from the run "
        "receipts in `artifacts/research_runs/` (independent scorer). Relative difference: positive = the first "
        "system is better. Ties are exact equal scores. Failed cells take the other system's score worsened by 10%.",
        "", section_dev(), section_fast(), section_small(), section_local(), NOTES]))
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
