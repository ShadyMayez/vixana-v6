"""Corpus v1: design and confirmation task sets for Core V5.2, disjoint from dev_v1 and B0.

The selection rule is fixed in code and in ``docs/research/v5_2_preregistration.md`` before any
V5.2 result exists. Pool = OpenML-CTR23 (study 353) ∪ TabArena-v0.1 (457) ∪ OpenML-CC18 (99).
Each eligible dataset goes to ``design`` or ``confirmation`` by a seeded hash, balanced within
task group. Confirmation is sealed until V5.2 is frozen.

    python3 -m tools.research.corpus build            # metadata + parquet into the OpenML cache
    python3 -m tools.research.corpus run --split design --systems vixana_core_v5_1@frozen --label corpus_v1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, DEV_DATASETS, run

SUITES = {353: "OpenML-CTR23", 457: "TabArena-v0.1", 99: "OpenML-CC18"}
B0_DATASETS = {31, 150, 1596, 44025, 44977}  # credit-g, covertype (two ids), california (two ids)
# Same data under another name; kept out so a dataset cannot sit in both splits or shadow dev_v1/B0.
ALIASES = {"houses": "california", "wine_quality": "red_wine"}
MIN_ROWS, MAX_ROWS, MAX_FEATURES, MAX_CELLS = 500, 200_000, 1000, 20_000_000
MAX_CLASSES, MIN_CLASS = 30, 15
SPLIT_RULE = "vixana-corpus-v1/split/1"
FOLDS = 3
MANIFEST = REPO / "docs" / "research" / "corpus_v1.json"
API = "https://www.openml.org/api/v1"


def _get(url: str, raw: bool = False):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
            return data if raw else json.loads(data)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))


def _norm(name: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    return re.sub(r"[^a-z0-9]", "", ALIASES.get(name.lower(), key))


def _meta(did: int) -> dict:
    d = _get(f"{API}/json/data/{did}")["data_set_description"]
    q = {x["name"]: x["value"] for x in _get(f"{API}/json/data/qualities/{did}")["data_qualities"]["quality"]}
    feats = _get(f"{API}/json/data/features/{did}")["data_features"]["feature"]
    ttype = next((f["data_type"] for f in feats if f["name"] == d.get("default_target_attribute")), "?")
    n, p = int(float(q["NumberOfInstances"])), int(float(q["NumberOfFeatures"])) - 1
    k = int(float(q.get("NumberOfClasses") or 0))
    minority = int(float(q["MinorityClassSize"])) if q.get("MinorityClassSize") else None
    return {"did": did, "name": d["name"], "version": int(d["version"]), "n": n, "p": p, "k": k,
            "minority": minority, "target": d.get("default_target_attribute"), "target_type": ttype,
            "parquet_url": d.get("parquet_url")}


def select(pool: list[dict]) -> list[dict]:
    """Apply the fixed eligibility rule; every row gets ``excluded`` (reasons) and ``group``."""
    held = DEV_DATASETS.keys() | B0_DATASETS
    held_shapes = {(r["n"], r["p"]) for r in pool if r["did"] in held}
    held_names = {_norm(r["name"]) for r in pool if r["did"] in held} | {"california", "covertype", "creditg"}
    seen: set[str] = set()
    for r in sorted(pool, key=lambda r: r["did"]):  # lowest id wins among duplicates
        why = []
        if r["did"] in DEV_DATASETS:
            why.append("dev_v1")
        if r["did"] in B0_DATASETS:
            why.append("b0")
        name = _norm(r["name"])
        if not why and ((r["n"], r["p"]) in held_shapes or name in held_names):
            why.append("duplicate of dev_v1/b0")
        if not why and name in seen:
            why.append("duplicate in pool")
        seen.add(name)
        if r["n"] < MIN_ROWS or r["n"] > MAX_ROWS:
            why.append("rows")
        if r["p"] > MAX_FEATURES or r["n"] * r["p"] > MAX_CELLS:
            why.append("width")
        if r["target_type"] == "nominal" and (r["k"] > MAX_CLASSES or (r["minority"] or 0) < MIN_CLASS):
            why.append("classes")
        if r["target_type"] not in ("nominal", "numeric"):
            why.append("target type")
        r["excluded"] = why
        r["group"] = "regression" if r["target_type"] == "numeric" else ("binary" if r["k"] == 2 else "multiclass")
    return pool


def split(pool: list[dict]) -> None:
    """Within each group, order by SHA-256(rule, did) and alternate design / confirmation."""
    for group in ("regression", "binary", "multiclass"):
        rows = [r for r in pool if not r["excluded"] and r["group"] == group]
        rows.sort(key=lambda r: hashlib.sha256(f"{SPLIT_RULE}/{r['did']}".encode()).hexdigest())
        for i, r in enumerate(rows):
            r["split"] = "design" if i % 2 == 0 else "confirmation"


def _download(r: dict) -> str:
    d = CACHE / str(r["did"])
    d.mkdir(parents=True, exist_ok=True)
    pq, xml = d / f"dataset_{r['did']}.pq", d / "description.xml"
    if not xml.exists():
        xml.write_bytes(_get(f"{API}/data/{r['did']}", raw=True))
    if not pq.exists():
        pq.write_bytes(_get(r["parquet_url"], raw=True))
    return hashlib.sha256(pq.read_bytes()).hexdigest()


def build() -> dict:
    suites = {sid: [int(x) for x in _get(f"{API}/json/study/{sid}")["study"]["data"]["data_id"]] for sid in SUITES}
    pool = [_meta(did) for did in sorted({i for ids in suites.values() for i in ids})]
    for r in pool:
        r["suites"] = [SUITES[s] for s, ids in suites.items() if r["did"] in ids]
    split(select(pool))
    for r in pool:
        if not r["excluded"]:
            r["sha256"] = _download(r)
    manifest = {"schema": "vixana.research.corpus/1", "label": "corpus_v1", "split_rule": SPLIT_RULE, "folds": FOLDS,
                "rule": {"suites": SUITES, "rows": [MIN_ROWS, MAX_ROWS], "max_features": MAX_FEATURES,
                         "max_cells": MAX_CELLS, "max_classes": MAX_CLASSES, "min_class": MIN_CLASS,
                         "aliases": ALIASES, "excluded_ids": {"dev_v1": sorted(DEV_DATASETS), "b0": sorted(B0_DATASETS)},
                         "metrics": {"binary": "roc_auc (minority class positive)", "multiclass": "log_loss",
                                     "regression": "mae"}},
                "datasets": pool}
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def specs(split_name: str) -> dict[int, tuple[str, str | None]]:
    """dev_suite-style specs: metric and positive class for every dataset in one split."""
    import pandas as pd
    out = {}
    for r in json.loads(MANIFEST.read_text())["datasets"]:
        if r["excluded"] or r["split"] != split_name:
            continue
        positive = None
        if r["group"] == "binary":
            y = pd.read_parquet(CACHE / str(r["did"]) / f"dataset_{r['did']}.pq", columns=[r["target"]])[r["target"]]
            counts = y.astype(str).value_counts()
            positive = str(counts.index[-1]) if counts.iloc[-1] < counts.iloc[0] else str(sorted(counts.index)[-1])
        out[r["did"]] = ({"regression": "mae", "binary": "roc_auc", "multiclass": "log_loss"}[r["group"]], positive)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    rp = sub.add_parser("run")
    rp.add_argument("--split", choices=["design", "confirmation"], required=True)
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="corpus_v1")
    rp.add_argument("--datasets", nargs="+", type=int, default=None)
    rp.add_argument("--options", type=Path)
    rp.add_argument("--cpus", type=int, default=2)
    rp.add_argument("--cpu-offset", type=int, default=0)
    rp.add_argument("--memory-mb", type=int, default=4096)
    rp.add_argument("--time-limit", type=int, default=1800)
    a = ap.parse_args()
    if a.cmd == "build":
        m = build()
        inc = [r for r in m["datasets"] if not r["excluded"]]
        for s in ("design", "confirmation"):
            groups = [r["group"] for r in inc if r["split"] == s]
            print(s, {g: groups.count(g) for g in ("regression", "binary", "multiclass")})
        return 0
    sp = specs(a.split)
    if a.split == "confirmation" and not (REPO / "docs" / "research" / "core_v5_2_freeze.json").exists():
        raise SystemExit("confirmation split is sealed until core_v5_2_freeze.json exists")
    options = json.loads(a.options.read_text()) if a.options else {}
    run(a.systems, f"{a.label}_{a.split}", a.datasets or list(sp), options, a.cpus, a.cpu_offset, a.memory_mb,
        a.time_limit, specs=sp, k=FOLDS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
