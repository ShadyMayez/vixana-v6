"""fresh_source_v1 §2.2 extractor test: 20 datasets outside the catalogue, human-read targets recorded first.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

    python -m tools.research.fresh_extractor_test sample   # seeded order of out-of-catalogue HF candidates + cards
    (a human writes docs/research/fresh_source_v1_extractor_human.json and commits it)
    python -m tools.research.fresh_extractor_test score    # runs the frozen extractor, prints the confusion table

Candidates: HF tabular datasets whose licence is outside the allow-list (NC, "other", "unknown" or missing), not
gated, exactly one csv/tsv/parquet data file, one config with one split, README body of at least 300 characters.
They are taken in a seeded order; the human reads each card and records the target column, or "unreadable" (skipped,
not counted), until 20 readable datasets are recorded. At most one dataset per author (the first in the seeded
order), so bulk uploaders (thousands of listings or indicator tables from one account) do not fill the test. When
that order is exhausted with fewer than 20 readable datasets (it was: 728 authors, 19 readable), a second pass over the
same seeded order allows a second dataset per author. Byte-identical cards count once (the first). Kaggle is not included until the owner adds the token.
"""

from __future__ import annotations

import json
import random
import sys
import time
import urllib.parse
from pathlib import Path

from tools.research import fresh_catalogue as fc

SEED = 20261119
POOL_CAP = 120
OUT = fc.OUT / "extractor_test"
HUMAN = fc.ROOT / "docs" / "research" / "fresh_source_v1_extractor_human.json"


def candidates() -> list[dict]:
    out = []
    for e in fc.hf_entries().values():
        card = e["cardData"]
        if e.get("gated") or e.get("disabled") or any(k.startswith("extra_gated") for k in card):
            continue
        if fc.card_licence(card) in fc.LICENCES:
            continue
        out.append(e)
    out.sort(key=lambda e: e["id"])
    random.Random(SEED).shuffle(out)
    return out


def sample(extend: int = 0, per_author: int = 1) -> None:
    """Draw POOL_CAP candidates; with ``extend`` > 0, continue the same seeded order after the last kept one."""
    OUT.mkdir(parents=True, exist_ok=True)
    kept, tried, authors, order, start = [], 0, [], candidates(), 0
    if extend:
        prev = json.loads((OUT / "candidates.json").read_text())
        kept, tried = prev["kept"], prev["tried"]
        authors = [c["id"].split("/")[0].lower() for c in kept]
        last = kept[-1]["id"]
        start = [e["id"] for e in order].index(last) + 1 if prev.get("pass", 1) == per_author else 0
    cap = len(kept) + extend if extend else POOL_CAP
    for e in order[start:]:
        if len(kept) >= cap:
            break
        author = e["id"].split("/")[0].lower()
        if authors.count(author) >= per_author or any(c["id"] == e["id"] for c in kept):
            continue
        tried += 1
        rev, _ = fc.fetch(fc.HF_REV.format(id=e["id"], sha=e["sha"]))
        files = [s["rfilename"] for s in (rev or {}).get("siblings", [])]
        data = [f for f in files if not fc.NOT_DATA.search(f)]
        if len(data) != 1 or not data[0].lower().endswith(fc.DATA_EXT):
            continue
        readme, _ = fc.fetch(fc.HF_README.format(id=e["id"], sha=e["sha"]), raw=True)
        body = fc.strip_yaml(readme.decode("utf-8", "replace") if isinstance(readme, bytes) else "")
        if len(body.strip()) < 300:
            continue
        info, _ = fc.fetch(fc.HF_INFO.format(id=urllib.parse.quote(e["id"], safe="/")))
        di = (info or {}).get("dataset_info") or {}
        if len(di) != 1:
            continue
        cfg = next(iter(di.values()))
        if len(cfg.get("splits") or {}) != 1 or not cfg.get("features"):
            continue
        authors.append(author)
        kept.append({"order": len(kept), "id": e["id"], "sha": e["sha"], "licence": fc.card_licence(e["cardData"]),
                     "columns": list(cfg["features"]), "card": rev.get("cardData"), "readme_body": body})
        time.sleep(0.3)
    (OUT / "candidates.json").write_text(json.dumps({"seed": SEED, "tried": tried, "pass": per_author, "kept": kept},
                                                    indent=1))
    print(f"{len(kept)} candidates from {tried} tried -> {OUT / 'candidates.json'}")


def score() -> None:
    cands = {c["id"]: c for c in json.loads((OUT / "candidates.json").read_text())["kept"]}
    human = json.loads(HUMAN.read_text())
    rows, wrong = [], 0
    for h in human["datasets"]:
        if h["target"] in ("unreadable", "duplicate_card"):
            continue
        c = cands[h["id"]]
        got, how = fc.extract_target(fc.card_yaml_target(c["card"] or {}, c["columns"]), c["readme_body"], c["columns"])
        if got is None:
            verdict = "abstain"          # ineligible: costs a table, not a wrong label
        elif got == h["target"]:
            verdict = "correct"
        else:
            verdict = "WRONG"; wrong += 1
        rows.append({"id": h["id"], "human": h["target"], "extractor": got, "how": how, "verdict": verdict})
    res = {"n": len(rows), "correct": sum(r["verdict"] == "correct" for r in rows),
           "abstain": sum(r["verdict"] == "abstain" for r in rows), "wrong": wrong, "rows": rows}
    (OUT / "score.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))



# ------------------------------------------------------------------ second test (reviewer ruling 2026-11-18, option A)
# Pool: HF datasets tagged modality:tabular that are in neither catalogue task category, by none of the 125 dev-card
# authors. Seeded order (SEED) over ids sorted ascending; one per author and the same structural checks at draw time;
# byte-identical cards (also against the dev cards) count once. Non-tabular cards are skipped by a tag rule, counted.
POOL2 = OUT / "pool2"
POOL2_ORDER = fc.ROOT / "docs" / "research" / "fresh_source_v1_extractor_pool2.json"
HUMAN2 = fc.ROOT / "docs" / "research" / "fresh_source_v1_extractor_human2.json"
NON_TABULAR_MODALITY = {"image", "audio", "video", "3d", "document"}
TABULAR_TASKS_OK = {"time-series-forecasting"}
DEV_CARDS = 125


def pool2_enumerate() -> None:
    POOL2.mkdir(parents=True, exist_ok=True)
    url = "https://huggingface.co/api/datasets?filter=modality:tabular&limit=1000"
    pages = 0
    with (POOL2 / "pages.jsonl").open("w") as f:
        while url:
            items, headers = fc.fetch(url)
            f.write(json.dumps({"page": pages, "fetched_at": fc.now(), "items": [
                {k: it.get(k) for k in ("id", "sha", "gated", "disabled", "private", "tags")} for it in items]}) + "\n")
            pages += 1; url = fc.next_link(headers); time.sleep(0.5)
    print(f"pool2 listing: {pages} pages")


def pool2_order() -> None:
    dev = json.loads((OUT / "candidates.json").read_text())["kept"][:DEV_CARDS]
    dev_authors = {c["id"].split("/")[0].lower() for c in dev}
    seen, skipped, keep = set(), {}, []
    for line in (POOL2 / "pages.jsonl").open():
        for it in json.loads(line)["items"]:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            tags = it.get("tags") or []
            tasks = {t.split(":", 1)[1] for t in tags if t.startswith("task_categories:")}
            mods = {t.split(":", 1)[1] for t in tags if t.startswith("modality:")}
            why = None
            if tasks & set(fc.HF_CATEGORIES):
                why = "in_catalogue_category"
            elif it["id"].split("/")[0].lower() in dev_authors:
                why = "dev_author"
            elif it.get("gated") or it.get("disabled") or it.get("private"):
                why = "gated_or_disabled"
            elif mods & NON_TABULAR_MODALITY:
                why = "non_tabular_modality"
            elif tasks - TABULAR_TASKS_OK:
                why = "non_tabular_task"
            if why:
                skipped[why] = skipped.get(why, 0) + 1
            else:
                keep.append(it["id"])
    keep.sort()
    random.Random(SEED).shuffle(keep)
    out = {"seed": SEED, "listed": len(seen), "pool": len(keep), "skipped": skipped,
           "rule": "modality:tabular; not tabular-classification/regression; not a dev-card author; not gated; no "
                   f"modality in {sorted(NON_TABULAR_MODALITY)}; task categories only within {sorted(TABULAR_TASKS_OK)}",
           "order": keep}
    POOL2_ORDER.write_text(json.dumps(out))
    print(json.dumps({k: v for k, v in out.items() if k != "order"}, indent=1))



def pool2_sample(n: int = 140) -> None:
    """Take the committed seeded order; one per author; the structural checks of the first test; byte-identical cards
    (to any dev card or earlier pool-2 card) count once. Stops after n kept cards."""
    import hashlib
    order = json.loads(POOL2_ORDER.read_text())["order"]
    dev = json.loads((OUT / "candidates.json").read_text())["kept"][:DEV_CARDS]
    bodies = {hashlib.sha256(c["readme_body"].strip().encode()).hexdigest() for c in dev}
    kept, authors, skipped, tried = [], set(), {}, 0
    for did in order:
        if len(kept) >= n:
            break
        author = did.split("/")[0].lower()
        if author in authors:
            continue
        tried += 1
        cache = POOL2 / "cache" / f"{fc.safe(did)}.json"
        cached = json.loads(cache.read_text()) if cache.exists() else {}
        if "rev" in cached:
            rev = cached["rev"]
        else:
            rev, _ = fc.fetch(fc.HF_REV.format(id=did, sha="main"))
            cached["rev"] = {k: rev.get(k) for k in ("sha", "gated", "cardData", "siblings")} if rev else None
            rev = cached["rev"]
        files = [x["rfilename"] for x in (rev or {}).get("siblings", [])]
        data = [f for f in files if not fc.NOT_DATA.search(f)]
        why = None
        if not rev or rev.get("gated") or any(k.startswith("extra_gated") for k in (rev.get("cardData") or {})):
            why = "gated_or_missing"
        elif len(data) != 1 or not data[0].lower().endswith(fc.DATA_EXT):
            why = "not_one_data_file"
        if why is None:
            if "body" not in cached:
                readme, _ = fc.fetch(fc.HF_README.format(id=did, sha=rev["sha"]), raw=True)
                cached["body"] = fc.strip_yaml(readme.decode("utf-8", "replace") if isinstance(readme, bytes) else "")
            body = cached["body"]
            h = hashlib.sha256(body.strip().encode()).hexdigest()
            if len(body.strip()) < 300:
                why = "readme_short"
            elif h in bodies:
                why = "identical_card"
        if why is None:
            if "info" not in cached:
                cached["info"], _ = fc.fetch(fc.HF_INFO.format(id=urllib.parse.quote(did, safe="/")))
            di = (cached["info"] or {}).get("dataset_info") or {}
            cfg = next(iter(di.values())) if len(di) == 1 else {}
            if len(cfg.get("splits") or {}) != 1 or not cfg.get("features"):
                why = "schema"
        cache.parent.mkdir(parents=True, exist_ok=True); cache.write_text(json.dumps(cached))
        if why:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        authors.add(author); bodies.add(h)
        kept.append({"order": len(kept), "id": did, "sha": rev["sha"], "licence": fc.card_licence(rev.get("cardData") or {}),
                     "columns": list(cfg["features"]), "card": rev.get("cardData"), "readme_body": body})
        time.sleep(0.3)
    (POOL2 / "candidates.json").write_text(json.dumps({"tried": tried, "skipped": skipped, "kept": kept}, indent=1))
    print(f"{len(kept)} kept of {tried} tried; skipped {skipped}")


def pool2_score() -> None:
    cands = {c["id"]: c for c in json.loads((POOL2 / "candidates.json").read_text())["kept"]}
    human = json.loads(HUMAN2.read_text())
    rows = []
    for h in human["datasets"]:
        if h["target"] in ("unreadable", "duplicate_card", "non_tabular"):
            continue
        c = cands[h["id"]]
        got, how = fc.extract_target(fc.card_yaml_target(c["card"] or {}, c["columns"]), c["readme_body"],
                                     c["columns"], "v2")
        verdict = "abstain" if got is None else ("correct" if got == h["target"] else "WRONG")
        rows.append({"id": h["id"], "human": h["target"], "extractor": got, "how": how, "verdict": verdict})
    res = {"extractor": "v2", "n": len(rows), "correct": sum(r["verdict"] == "correct" for r in rows),
           "wrong": sum(r["verdict"] == "WRONG" for r in rows), "abstain": sum(r["verdict"] == "abstain" for r in rows),
           "rows": rows}
    res["pass"] = res["wrong"] <= 1 and res["correct"] >= 10
    (POOL2 / "score.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    if sys.argv[1] in ("pool2_enumerate", "pool2_order", "pool2_sample", "pool2_score"):
        fn = globals()[sys.argv[1]]
        fn(*[int(a) for a in sys.argv[2:]])
    elif sys.argv[1] == "sample":
        sample(int(sys.argv[2]) if len(sys.argv) > 2 else 0, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    else:
        score()
