"""RESEARCH_ONLY confirmation benchmark: AutoML Benchmark tasks no Vixana version has run on.

    python3 -m tools.research.amlb_unseen build       # OpenML parquet, description and the task's split file
    python3 -m tools.research.amlb_unseen run --systems autogluon163 --options docs/research/amlb_unseen_options.json

Tasks, metrics and the three folds are fixed in ``docs/research/amlb_unseen_v1.json`` (written before any system
ran on these tasks). Splits are the official OpenML task splits that AMLB uses (10-fold CV, repeat 0); the
first three folds are run. Rows are addressed by position in the OpenML parquet, as in the split file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, run

MANIFEST = REPO / "docs" / "research" / "amlb_unseen_v1.json"
SPLITS = REPO / "artifacts" / "research_data" / "amlb_unseen" / "splits"
API = "https://www.openml.org/api/v1/json"


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def _rows() -> list[dict]:
    return json.loads(MANIFEST.read_text())["tasks"]


def build() -> None:
    SPLITS.mkdir(parents=True, exist_ok=True)
    for r in _rows():
        did, tid = r["did"], r["task_id"]
        d = CACHE / str(did)
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "description.xml").exists():
            (d / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{did}"))
        pq = d / f"dataset_{did}.pq"
        if not pq.exists():
            desc = json.loads(_get(f"{API}/data/{did}"))["data_set_description"]
            pq.write_bytes(_get(desc["parquet_url"]))
        sp = SPLITS / f"task_{tid}.arff"
        if not sp.exists():
            sp.write_bytes(_get(f"https://www.openml.org/api_splits/get/{tid}/Task_{tid}_splits.arff"))
        print(r["name"], did, tid, hashlib.sha256(pq.read_bytes()).hexdigest()[:16],
              hashlib.sha256(sp.read_bytes()).hexdigest()[:16], flush=True)


def specs() -> dict[int, tuple[str, str | None]]:
    import pandas as pd
    from tools.research.dev_suite import load_dev
    out = {}
    for r in _rows():
        positive = None
        if r["positive"] == "MINORITY":  # minority class is positive, as in corpus_v1
            y = pd.Series(load_dev(r["did"], ("roc_auc", None))["targets"]).astype(str)
            positive = str(y.value_counts().index[-1])
        out[r["did"]] = (r["metric"], positive)
    return out


def splits(data: dict) -> list[tuple[np.ndarray, np.ndarray]]:
    """Folds 0-2 of repeat 0 of the task's official split file (row positions)."""
    r = next(x for x in _rows() if x["did"] == data["did"])
    parts: dict[tuple[str, int], list[int]] = {}
    body = (SPLITS / f"task_{r['task_id']}.arff").read_text().split("@DATA", 1)[-1].split("@data", 1)[-1]
    for line in body.splitlines():
        f = [x.strip().strip("'\"") for x in line.split(",")]
        if len(f) < 4 or int(f[2]) != 0:
            continue
        parts.setdefault((f[0], int(f[3])), []).append(int(f[1]))
    n = len(data["targets"])
    out = []
    for fold in r["folds"]:
        tr, te = np.asarray(parts[("TRAIN", fold)]), np.asarray(parts[("TEST", fold)])
        assert len(np.intersect1d(tr, te)) == 0 and max(tr.max(), te.max()) < n
        out.append((tr, te))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    rp = sub.add_parser("run")
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="amlb_unseen_v1")
    rp.add_argument("--datasets", nargs="+", default=None, help="manifest names")
    rp.add_argument("--options", type=Path)
    rp.add_argument("--cpus", type=int, default=2)
    rp.add_argument("--cpu-offset", type=int, default=0)
    rp.add_argument("--memory-mb", type=int, default=4096)
    rp.add_argument("--time-limit", type=int, default=1800)
    a = ap.parse_args()
    if a.cmd == "build":
        build()
        return 0
    dids = [r["did"] for r in _rows() if a.datasets is None or r["name"] in a.datasets]
    options = json.loads(a.options.read_text()) if a.options else {}
    run(a.systems, a.label, dids, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit, specs=specs(),
        split_fn=splits)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
