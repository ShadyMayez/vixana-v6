"""RESEARCH_ONLY external benchmark: BeyondArena datasets Vixana never saw during development.

    python3 -m tools.research.beyond_arena build     # raw BeyondArena containers -> parquet + description in the cache
    python3 -m tools.research.beyond_arena run --systems autogluon163 vixana_core_v5_5_1 --options docs/research/beyondarena_options.json

BeyondArena (TabArena team, arXiv 2606.30410, June 2026) ships each dataset as a container: dataset.parquet,
dtypes, task metadata and the official train/test splits. Which datasets are used, the three splits per
dataset and the metrics are fixed in ``docs/research/beyondarena_v1.json`` (written before any model ran on
these data). Dataset ids are 8,000,000 + the manifest index. Date columns are passed as ISO strings and text
columns as strings, exactly as a user's file would give them; every system sees the same table.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, run

MANIFEST = REPO / "docs" / "research" / "beyondarena_v1.json"
RAW = REPO / "artifacts" / "research_data" / "beyondarena" / "raw"
OFFSET = 8_000_000
METRIC = {"regression": "mae", "binary_classification": "roc_auc", "multiclass_classification": "log_loss"}


def _container(r: dict) -> Path:
    return RAW / r["container"]


def build() -> None:
    import pandas as pd
    for r in json.loads(MANIFEST.read_text())["datasets"]:
        did = r["did"]
        df = pd.read_parquet(_container(r) / "dataset.parquet")
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d %H:%M:%S").where(df[c].notna(), None)
            elif pd.api.types.is_string_dtype(df[c]) and df[c].dtype != object:
                df[c] = df[c].astype(object).where(df[c].notna(), None)  # pandas "string" -> plain str for load_dev
        df = df.rename(columns={r["target"]: "target"})
        d = CACHE / str(did)
        d.mkdir(parents=True, exist_ok=True)
        pq = d / f"dataset_{did}.pq"
        df.to_parquet(pq, index=False)
        (d / "description.xml").write_text(
            f"<oml:data_set_description><oml:name>{r['name']}</oml:name>"
            f"<oml:default_target_attribute>target</oml:default_target_attribute></oml:data_set_description>\n")
        print(r["name"], did, df.shape, hashlib.sha256(pq.read_bytes()).hexdigest()[:16])


def _by_did() -> dict[int, dict]:
    return {r["did"]: r for r in json.loads(MANIFEST.read_text())["datasets"]}


def specs() -> dict[int, tuple[str, str | None]]:
    import pandas as pd
    out = {}
    for did, r in _by_did().items():
        positive = None
        if r["problem_type"] == "binary_classification":
            y = pd.read_parquet(CACHE / str(did) / f"dataset_{did}.pq", columns=["target"])["target"].astype(str)
            positive = str(y.value_counts().index[-1])  # minority class, as in corpus_v1
        out[did] = (METRIC[r["problem_type"]], positive)
    return out


def splits(data: dict) -> list[tuple[np.ndarray, np.ndarray]]:
    """The manifest's official BeyondArena splits (positional row indices) for one dataset."""
    r = _by_did()[data["did"]]
    official = json.loads(next(_container(r).glob("experiment_metadata*.json")).read_text())["splits"]
    return [(np.asarray(official[str(rep)][str(fold)][0]), np.asarray(official[str(rep)][str(fold)][1]))
            for rep, fold in r["splits"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    rp = sub.add_parser("run")
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="beyondarena_v1")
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
    rows = _by_did()
    dids = [d for d, r in rows.items() if a.datasets is None or r["name"] in a.datasets]
    options = json.loads(a.options.read_text()) if a.options else {}
    run(a.systems, a.label, dids, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit, specs=specs(),
        split_fn=splits)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
