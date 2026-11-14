"""RESEARCH_ONLY vs_autogluon_v1 (``docs/research/vs_autogluon_v1_preregistration.md``): Vixana (G1.1 on GPU,
V5.7.1 on CPU) vs AutoGluon 1.6.3 (best_quality on CPU, extreme_quality on GPU) on ~70 unseen OpenML tasks, run in
stages from the smallest tables to the largest, with a stop-and-fix gate after each stage.

    python3 -m tools.research.vs_ag select           # writes docs/research/vs_autogluon_v1.json (before any run)
    python3 -m tools.research.vs_ag build            # parquet + description into the local OpenML cache
    python3 -m tools.research.vs_ag run --stage S --systems vixana_g1_1 --cpu-offset 0 ...
    python3 -m tools.research.vs_ag gate --stage S   # the pre-registered stage analysis

Pool: every active OpenML dataset (one call to the list API, with its qualities), not used by any earlier Vixana
corpus or benchmark (``gpu_unseen.used`` plus all of ``gpu_unseen_v1`` and its 17 untouched tasks, which are kept as
the reserve for checking fixes), by OpenML id and by name (containment). One dataset per name family (the name with
digits and punctuation cut off: BNG(...), fri_c..., QSAR-TID-... each count once). Strata by rows: S 100-1,000,
M 1,000-10,000, L 10,000-100,000, XL 100,000-500,000; per stratum a seeded draw by task type, each draw checked
(single default target, parquet file, target values fit the task type: a regression target is numeric with more
than 20 distinct values, a classification target has exactly the listed number of classes) and replaced by the next
one in the seeded order if it fails. Also dropped before the draw: a second dataset with the same rows x features
shape (copies under another name), benchmark subsamples (``_seed_``, ``nrows``) and names with a ``test`` token.
The first draw (draft 0, no run) let in copies and 0/1 targets as regression; this rule replaced it before any run.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, run
from tools.research.gpu_unseen import API, _get, norm, used

MANIFEST = REPO / "docs" / "research" / "vs_autogluon_v1.json"
SEED = 20261104
STRATA = {"S": (100, 1_000), "M": (1_000, 10_000), "L": (10_000, 100_000), "XL": (100_000, 500_000)}
DRAW = {"S": {"binary": 8, "multiclass": 6, "regression": 6}, "M": {"binary": 8, "multiclass": 6, "regression": 6},
        "L": {"binary": 8, "multiclass": 6, "regression": 6}, "XL": {"binary": 4, "multiclass": 3, "regression": 3}}
RULE = {"max_features": 500, "max_cells": 20_000_000, "max_classes": 30, "min_class": 20}
FOLDS = {"S": (5, (0, 1, 2)), "M": (10, (0, 1, 2)), "L": (10, (0, 1, 2)), "XL": (10, (0,))}
METRICS = {"binary": "roc_auc", "multiclass": "log_loss", "regression": "mae"}


def family(name: str) -> str:
    return re.split(r"[\d_\-().\s]", name.lower().strip(), maxsplit=1)[0] or name.lower()


def _q(d: dict) -> dict:
    return {q["name"]: float(q["value"]) for q in d.get("quality", []) if q.get("value") not in (None, "")}


def select() -> None:
    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST} exists: the task list is fixed once written")
    ids, names = used()
    gu = json.loads((REPO / "docs" / "research" / "gpu_unseen_v1.json").read_text())
    reserve = [t for t in gu["tasks"] if t["did"] not in {x["did"] for x in
               json.loads((REPO / "docs" / "research" / "gpu_local_v1.json").read_text())["tasks"]}]
    for t in gu["tasks"]:
        ids.add(t["did"])
        names.add(norm(t["name"]))
    listing = []
    for offset in range(0, 30000, 10000):
        try:
            chunk = json.loads(_get(f"{API}/data/list/status/active/limit/10000/offset/{offset}"))["data"]["dataset"]
        except Exception:
            break
        listing += chunk
    by_family: dict[str, dict] = {}
    shapes: set[tuple[int, int]] = set()
    excluded = {"used": 0, "size": 0, "classes": 0, "family duplicate": 0}
    for d in sorted(listing, key=lambda d: d["did"]):
        q = _q(d)
        n, p, k = int(q.get("NumberOfInstances", 0)), int(q.get("NumberOfFeatures", 1)) - 1, int(q.get("NumberOfClasses", 0))
        nm = norm(d["name"])
        if d["did"] in ids or any(a in b or b in a for a in [nm] for b in names if a and b):
            excluded["used"] += 1
            continue
        stratum = next((s for s, (lo, hi) in STRATA.items() if lo <= n < hi or (s == "XL" and n == hi)), None)
        if stratum is None or p < 2 or p > RULE["max_features"] or n * p > RULE["max_cells"]:
            excluded["size"] += 1
            continue
        if k == 1 or k > RULE["max_classes"] or (k >= 2 and q.get("MinorityClassSize", 0) < RULE["min_class"]):
            excluded["classes"] += 1
            continue
        fam = family(d["name"])
        if re.search(r"_seed_|nrows|(^|[^a-z])test", d["name"].lower()):
            excluded["subsample or test"] = excluded.get("subsample or test", 0) + 1
            continue
        if fam in by_family or (n, p) in shapes:
            excluded["family duplicate"] += 1
            continue
        group = "regression" if k == 0 else ("binary" if k == 2 else "multiclass")
        shapes.add((n, p))
        by_family[fam] = {"did": d["did"], "name": d["name"], "version": d["version"], "n": n, "p": p, "k": k,
                          "group": group, "stratum": stratum, "metric": METRICS[group],
                          "missing": int(q.get("NumberOfMissingValues", 0)),
                          "symbolic": int(q.get("NumberOfSymbolicFeatures", 0))}
    rng = np.random.default_rng(SEED)
    tasks, rejected = [], []
    for stratum, counts in DRAW.items():
        for group, count in counts.items():
            pool = sorted((r for r in by_family.values() if r["stratum"] == stratum and r["group"] == group),
                          key=lambda r: r["did"])
            got = 0
            for i in rng.permutation(len(pool)):
                if got == count:
                    break
                r = pool[int(i)]
                try:
                    desc = json.loads(_get(f"{API}/data/{r['did']}"))["data_set_description"]
                except Exception as exc:
                    rejected.append({"did": r["did"], "name": r["name"], "reason": f"no description: {exc}"[:80]})
                    continue
                target = desc.get("default_target_attribute")
                if not target or "," in target or not desc.get("parquet_url"):
                    rejected.append({"did": r["did"], "name": r["name"], "reason": "no single target or no parquet"})
                    continue
                why = _check_target(r, target, desc["parquet_url"])
                if why:
                    rejected.append({"did": r["did"], "name": r["name"], "reason": why})
                    continue
                tasks.append({**r, "target": target, "parquet_url": desc["parquet_url"], "licence": desc.get("licence"),
                              "positive": "MINORITY" if group == "binary" else None,
                              "split": {"k": FOLDS[stratum][0], "folds": list(FOLDS[stratum][1]), "seed": SEED}})
                got += 1
            if got < count:
                rejected.append({"stratum": stratum, "group": group, "reason": f"pool had only {got} valid"})
    MANIFEST.write_text(json.dumps({
        "schema": "vixana.research.vs-autogluon/1", "label": "vs_autogluon_v1", "status": "SELECTED_BEFORE_ANY_RUN",
        "written": time.strftime("%Y-%m-%dT%H:%M%z"), "seed": SEED, "strata": STRATA, "draw": DRAW, "rule": RULE,
        "pool": {"listed": len(listing), "eligible_families": len(by_family), "excluded": excluded},
        "tasks": tasks, "rejected_draws": rejected,
        "reserve_for_fix_checks": [{"did": t["did"], "name": t["name"], "group": t["group"], "n": t["n"]} for t in reserve]},
        indent=1))
    print(f"{len(tasks)} tasks from {len(by_family)} eligible families -> {MANIFEST}")


def _check_target(r: dict, target: str, url: str) -> str | None:
    """Download the parquet into the cache and check the target fits the task type; None if it does."""
    import pandas as pd
    d = CACHE / str(r["did"])
    d.mkdir(parents=True, exist_ok=True)
    pq = d / f"dataset_{r['did']}.pq"
    if not pq.exists():
        try:
            pq.write_bytes(_get(url))
        except Exception as exc:
            return f"parquet download failed: {exc}"[:80]
    try:
        y = pd.read_parquet(pq, columns=[target])[target].dropna()
    except Exception as exc:
        return f"parquet unreadable or no target column: {exc}"[:80]
    if r["group"] == "regression":
        if not pd.api.types.is_numeric_dtype(y) or y.nunique() <= 20:
            return f"regression target has {y.nunique()} distinct values"
    elif y.astype(str).nunique() != r["k"]:
        return f"target has {y.astype(str).nunique()} classes, listed {r['k']}"
    return None


def _rows(stage: str | None = None) -> list[dict]:
    rows = json.loads(MANIFEST.read_text())["tasks"]
    return [r for r in rows if stage is None or r["stratum"] == stage]


def build() -> None:
    for r in _rows():
        d = CACHE / str(r["did"])
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "description.xml").exists():
            (d / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{r['did']}"))
        pq = d / f"dataset_{r['did']}.pq"
        if not pq.exists():
            pq.write_bytes(_get(r["parquet_url"]))
        print("ok", r["stratum"], r["did"], r["name"], flush=True)


def specs(rows: list[dict]) -> dict[int, tuple[str, str | None]]:
    import pandas as pd
    from tools.research.dev_suite import load_dev
    out = {}
    for r in rows:
        positive = None
        if r["positive"] == "MINORITY":
            y = pd.Series(load_dev(r["did"], ("roc_auc", None))["targets"]).astype(str)
            positive = str(y.value_counts().index[-1])
        out[r["did"]] = (r["metric"], positive)
    return out


def make_splits(rows: list[dict]):
    from sklearn.model_selection import KFold, StratifiedKFold
    split = {r["did"]: r["split"] for r in rows}

    def splits(data: dict) -> list[tuple[np.ndarray, np.ndarray]]:
        s = split[data["did"]] if "did" in data else next(iter(split.values()))
        n = len(data["targets"])
        if data["task_type"] == "REGRESSION":
            folds = list(KFold(s["k"], shuffle=True, random_state=s["seed"]).split(np.zeros(n)))
        else:
            folds = list(StratifiedKFold(s["k"], shuffle=True, random_state=s["seed"]).split(np.zeros(n), data["targets"]))
        # Amendment 5: rows with a missing target are dropped AFTER the registered split, from train and test
        # separately, the same for every system (label-only), so every other row keeps its registered fold.
        bad = np.asarray([v is None or (isinstance(v, float) and v != v) or v == "nan" for v in data["targets"]])
        if not bad.any():
            return [folds[f] for f in s["folds"]]
        out = [(tr[~bad[tr]], te[~bad[te]]) for tr, te in (folds[f] for f in s["folds"])]
        record = {"amendment": 5, "rule": "missing targets dropped after the registered split, train and test apart",
                  "folds": {str(f): {"train_dropped": int(bad[folds[f][0]].sum()), "test_dropped": int(bad[folds[f][1]].sum()),
                                     "train_rows": len(o[0]), "test_rows": len(o[1])} for f, o in zip(s["folds"], out)}}
        sidecar = REPO / "artifacts" / "research_runs" / "missing_targets" / f"dev_{data['did']}.json"
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps(record, indent=1))
        return out
    return splits


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    sub.add_parser("build")
    gp = sub.add_parser("gate")
    gp.add_argument("--stage", required=True, choices=list(STRATA))
    rp = sub.add_parser("run")
    rp.add_argument("--stage", required=True, choices=list(STRATA))
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="vs_autogluon_v1")
    rp.add_argument("--options", type=Path, default=REPO / "docs" / "research" / "vs_autogluon_options.json")
    rp.add_argument("--cpus", type=int, default=2)
    rp.add_argument("--cpu-offset", type=int, default=0)
    rp.add_argument("--memory-mb", type=int, default=8192)
    rp.add_argument("--time-limit", type=int, default=1800)
    rp.add_argument("--tasks", nargs="+", type=int, help="only these OpenML ids (loss re-checks)")
    cp = sub.add_parser("recheck")
    cp.add_argument("--stage", required=True, choices=list(STRATA))
    cp.add_argument("--tasks", nargs="+", type=int, required=True)
    cp.add_argument("--new", required=True)
    cp.add_argument("--old", required=True)
    cp.add_argument("--ref", required=True)
    cp.add_argument("--label", default="vs_autogluon_v1_recheck")
    a = ap.parse_args()
    if a.cmd == "select":
        select()
        return 0
    if a.cmd == "build":
        build()
        return 0
    if a.cmd == "gate":
        return _gate_main(a.stage)
    if a.cmd == "recheck":
        return _recheck_main(a)
    rows = sorted(_rows(a.stage), key=lambda r: (r["n"] * r["p"], r["did"]))  # smallest tables first
    if a.tasks:
        rows = [r for r in rows if r["did"] in set(a.tasks)]
    options = json.loads(a.options.read_text())
    if a.stage == "XL":
        options = {**options, "framework_budget": options.get("framework_budget_xl", 1800)}
    claims = REPO / "artifacts" / "research_runs" / a.label / "claims"
    claims.mkdir(parents=True, exist_ok=True)
    for r in rows:  # one task at a time so the split function knows its task
        claim = claims / f"{r['did']}_{'+'.join(a.systems)}"
        try:  # several lanes may run the same system: each task is taken by one lane only
            claim.touch(exist_ok=False)
        except FileExistsError:
            continue
        run(a.systems, a.label, [r["did"]], options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit,
            specs=specs([r]), split_fn=make_splits([r]))
    return 0



def _means(root: Path, r: dict, system: str) -> float | None:
    vals = []
    for i in range(len(r["split"]["folds"])):
        p = root / f"dev_{r['did']}" / f"fold{i}" / system / "receipt.json"
        if not p.exists():
            return None
        d = json.loads(p.read_text())
        if d["status"] != "PASS":
            return None
        vals.append(d["independent_score"]["value"])
    return float(np.mean(vals))


def _recheck_main(a: argparse.Namespace) -> int:
    """Owner rule 2026-11-04 (Amendment 2): a fixed version is re-run on part of the tasks the stage lost, same
    folds and seeds, and must beat AutoGluon there before the line goes on. POST-HOC: these tasks were seen and
    chose the fix's target, so a win here is a repair check, not unseen evidence."""
    main_root = REPO / "artifacts" / "research_runs" / "vs_autogluon_v1"
    new_root = REPO / "artifacts" / "research_runs" / a.label
    rows = [r for r in _rows(a.stage) if r["did"] in set(a.tasks)]
    out, rel_ref, rel_old = [], [], []
    for r in rows:
        new, old, ref = _means(new_root, r, a.new), _means(main_root, r, a.old), _means(main_root, r, a.ref)
        if None in (new, old, ref):
            print(f"{r['name']}: not finished")
            continue
        hi = r["metric"] == "roc_auc"
        rel = lambda x, y: ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rel_ref.append(rel(new, ref))
        rel_old.append(rel(new, old))
        out.append({"did": r["did"], "name": r["name"], "metric": r["metric"], a.new: new, a.old: old, a.ref: ref,
                    "new_vs_ref": rel_ref[-1], "old_vs_ref": rel(old, ref), "new_vs_old": rel_old[-1]})
        print(f"{r['name'][:30]:30s} new {new:.5g} old {old:.5g} ref {ref:.5g}  new vs ref {rel_ref[-1] * 100:+.2f}% "
              f"(old {rel(old, ref) * 100:+.2f}%)  new vs old {rel_old[-1] * 100:+.2f}%")
    x = np.asarray(rel_ref)
    verdict = "PASS" if len(x) and (x > 1e-12).sum() > (x < -1e-12).sum() and np.median(x) > 0 else "FAIL"
    print(f"{a.new} vs {a.ref} on {len(x)} re-checked tasks: won {(x > 1e-12).sum()} lost {(x < -1e-12).sum()} "
          f"median {np.median(x) * 100 if len(x) else float('nan'):+.2f}% -> {verdict} (post-hoc)")
    path = REPO / "docs" / "research" / f"vs_autogluon_v1_recheck_{a.stage}_{a.new}.json"
    path.write_text(json.dumps({"stage": a.stage, "new": a.new, "old": a.old, "ref": a.ref, "post_hoc": True,
                                "verdict": verdict, "rows": out}, indent=1))
    return 0


# The Vixana version that runs each stage (Amendment 1: the next stage runs the fixed version). S and M ran
# G1.1 / V5.7.1; L and XL run G1.2 / V5.7.3 (frozen 2026-11-04, core_g1_2_freeze.json, core_v5_7_3_freeze.json).
VERSIONS = {"S": ("vixana_g1_1", "G1.1", "vixana_core_v5_7_1", "V5.7.1"),
            "M": ("vixana_g1_1", "G1.1", "vixana_core_v5_7_1", "V5.7.1"),
            "L": ("vixana_g1_2", "G1.2", "vixana_core_v5_7_3", "V5.7.3"),
            "XL": ("vixana_g1_2", "G1.2", "vixana_core_v5_7_3", "V5.7.3")}


def pairs(stage: str) -> tuple:
    gpu, gname, cpu, cname = VERSIONS[stage]
    return ((gpu, "autogluon163", f"GPU: {gname} vs AutoGluon best_quality"),
            (gpu, "autogluon163gpu", f"GPU: {gname} vs AutoGluon extreme_quality"),
            (cpu, "autogluon163", f"CPU: {cname} vs AutoGluon best_quality"))


PAIRS = pairs("S")


def gate(stage: str, label: str = "vs_autogluon_v1") -> dict:
    """The pre-registered stage analysis. Per task the mean over folds; a failed run takes the other system's score
    worsened by 10% (counted as a failure). A pair FAILS the gate when AutoGluon wins more tasks than Vixana or the
    median relative difference is not positive."""
    from scipy.stats import wilcoxon
    root = REPO / "artifacts" / "research_runs" / label
    out = {"stage": stage, "pairs": []}
    for a, b, title in pairs(stage):
        rel, fails, rows = [], {a: 0, b: 0}, []
        for r in _rows(stage):
            per = {}
            for s in (a, b):
                vals = []
                for f in r["split"]["folds"]:
                    p = root / f"dev_{r['did']}" / f"fold{r['split']['folds'].index(f)}" / s / "receipt.json"
                    if p.exists():
                        d = json.loads(p.read_text())
                        vals.append(d["independent_score"]["value"] if d["status"] == "PASS" else None)
                per[s] = vals
            if len(per[a]) != len(r["split"]["folds"]) or len(per[b]) != len(r["split"]["folds"]):
                continue  # not finished
            hi = r["metric"] == "roc_auc"
            xs, ys = [], []
            for x, y in zip(per[a], per[b]):
                if x is None and y is None:
                    continue
                if x is None:
                    fails[a] += 1
                    x = y * (0.9 if hi else 1.1)
                if y is None:
                    fails[b] += 1
                    y = x * (0.9 if hi else 1.1)
                xs.append(x)
                ys.append(y)
            if not xs:
                continue
            x, y = float(np.mean(xs)), float(np.mean(ys))
            d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
            rel.append(d)
            rows.append({"did": r["did"], "name": r["name"], "group": r["group"], "metric": r["metric"], a: x, b: y,
                         "vixana_better": d})
        r_ = np.asarray(rel)
        won, lost = int((r_ > 1e-12).sum()), int((r_ < -1e-12).sum())
        nz = r_[np.abs(r_) > 1e-12]
        med = float(np.median(r_)) if len(r_) else float("nan")
        out["pairs"].append({"pair": title, "a": a, "b": b, "tasks": len(r_), "won": won, "lost": lost,
                             "tied": len(r_) - won - lost, "median": med, "mean": float(np.mean(r_)) if len(r_) else None,
                             "wilcoxon_p": float(wilcoxon(nz).pvalue) if len(nz) > 1 else None, "failures": fails,
                             "gate": "PASS" if len(r_) and won > lost and med > 0 else "FAIL", "rows": rows})
    return out


def missing_target_check(stage: str, label: str = "vs_autogluon_v1") -> list[str]:
    """Amendment 5 check (reviewer): for every task with a missing-target sidecar and every system run, the scored
    test row ids must number exactly the sidecar's test_rows and include none of the dropped rows. A failing cell is
    a harness failure, not a system loss."""
    from tools.research.dev_suite import load_dev
    root = REPO / "artifacts" / "research_runs" / label
    issues = []
    for r in _rows(stage):
        side = REPO / "artifacts" / "research_runs" / "missing_targets" / f"dev_{r['did']}.json"
        if not side.exists():
            continue
        rec = json.loads(side.read_text())
        data = load_dev(r["did"], specs([r])[r["did"]])
        dropped = {str(i) for i, v in enumerate(data["targets"])
                   if v is None or (isinstance(v, float) and v != v) or v == "nan"}
        for i, f in enumerate(r["split"]["folds"]):
            want = rec["folds"][str(f)]["test_rows"]
            for pred in sorted((root / f"dev_{r['did']}" / f"fold{i}").glob("*/predictions.json")):
                ids = [str(x) for x in json.loads(pred.read_text())["row_ids"]]
                if len(ids) != want or dropped & set(ids):
                    issues.append(f"HARNESS FAILURE dev_{r['did']} fold{i} {pred.parent.name}: {len(ids)} scored rows "
                                  f"(expected {want}), {len(dropped & set(ids))} dropped rows present")
    return issues


def g_route_check(stage: str, label: str = "vs_autogluon_v1", systems: tuple[str, ...] = ()) -> list[str]:
    """Freeze check (reviewer, 2026-11-05): nn_fix and lane TabICL below 1,000 rows are removed from the frozen G line,
    so no G cell's route may carry an 'nn' or 'tabicl' tag (route prefix ``g1_2(<tags>)``). A mismatch is a harness
    failure."""
    root = REPO / "artifacts" / "research_runs" / label
    issues = []
    for r in _rows(stage):
        for i, _ in enumerate(r["split"]["folds"]):
            for s in systems:
                f = root / f"dev_{r['did']}" / f"fold{i}" / s / "child_output.json"
                if not f.exists():
                    continue
                route = str(json.loads(f.read_text()).get("route", ""))
                tags = route[route.find("(") + 1:route.find(")")].split(",") if route.startswith("g1_2(") else []
                if "nn" in tags or "tabicl" in tags:
                    issues.append(f"HARNESS FAILURE dev_{r['did']} fold{i} {s}: route {route[:60]} carries a removed part")
    return issues


def _gate_main(stage: str) -> int:
    for issue in missing_target_check(stage):
        print(issue)
    g = gate(stage)
    for p in g["pairs"]:
        print(f"{p['pair']}: tasks {p['tasks']} won {p['won']} lost {p['lost']} tied {p['tied']} median "
              f"{p['median'] * 100:+.2f}% p={p['wilcoxon_p']} failures {p['failures']} -> {p['gate']}")
    (REPO / "docs" / "research" / f"vs_autogluon_v1_gate_{stage}.json").write_text(json.dumps(g, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
