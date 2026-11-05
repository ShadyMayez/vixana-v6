"""RESEARCH_ONLY: build ``dataset_benchmarks/`` — one folder per benchmark Vixana was developed or tested on, with
its dataset list, its data files and a results document (Vixana against every other system), generated from the
run receipts. Re-run it to refresh (e.g. while vs_autogluon_v1 is running).

    python3 -m tools.research.dataset_benchmarks

Data files are hard links to the local OpenML cache (no extra disk space) under ``<benchmark>/data/``, which Git
ignores; ``fetch.sh`` in each folder downloads them again from OpenML where they came from there.
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, DEV_DATASETS

ROOT = REPO / "dataset_benchmarks"
RUNS = REPO / "artifacts" / "research_runs"
DOCS = REPO / "docs" / "research"
EPS = 1e-12

# name, title, role, manifest (json, key), [(run label, section title)], reports, protocol
BENCHMARKS = [
    ("01_dev_v1", "Development suite dev_v1", "DEVELOPMENT — Vixana was designed on these datasets; not evidence",
     None, [("dev_v1", "Core versions V1 → V5.1 (5-fold, various budgets)"),
            ("g1_dev_v1", "G1 GPU settings test (600 s, 2 CPUs, GTX 1650)"),
            ("g1_dev_fast", "G1 fast versions (150 s; incomplete, stopped)"),
            ("small_dev_v1", "V5.7.1 small-data test (training rows cut to 50/200; 60 s)")],
     ["V2_V5_COMPARISON.md", "V5_1_ABLATIONS.md", "G1_V5_7_1_RESULTS.md"],
     "Seeded 5-fold splits of 14 OpenML datasets; budgets per section."),
    ("02_b0_v1", "B0 baseline (credit-g, california, covertype)", "DEVELOPMENT — early baseline",
     ("b0_protocol.json", None), [("b0_v1", "B0, 10 folds")], ["b0_v1_results.md"], "See b0_protocol.json."),
    ("03_corpus_v1", "corpus_v1 (OpenML CC18 / CTR23 / TabArena tables)",
     "DEVELOPMENT AND CONFIRMATION of V5.1–V5.6 (sealed confirmation, then reference set)",
     ("corpus_v1.json", "datasets"), [("corpus_v1_design", "Design runs (Vixana variants only)"),
                                       ("corpus_v1_confirmation", "Confirmation, 120 s"),
                                       ("corpus_v1_b300_confirmation", "Confirmation, 300 s")],
     ["CONFIRMATION_V5_2.md", "CORE_V5_1_FROZEN.md"], "OpenML task splits; 120 s or 300 s, 2 CPUs, 4 GiB."),
    ("04_corpus_fe_v1", "corpus_fe_v1 (12 UCI tables with dates or text)", "DEVELOPMENT of V5.7 preparation",
     ("corpus_fe_v1.json", "datasets"), [("corpus_fe_v1", "V5.7 development, 120 s")], ["SESSION_REPORT_V5_7.md"],
     "Seeded splits, 120 s, 2 CPUs, 4 GiB."),
    ("05_beyondarena_v1", "BeyondArena v1 (23 datasets, TabArena team 2026)",
     "UNSEEN — pre-registered for V5.5.1; V5.7 re-run is post-hoc",
     ("beyondarena_v1.json", "datasets"), [("beyondarena_v1", "Pre-registered run (V5.5.1 and 5 AutoML systems)"),
                                           ("beyondarena_v1_rerun", "Post-hoc re-run (V5.7; AutoGluon and LightAutoML with raw strings)")],
     ["beyondarena_v1_preregistration.md", "SESSION_REPORT_V5_7.md"], "Seeded splits, folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU."),
    ("06_amlb_unseen_v1", "amlb_unseen_v1 (31 AutoML Benchmark tasks)", "UNSEEN — main pre-registered CPU benchmark (V5.7)",
     ("amlb_unseen_v1.json", "tasks"), [("amlb_unseen_v1", "V5.7 vs 5 AutoML systems")],
     ["amlb_unseen_v1_preregistration.md", "SESSION_REPORT_V5_7.md"], "Official OpenML folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU."),
    ("07_gpu_unseen_v1", "gpu_unseen_v1 / gpu_local_v1 (12 of 29 unseen tasks run)", "UNSEEN — first GPU check (G1)",
     ("gpu_local_v1.json", "tasks"), [("gpu_unseen_v1", "G1, V5.7.1 and AutoGluon 1.6.3 (best, extreme), fold 0")],
     ["gpu_local_v1_preregistration.md", "gpu_local_v1_results.md"], "Seeded 10-fold, fold 0, 300 s, 2 CPUs, 8 GiB, GTX 1650."),
    ("08_vs_autogluon_v1", "vs_autogluon_v1 (70 unseen OpenML tasks, stages S → XL)",
     "UNSEEN — the large staged comparison (running)",
     ("vs_autogluon_v1.json", "tasks"), [("vs_autogluon_v1", "All stages so far")],
     ["vs_autogluon_v1_preregistration.md", "VS_AUTOGLUON_LOG.md"], "See the pre-registration (stage budgets)."),
]


def load(label: str) -> dict[tuple, dict[str, list]]:
    """{(dataset id, name, metric): {system: [(fold, score or None, wall)]}}"""
    out: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for f in (RUNS / label).glob("*/fold*/*/receipt.json"):
        d = json.loads(f.read_text())
        t = d["task"]
        key = (t.get("dataset_id") or t.get("name"), t.get("dataset_name") or t.get("name"), t["metric_id"])
        out[key][d["system"]].append((d["official_fold"]["fold"], d["independent_score"]["value"]
                                      if d["status"] == "PASS" else None, d["resources"]["wall_seconds"]))
    return out


def task_scores(data: dict) -> tuple[dict, dict, dict]:
    """Per task and system: mean score over folds (failed fold -> worst score any system got on that fold)."""
    scores, fails, walls = {}, defaultdict(int), defaultdict(list)
    for key, systems in data.items():
        hi = key[2] == "roc_auc"
        folds = sorted({f for runs in systems.values() for f, _, _ in runs})
        worst = {}
        for f in folds:
            vals = [s for runs in systems.values() for ff, s, _ in runs if ff == f and s is not None]
            worst[f] = (min(vals) if hi else max(vals)) if vals else None
        scores[key] = {}
        for sys_, runs in systems.items():
            got = {f: s for f, s, _ in runs}
            if set(got) != set(folds):
                continue  # incomplete
            vals = []
            for f in folds:
                if got[f] is None:
                    fails[sys_] += 1
                    if worst[f] is None:
                        break
                    vals.append(worst[f])
                else:
                    vals.append(got[f])
            else:
                scores[key][sys_] = float(np.mean(vals))
            walls[sys_] += [w for _, _, w in runs]
    return scores, fails, walls


def rel(a: float, b: float, metric: str) -> float:
    if not b:
        return 0.0
    return (a - b) / abs(b) if metric == "roc_auc" else (b - a) / abs(b)


def pairwise(scores: dict, a: str, b: str) -> tuple:
    r = np.asarray([rel(v[a], v[b], k[2]) for k, v in scores.items() if a in v and b in v])
    if not len(r):
        return None
    nz = r[np.abs(r) > EPS]
    p = float(wilcoxon(nz).pvalue) if len(nz) > 1 else float("nan")
    return len(r), int((r > EPS).sum()), int((r < -EPS).sum()), int((np.abs(r) <= EPS).sum()), float(np.median(r)), p


def ranks(scores: dict, systems: list[str]) -> dict[str, float]:
    keys = [k for k, v in scores.items() if all(s in v for s in systems)]
    if not keys:
        return {}
    acc = defaultdict(list)
    for k in keys:
        vals = np.asarray([scores[k][s] for s in systems])
        order = -vals if k[2] == "roc_auc" else vals
        from scipy.stats import rankdata
        for s, rnk in zip(systems, rankdata(order)):
            acc[s].append(rnk)
    return {s: float(np.mean(v)) for s, v in acc.items()} | {"_tasks": len(keys)}


def section(label: str, title: str) -> str:
    data = load(label)
    if not data:
        return f"### {title} (`{label}`)\n\nNo receipts yet.\n"
    scores, fails, walls = task_scores(data)
    systems = sorted({s for v in scores.values() for s in v})
    vix = [s for s in systems if s.startswith("vixana")]
    others = [s for s in systems if not s.startswith("vixana")]
    lines = [f"### {title} (`{label}`)", ""]
    if others and len(vix) <= 6:
        rk = ranks(scores, systems)
        if rk:
            lines += [f"**Average rank** over the {rk.pop('_tasks')} tasks every system finished (1 = best):", "",
                      "| System | Avg rank | Failed runs | Mean wall (s) |", "|---|---|---|---|"]
            for s in sorted(rk, key=rk.get):
                lines.append(f"| {s} | {rk[s]:.2f} | {fails[s]} | {np.mean(walls[s]):.0f} |")
            lines.append("")
    pairs = [(v, o) for v in vix for o in others] or [(v, w) for i, v in enumerate(vix) for w in vix[i + 1:]][:20]
    if pairs:
        lines += ["**Vixana against each system** (per task, mean over folds; positive median = Vixana better):", "",
                  "| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |",
                  "|---|---|---|---|---|---|---|---|"]
        for a, b in pairs:
            pr = pairwise(scores, a, b)
            if pr:
                lines.append(f"| {a} | {b} | {pr[0]} | {pr[1]} | {pr[2]} | {pr[3]} | {pr[4] * 100:+.2f}% | {pr[5]:.3g} |")
        lines.append("")
    if len(systems) <= 7:
        lines += ["<details><summary>Per-task scores (mean over folds; best in bold)</summary>", "",
                  "| Dataset | Metric | " + " | ".join(systems) + " |", "|---|---|" + "---|" * len(systems)]
        for k in sorted(scores, key=lambda k: str(k[1]).lower()):
            v = scores[k]
            if not v:
                continue
            best = max(v.values()) if k[2] == "roc_auc" else min(v.values())
            cells = [("**%.5g**" if v[s] == best else "%.5g") % v[s] if s in v else "–" for s in systems]
            lines.append(f"| {k[0]} {str(k[1])[:28]} | {k[2]} | " + " | ".join(cells) + " |")
        lines += ["", "</details>", ""]
    return "\n".join(lines)


def datasets_for(name: str, manifest, labels) -> list[dict]:
    rows = []
    if name == "01_dev_v1":
        rows = [{"did": d, "metric": m} for d, (m, _) in DEV_DATASETS.items()]
    elif manifest:
        doc = json.loads((DOCS / manifest[0]).read_text())
        items = doc[manifest[1]] if manifest[1] else doc.get("tasks") or doc.get("datasets") or []
        for it in items if isinstance(items, list) else []:
            if isinstance(it, dict):
                if "did" not in it and "uci" in it:  # corpus_fe_v1: UCI tables cached as 9,000,000 + UCI id
                    it = {**it, "did": 9_000_000 + it["uci"]}
                rows.append({k: it.get(k) for k in ("did", "name", "group", "metric", "n", "p", "k", "stratum",
                                                     "task_id", "openml_task_id") if it.get(k) is not None})
    if not rows:  # fall back to what the receipts ran
        seen = {}
        for label, _ in labels:
            for k in load(label):
                seen[k[0]] = {"did": k[0], "name": k[1], "metric": k[2]}
        rows = list(seen.values())
    return rows


def link_data(folder: Path, rows: list[dict]) -> int:
    n = 0
    for r in rows:
        did = r.get("did")
        src = CACHE / str(did)
        if not did or not src.is_dir():
            continue
        dst = folder / "data" / str(did)
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            t = dst / f.name
            if f.is_file() and not t.exists():
                try:
                    os.link(f, t)
                except OSError:
                    t.symlink_to(f)
        n += 1
    return n


def main() -> int:
    ROOT.mkdir(exist_ok=True)
    (ROOT / ".gitignore").write_text("*/data/\n")
    index = ["# Dataset benchmarks", "",
             "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Every benchmark Vixana was developed or tested on: its dataset "
             "list, its data (`data/`, hard links to the local OpenML cache, not in Git; `fetch.sh` downloads it "
             "again) and a results document generated from the run receipts by "
             "`python3 -m tools.research.dataset_benchmarks`.", "",
             "**Role matters:** results on DEVELOPMENT benchmarks are not evidence (Vixana was tuned on them); claims "
             "come only from UNSEEN benchmarks. Where a pre-registered report exists, its numbers are the "
             "authority; this generated summary uses one simple rule for every benchmark (failed fold = worst score "
             "on that fold).", "",
             "| Folder | Benchmark | Role | Datasets |", "|---|---|---|---|"]
    for name, title, role, manifest, labels, reports, protocol in BENCHMARKS:
        folder = ROOT / name
        folder.mkdir(exist_ok=True)
        rows = datasets_for(name, manifest, labels)
        if name == "04_corpus_fe_v1":
            rows = [{**r, "source": "UCI (see docs/research/corpus_fe_v1.json for the download URLs)"} for r in rows]
        (folder / "datasets.json").write_text(json.dumps(rows, indent=1))
        linked = link_data(folder, rows)
        dids = [str(r["did"]) for r in rows if isinstance(r.get("did"), int) and r["did"] < 8_000_000]
        (folder / "fetch.sh").write_text("#!/usr/bin/env bash\n# Download the OpenML datasets of this benchmark into data/.\n"
                                         "set -euo pipefail\ncd \"$(dirname \"$0\")\"\nfor did in " + " ".join(dids) +
                                         "; do\n  mkdir -p data/$did\n  curl -sfL -o data/$did/description.xml "
                                         "https://www.openml.org/api/v1/data/$did\n  url=$(grep -o '<oml:parquet_url>[^<]*' "
                                         "data/$did/description.xml | cut -d'>' -f2)\n  [ -n \"$url\" ] && curl -sfL -o "
                                         "data/$did/dataset_$did.pq \"$url\"\ndone\n")
        os.chmod(folder / "fetch.sh", 0o755)
        doc = [f"# {title}", "", f"**Role:** {role}", "", f"**Protocol:** {protocol}", "",
               "**Reports:** " + ", ".join(f"[`{r}`](../../docs/research/{r})" for r in reports), "",
               f"**Datasets:** {len(rows)} (`datasets.json`; data files in `data/`: {linked}). Metrics: ROC AUC for "
               "binary (higher better), log loss for multiclass and MAE for regression (lower better).", "",
               "## Results (generated from the receipts)", ""]
        doc += [section(label, t) for label, t in labels]
        (folder / "README.md").write_text("\n".join(doc))
        index.append(f"| [{name}]({name}/README.md) | {title} | {role} | {len(rows)} |")
        print(name, len(rows), "datasets,", linked, "linked", flush=True)
    (ROOT / "README.md").write_text("\n".join(index) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
