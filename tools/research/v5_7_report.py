"""RESEARCH_ONLY analysis of Core V5.7 on the three benchmarks, with the rules fixed in the pre-registrations.

    python3 -m tools.research.v5_7_report amlb          # amlb_unseen_v1: V5.7 vs AutoGluon 1.6.3 (Amendment 1)
    python3 -m tools.research.v5_7_report amlb6         # amlb_unseen_v1: all six systems (Amendment 3)
    python3 -m tools.research.v5_7_report beyondarena   # 6 systems, V5.7 + AutoGluon regression from the re-run
    python3 -m tools.research.v5_7_report beyondarena_fallback  # sensitivity: a failed raw-strings re-run cell of
                                                        # AutoGluon or LightAutoML uses its original result instead
    python3 -m tools.research.v5_7_report corpus        # corpus_v1 confirmation (57 datasets, 120 s)

Per dataset: mean over the three splits; a failed or missing cell gets the worst score any system recorded on that
split (and counts as a failure). Average rank with the Friedman test; V5.7 vs each system: datasets won/lost,
median relative difference (positive = V5.7 better), Wilcoxon signed-rank p-value. Writes
``docs/research/v5_7_<benchmark>_results.json``.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import numpy as np
from scipy import stats

from tools.research.datasets import REPO

RUNS = REPO / "artifacts" / "research_runs"
V57 = "vixana_core_v5_7"
NAMES = {V57: "Vixana Core V5.7", "autogluon163": "AutoGluon 1.6.3", "autogluon": "AutoGluon 1.4.0",
         "flaml270": "FLAML 2.7.0", "flaml": "FLAML 2.6.0", "h2o": "H2O AutoML 3.46.0.12",
         "lightautoml": "LightAutoML 0.4.2", "mljar": "mljar-supervised 1.3.2",
         "vixana_core_v5_5_1": "Vixana Core V5.5.1"}
METRIC = {"regression": "mae", "binary": "roc_auc", "multiclass": "log_loss", "binary_classification": "roc_auc",
          "multiclass_classification": "log_loss", "mae": "mae", "roc_auc": "roc_auc", "log_loss": "log_loss"}
TYPE = {"mae": "regression", "roc_auc": "binary", "log_loss": "multiclass"}


def _datasets(bench: str) -> tuple[list[dict], dict[str, str], str]:
    """[{name, did, metric}], system -> run folder (per dataset type where it differs), setting."""
    if bench in ("amlb", "amlb6"):
        rows = json.loads((REPO / "docs/research/amlb_unseen_v1.json").read_text())["tasks"]
        ds = [{"name": r["name"], "did": r["did"], "metric": r["metric"]} for r in rows]
        systems = [V57, "autogluon163"] + (["flaml270", "h2o", "lightautoml", "mljar"] if bench == "amlb6" else [])
        return ds, {s: "amlb_unseen_v1" for s in systems}, \
            "amlb_unseen_v1: 31 unseen AMLB tasks, official folds 0-2, 300 s, 2 CPUs, 4 GiB, CPU only"
    if bench.startswith("beyondarena"):
        from tools.research.beyond_arena import MANIFEST
        rows = json.loads(MANIFEST.read_text())["datasets"]
        ds = [{"name": r["name"], "did": r["did"], "metric": METRIC[r["problem_type"]]} for r in rows]
        src = {V57: "beyondarena_v1_rerun", "autogluon163": "beyondarena_v1", "flaml270": "beyondarena_v1",
               "h2o": "beyondarena_v1", "lightautoml": "beyondarena_v1", "mljar": "beyondarena_v1"}
        return ds, src, ("beyondarena_v1 (23 datasets, 3 official splits, 300 s, 2 CPUs, 4 GiB, CPU only); V5.7 and "
                         "AutoGluon's regression and date/text cells and LightAutoML's date/text cells (given raw strings) from "
                         "beyondarena_v1_rerun, run after the V5.5.1 results were seen")
    rows = [r for r in json.loads((REPO / "docs/research/corpus_v1.json").read_text())["datasets"]
            if not r["excluded"] and r["split"] == "confirmation"]
    ds = [{"name": r["name"], "did": r["did"], "metric": METRIC[r["group"]]} for r in rows]
    return ds, {s: "corpus_v1_confirmation" for s in (V57, "autogluon163", "autogluon", "flaml")}, \
        "corpus_v1 confirmation (57 OpenML datasets, 3 folds, 120 s, 2 CPUs, 4 GiB, CPU only); seen in V5.x development"


AG_RERUN = {"emscad", "ghanas_indigenous_intel", "hotel_booking_demand", "kick"}  # classification with dates/text
LAMA_RERUN = {"early_learning_predictors", "emscad", "garments_worker_productivity", "ghanas_indigenous_intel",
              "hotel_booking_demand", "kick", "mutual_funds_india", "sf_permit_time", "wine_world_cost"}  # dates/text


def _folder(bench: str, src: dict, system: str, d: dict) -> str:
    """BeyondArena: AutoGluon's regression and date/text cells come from the raw-strings re-run."""
    if bench.startswith("beyondarena") and system == "autogluon163" and (d["metric"] == "mae" or d["name"] in AG_RERUN):
        return "beyondarena_v1_rerun"
    if bench.startswith("beyondarena") and system == "lightautoml" and d["name"] in LAMA_RERUN:
        return "beyondarena_v1_rerun"
    return src[system]


def _score(path) -> tuple[float | None, float | None]:
    if not path.exists():
        return None, None
    r = json.loads(path.read_text())
    s = r.get("independent_score")
    s = s.get("value") if isinstance(s, dict) else s
    wall = r.get("resources", {}).get("wall_seconds")
    return (None if r.get("status") != "PASS" or s is None else float(s)), wall


def collect(bench: str) -> tuple[dict, list[str], str]:
    ds, src, setting = _datasets(bench)
    systems = list(src)
    data = {}
    for d in ds:
        hb = d["metric"] == "roc_auc"
        cells, walls, fails = defaultdict(list), defaultdict(list), defaultdict(int)
        for k in range(3):
            got = {}
            for s in systems:
                folder = _folder(bench, src, s, d)
                v, w = _score(RUNS / folder / f"dev_{d['did']}" / f"fold{k}" / s / "receipt.json")
                if v is None and bench == "beyondarena_fallback" and folder != src[s]:
                    v, w = _score(RUNS / src[s] / f"dev_{d['did']}" / f"fold{k}" / s / "receipt.json")
                got[s] = v
                if w is not None:
                    walls[s].append(w)
            ok = [v for v in got.values() if v is not None]
            for s in systems:
                if got[s] is None:
                    fails[s] += 1
                cells[s].append(got[s] if got[s] is not None else ((min if hb else max)(ok) if ok else np.nan))
        data[d["name"]] = {"metric": d["metric"], "type": TYPE[d["metric"]], "higher_better": hb,
                           "scores": {s: float(np.mean(cells[s])) for s in systems}, "split_scores": dict(cells),
                           "walls": dict(walls), "failures": dict(fails)}
    return data, systems, setting


def rel(d: dict, a: str, b: str) -> float:
    x, y = d["scores"][a], d["scores"][b]
    return (x - y) / abs(y) if d["higher_better"] else (y - x) / abs(y)


def analyse(data: dict, systems: list[str]) -> dict:
    names = [n for n in data if all(np.isfinite(data[n]["scores"][s]) for s in systems)]

    def ranks(sub):
        return np.array([stats.rankdata([-data[n]["scores"][s] if data[n]["higher_better"] else data[n]["scores"][s]
                                         for s in systems]) for n in sub])

    def pair(sub, s):
        r = np.array([rel(data[n], V57, s) for n in sub])
        return {"won": int((r > 0).sum()), "lost": int((r < 0).sum()), "median_rel": float(np.median(r)),
                "wilcoxon_p": float(stats.wilcoxon(r).pvalue) if len(r) > 1 and np.any(r != 0) else 1.0}

    R = ranks(names)
    out = {"n_datasets": len(names), "n_incomplete": len(data) - len(names),
           "avg_rank": {s: float(R[:, i].mean()) for i, s in enumerate(systems)},
           "wins_first": {s: int((R[:, i] == R.min(axis=1)).sum()) for i, s in enumerate(systems)},
           "pairwise_v5_7": {s: pair(names, s) for s in systems[1:]}}
    if len(systems) > 2:
        out["friedman_p"] = float(stats.friedmanchisquare(*[R[:, i] for i in range(len(systems))]).pvalue)
    out["by_type"] = {}
    for t in ("binary", "multiclass", "regression"):
        sub = [n for n in names if data[n]["type"] == t]
        if sub:
            Rt = ranks(sub)
            out["by_type"][t] = {"n": len(sub), "avg_rank": {s: float(Rt[:, i].mean()) for i, s in enumerate(systems)},
                                 "pairwise_v5_7": {s: pair(sub, s) for s in systems[1:]}}
    out["wall_mean_s"] = {s: float(np.mean([w for d in data.values() for w in d["walls"].get(s, [])] or [np.nan])) for s in systems}
    out["wall_max_s"] = {s: float(np.max([w for d in data.values() for w in d["walls"].get(s, [])] or [np.nan])) for s in systems}
    out["failures"] = {s: int(sum(d["failures"].get(s, 0) for d in data.values())) for s in systems}
    out["per_dataset_rel_v5_7"] = {n: {s: rel(data[n], V57, s) for s in systems[1:]} for n in names}
    return out


def main() -> int:
    bench = sys.argv[1]
    data, systems, setting = collect(bench)
    res = analyse(data, systems)
    (REPO / f"docs/research/v5_7_{bench}_results.json").write_text(json.dumps(
        {"schema": "vixana.research.v5_7-results/1", "execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED",
         "benchmark": bench, "setting": setting, "systems": {s: NAMES[s] for s in systems}, "summary": res,
         "datasets": data}, indent=1, default=float))
    print(setting)
    print(f"{res['n_datasets']} complete datasets ({res['n_incomplete']} incomplete)"
          + (f"; Friedman p = {res['friedman_p']:.2g}" if "friedman_p" in res else ""))
    for s in sorted(systems, key=res["avg_rank"].get):
        print(f"  {NAMES[s]:26} rank {res['avg_rank'][s]:.2f}  1st {res['wins_first'][s]:3d}  fails {res['failures'][s]:3d}"
              f"  wall {res['wall_mean_s'][s]:5.0f}/{res['wall_max_s'][s]:5.0f}")
    for s, p in res["pairwise_v5_7"].items():
        print(f"  V5.7 vs {NAMES[s]:24} {p['won']:2d}/{p['lost']:<2d} median {100 * p['median_rel']:+6.2f}%  p={p['wilcoxon_p']:.3f}")
    for t, v in res["by_type"].items():
        print(f"  {t} (n={v['n']}): " + ", ".join(f"{NAMES[s]} {v['avg_rank'][s]:.2f}" for s in sorted(systems, key=v['avg_rank'].get)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
