"""RESEARCH_ONLY corpus_fe_v1: public date/text tables (UCI, CC BY 4.0) for Core V5.6.

    python3 -m tools.research.corpus_fe build     # raw UCI files -> parquet + description in the OpenML cache
    python3 -m tools.research.corpus_fe run --systems autogluon vixana_core_v5_6 --options docs/research/corpus_options.json

Tasks, targets, dropped columns and row rules are fixed in ``docs/research/corpus_fe_v1.json`` (written before
any model ran on these data). Dataset ids are 9,000,000 + the UCI id so they cannot collide with OpenML ids.
Date and text columns stay as strings; the systems see them exactly as a user's file would give them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, run

MANIFEST = REPO / "docs" / "research" / "corpus_fe_v1.json"
RAW = REPO / "artifacts" / "research_data" / "corpus_fe_v1" / "raw"
OFFSET, FOLDS, SAMPLE_SEED = 9_000_000, 3, 20261101


def _frame(r: dict):
    """The task table of one manifest entry: features plus a column named ``target``."""
    import pandas as pd
    uci = r["uci"]
    if uci == 359:
        df = pd.read_csv(RAW / "359/unz/newsCorpora.csv", sep="\t", header=None, names=r["columns"])
        df = df.drop(columns=["ID", "STORY"]).rename(columns={"CATEGORY": "target"})
        df["TIMESTAMP"] = pd.to_datetime(df["TIMESTAMP"], unit="ms").dt.strftime("%Y-%m-%d %H:%M:%S")
        df = df.groupby("target", group_keys=False).sample(frac=50_000 / len(df), random_state=SAMPLE_SEED)
        return df.reset_index(drop=True)
    if uci == 228:
        rows = [line.rstrip("\n").split("\t", 1) for line in (RAW / "228/unz/SMSSpamCollection").open(errors="ignore")
                if "\t" in line]
        return pd.DataFrame(rows, columns=["target", "message"])
    if uci == 331:
        parts = []
        for p in sorted((RAW / "331/unz/sentiment labelled sentences").glob("*_labelled.txt")):
            for line in p.open(errors="ignore"):
                if "\t" in line:
                    text, label = line.rstrip("\n").rsplit("\t", 1)
                    parts.append((text, p.name.split("_")[0], label.strip()))
        return pd.DataFrame(parts, columns=["sentence", "source", "target"])
    path = RAW / r["file"]
    try:
        df = pd.read_csv(path)
    except UnicodeDecodeError:
        df = pd.read_csv(path, encoding="latin-1")
    if uci == 461:
        df = df.rename(columns={"rating": "target"})
    elif uci == 911:
        df["target"] = (df.pop("stars") == 5).map({True: "5", False: "other"})
    elif uci == 432:
        df = df[df["Facebook"] >= 0].drop(columns=["GooglePlus", "LinkedIn"]).rename(columns={"Facebook": "target"})
    elif uci == 275:
        df = df.drop(columns=["casual", "registered"]).rename(columns={"cnt": "target"})
    elif uci == 560:
        df = df.rename(columns={"Rented Bike Count": "target"})
    elif uci == 492:
        df = df.rename(columns={"traffic_volume": "target"})
    elif uci == 374:
        df = df.rename(columns={"Appliances": "target"})
    elif uci == 360:
        df = df[df["CO(GT)"] != -200].rename(columns={"CO(GT)": "target"})
        df = df.mask(df.isin([-200, -200.0]))
    elif uci == 357:
        df = df[pd.to_numeric(df["Occupancy"], errors="coerce").notna()].copy()
        for c in ("Temperature", "Humidity", "Light", "CO2", "HumidityRatio"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["target"] = df.pop("Occupancy").astype(float).astype(int).astype(str)
    return df.reset_index(drop=True)


def build() -> None:
    m = json.loads(MANIFEST.read_text())
    for r in m["datasets"]:
        did = OFFSET + r["uci"]
        df = _frame(r)
        d = CACHE / str(did)
        d.mkdir(parents=True, exist_ok=True)
        pq = d / f"dataset_{did}.pq"
        df.to_parquet(pq, index=False)
        (d / "description.xml").write_text(
            f"<oml:data_set_description><oml:name>{r['key']}</oml:name>"
            f"<oml:default_target_attribute>target</oml:default_target_attribute></oml:data_set_description>\n")
        print(r["key"], did, df.shape, hashlib.sha256(pq.read_bytes()).hexdigest()[:16])


def specs() -> dict[int, tuple[str, str | None]]:
    import pandas as pd
    out = {}
    for r in json.loads(MANIFEST.read_text())["datasets"]:
        did = OFFSET + r["uci"]
        positive = None
        if r["group"] == "binary":
            y = pd.read_parquet(CACHE / str(did) / f"dataset_{did}.pq", columns=["target"])["target"].astype(str)
            counts = y.value_counts()
            positive = str(counts.index[-1])  # minority class, as in corpus_v1
        out[did] = ({"regression": "mae", "binary": "roc_auc", "multiclass": "log_loss"}[r["group"]], positive)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    rp = sub.add_parser("run")
    rp.add_argument("--systems", nargs="+", required=True)
    rp.add_argument("--label", default="corpus_fe_v1")
    rp.add_argument("--datasets", nargs="+", type=int, default=None, help="UCI ids")
    rp.add_argument("--options", type=Path)
    rp.add_argument("--cpus", type=int, default=2)
    rp.add_argument("--cpu-offset", type=int, default=0)
    rp.add_argument("--memory-mb", type=int, default=4096)
    rp.add_argument("--time-limit", type=int, default=1800)
    a = ap.parse_args()
    if a.cmd == "build":
        build()
        return 0
    sp = specs()
    options = json.loads(a.options.read_text()) if a.options else {}
    dids = [OFFSET + i for i in a.datasets] if a.datasets else list(sp)
    run(a.systems, a.label, dids, options, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit, specs=sp, k=FOLDS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
