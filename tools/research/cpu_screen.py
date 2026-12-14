"""RESEARCH_ONLY cpu_screen_v1 (CPU plan 2026-11-14, phase 1): a fresh 40-table set to rank the frozen CPU candidates
C0/C1/C2/C3k (docs/research/cpu_screen_v1_candidates.json). Draw = vs_autogluon_v2's mechanical draw
(vs_ag_v2.select: v1/v2 size, class and target rules, family/shape uniqueness, copy audit, seeded order) with its
own seed, strata up to 30,000 rows and an explicit extra exclusion list. Registration:
docs/research/cpu_screen_v1_registration.md.

    python3.14 -m tools.research.cpu_screen pools   # exclusion and pool sizes only; draws nothing, caches nothing
    python3.14 -m tools.research.cpu_screen draw    # once; writes docs/research/cpu_screen_v1.json
    python3.14 -m tools.research.cpu_screen fill    # once, after draw: shortfalls -> regression, same stratum
    python3.14 -m tools.research.cpu_screen table   # final stratum x type table (own row-count stratum)
"""
from __future__ import annotations

import argparse
import json

from tools.research import vs_ag_v2 as v2

DOCS = v2.DOCS
MANIFEST = DOCS / "cpu_screen_v1.json"
FILL_MANIFEST = DOCS / "cpu_screen_v1_fill.json"
FILL_SEED = 20261115
SEED = 20261114
STRATA = {"S": (100, 1_000), "M": (1_000, 10_000), "L": (10_000, 30_000)}  # L includes n == 30,000
DRAW = {"S": {"binary": 5, "multiclass": 5, "regression": 4},
        "M": {"binary": 5, "multiclass": 4, "regression": 5},
        "L": {"binary": 4, "multiclass": 4, "regression": 4}}
FOLDS = {"S": (5, (0, 1)), "M": (10, (0, 1)), "L": (10, (0, 1))}
SMOKE_DIDS = {1049, 40984, 44958}  # cpu_c3k_smoke design tables
PROBE_DIDS = {44311}  # probe 2 (Job_Profitability); probe 1 used synthetic data only


def explicit_exclusion() -> dict[str, set[int]]:
    """The reviewer's explicit list (2026-11-14), on top of v2's exclusion (which already reads every docs JSON)."""
    from tools.research.final_eval import RESERVE
    out: dict[str, set[int]] = {}
    for key, name in (("corpus_v1", "corpus_v1.json"), ("vs_autogluon_v2", "vs_autogluon_v2.json"),
                      ("vs_autogluon_v2_fill", "vs_autogluon_v2_fill.json")):
        ids: set[int] = set()
        v2._dids(json.loads((DOCS / name).read_text()), ids)
        out[key] = ids
    out["reserve"] = {int(d) for d in RESERVE}
    out["cpu_probe_and_smoke"] = PROBE_DIDS | SMOKE_DIDS
    return out


def _listing_guard() -> int:
    """2026-11-14 defect: the first draw got an empty OpenML listing (select() ends its listing loop on any error) and
    wrote empty manifests (quarantined, no table seen). The listing is now fetched here with retries and served to
    select() from memory; an empty or short listing stops the draw before anything is written."""
    import time
    pages: dict[str, bytes] = {}
    total = 0
    for offset in range(0, 40000, 10000):
        url = f"{v2.API}/data/list/status/active/limit/10000/offset/{offset}"
        for attempt in range(6):
            try:
                body = v2._get(url)
                n = len(json.loads(body)["data"]["dataset"])
                break
            except Exception as exc:  # noqa: BLE001
                print("listing retry", offset, attempt, f"{exc}"[:120], flush=True)
                time.sleep(30)
        else:
            raise SystemExit(f"OpenML listing failed at offset {offset}: nothing drawn")
        pages[url], total = body, total + n
        if n < 10000:
            break
    if total < 5000:
        raise SystemExit(f"OpenML listing has only {total} datasets: nothing drawn")
    real_get = v2._get
    v2._get = lambda url, *a, **k: pages[url] if url in pages else real_get(url, *a, **k)
    print("listing", total, flush=True)
    return total


def _patch() -> dict[str, set[int]]:
    v2.STRATA, v2.FOLDS, v2.SEED = STRATA, FOLDS, SEED
    extra = explicit_exclusion()
    base = v2.exclusion

    def exclusion():
        ids, names, src = base()
        before = len(ids)
        for v in extra.values():
            ids |= v
        src["explicit list (not already excluded)"] = len(ids) - before
        src["explicit list sizes"] = {k: len(v) for k, v in extra.items()}
        return ids, names, src
    v2.exclusion = exclusion
    return extra


def pools() -> None:
    _patch()
    from tools.research.dev_suite import CACHE
    cached = sorted(int(p.name) for p in CACHE.iterdir() if p.name.isdigit())
    ids, names, src = v2.exclusion()
    seen_names = v2._seen_names_all(names, cached)
    fams = {v2.family(n) for n in seen_names if n}
    listing = []
    for offset in range(0, 40000, 10000):
        chunk = json.loads(v2._get(f"{v2.API}/data/list/status/active/limit/10000/offset/{offset}"))["data"]["dataset"]
        listing += chunk
        if len(chunk) < 10000:
            break
    by_family, excluded = v2._eligible(listing, ids, names, fams)
    counts = {s: {g: sum(1 for r in by_family.values() if r["stratum"] == s and r["group"] == g)
                  for g in ("binary", "multiclass", "regression")} for s in STRATA}
    print(json.dumps({"exclusion_ids": len(ids), "names": len(names), "sources": src, "listed": len(listing),
                      "eligible_families": len(by_family), "excluded": excluded, "pool": counts,
                      "draw": DRAW}, indent=1, default=str))


def draw() -> None:
    _patch()
    _listing_guard()
    v2.select(manifest=MANIFEST, seed=SEED, draw=DRAW, label="cpu_screen_v1", part="main",
              extra={"registration": "docs/research/cpu_screen_v1_registration.md"})
    print("sha256", v2.seal(MANIFEST))


def fill() -> None:
    """Registration §2 (reviewer ruling 2026-11-14): one separate draw, seed 20261115; each unfilled slot of stratum s
    becomes a regression slot in s. The main manifest is part of the exclusion (docs JSON), so nothing repeats."""
    main = json.loads(MANIFEST.read_text())
    got: dict[str, int] = {}
    for t in main["tasks"]:
        got[t["stratum"]] = got.get(t["stratum"], 0) + 1
    need = {s: sum(DRAW[s].values()) - got.get(s, 0) for s in DRAW}
    draw_fill = {s: {"regression": k} for s, k in need.items() if k > 0}
    print("fill", json.dumps(draw_fill), flush=True)
    if not draw_fill:
        return
    _patch()
    _listing_guard()
    v2.SEED = SEED  # splits keep the screen's split seed
    v2.select(manifest=FILL_MANIFEST, seed=FILL_SEED, draw=draw_fill, label="cpu_screen_v1", part="fill",
              extra={"registration": "docs/research/cpu_screen_v1_registration.md", "main_manifest_sha256": v2.seal(MANIFEST)})
    print("sha256", v2.seal(FILL_MANIFEST))


def rows() -> list[dict]:
    out = json.loads(MANIFEST.read_text())["tasks"]
    if FILL_MANIFEST.exists():
        out += json.loads(FILL_MANIFEST.read_text())["tasks"]
    return out


def table() -> None:
    t = rows()
    for s in STRATA:
        print(s, {g: sum(1 for r in t if r["stratum"] == s and r["group"] == g) for g in ("binary", "multiclass", "regression")},
              "total", sum(1 for r in t if r["stratum"] == s))
    print("all", len(t))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pools", "draw", "fill", "table"])
    a = ap.parse_args()
    {"pools": pools, "draw": draw, "fill": fill, "table": table}[a.cmd]()
