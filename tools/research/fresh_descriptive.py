"""RESEARCH_ONLY fresh_descriptive_v1: the draw, download and audit (registration
docs/research/fresh_descriptive_v1_registration_DRAFT.md, §1-§3, A3-A5, A7, A10), and the table loader the harness uses.

    python3.14 -m tools.research.fresh_descriptive draw     # once: downloads, audits, writes the manifest
    python3.14 -m tools.research.fresh_descriptive summary  # counts only (no scores exist at this stage)

The draw reads only the frozen catalogue (fresh_descriptive_v1_freeze.json); its file shas are checked first. Kept
tables are stored as parquet under artifacts/research_runs/fresh_descriptive_v1/tables with ids 9,000,001 and up, so
the harness can address them like OpenML ids without touching the OpenML cache.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import re
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from tools.research.datasets import REPO

DOCS = REPO / "docs" / "research"
FREEZE = DOCS / "fresh_descriptive_v1_freeze.json"
MANIFEST = DOCS / "fresh_descriptive_v1.json"
RAW = REPO / "artifacts" / "research_runs" / "fresh_source_v1"
LISTING = RAW / "openml_listing" / "openml_list_frozen.json"
STORE = REPO / "artifacts" / "research_runs" / "fresh_descriptive_v1" / "tables"
SEED = 20261120
ID_BASE = 9_000_000
S_CAP = 10
FOLDS = {"S": (5, (0, 1, 2)), "M": (10, (0, 1, 2)), "L": (10, (0, 1, 2))}
METRIC = {"binary": "roc_auc", "multiclass": "log_loss", "regression": "mae"}
UA = {"User-Agent": "research-client"}
DATE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T]\d{1,2}:\d{2}(:\d{2})?)?$")


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def stratum(n: int) -> str | None:
    return "S" if 100 <= n < 1000 else "M" if 1000 <= n < 10000 else "L" if 10000 <= n <= 100_000 else None


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _get(url: str, tries: int = 5) -> bytes:
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            if i == tries - 1 or 400 <= getattr(exc, "code", 0) < 500:
                raise
            time.sleep(5 * (i + 1))
    raise RuntimeError("unreachable")


def _lit(x):
    return ast.literal_eval(x) if isinstance(x, str) and x[:1] in "[{" else x


# --- download ---------------------------------------------------------------------------------------------------

def download(c: dict) -> tuple[pd.DataFrame, str, dict]:
    """The table with its target column, ID-role columns dropped (UCI), and download facts."""
    if c["source"] == "uci":
        det = json.loads((RAW / "catalogue_raw" / "uci_details" / f"{c['id']}.json").read_text())["detail"]
        raw = _get(det["data_url"])
        df = pd.read_csv(io.BytesIO(raw), low_memory=False)
        variables = _lit(det.get("variables")) or []
        keep = [v["name"] for v in variables if v.get("role") in ("Feature", "Target")]
        missing = [k for k in keep if k not in df.columns]
        if missing:
            raise ValueError(f"columns named by UCI metadata are missing from data.csv: {missing[:5]}")
        df = df[keep]
        donor = sorted(norm(x) for x in (_lit(det.get("creators")) or []))
        return df, c["target"], {"url": det["data_url"], "bytes_sha256": hashlib.sha256(raw).hexdigest(),
                                 "donor": donor, "dropped_id_columns": [v["name"] for v in variables if v.get("role") == "ID"]}
    d = json.loads((RAW / "catalogue_raw" / "hf_details" / (c["id"].replace("/", "__") + ".json")).read_text())
    files = _lit(d["data_files"])
    if len(files) != 1:
        raise ValueError(f"not one data file: {files}")
    url = f"https://huggingface.co/datasets/{c['id']}/resolve/{d['sha']}/{files[0]}"
    raw = _get(url)
    df = pd.read_parquet(io.BytesIO(raw)) if files[0].endswith(".parquet") else \
        pd.read_csv(io.BytesIO(raw), sep="\t" if files[0].endswith(".tsv") else ",", low_memory=False)
    return df, c["target"], {"url": url, "bytes_sha256": hashlib.sha256(raw).hexdigest(),
                             "donor": [norm(c["id"].split("/")[0])], "dropped_id_columns": []}


def _canon(s: pd.Series) -> pd.Series:
    """Format-free cell text: a numeric column as '%.10g' floats (1 and 1.0 agree), missing as '', other text stripped."""
    num = pd.to_numeric(s, errors="coerce")
    if s.notna().sum() and num[s.notna()].notna().all():
        return num.map(lambda v: "" if pd.isna(v) else f"{float(v):.10g}")
    return s.map(lambda v: "" if pd.isna(v) else str(v).strip())


def content_hash(df: pd.DataFrame) -> str:
    """A4: sha256 of the CSV with columns sorted by name and rows sorted (cells in the format-free form of _canon)."""
    x = pd.DataFrame({str(c): _canon(df[c]) for c in sorted(df.columns, key=str)})
    x = x.sort_values(list(x.columns)).reset_index(drop=True)
    return hashlib.sha256(x.to_csv(index=False).encode()).hexdigest()


def column_signature(df: pd.DataFrame) -> str:
    """Name-free content signature: the sorted multiset of per-column sorted-value hashes (settles a shape REVIEW)."""
    sigs = sorted(hashlib.sha256("\n".join(sorted(_canon(df[c]))).encode()).hexdigest() for c in df.columns)
    return hashlib.sha256("".join(sigs).encode()).hexdigest()


# --- data rules (A3, A5, fresh_source_v1 §3) ---------------------------------------------------------------------

def task_type(y: pd.Series) -> tuple[str | None, int, str]:
    y = y.dropna()
    distinct = int(y.nunique())
    num = pd.to_numeric(y, errors="coerce")
    numeric = bool(len(y)) and num.notna().all()
    if numeric and distinct > 20:
        return "regression", distinct, "numeric target with more than 20 distinct values"
    counts = y.astype(str).value_counts()
    if 2 <= len(counts) <= 30 and counts.min() >= 20:
        return ("binary" if len(counts) == 2 else "multiclass"), distinct, "class rules pass"
    return None, distinct, f"not regression and class rules fail ({len(counts)} classes, smallest {int(counts.min()) if len(counts) else 0})"


def time_series_b(df: pd.DataFrame, target: str) -> str | None:
    """fresh_source_v1 §3 (b): a date or time column strictly increasing over the row order and unique per row."""
    for col in df.columns:
        if col == target:
            continue
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            t = s
        elif s.dtype == object:
            sample = s.dropna().astype(str).head(200)
            if not len(sample) or sample.map(lambda v: bool(DATE_RE.match(v.strip()))).mean() < 0.95:
                continue
            t = pd.to_datetime(s, errors="coerce")
            if t.isna().mean() > 0.05:
                continue
        else:
            continue
        if t.notna().all() and t.is_unique and t.is_monotonic_increasing:
            return f"column {col!r} is a unique, strictly increasing date/time over the row order"
    return None


def data_rules(df: pd.DataFrame, target: str) -> tuple[dict | None, str | None]:
    from tools.research.fresh_catalogue import MOLECULE_COL
    if target not in df.columns:
        return None, f"target column {target!r} not in the file"
    dup = df.columns[df.columns.duplicated()].tolist()
    if dup:
        return None, f"duplicate column names in the file {dup[:5]}"
    n, p = len(df), df.shape[1] - 1
    st = stratum(n)
    if st is None:
        return None, f"rows out of range ({n})"
    if not 2 <= p <= 500:
        return None, f"features out of range ({p})"
    if n * p > 20_000_000:
        return None, "more than 20M cells"
    mol = [c for c in df.columns if MOLECULE_COL.match(str(c))]
    if mol:
        return None, f"molecule/sequence column {mol}"
    ts = time_series_b(df, target)
    if ts:
        return None, "time series (b): " + ts
    group, distinct, why = task_type(df[target])
    if group is None:
        return None, "task type (A5): " + why
    return {"n": n, "p": p, "stratum": st, "group": group, "distinct_target_values": distinct, "type_rule": why}, None


# --- audit (A10) -------------------------------------------------------------------------------------------------

def _listing() -> tuple[dict[str, list[int]], dict[int, list[tuple[int, int]]], dict[int, tuple[int, int, str]]]:
    by_name: dict[str, list[int]] = {}
    by_rows: dict[int, list[tuple[int, int]]] = {}
    shape: dict[int, tuple[int, int, str]] = {}
    for d in json.loads(LISTING.read_text()):
        q = {x["name"]: x["value"] for x in d.get("quality", [])}
        by_name.setdefault(norm(d["name"]), []).append(int(d["did"]))
        try:
            r, f = int(float(q["NumberOfInstances"])), int(float(q["NumberOfFeatures"]))
        except (KeyError, TypeError, ValueError):
            continue
        by_rows.setdefault(r, []).append((f, int(d["did"])))
        shape[int(d["did"])] = (r, f, d["name"])
    return by_name, by_rows, shape


def _name_hits(n: str, names) -> list[str]:
    """Normalised-name equality or containment (both names at least 6 characters for containment)."""
    if len(n) < 4:
        return []
    return [m for m in names if m == n or (len(m) >= 6 and len(n) >= 6 and (m in n or n in m))]


def _features(did: int) -> set[str] | None:
    from tools.research.vs_ag_v2 import CACHE
    pq = CACHE / str(did) / f"dataset_{did}.pq"
    if pq.exists():
        import pyarrow.parquet as pqm
        return {c.lower() for c in pqm.read_metadata(pq).schema.names}
    try:
        js = json.loads(_get(f"https://www.openml.org/api/v1/json/data/features/{did}"))
        return {f["name"].lower() for f in js["data_features"]["feature"]}
    except Exception:  # noqa: BLE001
        return None


def _cached_signature(did: int) -> str | None:
    from tools.research.vs_ag_v2 import CACHE
    pq = CACHE / str(did) / f"dataset_{did}.pq"
    return column_signature(pd.read_parquet(pq)) if pq.exists() else None


def audit(name: str, df: pd.DataFrame, used_ids: set[int], used_names: set[str], by_name, by_rows) -> dict:
    """A10. Drop: a name match to a used table, an OpenML match whose did is used, or an alias by shape against a used
    table (rows equal, columns +-1, then >= 60% shared named columns = COPY; fewer = REVIEW, settled only by the
    name-free content signature of a cached copy, otherwise dropped). Any other OpenML match is a label."""
    from tools.research.gen_suite import _named
    n = norm(name)
    hits_used = _name_hits(n, used_names)
    if hits_used:
        return {"drop": f"name matches a table Vixana used ({hits_used[:3]})"}
    hit_names = _name_hits(n, by_name.keys())
    name_dids = sorted({d for m in hit_names for d in by_name[m]})
    rows, cols = len(df), df.shape[1]
    shape_dids = sorted({did for f, did in by_rows.get(rows, []) if abs(f - cols) <= 1})
    used_match = [d for d in name_dids + shape_dids if d in used_ids]
    mine = _named(set(map(str, df.columns)))
    for did in sorted(set(used_match) | {d for d in shape_dids if d in used_ids}):
        if did in name_dids:
            return {"drop": f"OpenML name match {did} is a table Vixana used"}
        theirs = _features(did)
        if theirs is None:
            return {"drop": f"shape match to used table {did}; its features could not be read (REVIEW unsettled)"}
        theirs = _named(theirs)
        shared = len(mine & theirs)
        small = max(1, min(len(mine), len(theirs)))
        if shared >= 0.6 * small and shared > 0:
            return {"drop": f"alias of used table {did}: same shape and {shared} shared named columns ({shared / small:.0%})"}
        sig = _cached_signature(did)
        if sig is None:
            return {"drop": f"shape match to used table {did} with {shared} shared names; not cached (REVIEW unsettled)"}
        if sig == column_signature(df):
            return {"drop": f"alias of used table {did}: same content under other column names"}
    labels = sorted(set(name_dids) | set(shape_dids))
    return {"drop": None, "on_openml": bool(labels), "openml_dids": labels[:10],
            "openml_match": {"name": name_dids[:10], "shape": shape_dids[:10]}}


# --- the draw ----------------------------------------------------------------------------------------------------

def _siblings() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for v in json.loads((DOCS / "fresh_descriptive_v1_uci_check.json").read_text())["verdicts"]:
        for m in re.findall(r"sibling of (\d+)", v["reason"]):
            out.setdefault(v["id"], set()).add(m)
            out.setdefault(m, set()).add(v["id"])
    return out


def draw() -> None:
    from tools.research.vs_ag_v2 import exclusion
    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST} exists: the draw runs once")
    fz = json.loads(FREEZE.read_text())
    paths = {"catalogue_DRAFT.json": RAW / "catalogue_DRAFT.json", "openml_list_frozen.json": LISTING,
             "fresh_descriptive_v1_hf_check.json": DOCS / "fresh_descriptive_v1_hf_check.json",
             "fresh_descriptive_v1_uci_check.json": DOCS / "fresh_descriptive_v1_uci_check.json"}
    for k, p in paths.items():
        if _sha(p) != fz["files"][k]:
            raise SystemExit(f"{k} changed since the freeze")
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    used_ids, used_names, src = exclusion()
    by_name, by_rows, shape = _listing()
    from tools.research.vs_ag_v2 import CACHE, _seen_all
    cached = [int(p.name) for p in CACHE.iterdir() if p.name.isdigit()]
    for t in _seen_all(cached):  # used tables missing from the listing's qualities still get the alias shape test
        if t["did"] not in shape:
            by_rows.setdefault(t["rows"], []).append((len(t["cols"]), t["did"]))
    cands = sorted(fz["candidates"], key=lambda c: (c["source"], c["id"]))
    order = [cands[i] for i in np.random.default_rng(SEED).permutation(len(cands))]
    sib = _siblings()
    STORE.mkdir(parents=True, exist_ok=True)
    tasks, skipped, donors, taken_ids, hashes = [], [], {}, set(), {}
    s_count = 0
    for pos, c in enumerate(order):
        rec = {"order": pos, "source": c["source"], "id": c["id"], "name": c["name"]}

        def skip(reason: str, **extra) -> None:
            skipped.append({**rec, "reason": reason, **extra})
            print(f"skip {c['source']}:{c['id']} {c['name'][:40]!r}: {reason}", flush=True)

        if c["stratum"] == "S" and s_count >= S_CAP:
            skip("S cap reached (10)")
            continue
        partner = sib.get(c["id"], set()) & taken_ids if c["source"] == "uci" else set()
        if partner:
            skip(f"derived sibling of drawn uci:{sorted(partner)}")
            continue
        try:
            df, target, facts = download(c)
        except Exception as exc:  # noqa: BLE001
            skip(f"download or read failed: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        donor_hit = [d for d in facts["donor"] if d in donors]
        if donor_hit:
            skip(f"one table per author/donor: {donor_hit[0]} already drawn ({donors[donor_hit[0]]})")
            continue
        try:
            info, why = data_rules(df, target)
        except Exception as exc:  # noqa: BLE001  (an unreadable table is skipped and recorded, never repaired)
            info, why = None, f"data rules could not be evaluated: {type(exc).__name__}: {str(exc)[:200]}"
        if why:
            skip(why)
            continue
        a = audit(c["name"], df, used_ids, used_names, by_name, by_rows)
        if a["drop"]:
            skip("audit (A10): " + a["drop"])
            continue
        h = content_hash(df)
        dup = hashes.get((len(df), df.shape[1], h))
        if dup:
            skip(f"duplicate (A4): same shape and content hash as {dup}")
            continue
        did = ID_BASE + len(tasks) + 1
        df.to_parquet(STORE / f"{did}.parquet", index=False)
        st = info["stratum"]
        task = {"did": did, "name": c["name"], "source": c["source"], "source_id": c["id"], "target": target,
                "stratum": st, "group": info["group"], "metric": METRIC[info["group"]],
                "positive": "MINORITY" if info["group"] == "binary" else None, "n": info["n"], "p": info["p"],
                "distinct_target_values": info["distinct_target_values"], "type_rule": info["type_rule"],
                "on_openml": a["on_openml"], "openml_dids": a["openml_dids"], "openml_match": a["openml_match"],
                "licence": c["licence"], "content_sha256": h, "file_sha256": _sha(STORE / f"{did}.parquet"),
                "download": facts, "split": {"k": FOLDS[st][0], "folds": list(FOLDS[st][1]), "seed": SEED},
                "order": pos}
        tasks.append(task)
        hashes[(len(df), df.shape[1], h)] = f"{c['source']}:{c['id']}"
        for d in facts["donor"]:
            donors[d] = f"{c['source']}:{c['id']}"
        taken_ids.add(c["id"])
        s_count += st == "S"
        print(f"keep {did} {st} {info['group']} {c['source']}:{c['id']} {c['name'][:40]!r} n={info['n']} p={info['p']} "
              f"on_openml={a['on_openml']}", flush=True)
    counts = {"tasks": len(tasks), "skipped": len(skipped),
              "by_stratum": {s: sum(t["stratum"] == s for t in tasks) for s in "SML"},
              "by_group": {g: sum(t["group"] == g for t in tasks) for g in METRIC},
              "on_openml": sum(t["on_openml"] for t in tasks)}
    MANIFEST.write_text(json.dumps({
        "schema": "vixana.research.fresh-descriptive/1", "label": "fresh_descriptive_v1",
        "status": "DRAWN; cells wait for the reviewer's manifest check (A7)",
        "registration": "docs/research/fresh_descriptive_v1_registration_DRAFT.md", "started": started,
        "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seed": SEED, "s_cap": S_CAP, "folds": FOLDS,
        "freeze": fz["files"], "exclusion_sources": src, "used_ids": len(used_ids), "used_names": len(used_names),
        "counts": counts, "tasks": tasks, "skipped": skipped}, indent=1))
    print(json.dumps(counts), flush=True)


# --- harness loader ----------------------------------------------------------------------------------------------

def rows() -> list[dict]:
    return json.loads(MANIFEST.read_text())["tasks"]


def row(did: int) -> dict:
    return next(r for r in rows() if r["did"] == did)


def load(did: int) -> dict:
    """The same dict as dev_suite.load_dev, from the stored parquet; binary positive class by v2's MINORITY rule."""
    r = row(did)
    path = STORE / f"{did}.parquet"
    if _sha(path) != r["file_sha256"]:
        raise SystemExit(f"stored table {did} changed")
    df = pd.read_parquet(path)
    y = df.pop(r["target"])
    metric = r["metric"]
    if metric == "mae":
        y = pd.to_numeric(y, errors="coerce").astype(float)
        class_order, positive = [], None
    else:
        y = y.map(lambda v: None if pd.isna(v) else str(v))
        counts = y.dropna().value_counts()
        class_order = sorted(counts.index.tolist())
        positive = str(counts.index[-1]) if r["positive"] == "MINORITY" else None
        if positive is not None:
            class_order = [c for c in class_order if c != positive] + [positive]
    feats = {}
    for c in df.columns:
        col = df[c]
        key = re.sub(r"[^A-Za-z0-9_.-]", "_", str(c))
        key = key if key[:1].isalpha() else f"f_{key}"
        if isinstance(col.dtype, pd.CategoricalDtype) or col.dtype == object or col.dtype == bool \
                or pd.api.types.is_datetime64_any_dtype(col):
            feats[key] = [None if pd.isna(v) else str(v) for v in col]
        else:
            feats[key] = [None if pd.isna(v) else float(v) for v in col.astype(float)]
    targets = [None if (v is None or (isinstance(v, float) and v != v)) else v for v in y.tolist()]
    task_type = "REGRESSION" if metric == "mae" else ("BINARY" if len(class_order) == 2 else "MULTICLASS")
    return {"did": did, "name": r["name"], "target": r["target"], "features": feats, "targets": targets,
            "class_order": class_order, "positive": positive, "metric": metric, "task_type": task_type,
            "sha256": r["file_sha256"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["draw", "summary"])
    a = ap.parse_args()
    if a.cmd == "draw":
        draw()
    else:
        m = json.loads(MANIFEST.read_text())
        print(json.dumps(m["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
