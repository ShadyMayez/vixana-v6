"""RESEARCH_ONLY generality set for loss-review fixes (owner rule 2026-11-04: "make sure these fixes are general, not
just to bypass this task"). A fix found on a lost benchmark task is adopted only if it also helps on tables nobody
has looked at. This draws fresh OpenML tables that carry the trait each fix targets, so the fix can be checked where
it actually fires, not only where it is neutral by construction:

- ``units``: some column holds numbers inside text (a unit, a range or a JSON list; ``research_prep_units`` plans it);
- ``highcard``: some categorical column has 33 or more levels (and fewer than half the rows);
- ``regression``: any regression table (for model-configuration fixes such as the ExtraTrees defaults).

Pool: active OpenML datasets with 1,000-60,000 rows and 2-200 features, outside every earlier corpus or benchmark
(``gpu_unseen.used``: dev suite, corpora, AMLB reserve), outside ``gpu_unseen_v1`` and outside every
``vs_autogluon_v1`` task of every stage (XL included, which stays unseen). One table per name family. Candidates are
taken in a seeded random order and kept until each trait has its quota; the list is written once, before any run.

    python3 -m tools.research.gen_suite select    # writes docs/research/gen_v1.json

Later draws (rules pre-registered in ``pre_xl_fix_plan.md``) exclude every earlier gen set as well:

    python3 -m tools.research.gen_suite select --set gen_v2   # small multiclass log-loss tables (TabICL OOF check)
    python3 -m tools.research.gen_suite select --set gen_xl   # 100k-500k rows (T12 large-table CV check)
"""

from __future__ import annotations

import argparse
import json
import re
import time

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, load_dev
from tools.research.gpu_unseen import API, _get, norm, used
from tools.research.vs_ag import METRICS, _q, family

SETS = {
    "gen_v1": dict(seed=20261105, rows=(1_000, 60_000), features=(2, 200), max_cells=5_000_000, max_scan=600,
                   quota={"units": 10, "highcard": 12, "regression": 12}, groups=None, after=()),
    # reviewer round 3: half binary scored on log loss, half multiclass (the trigger is "metric = log loss"); every
    # class must keep >= 8 rows in the 250-row stratified cut (min_class_rows_at)
    "gen_v2": dict(seed=20261106, rows=(1_000, 60_000), features=(2, 200), max_cells=5_000_000, max_scan=600,
                   quota={"binary": 5, "multiclass": 5}, groups=("binary", "multiclass"), after=("gen_v1",),
                   metric="log_loss", min_class_rows_at=(250, 8)),
    "gen_xl": dict(seed=20261107, rows=(100_000, 500_001), features=(2, 200), max_cells=20_000_000, max_scan=300,
                   quota={"any": 7}, groups=None, after=("gen_v1", "gen_v2")),
}


def traits(data: dict) -> list[str]:
    from backend.automl.v6.research_prep_units import UnitPrep
    out = ["any", {"MULTICLASS": "multiclass", "BINARY": "binary"}.get(data["task_type"], "regression_task")]
    if UnitPrep().fit(data["features"]).plan:
        out.append("units")
    n = len(data["targets"])
    for col in data["features"].values():
        vals = [v for v in col if isinstance(v, str)]
        if len(vals) > 0.5 * n and 33 <= len(set(vals)) < 0.5 * n:
            out.append("highcard")
            break
    if data["task_type"] == "REGRESSION":
        out.append("regression")
    return out


def select(name: str = "gen_v1") -> None:
    cfg = SETS[name]
    SEED, ROWS, FEATURES, MAX_CELLS, MAX_SCAN, QUOTA = (cfg["seed"], cfg["rows"], cfg["features"], cfg["max_cells"],
                                                        cfg["max_scan"], cfg["quota"])
    MANIFEST = REPO / "docs" / "research" / f"{name}.json"
    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST} exists: the list is fixed once written")
    ids, names = used()
    docs = REPO / "docs" / "research"
    for f in ("gpu_unseen_v1.json", "vs_autogluon_v1.json") + tuple(f"{a}.json" for a in cfg["after"]):
        for t in json.loads((docs / f).read_text())["tasks"]:
            ids.add(t["did"])
            names.add(norm(t["name"]))
    listing = []
    for offset in range(0, 30000, 10000):
        try:
            listing += json.loads(_get(f"{API}/data/list/status/active/limit/10000/offset/{offset}"))["data"]["dataset"]
        except Exception:
            break
    pool, families = [], set()
    for d in sorted(listing, key=lambda d: d["did"]):
        q = _q(d)
        n, p, k = int(q.get("NumberOfInstances", 0)), int(q.get("NumberOfFeatures", 1)) - 1, int(q.get("NumberOfClasses", 0))
        nm, fam = norm(d["name"]), family(d["name"])
        if d["did"] in ids or any(a in nm or nm in a for a in names if a and nm):
            continue
        if not (ROWS[0] <= n < ROWS[1] and FEATURES[0] <= p <= FEATURES[1] and n * p <= MAX_CELLS):
            continue
        if k == 1 or k > 30 or (k >= 2 and q.get("MinorityClassSize", 0) < 20):
            continue
        if re.search(r"_seed_|nrows|(^|[^a-z])test", d["name"].lower()) or fam in families:
            continue
        families.add(fam)
        group = "regression" if k == 0 else ("binary" if k == 2 else "multiclass")
        if cfg["groups"] and group not in cfg["groups"]:
            continue
        pool.append({"did": d["did"], "name": d["name"], "n": n, "p": p, "k": k, "group": group,
                     "metric": cfg.get("metric", METRICS[group])})
    got = {t: 0 for t in QUOTA}
    tasks, scanned, rejected = [], 0, 0
    for i in np.random.default_rng(SEED).permutation(len(pool)):
        if all(got[t] >= QUOTA[t] for t in QUOTA) or scanned >= MAX_SCAN:
            break
        r = pool[int(i)]
        scanned += 1
        try:
            desc = json.loads(_get(f"{API}/data/{r['did']}"))["data_set_description"]
            target = desc.get("default_target_attribute")
            if not target or "," in target or not desc.get("parquet_url"):
                raise ValueError("no single target or no parquet")
            d = CACHE / str(r["did"])
            d.mkdir(parents=True, exist_ok=True)
            if not (d / "description.xml").exists():
                (d / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{r['did']}"))
            if not (d / f"dataset_{r['did']}.pq").exists():
                (d / f"dataset_{r['did']}.pq").write_bytes(_get(desc["parquet_url"]))
            data = load_dev(r["did"], (r["metric"], None))
            if r["group"] == "regression" and len(set(data["targets"])) <= 20:
                raise ValueError("regression target with few values")
            if r["group"] != "regression" and len(data["class_order"]) != r["k"]:
                raise ValueError("class count mismatch")
            if cfg.get("min_class_rows_at"):  # every class keeps enough rows for 8-fold CV in the small cut
                from tools.research.small_dev import _cut
                size, need = cfg["min_class_rows_at"]
                tr0 = np.arange(len(data["targets"]))
                cut = _cut(data["targets"], tr0, size, SEED)
                counts = np.unique([str(data["targets"][i]) for i in cut], return_counts=True)[1]
                if counts.min() < need:
                    raise ValueError(f"a class has {counts.min()} rows in the {size}-row cut")
            tr = [t for t in traits(data) if t in QUOTA or name == "gen_v1"]
        except Exception as exc:
            rejected += 1
            print("skip", r["did"], r["name"], f"{exc}"[:80], flush=True)
            continue
        want = [t for t in tr if got[t] < QUOTA[t]]
        if not want:
            continue
        for t in want:
            got[t] += 1
        tasks.append({**r, "target": target, "traits": tr, "counted_for": want})
        print("keep", r["did"], r["name"], tr, got, flush=True)
    MANIFEST.write_text(json.dumps({
        "schema": "vixana.research.generality-set/1", "label": name, "status": "SELECTED_BEFORE_ANY_RUN",
        "written": time.strftime("%Y-%m-%dT%H:%M%z"), "seed": SEED, "quota": QUOTA, "got": got,
        "rule": {"rows": ROWS, "features": FEATURES, "max_cells": MAX_CELLS, "max_scan": MAX_SCAN,
                 "groups": cfg["groups"], "metric": cfg.get("metric"), "min_class_rows_at": cfg.get("min_class_rows_at")},
        "pool": {"listed": len(listing), "eligible_families": len(pool), "scanned": scanned, "rejected": rejected},
        "tasks": tasks}, indent=1))
    print(MANIFEST, got)


def _seen_tables(exclude_sets: tuple[str, ...]) -> list[dict]:
    """Every table an earlier study touched whose description and parquet are cached: shape, target, creator /
    source and column names (for the strengthened family check)."""
    import re as _re

    import pyarrow.parquet as pq
    ids, _ = used()
    docs = REPO / "docs" / "research"
    for f in ("gpu_unseen_v1.json", "vs_autogluon_v1.json") + tuple(f"{a}.json" for a in exclude_sets):
        ids |= {t["did"] for t in json.loads((docs / f).read_text())["tasks"]}
    corpus = json.loads((docs / "corpus_v1.json").read_text())
    ids |= {d["did"] for d in corpus["datasets"]}
    out = []
    for did in sorted(ids):
        desc, path = CACHE / str(did) / "description.xml", CACHE / str(did) / f"dataset_{did}.pq"
        if not desc.exists() or not path.exists():
            continue
        x = desc.read_text(errors="replace")
        get = lambda tag: (_re.search(rf"<oml:{tag}>(.*?)</oml:{tag}>", x, _re.S) or [None, ""])[1].strip()
        meta = pq.read_metadata(path)
        out.append({"did": did, "rows": meta.num_rows, "cols": set(meta.schema.names), "target": get("default_target_attribute"),
                    "creator": get("creator"), "source": get("original_data_url") or get("citation")[:80]})
    return out


GENERIC = re.compile(r"^(v|var|att|attr|attribute|f|x|feature|feat|col|column|a)?_?\d+$|^(class|target|label|y|id)$", re.I)


def _named(cols: set[str]) -> set[str]:
    return {c.lower() for c in cols if not GENERIC.match(c)}


def _copy_of(did: int, seen: list[dict]) -> str | None:
    """Strengthened family check (reviewer ruling 2026-11-04): a candidate is a copy of a seen table when it has the
    same rows, features and target name; or the same creator / source together with half or more of the seen
    table's meaningful column names; or all of a seen table's meaningful column names (at least 4) with as many or
    more rows (a subsample family). Generic names (V1, att3, class, ...) are ignored."""
    import re as _re

    import pyarrow.parquet as pq
    x = (CACHE / str(did) / "description.xml").read_text(errors="replace")
    get = lambda tag: (_re.search(rf"<oml:{tag}>(.*?)</oml:{tag}>", x, _re.S) or [None, ""])[1].strip()
    meta = pq.read_metadata(CACHE / str(did) / f"dataset_{did}.pq")
    cols, rows, target = set(meta.schema.names), meta.num_rows, get("default_target_attribute")
    creator, source = get("creator"), get("original_data_url") or get("citation")[:80]
    mine = _named(cols)
    for t in seen:
        if t["did"] == did:
            continue
        theirs = _named(t["cols"])
        overlap = len(mine & theirs) / max(1, len(theirs))
        if (rows, len(cols), target) == (t["rows"], len(t["cols"]), t["target"]):
            return f"same shape and target as {t['did']}"
        if overlap >= 0.5 and len(theirs) >= 3 and (
                (creator and creator == t["creator"] and len(creator) > 3) or
                (source and source == t["source"] and len(source) > 10)):
            return f"same creator/source as {t['did']} and {overlap:.0%} of its named columns"
        if len(theirs) >= 4 and theirs <= mine and rows >= t["rows"]:
            return f"all of {t['did']}'s named columns with as many or more rows (subsample family)"
    return None


def _seen_names(exclude_sets: tuple[str, ...]) -> dict[str, str]:
    """Normalised name -> where it was seen, for every seen table (reviewer round on 180 covertype): names from
    ``used()``, every seen id's OpenML name (cached description, else the API), B0's tasks, and the "seen" names of
    the beyondarena / gpu_unseen / AMLB exclusion lists."""
    import re as _re
    ids, names = used()
    out = {n: "used()" for n in names}
    docs = REPO / "docs" / "research"
    for f in ("gpu_unseen_v1.json", "vs_autogluon_v1.json") + tuple(f"{a}.json" for a in exclude_sets):
        for t in json.loads((docs / f).read_text())["tasks"]:
            ids.add(t["did"])
            out[norm(t["name"])] = f
    ids |= {d["did"] for d in json.loads((docs / "corpus_v1.json").read_text())["datasets"]}
    for n in json.loads((docs / "b0_protocol.json").read_text())["tasks"]:
        out[norm(n)] = "b0_protocol"
    for e in json.loads((docs / "beyondarena_v1.json").read_text()).get("excluded", []):
        m = _re.search(r"seen in development \(([^)]+)\)", str(e.get("reason", "")))
        if m:
            out[norm(m.group(1))] = "beyondarena seen"
    gu = json.loads((docs / "gpu_unseen_v1.json").read_text())
    picked = {norm(t["name"]) for t in gu["tasks"]}
    for e in gu.get("excluded", []):  # "used: name" there also means "already picked by gpu_unseen itself"
        if str(e.get("reason", "")).startswith("used") and e.get("name") and norm(e["name"]) not in picked:
            out[norm(e["name"])] = "gpu_unseen excluded as used"
    for did in sorted(ids):
        desc = CACHE / str(did) / "description.xml"
        try:
            x = desc.read_text(errors="replace") if desc.exists() else _get(f"https://www.openml.org/api/v1/data/{did}").decode(errors="replace")
            nm = _re.search(r"<oml:name>(.*?)</oml:name>", x)
            if nm:
                out.setdefault(norm(nm.group(1)), f"seen id {did}")
        except Exception:
            pass
    return out


def audit(did: int, name: str, seen: list[dict], seen_names: dict[str, str]) -> tuple[list[str], list[str]]:
    """Two-tier family check (reviewer rulings 2026-11-04). COPY (removed): same rows + features + target; the same
    normalised name; meaningful columns shared in EITHER direction (at least 4 and 80% of the smaller set); same
    creator / source with half the seen table's named columns. REVIEW (manual ruling, never removed automatically):
    equal row count; a similar name (one contains the other, or difflib ratio >= 0.8); same creator / source; shared
    named columns (at least 4, or half of the smaller set)."""
    import difflib
    import re as _re

    import pyarrow.parquet as pq
    x = (CACHE / str(did) / "description.xml").read_text(errors="replace")
    get = lambda tag: (_re.search(rf"<oml:{tag}>(.*?)</oml:{tag}>", x, _re.S) or [None, ""])[1].strip()
    meta = pq.read_metadata(CACHE / str(did) / f"dataset_{did}.pq")
    cols, rows, target = set(meta.schema.names), meta.num_rows, get("default_target_attribute")
    creator, source = get("creator"), get("original_data_url") or get("citation")[:80]
    mine, me = _named(cols), norm(name)
    copy, review = [], []
    for n, where in seen_names.items():
        if not n or n == me and where.endswith(f"id {did}"):
            continue
        if n == me:
            copy.append(f"same name as a seen table ({where})")
        elif len(n) >= 5 and len(me) >= 5 and (n in me or me in n or difflib.SequenceMatcher(None, n, me).ratio() >= 0.8):
            review.append(f"similar name '{n}' ({where})")
    for t in seen:
        if t["did"] == did:
            continue
        theirs = _named(t["cols"])
        shared = len(mine & theirs)
        small = max(1, min(len(mine), len(theirs)))
        same_origin = (creator and creator == t["creator"] and len(creator) > 3) or (
            source and source == t["source"] and len(source) > 10)
        if (rows, len(cols), target.strip().lower()) == (t["rows"], len(t["cols"]), t["target"].strip().lower()):
            copy.append(f"same shape and target as {t['did']}")  # target names compared case-insensitively
        elif shared >= 4 and shared >= 0.8 * small:
            copy.append(f"shares {shared} named columns with {t['did']} ({shared / small:.0%} of the smaller set)")
        elif same_origin and len(theirs) >= 3 and shared >= 0.5 * len(theirs):
            copy.append(f"same creator/source as {t['did']} and {shared / len(theirs):.0%} of its named columns")
        else:
            if rows == t["rows"]:
                review.append(f"same row count as {t['did']}")
            if same_origin:
                review.append(f"same creator/source as {t['did']}")
            if shared >= 4 or (theirs and shared >= 0.5 * small and shared >= 2):
                review.append(f"shares {shared} named columns with {t['did']}")
    return copy, review


def replace(name: str, remove: list[int], why: str) -> None:
    """Replace tables found to be copies of seen data (reviewer ruling 2026-11-04): continue the set's SAME seeded
    scan from where it stopped, with the strengthened family check, and record the removal in the manifest."""
    cfg = SETS[name]
    path = REPO / "docs" / "research" / f"{name}.json"
    man = json.loads(path.read_text())
    gone = [t for t in man["tasks"] if t["did"] in remove]
    keep = [t for t in man["tasks"] if t["did"] not in remove]
    need: dict[str, int] = {}
    for t in gone:
        for q in t["counted_for"]:
            need[q] = need.get(q, 0) + 1
    seen = _seen_tables(cfg["after"])
    seen_names = _seen_names(cfg["after"])
    ids, names = used()
    docs = REPO / "docs" / "research"
    for f in ("gpu_unseen_v1.json", "vs_autogluon_v1.json") + tuple(f"{a}.json" for a in cfg["after"]):
        for t in json.loads((docs / f).read_text())["tasks"]:
            ids.add(t["did"])
            names.add(norm(t["name"]))
    listing = []
    for offset in range(0, 30000, 10000):
        try:
            listing += json.loads(_get(f"{API}/data/list/status/active/limit/10000/offset/{offset}"))["data"]["dataset"]
        except Exception:
            break
    pool, families = [], set()
    for d in sorted(listing, key=lambda d: d["did"]):  # the same eligibility code as select()
        q = _q(d)
        n, p, k = int(q.get("NumberOfInstances", 0)), int(q.get("NumberOfFeatures", 1)) - 1, int(q.get("NumberOfClasses", 0))
        nm, fam = norm(d["name"]), family(d["name"])
        if d["did"] in ids or any(a in nm or nm in a for a in names if a and nm):
            continue
        if not (cfg["rows"][0] <= n < cfg["rows"][1] and cfg["features"][0] <= p <= cfg["features"][1]
                and n * p <= cfg["max_cells"]):
            continue
        if k == 1 or k > 30 or (k >= 2 and q.get("MinorityClassSize", 0) < 20):
            continue
        if re.search(r"_seed_|nrows|(^|[^a-z])test", d["name"].lower()) or fam in families:
            continue
        families.add(fam)
        group = "regression" if k == 0 else ("binary" if k == 2 else "multiclass")
        if cfg["groups"] and group not in cfg["groups"]:
            continue
        pool.append({"did": d["did"], "name": d["name"], "n": n, "p": p, "k": k, "group": group,
                     "metric": cfg.get("metric", METRICS[group])})
    order = [pool[int(i)] for i in np.random.default_rng(cfg["seed"]).permutation(len(pool))]
    start = man["pool"]["scanned"]
    added, scanned, notes = [], 0, []
    for r in order[start:]:
        if not any(v > 0 for v in need.values()) or scanned >= cfg["max_scan"] - start:
            break
        if r["did"] in {t["did"] for t in man["tasks"]}:
            continue
        scanned += 1
        try:
            desc = json.loads(_get(f"{API}/data/{r['did']}"))["data_set_description"]
            target = desc.get("default_target_attribute")
            if not target or "," in target or not desc.get("parquet_url"):
                raise ValueError("no single target or no parquet")
            d = CACHE / str(r["did"])
            d.mkdir(parents=True, exist_ok=True)
            if not (d / "description.xml").exists():
                (d / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{r['did']}"))
            if not (d / f"dataset_{r['did']}.pq").exists():
                (d / f"dataset_{r['did']}.pq").write_bytes(_get(desc["parquet_url"]))
            copy, review = audit(r["did"], r["name"], seen, seen_names)
            if copy or review:  # replacements take only tables with no flag at all
                raise ValueError(f"flagged: {(copy + review)[:2]}")
            data = load_dev(r["did"], (r["metric"], None))
            if r["group"] == "regression" and len(set(data["targets"])) <= 20:
                raise ValueError("regression target with few values")
            if r["group"] != "regression" and len(data["class_order"]) != r["k"]:
                raise ValueError("class count mismatch")
            if cfg.get("min_class_rows_at"):
                from tools.research.small_dev import _cut
                size, need_rows = cfg["min_class_rows_at"]
                cut = _cut(data["targets"], np.arange(len(data["targets"])), size, cfg["seed"])
                if np.unique([str(data["targets"][i]) for i in cut], return_counts=True)[1].min() < need_rows:
                    raise ValueError(f"a class has too few rows in the {size}-row cut")
            tr = [t for t in traits(data) if t in cfg["quota"]]
        except Exception as exc:
            notes.append(f"skip {r['did']} {r['name']}: {exc}"[:140])
            print(notes[-1], flush=True)
            continue
        want = [t for t in tr if need.get(t, 0) > 0]
        if not want:
            continue
        for t in want:
            need[t] -= 1
        added.append({**r, "target": target, "traits": tr, "counted_for": want, "replacement": True})
        print("keep", r["did"], r["name"], tr, flush=True)
    man["tasks"] = keep + added
    man.setdefault("replacements", []).append({
        "written": time.strftime("%Y-%m-%dT%H:%M%z"), "removed": [{"did": t["did"], "name": t["name"]} for t in gone],
        "why": why, "added": [t["did"] for t in added], "scanned_from": start, "scanned": scanned,
        "unfilled": {k: v for k, v in need.items() if v > 0}, "skips": notes})
    path.write_text(json.dumps(man, indent=1))
    print(path, "removed", [t["did"] for t in gone], "added", [t["did"] for t in added], "unfilled", man["replacements"][-1]["unfilled"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["select", "replace"])
    ap.add_argument("--set", default="gen_v1", choices=list(SETS))
    ap.add_argument("--remove", nargs="*", type=int, default=[])
    ap.add_argument("--why", default="")
    a = ap.parse_args()
    replace(a.set, a.remove, a.why) if a.command == "replace" else select(a.set)
