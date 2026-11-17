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


if __name__ == "__main__":
    if sys.argv[1] == "sample":
        sample(int(sys.argv[2]) if len(sys.argv) > 2 else 0, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    else:
        score()
