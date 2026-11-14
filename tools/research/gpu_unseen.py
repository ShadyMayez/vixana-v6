"""RESEARCH_ONLY G1 confirmation benchmark (``docs/research/gpu_tier_g1_plan.md`` M3): OpenML tasks no Vixana
version has run on, for G1 vs AutoGluon 1.6.3 ``extreme`` vs V5.7 on one GPU.

    python3 -m tools.research.gpu_unseen select    # writes docs/research/gpu_unseen_v1.json (before any run)
    python3 -m tools.research.gpu_unseen build     # OpenML parquet and description into the local cache
    python3 -m tools.research.gpu_unseen run --systems vixana_g1 --options docs/research/gpu_unseen_options.json
    python3 -m tools.research.gpu_unseen local     # writes docs/research/gpu_local_v1.json (before any run)
    python3 -m tools.research.gpu_unseen run --local --systems vixana_g1 ...   # the local subset, fold 0 only

Pool: the Grinsztajn tabular benchmark (OpenML suites 334-337), TabZilla hard (379) and the older AutoML Benchmark
suites (218, 270), plus OpenML100 (14) for multiclass tasks. CC18, CTR23 and TabArena are all in corpus_v1, and AMLB 269/271 were used by amlb_unseen_v1,
so none of them is unseen. A dataset is dropped when its OpenML id or normalised name was used by corpus_v1,
dev_v1, B0, corpus_fe_v1, BeyondArena, amlb_unseen_v1 or the G1 development checks (a name that contains, or
is contained in, a used name counts as used: ``ada_agnostic`` is a variant of ``ada``), and when it breaks the
corpus_v1 size rule. Splits: a seeded 10-fold split (stratified for classification), folds 0-2.

``local`` (owner decision 2026-11-03: no rented GPU; G1 and AutoGluon run one after the other on the development
machine's 4 GB GTX 1650, fewer tasks, shorter budget): a seeded draw of 6 binary, 3 multiclass and 3 regression
tasks from the manifest, among those with at most 20,000 rows and 150 features, fold 0 only. The other tasks stay
unseen.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, DEV_DATASETS, run

MANIFEST = REPO / "docs" / "research" / "gpu_unseen_v1.json"
LOCAL = REPO / "docs" / "research" / "gpu_local_v1.json"
LOCAL_RULE = {"max_rows": 20000, "max_features": 150, "draw": {"binary": 6, "multiclass": 3, "regression": 3},
              "folds": [0], "seed": 20261103}
API = "https://www.openml.org/api/v1/json"
SUITES = {334: "Grinsztajn categorical classification", 335: "Grinsztajn categorical regression",
          336: "Grinsztajn numerical regression", 337: "Grinsztajn numerical classification",
          379: "TabZilla hard", 218: "AutoML Benchmark (2019)", 270: "AutoML Benchmark more classification",
          14: "OpenML100"}
RULE = {"rows": [500, 200000], "max_features": 1000, "max_cells": 20_000_000, "max_classes": 30, "min_class": 15}
G1_DEV_IDS = [6, 307]  # letter, vowel: G1's many-class checks (M1)
SPLIT_SEED, FOLDS = 20261103, (0, 1, 2)
METRICS = {"binary": "roc_auc", "multiclass": "log_loss", "regression": "mae"}


def _get(url: str, tries: int = 8) -> bytes:
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except Exception as exc:
            if i == tries - 1 or 400 <= getattr(exc, "code", 0) < 500:  # a client error will not go away
                raise
            time.sleep(3 * (i + 1))
    raise RuntimeError("unreachable")


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def used() -> tuple[set[int], set[str]]:
    """OpenML data ids and normalised names of every dataset an earlier study touched."""
    docs = REPO / "docs" / "research"
    ids, names = set(DEV_DATASETS) | set(G1_DEV_IDS), set()
    for did in ids:  # dev datasets by name too (MiniBooNE and superconductivity have other OpenML versions)
        desc = CACHE / str(did) / "description.xml"
        if desc.exists():
            names.add(norm(re.search(r"<oml:name>(.*?)</oml:name>", desc.read_text()).group(1)))
    corpus = json.loads((docs / "corpus_v1.json").read_text())
    for d in corpus["datasets"]:
        ids.add(d["did"])
        names.add(norm(d["name"]))
    for group in corpus["rule"]["excluded_ids"].values():
        ids.update(group)
    names.update(norm(a) for pair in corpus["rule"]["aliases"].items() for a in pair)
    for d in json.loads((docs / "corpus_fe_v1.json").read_text())["datasets"]:
        names.add(norm(d["name"]))
    for d in json.loads((docs / "beyondarena_v1.json").read_text())["datasets"]:
        names.add(norm(d["name"]))
    amlb = json.loads((docs / "amlb_unseen_v1.json").read_text())
    for d in amlb["tasks"]:
        ids.add(d["did"])
        names.add(norm(d["name"]))
    excluded = amlb["excluded_after_id_check"]
    for d in (excluded.values() if isinstance(excluded, dict) else excluded):
        if isinstance(d, dict) and "name" in d:
            names.add(norm(d["name"]))
    return ids, names


def _qualities(did: int) -> dict:
    desc = json.loads(_get(f"{API}/data/{did}"))["data_set_description"]
    q = {x["name"]: x["value"] for x in json.loads(_get(f"{API}/data/qualities/{did}"))["data_qualities"]["quality"]}
    return {"name": desc["name"], "version": int(desc["version"]), "target": desc.get("default_target_attribute"),
            "licence": desc.get("licence"), "parquet_url": desc.get("parquet_url"),
            "n": int(float(q.get("NumberOfInstances") or 0)), "p": int(float(q.get("NumberOfFeatures") or 1)) - 1,
            "k": int(float(q.get("NumberOfClasses") or 0)),
            "minority": int(float(q.get("MinorityClassSize") or 0))}


def select() -> None:
    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST} exists: the task list is fixed once written")
    ids, names = used()
    seen, rows, excluded = set(), [], []
    for suite, label in SUITES.items():
        for did in json.loads(_get(f"{API}/study/{suite}"))["study"]["data"]["data_id"]:
            did = int(did)
            if did in seen:
                continue
            seen.add(did)
            try:
                q = _qualities(did)
            except Exception as exc:  # e.g. a deactivated dataset without computed qualities
                excluded.append({"did": did, "name": None, "suite": suite, "reason": f"no metadata: {exc}"[:80]})
                continue
            why = None
            if did in ids:
                why = "used: OpenML id"
            elif any(a in b or b in a for a in [norm(q["name"])] for b in names if a and b):
                why = "used: name"
            elif not RULE["rows"][0] <= q["n"] <= RULE["rows"][1] or q["p"] > RULE["max_features"] \
                    or q["n"] * q["p"] > RULE["max_cells"]:
                why = "size rule"
            elif q["k"] > RULE["max_classes"] or (q["k"] >= 2 and q["minority"] < RULE["min_class"]):
                why = "class rule"
            elif not q["target"] or "," in q["target"]:
                why = "no single target"
            if why:
                excluded.append({"did": did, "name": q["name"], "suite": suite, "reason": why})
                continue
            group = "regression" if q["k"] < 2 else ("binary" if q["k"] == 2 else "multiclass")
            names.add(norm(q["name"]))  # one entry per name across suites
            rows.append({"did": did, **q, "suite": suite, "suite_name": label, "group": group,
                         "metric": METRICS[group], "positive": "MINORITY" if group == "binary" else None,
                         "folds": list(FOLDS)})
    MANIFEST.write_text(json.dumps({
        "schema": "vixana.research.gpu-unseen/1", "label": "gpu_unseen_v1", "status": "SELECTED_BEFORE_ANY_RUN",
        "written": time.strftime("%Y-%m-%dT%H:%M%z"), "source": {str(k): v for k, v in SUITES.items()},
        "rule": {**RULE, "unseen": "not in corpus_v1, dev_v1, B0, corpus_fe_v1, beyondarena_v1, amlb_unseen_v1 or "
                 "the G1 development checks, by OpenML data id and normalised name; first occurrence of a name only",
                 "split": f"seeded 10-fold (stratified for classification), seed {SPLIT_SEED}, folds 0-2",
                 "metrics": "binary ROC AUC (minority class positive), multiclass log loss, regression MAE"},
        "tasks": rows, "excluded": excluded}, indent=1))
    print(f"{len(rows)} tasks, {len(excluded)} excluded -> {MANIFEST}")


def _rows() -> list[dict]:
    return json.loads(MANIFEST.read_text())["tasks"]


def select_local() -> None:
    if LOCAL.exists():
        raise SystemExit(f"{LOCAL} exists: the task list is fixed once written")
    rng = np.random.default_rng(LOCAL_RULE["seed"])
    fits = [r for r in _rows() if r["n"] <= LOCAL_RULE["max_rows"] and r["p"] <= LOCAL_RULE["max_features"]]
    picked = []
    for group, count in LOCAL_RULE["draw"].items():
        pool = sorted((r for r in fits if r["group"] == group), key=lambda r: r["did"])
        picked += [pool[i] for i in sorted(rng.choice(len(pool), size=min(count, len(pool)), replace=False))]
    LOCAL.write_text(json.dumps({
        "schema": "vixana.research.gpu-local/1", "label": "gpu_local_v1", "status": "SELECTED_BEFORE_ANY_RUN",
        "written": time.strftime("%Y-%m-%dT%H:%M%z"), "from": MANIFEST.name, "rule": LOCAL_RULE,
        "tasks": [{k: r[k] for k in ("did", "name", "group", "metric", "n", "p", "k")} for r in picked]}, indent=1))
    print(f"{len(picked)} of {len(fits)} eligible tasks -> {LOCAL}")


def build() -> None:
    for r in _rows():
        d = CACHE / str(r["did"])
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "description.xml").exists():
            (d / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{r['did']}"))
        pq = d / f"dataset_{r['did']}.pq"
        if not pq.exists():
            pq.write_bytes(_get(r["parquet_url"]))
        print("ok", r["did"], r["name"], flush=True)


def specs() -> dict[int, tuple[str, str | None]]:
    import pandas as pd
    from tools.research.dev_suite import load_dev
    out = {}
    for r in _rows():
        positive = None
        if r["positive"] == "MINORITY":
            y = pd.Series(load_dev(r["did"], ("roc_auc", None))["targets"]).astype(str)
            positive = str(y.value_counts().index[-1])
        out[r["did"]] = (r["metric"], positive)
    return out


def splits(data: dict) -> list[tuple[np.ndarray, np.ndarray]]:
    from sklearn.model_selection import KFold, StratifiedKFold
    n = len(data["targets"])
    if data["task_type"] == "REGRESSION":
        all_folds = list(KFold(10, shuffle=True, random_state=SPLIT_SEED).split(np.zeros(n)))
    else:
        all_folds = list(StratifiedKFold(10, shuffle=True, random_state=SPLIT_SEED).split(np.zeros(n), data["targets"]))
    return [all_folds[f] for f in FOLDS]


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    sub.add_parser("build")
    sub.add_parser("local")
    rp = sub.add_parser("run")
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="gpu_unseen_v1")
    rp.add_argument("--datasets", nargs="+", default=None, help="manifest names")
    rp.add_argument("--local", action="store_true", help="the gpu_local_v1 subset, fold 0 only")
    rp.add_argument("--options", type=Path)
    rp.add_argument("--cpus", type=int, default=8)
    rp.add_argument("--cpu-offset", type=int, default=0)
    rp.add_argument("--memory-mb", type=int, default=32768)
    rp.add_argument("--time-limit", type=int, default=3600)
    a = ap.parse_args()
    if a.cmd == "select":
        select()
        return 0
    if a.cmd == "build":
        build()
        return 0
    if a.cmd == "local":
        select_local()
        return 0
    local = {r["did"] for r in json.loads(LOCAL.read_text())["tasks"]} if a.local else None
    dids = [r["did"] for r in _rows() if (a.datasets is None or r["name"] in a.datasets)
            and (local is None or r["did"] in local)]
    options = json.loads(a.options.read_text()) if a.options else {}
    run(a.systems, a.label, dids, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit, specs=specs(),
        split_fn=(lambda data: splits(data)[:len(LOCAL_RULE["folds"])]) if a.local else splits)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
