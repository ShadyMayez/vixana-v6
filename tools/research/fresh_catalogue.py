"""fresh_source_v1 catalogue: metadata-only enumeration of Hugging Face and UCI tabular datasets.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Implements docs/research/fresh_source_v1_registration_DRAFT.md §2.1-§2.3 and §3.
No table file is downloaded here: only listings, dataset cards (README), file lists, the dataset-viewer ``/info``
schema and UCI's metadata API and dataset page.

Stages (each one reads the previous stage's files, so a stage can be re-run without re-fetching):

    python -m tools.research.fresh_catalogue enumerate   # listings, pages stored in arrival order
    python -m tools.research.fresh_catalogue details     # per-entry card, files, schema (cached)
    python -m tools.research.fresh_catalogue build       # extractor + eligibility -> catalogue json

Kaggle is not enumerated yet (owner Q5: "later"); the catalogue is not frozen until that is decided.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "research_runs" / "fresh_source_v1"
RAW = OUT / "catalogue_raw"
UA = {"User-Agent": "research-catalogue/1.0"}

HF_CATEGORIES = ("tabular-classification", "tabular-regression")
HF_LIST = "https://huggingface.co/api/datasets?filter=task_categories:{cat}&limit=1000&full=true"
HF_REV = "https://huggingface.co/api/datasets/{id}/revision/{sha}"
HF_README = "https://huggingface.co/datasets/{id}/raw/{sha}/README.md"
HF_INFO = "https://datasets-server.huggingface.co/info?dataset={id}"
UCI_LIST = "https://archive.ics.uci.edu/api/datasets/list"
UCI_DETAIL = "https://archive.ics.uci.edu/api/dataset?id={id}"
UCI_PAGE = "https://archive.ics.uci.edu/dataset/{id}"

# §3 licence allow-list: exact strings only (lower-case card value), mapped to a class.
LICENCES = {
    "cc0-1.0": "cc0_pd", "pddl": "cc0_pd",
    "cc-by-2.0": "cc_by", "cc-by-3.0": "cc_by", "cc-by-4.0": "cc_by", "odc-by": "cc_by",
    "mit": "permissive", "apache-2.0": "permissive", "bsd-3-clause": "permissive",
    "cc-by-sa-3.0": "cc_by_sa", "cc-by-sa-4.0": "cc_by_sa", "odbl": "odbl_sa",
}
# UCI states its licence in prose on the dataset page.
UCI_LICENCE_TEXT = {
    "Creative Commons Attribution 4.0 International": "cc-by-4.0",
    "Creative Commons Zero v1.0 Universal": "cc0-1.0",
    "CC0 1.0": "cc0-1.0",
}

# §3 time-series rule (a), frozen.
TIME_SERIES = re.compile(
    r"(?i)\b(time[\s-]?series|forecast(?:ing)?|panel\s+data|per\s+(?:day|hour|minute)|daily\s+(?:prices|values)"
    r"|tick\s+data)\b")
# §2.2 target regex, frozen.
TARGET_RE = re.compile(
    r"(?i)\b(?:the\s+)?(?:target(?:\s+(?:variable|column))?|response(?:\s+variable)?|dependent\s+variable"
    r"|column\s+to\s+predict|we\s+(?:want|aim)\s+to\s+predict)\s*(?:is|:|=)\s*[`'\"]?(?P<col>[A-Za-z0-9_ .\-]{1,64})"
    r"[`'\"]?")

# Files that are not data (§3 "one data file"): everything else in the repository counts as a data file.
NOT_DATA = re.compile(
    r"(?i)(^|/)(\.gitattributes|\.gitignore|readme(\.[a-z]+)?|licen[cs]e(\.[a-z]+)?|citation(\.[a-z]+)?"
    r"|dataset_infos?\.json|croissant\.json|[^/]*\.(md|png|jpe?g|gif|svg|pdf|ipynb|py|yaml|yml))$|(^|/)\.huggingface/")
DATA_EXT = (".csv", ".tsv", ".parquet")

# §3 "also excluded", made mechanical (DECISIONS for the reviewer's ruling, stated in the build report).
SYNTHETIC_TAG = re.compile(r"(?i)\bsynthetic\b")
BENCHMARK_NAME = re.compile(r"(?i)(openml|tabarena|amlb|pmlb|tabzilla|talent|tabrepo|grinsztajn|tabular[-_ ]?benchmark)")
TEST_NAME = re.compile(r"(?i)(^|[^a-z])test([^a-z]|$)")
MOLECULE_COL = re.compile(r"(?i)^(smiles|canonical_smiles|inchi|inchikey|selfies|sequence|protein_sequence)$")
RAW_MEDIA_TYPES = {"Image", "Audio", "Sequence", "Array2D", "Array3D", "Video", "Pdf"}


# --------------------------------------------------------------------------------------------- fetching
def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch(url: str, *, raw: bool = False, tries: int = 6):
    """GET with retries on 429/5xx. Returns (body, headers) or (None, status) on 404/401/403."""
    wait, last = 2.0, None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                body = r.read()
                return (body if raw else json.loads(body)), r.headers
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 422):
                return None, e.code
            if e.code == 429 or e.code >= 500:
                last = e.code
                if e.code >= 500 and attempt >= 2:      # a persistent server error for this item: give up on it
                    return None, e.code
                time.sleep(float(e.headers.get("Retry-After") or wait)); wait = min(wait * 2, 120); continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(wait); wait = min(wait * 2, 120)
    raise RuntimeError(f"giving up on {url}")


def next_link(headers) -> str | None:
    m = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link") or "")
    return m.group(1) if m else None


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "__", name)


# --------------------------------------------------------------------------------------------- enumerate
HF_KEEP = ("id", "sha", "lastModified", "createdAt", "gated", "disabled", "private", "tags", "description",
           "downloads", "likes")


def enumerate_sources() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    run = {"started": now(), "queries": {}}
    for cat in HF_CATEGORIES:
        path = RAW / f"hf_{cat}_pages.jsonl"
        url, pages, n = HF_LIST.format(cat=cat), 0, 0
        with path.open("w") as f:
            while url:
                items, headers = fetch(url)
                f.write(json.dumps({"page": pages, "fetched_at": now(), "url": url, "items": [
                    {**{k: it.get(k) for k in HF_KEEP}, "cardData": it.get("cardData") or {}} for it in items]}) + "\n")
                pages += 1; n += len(items); url = next_link(headers)
                time.sleep(0.5)
        run["queries"][f"hf:{cat}"] = {"pages": pages, "items": n}
        print(f"hf {cat}: {n} items, {pages} pages", flush=True)
    listing, _ = fetch(UCI_LIST)
    ids = [d["id"] for d in listing["data"]]
    with (RAW / "uci_list.json").open("w") as f:
        json.dump({"fetched_at": now(), "data": listing["data"]}, f)
    run["queries"]["uci:list"] = {"pages": 1, "items": len(ids)}
    run["ended"] = now()
    (RAW / "enumeration_run.json").write_text(json.dumps(run, indent=1))
    print(f"uci: {len(ids)} ids", flush=True)


# --------------------------------------------------------------------------------------------- prefilter
def card_licence(card: dict) -> str | None:
    """The card's licence if it is exactly one string (or a one-element list); else None."""
    lic = card.get("license")
    if isinstance(lic, list):
        lic = lic[0] if len(lic) == 1 else None
    return lic.strip().lower() if isinstance(lic, str) else None


SIZE_OVER = ("100K<n<1M", "1M<n<10M", "10M<n<100M", "100M<n<1B", "1B<n<10B", "10B<n<100B", "100B<n<1T", "n>1T")


def hf_entries() -> dict[str, dict]:
    """All HF listing items, deduplicated by id, in arrival order, with the categories they appeared under."""
    out: dict[str, dict] = {}
    for cat in HF_CATEGORIES:
        for line in (RAW / f"hf_{cat}_pages.jsonl").open():
            for it in json.loads(line)["items"]:
                e = out.setdefault(it["id"], {**it, "categories": []})
                e["categories"].append(cat)
    return out


def hf_prefilter(e: dict) -> str | None:
    """Mechanical §3 checks possible from the listing alone. Returns a reason when ineligible."""
    card = e["cardData"]
    if e.get("gated") or e.get("disabled") or e.get("private"):
        return "gated_or_disabled"
    if any(k.startswith("extra_gated") for k in card):
        return "terms_required"
    lic = card_licence(card)
    if lic not in LICENCES:
        return "licence"
    sizes = card.get("size_categories") or []
    sizes = [sizes] if isinstance(sizes, str) else sizes
    if sizes and all(s in SIZE_OVER for s in sizes):
        return "rows_over_100k"
    tags = " ".join(e.get("tags") or []) + " " + " ".join(map(str, card.get("tags") or []))
    if TIME_SERIES.search(tags) or TIME_SERIES.search(e.get("description") or ""):
        return "time_series_a"      # the listing description is a prefix of the card, so a match here holds there
    if SYNTHETIC_TAG.search(tags):
        return "synthetic"
    return None


# --------------------------------------------------------------------------------------------- details
def hf_details(limit: int | None = None) -> None:
    cache = RAW / "hf_details"; cache.mkdir(parents=True, exist_ok=True)
    entries = [e for e in hf_entries().values() if hf_prefilter(e) is None]
    entries.sort(key=lambda e: e["id"])
    print(f"hf details for {len(entries)} prefiltered entries", flush=True)
    for i, e in enumerate(entries[:limit]):
        p = cache / f"{safe(e['id'])}.json"
        if p.exists() and json.loads(p.read_text()).get("sha") == e["sha"]:
            continue
        rev, _ = fetch(HF_REV.format(id=e["id"], sha=e["sha"]))
        files = [s["rfilename"] for s in (rev or {}).get("siblings", [])]
        data_files = [f for f in files if not NOT_DATA.search(f)]
        readme = info = None
        if len(data_files) == 1 and data_files[0].lower().endswith(DATA_EXT):   # else ineligible: fetch no more
            readme, _ = fetch(HF_README.format(id=e["id"], sha=e["sha"]), raw=True)
            info, _ = fetch(HF_INFO.format(id=urllib.parse.quote(e["id"], safe="/")))
        p.write_text(json.dumps({
            "id": e["id"], "sha": e["sha"], "fetched_at": now(),
            "rev_card": (rev or {}).get("cardData"), "rev_gated": (rev or {}).get("gated"),
            "files": files, "data_files": data_files,
            "readme": readme.decode("utf-8", "replace") if isinstance(readme, bytes) else None,
            "info": info}))
        if i % 100 == 0:
            print(f"  {i}/{len(entries)}", flush=True)
        time.sleep(0.3)


def uci_details() -> None:
    cache = RAW / "uci_details"; cache.mkdir(parents=True, exist_ok=True)
    ids = [d["id"] for d in json.loads((RAW / "uci_list.json").read_text())["data"]]
    for uid in sorted(ids):
        p = cache / f"{uid}.json"
        if p.exists():
            continue
        det, _ = fetch(UCI_DETAIL.format(id=uid))
        page, _ = fetch(UCI_PAGE.format(id=uid), raw=True)
        html = page.decode("utf-8", "replace") if isinstance(page, bytes) else ""
        lic = next((v for k, v in UCI_LICENCE_TEXT.items() if k in html), None)
        p.write_text(json.dumps({"id": uid, "fetched_at": now(), "detail": (det or {}).get("data"),
                                 "licence_from_page": lic}))
        time.sleep(0.3)
    print(f"uci details for {len(ids)} ids", flush=True)


# --------------------------------------------------------------------------------------------- target extractor
def match_capture(capture: str, columns: list[str]) -> str | None:
    """§2.2 capture-to-column matching, frozen: trim/strip, exact (case-insensitive), else the longest column that is
    a prefix of the capture ending at a word boundary."""
    c = capture.strip().rstrip(".,;:!?)'\"`").strip()
    low = {col.strip().lower(): col for col in columns}
    if c.lower() in low:
        return low[c.lower()]
    best = None
    for key, col in low.items():
        if key and c.lower().startswith(key):
            rest = c[len(key):]
            if (not rest or not (rest[0].isalnum() or rest[0] == "_")) and (best is None or len(key) > len(best[0])):
                best = (key, col)
    return best[1] if best else None


def card_yaml_target(card: dict, columns: list[str]) -> str | None:
    """§2.2 step 1 for HF: train-eval-index col_mapping to target/label, or a feature named 'target'."""
    hits = set()
    for idx in card.get("train-eval-index") or []:
        for src, dst in ((idx or {}).get("col_mapping") or {}).items():
            if str(dst).lower() in ("target", "label") and src in columns:
                hits.add(src)
    if not hits:
        hits = {c for c in columns if c.lower() == "target"}
    return hits.pop() if len(hits) == 1 else None


def regex_target(text: str, columns: list[str]) -> tuple[str | None, str]:
    """§2.2 step 2. Returns (column, how). Different columns from several matches -> ambiguous."""
    # Every cue occurrence counts, including one inside an earlier match's capture (the capture class allows spaces,
    # so non-overlapping finditer would hide "... is A and the target is B").
    found, pos, text = {}, 0, text or ""
    while (m := TARGET_RE.search(text, pos)) is not None:
        col = match_capture(m.group("col"), columns)
        if col is not None:
            found.setdefault(col, m.group(0))
        pos = m.start() + 1
    if len(found) == 1:
        col, txt = next(iter(found.items()))
        return col, f"regex: {txt!r}"
    return None, ("regex_ambiguous" if found else "regex_none")


# ---- extractor v2 (reviewer ruling 2026-11-18: one revision for recall, fixed on the 125 development cards only)
# The v1 regex (TARGET_RE) still runs, on Markdown-normalised text. Two row patterns are added. All hits from all
# patterns are pooled; exactly one distinct column is accepted, anything else abstains.
TABLE_KEYS = {"target", "target variable", "target column", "response", "response variable", "dependent variable",
              "column to predict"}
ROLE_CELL = re.compile(r"(?i)^target(?:\s+(?:variable|column))?\s*(?::|$)")
COLUMN_FIRST = re.compile(
    r"(?i)^\s*(?:[-+]\s+)?(?P<col>[^:\u2014\u2013|]{1,64}?)\s*(?::|\u2014|\u2013|\s-\s)\s*"
    r"(?:(?:the|a|an|binary|numeric|numerical|categorical|continuous)\s+)*target(?:\s+(?:variable|column))?\b")


def normalise_markdown(text: str) -> str:
    """Drop emphasis asterisks and backticks; keep everything else (underscores are common in column names)."""
    return (text or "").replace("*", "").replace("`", "")


def table_cells(line: str) -> list[str] | None:
    line = line.strip()
    if not (line.startswith("|") and line.endswith("|")) or set(line) <= set("|-: "):
        return None
    return [c.strip() for c in line.strip("|").split("|")]


def exact_column(cell: str, columns: list[str]) -> str | None:
    low = {c.strip().lower(): c for c in columns}
    return low.get(cell.strip().lower())


def regex_target_v2(text: str, columns: list[str]) -> tuple[str | None, str]:
    norm = normalise_markdown(text)
    found: dict[str, str] = {}
    pos = 0
    while (m := TARGET_RE.search(norm, pos)) is not None:                      # v1 cue, after normalisation
        col = match_capture(m.group("col"), columns)
        if col is not None:
            found.setdefault(col, "cue: " + m.group(0))
        pos = m.start() + 1
    for line in norm.split("\n"):
        cells = table_cells(line)
        if cells and len(cells) >= 2:
            if cells[0].lower() in TABLE_KEYS:                                 # | Target | SalePrice (USD) |
                col = match_capture(cells[1], columns)
                if col is not None:
                    found.setdefault(col, "table key: " + line.strip()[:120])
            col = exact_column(cells[0], columns)                              # | log(Rc) | target | ... |
            if col is not None and any(ROLE_CELL.match(c) for c in cells[1:]):
                found.setdefault(col, "table role: " + line.strip()[:120])
        elif (m := COLUMN_FIRST.match(line)) is not None:                      # - diagnosis: The target variable
            col = exact_column(m.group("col"), columns)
            if col is not None:
                found.setdefault(col, "column first: " + line.strip()[:120])
    if len(found) == 1:
        col, how = next(iter(found.items()))
        return col, how
    return None, ("v2_ambiguous: " + ", ".join(sorted(found))) if found else "v2_none"


EXTRACTOR_VERSION = "v2"


def extract_target(structured: str | None, text: str, columns: list[str], version: str | None = None
                   ) -> tuple[str | None, str]:
    if structured is not None:
        return structured, "structured"
    return (regex_target_v2 if (version or EXTRACTOR_VERSION) == "v2" else regex_target)(text, columns)


def strip_yaml(readme: str | None) -> str:
    if not readme:
        return ""
    return re.sub(r"\A---\n.*?\n---\n", "", readme, flags=re.S)


# --------------------------------------------------------------------------------------------- build
def stratum(rows: int) -> str | None:
    if 100 <= rows <= 999: return "S"
    if 1000 <= rows <= 9999: return "M"
    if 10000 <= rows <= 100000: return "L"
    return None


def hf_build_entry(e: dict, d: dict) -> dict:
    card = d.get("rev_card") or e["cardData"]
    lic = card_licence(card)
    ent = {"source": "huggingface", "id": e["id"], "pin": {"revision": d["sha"]}, "licence": lic,
           "licence_class": LICENCES.get(lic), "categories": e["categories"], "files": d["data_files"],
           "fetched_at": d["fetched_at"], "reason": None}
    text = strip_yaml(d.get("readme"))
    tags = " ".join(e.get("tags") or []) + " " + " ".join(map(str, card.get("tags") or []))
    if lic not in LICENCES:
        ent["reason"] = "licence_at_revision"; return ent
    if d.get("rev_gated") or any(k.startswith("extra_gated") for k in card):
        ent["reason"] = "gated_or_terms"; return ent
    if len(d["data_files"]) != 1 or not d["data_files"][0].lower().endswith(DATA_EXT):
        ent["reason"] = "not_one_data_file"; return ent
    info = ((d.get("info") or {}).get("dataset_info") or {})
    if len(info) != 1:
        ent["reason"] = "no_schema" if not info else "several_configs"; return ent
    cfg = next(iter(info.values()))
    splits = cfg.get("splits") or {}
    feats = cfg.get("features") or {}
    if len(splits) != 1 or not feats:
        ent["reason"] = "schema_splits"; return ent
    rows = int(next(iter(splits.values())).get("num_examples") or 0)
    columns = list(feats)
    ent.update(rows=rows, columns=len(columns), column_names=columns,
               dtypes={k: ((v.get("dtype") or v.get("_type")) if isinstance(v, dict) else "list") for k, v in feats.items()})
    target, how = extract_target(card_yaml_target(card, columns), text, columns)
    ent.update(target=target, target_how=how)
    ent["reason"] = common_rules(ent, name=e["id"], tags=tags, text=text, feats=feats)
    return ent


def uci_build_entry(d: dict) -> dict:
    det = d.get("detail") or {}
    lic = d.get("licence_from_page")
    ent = {"source": "uci", "id": str(d["id"]), "name": det.get("name"), "pin": {"last_updated": det.get("last_updated")},
           "licence": lic, "licence_class": LICENCES.get(lic or ""), "fetched_at": d["fetched_at"], "reason": None}
    if not det:
        ent["reason"] = "no_metadata"; return ent
    if lic not in LICENCES:
        ent["reason"] = "licence"; return ent
    if not det.get("data_url"):
        ent["reason"] = "not_one_data_file"; return ent
    variables = det.get("variables") or []
    columns = [v["name"] for v in variables if v.get("role") != "ID"]
    tc = det.get("target_col")
    tc = tc if isinstance(tc, list) else (json.loads(tc.replace("'", '"')) if isinstance(tc, str) and tc.startswith("[") else None)
    structured = tc[0] if tc and len(tc) == 1 and tc[0] in columns else None
    text = " ".join(str(x) for x in (det.get("abstract"), (det.get("additional_info") or {}).get("summary") if isinstance(det.get("additional_info"), dict) else det.get("additional_info")) if x)
    rows = int(det.get("num_instances") or 0)
    tasks = str(det.get("tasks") or "")
    cats = [c for c, k in (("tabular-classification", "Classification"), ("tabular-regression", "Regression")) if k in tasks]
    ent.update(rows=rows, columns=len(columns), column_names=columns, categories=cats,
               dtypes={v["name"]: v.get("type") for v in variables})
    target, how = extract_target(structured, text, columns)
    ent.update(target=target, target_how=how)
    ent["reason"] = common_rules(ent, name=det.get("name") or "", tags=str(det.get("area") or ""), text=text, feats={})
    return ent


def common_rules(ent: dict, *, name: str, tags: str, text: str, feats: dict) -> str | None:
    if ent.get("target") is None:
        return "target_" + ent.get("target_how", "none")
    if not ent.get("categories"):
        return "no_task_type"
    if stratum(ent["rows"]) is None:
        return "rows_out_of_range"
    nfeat = ent["columns"] - 1
    if not 2 <= nfeat <= 500:
        return "features_out_of_range"
    if ent["rows"] * nfeat > 20_000_000:
        return "cells_over_20m"
    if TIME_SERIES.search(tags) or TIME_SERIES.search(text):
        return "time_series_a"
    if SYNTHETIC_TAG.search(tags):
        return "synthetic"
    if BENCHMARK_NAME.search(name):
        return "benchmark_subsample"
    if TEST_NAME.search(name.split("/")[-1]):
        return "named_test"
    if any(MOLECULE_COL.match(c) for c in ent["column_names"]):
        return "molecule_or_sequence"
    if any((isinstance(v, dict) and v.get("_type") in RAW_MEDIA_TYPES) or isinstance(v, list) for v in feats.values()):
        return "raw_media"
    return None


def build() -> None:
    hf = hf_entries()
    out, reasons = [], {}
    for e in sorted(hf.values(), key=lambda e: e["id"]):
        r = hf_prefilter(e)
        if r is None:
            p = RAW / "hf_details" / f"{safe(e['id'])}.json"
            if not p.exists():
                r = "details_missing"
            else:
                ent = hf_build_entry(e, json.loads(p.read_text()))
                out.append(ent); r = ent["reason"]
        reasons[r or "eligible"] = reasons.get(r or "eligible", 0) + 1
    for p in sorted((RAW / "uci_details").glob("*.json"), key=lambda p: int(p.stem)):
        ent = uci_build_entry(json.loads(p.read_text()))
        out.append(ent)
        k = "uci:" + (ent["reason"] or "eligible"); reasons[k] = reasons.get(k, 0) + 1
    eligible = [e for e in out if e["reason"] is None]
    for e in eligible:
        e["stratum"] = stratum(e["rows"])
    cat = {"status": "DRAFT (not frozen; Kaggle undecided)", "built_at": now(),
           "enumeration": json.loads((RAW / "enumeration_run.json").read_text()),
           "reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
           "eligible_counts": counts(eligible), "entries": out}
    path = OUT / "catalogue_DRAFT.json"
    path.write_text(json.dumps(cat, indent=1))
    print(json.dumps({"reasons": cat["reasons"], "eligible": cat["eligible_counts"]}, indent=1))
    print(path, hashlib.sha256(path.read_bytes()).hexdigest())


def counts(eligible: list[dict]) -> dict:
    c: dict[str, int] = {}
    for e in eligible:
        kind = "/".join(sorted(x.split("-")[1] for x in e["categories"]))
        k = f"{e['source']}:{e['stratum']}:{kind}"
        c[k] = c.get(k, 0) + 1
    return dict(sorted(c.items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["enumerate", "details", "build"])
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    if a.stage == "enumerate":
        enumerate_sources()
    elif a.stage == "details":
        uci_details(); hf_details(a.limit)
    else:
        build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
