"""kumo_ft_v1 training pool (plan §2–§3): the cached OpenML tables Kumo-Tabular small may be fine-tuned on.

    python3.14 -m tools.research.kumo_ft_pool build     # writes docs/research/kumo_ft_v1_pool.json (no training)

Owner, 2026-11-17: research pool first, option (b). That means the exact-allow-list licences plus OpenML's "Public"
default, and the weights stay research-only. Each table keeps its raw licence string and its class: cc0_pd, cc_by,
cc_by_sa, dbcl, odbl_sa or public_default. The shippable subsets (98 without share-alike, 103 with) are read from these
classes later.

Steps, all mechanical:

1. **Candidates.** Cached datasets with a parquet file, minus v2's 30 test tables.
2. **Licence.** A full-string match against the allow-list. NC, ND, missing and unlisted strings are excluded.
3. **Rules.**
   - a single default target that is a column of the table;
   - 2–500 features, at least 100 rows, at most 20M cells;
   - classification: 2–30 classes, at least 20 rows in the smallest class;
   - regression: a numeric target with more than 20 distinct values;
   - no synthetic generators (BNG, Friedman, …).
   (v2's 100k-row cap is a benchmark-time rule. Training subsamples, so it applies only to the gate-A holdout.)
4. **Copy guard against v2's 30 test tables** (plan §3). Any of these removes the pool table:
   - a similar name;
   - the same shape and target;
   - shared named columns;
   - the same creator or source with shared columns;
   - row-hash overlap (at least 3 numeric columns, and at least 20 sampled rows or 0.5%).
5. **Dedup inside the pool by name family.** One table per family, the lowest id; one per rows × columns × target.
6. **Split by family, seeded.**
   - validation-select: about 15%, with at least 8 tables of 8k rows or more;
   - gate-A holdout: 20 tables of at most 100k rows;
   - train: the rest.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs" / "research"
CACHE = Path.home() / ".cache" / "openml" / "org" / "openml" / "www" / "datasets"
OUT = DOCS / "kumo_ft_v1_pool.json"
SEED = 20261118
TEST_FILES = ("vs_autogluon_v2.json", "vs_autogluon_v2_fill.json")

# plan §2: exact raw strings -> class (full-string match; anything else is excluded)
LICENCES = {
    **{s: "cc0_pd" for s in ("CC0", "CC0: Public Domain", "Public Domain", "CC 0: Public Domain",
                             "Kaggle, CC0: Public Domain", "Public Domain (CC0)", "Kaggle CC0: Public Domain", "CC0 1.0")},
    **{s: "cc_by" for s in ("CC BY 4.0", "CC-BY", "CC BY", "Attribution (CC BY)",
                            "Kaggle Attribution 4.0 International (CC BY 4.0)",
                            "Kaggle, Attribution 4.0 International (CC BY 4.0)")},
    **{s: "cc_by_sa" for s in ("CC BY-SA", "CC-BY-SA-4.0", "CC-BY-SA", "CC BY-SA 4.0")},
    "Database Contents License (DbCL) v1.0": "dbcl",
    "Open Database License (ODbL) + Database Content License(DbCL)": "odbl_sa",
    **{s: "public_default" for s in ("Public", "public", "Publicly available")},
}
SHIPPABLE_NO_SA = {"cc0_pd", "cc_by", "dbcl"}
SYNTHETIC = re.compile(r"(?i)(^bng|friedman|fri_c\d|synthetic|artificial|simulated|^mv$|^2dplanes|^puma\d)")
GENERIC = re.compile(r"^(v|var|att|attr|attribute|f|x|feature|feat|col|column|a)?_?\d+$|^(class|target|label|y|id)$", re.I)


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def family(name: str) -> str:
    """Name family: normalised name without version / size suffixes (credit-g_v2, adult-1000 -> creditg, adult)."""
    n = re.sub(r"(?i)[_\-. ]?(v\d+|\d+|small|large|full|clean|cleaned|processed|subsample\w*)$", "", name.strip())
    return norm(n) or norm(name)


def _get(xml: str, tag: str) -> str:
    m = re.search(rf"<oml:{tag}>(.*?)</oml:{tag}>", xml, re.S)
    return m.group(1).strip() if m else ""


def _named(cols) -> set[str]:
    return {c.lower() for c in cols if not GENERIC.match(c)}


def describe(did: int) -> dict | None:
    import pyarrow.parquet as pq

    d = CACHE / str(did)
    pqf, desc = d / f"dataset_{did}.pq", d / "description.xml"
    if not pqf.exists() or not desc.exists():
        return None
    x = desc.read_text(errors="replace")
    meta = pq.read_metadata(pqf)
    return {"did": did, "name": _get(x, "name"), "version": _get(x, "version"), "licence_raw": _get(x, "licence"),
            "target": _get(x, "default_target_attribute"), "creator": _get(x, "creator"),
            "source": _get(x, "original_data_url") or _get(x, "citation")[:80],
            "rows": meta.num_rows, "cols": list(meta.schema.names), "file": str(pqf)}


def task_of(t: dict) -> tuple[str | None, str]:
    """('classification'|'regression'|None, why) from the target column itself."""
    import pandas as pd

    y = pd.read_parquet(t["file"], columns=[t["target"]])[t["target"]].dropna()
    if len(y) < 100:
        return None, "fewer than 100 labelled rows"
    numeric = pd.api.types.is_numeric_dtype(y) and not pd.api.types.is_bool_dtype(y)
    distinct = y.nunique()
    if numeric and distinct > 20:
        return "regression", ""
    if 2 <= distinct <= 30:
        if y.value_counts().min() < 20:
            return None, "smallest class under 20 rows"
        return "classification", ""
    return None, f"target has {distinct} distinct values"


def quality(t: dict) -> str:
    """Plan §12 item 1 (Real-TabPFN: curate by quality). Drop near-constant targets and tables a quick model solves
    almost perfectly (trivial or leaky). The quick model: LightGBM, 100 trees, 3-fold CV on at most 5,000 rows.
    Balanced accuracy or R² of at least 0.995 drops the table."""
    import lightgbm as lgb
    import pandas as pd
    from sklearn.model_selection import cross_val_score

    df = pd.read_parquet(t["file"])
    df = df[df[t["target"]].notna()]
    if len(df) > 5000:
        df = df.sample(5000, random_state=SEED)
    y = df.pop(t["target"])
    if t["task"] == "classification":
        if y.value_counts(normalize=True).iloc[0] >= 0.98:
            return "near-constant target (majority class >= 98%)"
    elif y.value_counts(normalize=True).iloc[0] >= 0.5:
        return "near-constant target (one value >= 50% of rows)"
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]):
            df[c] = df[c].astype("category")
    if t["task"] == "classification":
        y = pd.Categorical(y.astype(str)).codes
        est, scoring = lgb.LGBMClassifier(n_estimators=100, verbose=-1, n_jobs=2), "balanced_accuracy"
    else:
        y = pd.to_numeric(y, errors="coerce").to_numpy(float)
        est, scoring = lgb.LGBMRegressor(n_estimators=100, verbose=-1, n_jobs=2), "r2"
    try:
        score = float(np.mean(cross_val_score(est, df, y, cv=3, scoring=scoring)))
    except Exception as exc:  # noqa: BLE001 - a table the quick model cannot fit is kept (not evidence of triviality)
        t["quick_score"] = None
        return ""
    t["quick_score"] = round(score, 4)
    return f"trivial or leaky: quick LightGBM {scoring} {score:.4f} >= 0.995" if score >= 0.995 else ""


def row_hashes(file: str, n: int = 2000) -> tuple[set[str], int]:
    """Hashes of rounded numeric rows (seeded sample) and the numeric column count."""
    import pandas as pd

    df = pd.read_parquet(file)
    num = df.select_dtypes("number")
    if num.shape[1] < 3:
        return set(), num.shape[1]
    if len(num) > n:
        num = num.sample(n, random_state=SEED)
    vals = np.round(num.to_numpy(dtype=float), 6)
    out = set()
    for r in vals:
        out.add(hashlib.sha1(np.array2string(r, precision=6, floatmode="maxprec").encode()).hexdigest())
    return out, num.shape[1]


def guard(t: dict, tests: list[dict]) -> str:
    """Why ``t`` must leave the pool because of a v2 test table ('' if it may stay)."""
    import difflib

    me, mine = norm(t["name"]), _named(t["cols"])
    for s in tests:
        them = norm(s["name"])
        if me == them or family(t["name"]) == family(s["name"]) or (
                len(me) >= 5 and len(them) >= 5 and (me in them or them in me
                                                     or difflib.SequenceMatcher(None, me, them).ratio() >= 0.8)):
            return f"name like test {s['did']} ({s['name']})"
        if (t["rows"], len(t["cols"]), t["target"].lower()) == (s["rows"], len(s["cols"]), s["target"].lower()):
            return f"same shape and target as test {s['did']}"
        theirs = _named(s["cols"])
        shared = len(mine & theirs)
        small = max(1, min(len(mine), len(theirs)))
        if shared >= 4 and shared >= 0.5 * small:
            return f"shares {shared} named columns with test {s['did']}"
        same_origin = (t["creator"] and t["creator"] == s["creator"] and len(t["creator"]) > 3) or (
            t["source"] and t["source"] == s["source"] and len(t["source"]) > 10)
        if same_origin and shared >= 2:
            return f"same creator/source as test {s['did']}"
    hashes, ncols = row_hashes(t["file"])
    if ncols >= 3:
        for s in tests:
            if s["ncols_numeric"] < 3:
                continue
            both = len(hashes & s["hashes"])
            if both >= 20 or both >= 0.005 * max(1, min(len(hashes), len(s["hashes"]))):
                return f"row-hash overlap with test {s['did']}: {both} rows"
    return ""


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build() -> None:
    test_ids = set()
    for f in TEST_FILES:
        test_ids |= {int(x["did"]) for x in json.loads((DOCS / f).read_text())["tasks"]}
    tests = [describe(d) for d in sorted(test_ids)]
    tests = [t for t in tests if t]
    for s in tests:
        s["hashes"], s["ncols_numeric"] = row_hashes(s["file"])
    print(f"test tables described: {len(tests)} of {len(test_ids)}", flush=True)

    kept, dropped = [], []
    for d in sorted(int(x) for x in (p.name for p in CACHE.iterdir()) if x.isdigit()):
        if d in test_ids:
            continue
        t = describe(d)
        if t is None:
            continue
        cls = LICENCES.get(t["licence_raw"])
        why = ""
        if cls is None:
            why = f"licence not on the allow-list: {t['licence_raw']!r}"
        elif not t["target"] or "," in t["target"] or t["target"] not in t["cols"]:
            why = "no single default target in the table"
        elif not 2 <= len(t["cols"]) - 1 <= 500:
            why = f"{len(t['cols']) - 1} features"
        elif t["rows"] < 100 or t["rows"] * len(t["cols"]) > 20_000_000:
            why = f"size {t['rows']} x {len(t['cols'])}"
        elif SYNTHETIC.search(t["name"]):
            why = "synthetic generator"
        if not why:
            task, why = task_of(t)
            t["task"] = task
        if not why:
            why = quality(t)
        if not why:
            why = guard(t, tests)
        row = {k: t[k] for k in ("did", "name", "version", "licence_raw", "rows", "target")}
        if why:
            dropped.append({**row, "why": why})
            continue
        t["licence_class"] = cls
        kept.append(t)
        print(f"keep {d} {t['name'][:40]}", flush=True)

    # dedup inside the pool: one per family (lowest id), one per rows x cols x target
    seen_fam, seen_shape, pool = {}, {}, []
    for t in sorted(kept, key=lambda t: t["did"]):
        f, shape = family(t["name"]), (t["rows"], len(t["cols"]), t["target"].lower())
        if f in seen_fam or shape in seen_shape:
            dropped.append({**{k: t[k] for k in ("did", "name", "version", "licence_raw", "rows", "target")},
                            "why": f"duplicate of {seen_fam.get(f) or seen_shape.get(shape)} in the pool"})
            continue
        seen_fam[f], seen_shape[shape] = t["did"], t["did"]
        t["family"] = f
        pool.append(t)

    # split by family (one table per family now), seeded
    rng = np.random.default_rng(SEED)
    order = [pool[i] for i in rng.permutation(len(pool))]
    n_val = max(8, round(0.15 * len(pool)))
    big = [t for t in order if t["rows"] >= 8000]
    val = big[:8]
    val += [t for t in order if t not in val][: n_val - len(val)]
    rest = [t for t in order if t not in val]
    import pandas as pd

    for t in pool:  # binary / multiclass / regression, for quotas and counts
        if t["task"] == "regression":
            t["kind"] = "regression"
        else:
            k = pd.read_parquet(t["file"], columns=[t["target"]])[t["target"]].nunique()
            t["kind"] = "binary" if k == 2 else "multiclass"
    # gate-A holdout (reviewer, 2026-11-17): 8 binary / 6 multiclass / 6 regression, at most 100k rows and 500
    # features, drawn in the seeded order in three passes: first tables with >= 4,000 rows until 5 are taken, then
    # tables with >= 1,000 rows until 12 are taken, then any table, each pass within the type quotas
    gate, quota = [], {"binary": 8, "multiclass": 6, "regression": 6}
    ok = [t for t in rest if t["rows"] <= 100_000 and len(t["cols"]) - 1 <= 500]
    for min_rows, until in ((4000, 5), (1000, 12), (0, 20)):
        for t in ok:
            if len(gate) >= until:
                break
            if t not in gate and t["rows"] >= min_rows and quota[t["kind"]] > 0:
                gate.append(t)
                quota[t["kind"]] -= 1
    for t in pool:
        t["part"] = "validation_select" if t in val else "gate_a_holdout" if t in gate else "train"

    entries = [{"did": t["did"], "name": t["name"], "version": t["version"], "family": t["family"],
                "licence_raw": t["licence_raw"], "licence_class": t["licence_class"], "task": t["task"],
                "rows": t["rows"], "columns": len(t["cols"]), "target": t["target"], "part": t["part"],
                "kind": t["kind"], "quick_score": t.get("quick_score"),
                "file_sha256": sha256(t["file"])} for t in sorted(pool, key=lambda t: t["did"])]
    counts = {p: sum(e["part"] == p for e in entries) for p in ("train", "validation_select", "gate_a_holdout")}
    rec = {
        "label": "kumo_ft_v1_pool", "status": "DRAFT (not frozen; registration pending)",
        "owner_choice": "Q1 (b): research pool, weights research-only (owner 2026-11-17)",
        "seed": SEED, "test_tables_excluded": sorted(test_ids),
        "counts": {**counts, "pool": len(entries), "dropped": len(dropped),
                   "validation_select_8k_rows": sum(e["part"] == "validation_select" and e["rows"] >= 8000 for e in entries),
                   "shippable_no_sa": sum(e["licence_class"] in SHIPPABLE_NO_SA for e in entries),
                   "by_licence": {c: sum(e["licence_class"] == c for e in entries) for c in sorted(set(LICENCES.values()))},
                   "by_task": {k: sum(e["task"] == k for e in entries) for k in ("classification", "regression")},
                   "by_part": {p: {"kind": {k: sum(e["part"] == p and e["kind"] == k for e in entries)
                                            for k in ("binary", "multiclass", "regression")},
                                   "rows": {b: sum(e["part"] == p and lo <= e["rows"] < hi for e in entries)
                                            for b, lo, hi in (("<1k", 0, 1000), ("1k-4k", 1000, 4000),
                                                              ("4k-8k", 4000, 8000), (">=8k", 8000, 10**12))}}
                               for p in ("train", "validation_select", "gate_a_holdout")}},
        "gate_rule": "8/6/6 by type, <=100k rows, <=500 features; seeded order; passes: >=4k rows until 5, >=1k until 12, any",
        "entries": entries, "dropped": dropped,
    }
    OUT.write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec["counts"], indent=1))
    print("sha256", hashlib.sha256(OUT.read_bytes()).hexdigest())


if __name__ == "__main__":
    {"build": build}[sys.argv[1] if len(sys.argv) > 1 else "build"]()
