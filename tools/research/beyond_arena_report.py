"""RESEARCH_ONLY analysis of beyondarena_v1, exactly as fixed in docs/research/beyondarena_v1_preregistration.md.

    python3 -m tools.research.beyond_arena_report            # prints the tables, writes docs/research/beyondarena_v1_results.json

Per dataset: mean over the three official splits; a failed or timed-out cell gets the worst score any system
recorded on that split. Headline: average rank (lower is better) with the Friedman test; pairwise Vixana vs each
system: datasets won/lost, median relative difference (positive = Vixana better), Wilcoxon signed-rank p-value.
"""

from __future__ import annotations

import json
from collections import defaultdict

import numpy as np
from scipy import stats

from tools.research.beyond_arena import MANIFEST
from tools.research.datasets import REPO

RUNS = REPO / "artifacts" / "research_runs" / "beyondarena_v1"
OUT = REPO / "docs" / "research" / "beyondarena_v1_results.json"
VIXANA = "vixana_core_v5_5_1"
SYSTEMS = [VIXANA, "autogluon163", "flaml270", "h2o", "lightautoml", "mljar"]
NAMES = {VIXANA: "Vixana Core V5.5.1", "autogluon163": "AutoGluon 1.6.3", "flaml270": "FLAML 2.7.0",
         "h2o": "H2O AutoML 3.46.0.12", "lightautoml": "LightAutoML 0.4.2", "mljar": "mljar-supervised 1.3.2"}
HIGHER_BETTER = {"roc_auc"}


def _score(r: dict) -> float | None:
    s = r.get("independent_score")
    s = s.get("value") if isinstance(s, dict) else s
    return None if r["status"] != "PASS" or s is None else float(s)


def collect() -> dict:
    manifest = json.loads(MANIFEST.read_text())["datasets"]
    data = {}
    for d in manifest:
        metric = {"regression": "mae", "binary_classification": "roc_auc",
                  "multiclass_classification": "log_loss"}[d["problem_type"]]
        better = max if metric in HIGHER_BETTER else min
        worse = min if metric in HIGHER_BETTER else max
        cells, walls, fails = defaultdict(list), defaultdict(list), defaultdict(int)
        for split in range(len(d["splits"])):
            got = {}
            for s in SYSTEMS:
                p = RUNS / f"dev_{d['did']}" / f"fold{split}" / s / "receipt.json"
                r = json.loads(p.read_text()) if p.exists() else {"status": "MISSING"}
                got[s] = _score(r)
                if "resources" in r:
                    walls[s].append(r["resources"]["wall_seconds"])
            ok = [v for v in got.values() if v is not None]
            for s in SYSTEMS:
                if got[s] is None:
                    fails[s] += 1
                cells[s].append(got[s] if got[s] is not None else worse(ok))
        data[d["name"]] = {"metric": metric, "higher_better": better is max, "type": d["problem_type"],
                           "regime": d["regime"], "scores": {s: float(np.mean(cells[s])) for s in SYSTEMS},
                           "split_scores": dict(cells), "walls": dict(walls), "failures": dict(fails)}
    return data


def ranks(data: dict, names: list[str]) -> np.ndarray:
    rows = []
    for name in names:
        d = data[name]
        v = np.array([d["scores"][s] for s in SYSTEMS])
        rows.append(stats.rankdata(-v if d["higher_better"] else v))
    return np.array(rows)


def rel(d: dict, a: str, b: str) -> float:
    """Relative difference of a over b, positive when a is better."""
    x, y = d["scores"][a], d["scores"][b]
    return (x - y) / abs(y) if d["higher_better"] else (y - x) / abs(y)


def analyse(data: dict) -> dict:
    names = list(data)
    R = ranks(data, names)
    out = {"n_datasets": len(names), "avg_rank": {s: float(R[:, i].mean()) for i, s in enumerate(SYSTEMS)},
           "friedman_p": float(stats.friedmanchisquare(*[R[:, i] for i in range(len(SYSTEMS))]).pvalue),
           "wins_first": {s: int((R[:, i] == R.min(axis=1)).sum()) for i, s in enumerate(SYSTEMS)}}
    pair = {}
    for s in SYSTEMS[1:]:
        r = np.array([rel(data[n], VIXANA, s) for n in names])
        pair[s] = {"won": int((r > 0).sum()), "lost": int((r < 0).sum()), "tied": int((r == 0).sum()),
                   "median_rel": float(np.median(r)),
                   "wilcoxon_p": float(stats.wilcoxon(r).pvalue) if np.any(r != 0) else 1.0}
    out["pairwise_vixana"] = pair
    groups = {}
    for key in ("type", "regime"):
        for g in sorted({data[n][key] for n in names}):
            sub = [n for n in names if data[n][key] == g]
            Rg = ranks(data, sub)
            groups[f"{key}={g}"] = {"n": len(sub), "avg_rank": {s: float(Rg[:, i].mean()) for i, s in enumerate(SYSTEMS)},
                                    "vixana_won_lost": {s: [int(sum(rel(data[n], VIXANA, s) > 0 for n in sub)),
                                                            int(sum(rel(data[n], VIXANA, s) < 0 for n in sub))]
                                                        for s in SYSTEMS[1:]}}
    out["groups"] = groups
    out["wall_mean_s"] = {s: float(np.mean([w for d in data.values() for w in d["walls"].get(s, [])])) for s in SYSTEMS}
    out["wall_max_s"] = {s: float(np.max([w for d in data.values() for w in d["walls"].get(s, [])])) for s in SYSTEMS}
    out["failures"] = {s: int(sum(d["failures"].get(s, 0) for d in data.values())) for s in SYSTEMS}
    out["per_dataset_rank"] = {n: dict(zip(SYSTEMS, map(float, R[i]))) for i, n in enumerate(names)}
    return out


def main() -> int:
    data = collect()
    res = analyse(data)
    OUT.write_text(json.dumps({"schema": "vixana.research.beyondarena-results/1",
                               "execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED",
                               "setting": "300 s budget, 2 CPUs, 4 GiB, CPU only, no network, 3 official splits",
                               "systems": NAMES, "summary": res, "datasets": data}, indent=1))
    order = sorted(SYSTEMS, key=res["avg_rank"].get)
    print(f"{res['n_datasets']} datasets; Friedman p = {res['friedman_p']:.2g}")
    print(f"{'system':26} avg rank  1st  fails  mean wall  max wall")
    for s in order:
        print(f"{NAMES[s]:26} {res['avg_rank'][s]:8.2f} {res['wins_first'][s]:4d} {res['failures'][s]:6d} "
              f"{res['wall_mean_s'][s]:9.0f} {res['wall_max_s'][s]:9.0f}")
    print("\nVixana vs     won/lost  median rel  Wilcoxon p")
    for s, p in res["pairwise_vixana"].items():
        print(f"{NAMES[s]:26} {p['won']:2d}/{p['lost']:<2d}  {100 * p['median_rel']:+7.2f}%  {p['wilcoxon_p']:.3f}")
    print()
    for g, v in res["groups"].items():
        o = sorted(SYSTEMS, key=v["avg_rank"].get)
        print(f"{g} (n={v['n']}): " + ", ".join(f"{NAMES[s].split()[0]} {v['avg_rank'][s]:.2f}" for s in o))
    print()
    for n, d in data.items():
        best = (max if d["higher_better"] else min)(d["scores"].values())
        print(f"{n[:34]:34} {d['metric']:8} " + " ".join(
            f"{NAMES[s].split()[0][:6]}={d['scores'][s]:.4g}{'*' if d['scores'][s] == best else ''}" for s in SYSTEMS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
