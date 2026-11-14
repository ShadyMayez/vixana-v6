"""RESEARCH_ONLY vs_autogluon_v2: the sealed fresh benchmark for the paper (``vs_autogluon_v2_registration.md``).

Owner, 2026-11-10 (Q1): "30 tasks, <=100k rows". Strata S/M/L as in vs_autogluon_v1, 10 tasks each
(4 binary / 3 multiclass / 3 regression), no XL bucket, so the paper makes no large-table claim.

Unseen means: not in ANY earlier Vixana study. The exclusion set is the union of
  (a) ``gpu_unseen.used()`` ids and names (dev suite, corpora, AMLB, beyondarena),
  (b) every ``did`` anywhere in any docs/research/*.json (every manifest, result, rejected draw and reserve),
  (c) every ``dev_<did>`` directory under artifacts/research_runs (anything ever run),
  (d) every dataset in the local OpenML cache (anything ever downloaded, even if never run),
by OpenML id, by normalised-name containment and by name family. Every candidate that passes the target check is
then copy-audited against every cached table (``gen_suite.audit``: same name, shape + target, shared named columns,
creator/source) and is dropped on ANY flag, COPY or REVIEW; the next table in the same seeded order takes its place.
No human ruling happens between the draw and the seal.

    python3.14 -m tools.research.vs_ag_v2 select   # writes docs/research/vs_autogluon_v2.json once
    python3.14 -m tools.research.vs_ag_v2 seal     # prints the manifest sha256 (recorded in the registration)
    python3.14 -m tools.research.vs_ag_v2 fill     # Amendment 1: the one separate regression fill draw (run once)
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import CACHE, load_dev
from tools.research.gen_suite import _named, audit  # noqa: F401  (audit is the registered two-tier check)
from tools.research.gpu_unseen import API, _get, norm, used
from tools.research.vs_ag import METRICS, RULE, _check_target, _q, family

DOCS = REPO / "docs" / "research"
MANIFEST = DOCS / "vs_autogluon_v2.json"
SEED = 20261111
STRATA = {"S": (100, 1_000), "M": (1_000, 10_000), "L": (10_000, 100_000)}  # L includes n == 100,000
DRAW = {s: {"binary": 4, "multiclass": 3, "regression": 3} for s in STRATA}
FOLDS = {"S": (5, (0, 1, 2)), "M": (10, (0, 1, 2)), "L": (10, (0, 1, 2))}
BUDGET_S = 300


def _dids(x, out: set[int]) -> None:
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "did" and isinstance(v, (int, str)) and str(v).isdigit():
                out.add(int(v))
            else:
                _dids(v, out)
    elif isinstance(x, list):
        for v in x:
            _dids(v, out)


def _names(x, out: set[str]) -> None:
    if isinstance(x, dict):
        if "did" in x and isinstance(x.get("name"), str):
            out.add(norm(x["name"]))
        for v in x.values():
            _names(v, out)
    elif isinstance(x, list):
        for v in x:
            _names(v, out)


def exclusion() -> tuple[set[int], set[str], dict[str, int]]:
    ids, names = used()
    src = {"used()": len(ids)}
    before = len(ids)
    for f in sorted(DOCS.glob("*.json")):
        try:
            data = json.loads(f.read_text())
        except Exception:
            continue
        _dids(data, ids)
        _names(data, names)
    src["docs json dids"] = len(ids) - before
    before = len(ids)
    runs = REPO / "artifacts" / "research_runs"
    for d in runs.glob("*/dev_*"):
        if d.name[4:].isdigit():
            ids.add(int(d.name[4:]))
    src["research_runs dirs"] = len(ids) - before
    before = len(ids)
    cached = [int(p.name) for p in CACHE.iterdir() if p.name.isdigit()]
    ids.update(cached)
    src["local cache"] = len(ids) - before
    for did in cached:  # names of everything cached
        desc = CACHE / str(did) / "description.xml"
        if desc.exists():
            m = re.search(r"<oml:name>(.*?)</oml:name>", desc.read_text(errors="replace"))
            if m:
                names.add(norm(m.group(1)))
    return ids, names, src


def _seen_all(cached: list[int]) -> list[dict]:
    """Every cached table with description and parquet: the copy audit's reference set."""
    import pyarrow.parquet as pq
    out = []
    for did in sorted(cached):
        desc, path = CACHE / str(did) / "description.xml", CACHE / str(did) / f"dataset_{did}.pq"
        if not desc.exists() or not path.exists():
            continue
        x = desc.read_text(errors="replace")
        get = lambda tag: (re.search(rf"<oml:{tag}>(.*?)</oml:{tag}>", x, re.S) or [None, ""])[1].strip()
        try:
            meta = pq.read_metadata(path)
        except Exception:
            continue
        out.append({"did": did, "rows": meta.num_rows, "cols": set(meta.schema.names),
                    "target": get("default_target_attribute"), "creator": get("creator"),
                    "source": get("original_data_url") or get("citation")[:80]})
    return out


def _seen_names_all(names: set[str], cached: list[int]) -> dict[str, str]:
    out = {n: "earlier study" for n in names if n}
    for did in cached:
        desc = CACHE / str(did) / "description.xml"
        if desc.exists():
            m = re.search(r"<oml:name>(.*?)</oml:name>", desc.read_text(errors="replace"))
            if m:
                out[norm(m.group(1))] = f"seen id {did}"
    return out


def _eligible(listing: list, ids: set[int], names: set[str], seen_families: set[str]) -> tuple[dict, dict]:
    by_family: dict[str, dict] = {}
    shapes: set[tuple[int, int]] = set()
    excluded = {"seen id or name": 0, "seen family": 0, "size": 0, "classes": 0, "subsample or test": 0,
                "family or shape duplicate": 0}
    for d in sorted(listing, key=lambda d: d["did"]):
        q = _q(d)
        n, p, k = int(q.get("NumberOfInstances", 0)), int(q.get("NumberOfFeatures", 1)) - 1, int(q.get("NumberOfClasses", 0))
        nm, fam = norm(d["name"]), family(d["name"])
        if d["did"] in ids or any(a in nm or nm in a for a in names if a and nm):
            excluded["seen id or name"] += 1
            continue
        if fam in seen_families:
            excluded["seen family"] += 1
            continue
        stratum = next((s for s, (lo, hi) in STRATA.items() if lo <= n < hi or (s == "L" and n == hi)), None)
        if stratum is None or p < 2 or p > RULE["max_features"] or n * p > RULE["max_cells"]:
            excluded["size"] += 1
            continue
        if k == 1 or k > RULE["max_classes"] or (k >= 2 and q.get("MinorityClassSize", 0) < RULE["min_class"]):
            excluded["classes"] += 1
            continue
        if re.search(r"_seed_|nrows|(^|[^a-z])test", d["name"].lower()):
            excluded["subsample or test"] += 1
            continue
        if fam in by_family or (n, p) in shapes:
            excluded["family or shape duplicate"] += 1
            continue
        group = "regression" if k == 0 else ("binary" if k == 2 else "multiclass")
        shapes.add((n, p))
        by_family[fam] = {"did": d["did"], "name": d["name"], "version": d["version"], "n": n, "p": p, "k": k,
                          "group": group, "stratum": stratum, "metric": METRICS[group],
                          "missing": int(q.get("NumberOfMissingValues", 0)),
                          "symbolic": int(q.get("NumberOfSymbolicFeatures", 0))}
    return by_family, excluded


def select(manifest=MANIFEST, seed: int = SEED, draw: dict = DRAW, label: str = "vs_autogluon_v2",
           part: str = "main", extra: dict | None = None) -> None:
    if manifest.exists():
        raise SystemExit(f"{manifest} exists: the task list is fixed once written")
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    cached_before = sorted(int(p.name) for p in CACHE.iterdir() if p.name.isdigit())
    ids, names, src = exclusion()
    seen = _seen_all(cached_before)
    seen_names = _seen_names_all(names, cached_before)
    seen_families = {family(n) for n in seen_names if n}
    listing = []
    for offset in range(0, 40000, 10000):
        try:
            chunk = json.loads(_get(f"{API}/data/list/status/active/limit/10000/offset/{offset}"))["data"]["dataset"]
        except Exception:
            break
        listing += chunk
        if len(chunk) < 10000:
            break
    by_family, excluded = _eligible(listing, ids, names, seen_families)
    pool_counts = {s: {g: sum(1 for r in by_family.values() if r["stratum"] == s and r["group"] == g)
                       for g in draw[s]} for s in draw}
    print("pool", json.dumps(pool_counts), flush=True)
    rng = np.random.default_rng(seed)
    tasks, rejected = [], []
    for stratum, counts in draw.items():
        for group, count in counts.items():
            pool = sorted((r for r in by_family.values() if r["stratum"] == stratum and r["group"] == group),
                          key=lambda r: r["did"])
            got, scanned = 0, 0
            for i in rng.permutation(len(pool)):
                if got == count:
                    break
                r = pool[int(i)]
                scanned += 1
                try:
                    desc = json.loads(_get(f"{API}/data/{r['did']}"))["data_set_description"]
                    target = desc.get("default_target_attribute")
                    if not target or "," in target or not desc.get("parquet_url"):
                        raise ValueError("no single target or no parquet")
                    why = _check_target(r, target, desc["parquet_url"])
                    if why:
                        raise ValueError(why)
                    dd = CACHE / str(r["did"])
                    if not (dd / "description.xml").exists():
                        (dd / "description.xml").write_bytes(_get(f"https://www.openml.org/api/v1/data/{r['did']}"))
                    copy, review = audit(r["did"], r["name"], seen, seen_names)
                    if copy or review:
                        raise ValueError("copy audit: " + "; ".join((copy + review)[:3]))
                    data = load_dev(r["did"], (r["metric"], None))
                    if group != "regression" and len(data["class_order"]) != r["k"]:
                        raise ValueError("class count mismatch in the loader")
                except Exception as exc:
                    rejected.append({"did": r["did"], "name": r["name"], "stratum": stratum, "group": group,
                                     "reason": f"{exc}"[:200]})
                    print("skip", stratum, group, r["did"], r["name"], f"{exc}"[:100], flush=True)
                    continue
                tasks.append({**r, "target": target, "parquet_url": desc["parquet_url"], "licence": desc.get("licence"),
                              "positive": "MINORITY" if group == "binary" else None, "part": part,
                              "split": {"k": FOLDS[stratum][0], "folds": list(FOLDS[stratum][1]), "seed": SEED}})
                got += 1
                print("keep", stratum, group, r["did"], r["name"], r["n"], r["p"], flush=True)
            if got < count:
                rejected.append({"stratum": stratum, "group": group, "reason": f"pool had only {got} valid"})
    manifest.write_text(json.dumps({
        "schema": "vixana.research.vs-autogluon/2", "label": label, "status": "SEALED_BEFORE_ANY_RUN",
        **(extra or {}),
        "started": started, "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seed": seed, "strata": STRATA,
        "draw": draw, "rule": RULE, "folds": FOLDS, "budget_s": BUDGET_S,
        "exclusion": {"ids": len(ids), "names": len(names), "sources": src, "copy_audit_reference_tables": len(seen)},
        "pool": {"listed": len(listing), "eligible_families": len(by_family), "by_stratum_group": pool_counts,
                 "excluded": excluded},
        "tasks": tasks, "rejected_draws": rejected}, indent=1))
    print(f"{len(tasks)} tasks -> {manifest}")


def seal(manifest=MANIFEST) -> str:
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


# Amendment 1 (reviewer, 2026-11-10): a separate fill draw, run once, for the 7 classification slots draw 1 could not
# fill. Regression only, same stratum. Its own seed and file; vs_autogluon_v2.json stays byte-identical. Splits keep
# the benchmark's split seed (SEED) so every task of the set is split the same way.
FILL_MANIFEST = DOCS / "vs_autogluon_v2_fill.json"
FILL_SEED = 20261112
FILL_DRAW = {"M": {"regression": 4}, "L": {"regression": 3}}
DRAW1_SHA = "2ee6376c7a237e1beb43bcdcf8eeb182b88811dd29c3f728600873227341ec31"


def v2_rows() -> list[dict]:
    """The sealed tasks: draw 1 plus the regression fill (Amendment 1), as written in the two sealed manifests."""
    return json.loads(MANIFEST.read_text())["tasks"] + json.loads(FILL_MANIFEST.read_text())["tasks"]


def fill() -> None:
    if seal() != DRAW1_SHA:
        raise SystemExit("vs_autogluon_v2.json changed: the fill needs draw 1 byte-identical")
    select(FILL_MANIFEST, FILL_SEED, FILL_DRAW, "vs_autogluon_v2_fill", "fill",
           {"amendment": "vs_autogluon_v2_registration.md \u00a77 (Amendment 1)", "draw1_sha256": DRAW1_SHA})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "seal"
    if cmd == "select":
        select()
    if cmd == "fill":
        fill()
    print(seal())
    if FILL_MANIFEST.exists():
        print(seal(FILL_MANIFEST), "fill")
