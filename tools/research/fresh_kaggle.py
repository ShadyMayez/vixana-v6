"""fresh_source_v1 Kaggle enumeration (registration §2.1 and §3; metadata only, no table data).

The owner's API token is read from ~/.kaggle/access_token only inside `_headers()` and sent as a bearer header to
www.kaggle.com. It is never printed, logged, stored, or put in a URL; error text is redacted before it is saved.
"""
from __future__ import annotations

import http.client
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://www.kaggle.com/api/v1"
TOKEN_FILE = Path.home() / ".kaggle" / "access_token"


def _headers() -> dict:
    return {"Authorization": "Bearer " + TOKEN_FILE.read_text().strip(), "User-Agent": "research-client",
            "Accept": "application/json"}


def _redact(text: str) -> str:
    tok = TOKEN_FILE.read_text().strip()
    return text.replace(tok, "<redacted>") if tok else text


PAUSE = 0.25                             # seconds between requests (be gentle; Kaggle drops bursts)


def get(path: str, params: dict | None = None, tries: int = 8):
    """GET API path; returns (json or None, http status). Retries rate limits, server errors and dropped
    connections with backoff; never raises with the token in the message."""
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(tries):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=_headers()), timeout=60) as r:
                return json.load(r), r.status
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(min(300, 15 * 2 ** attempt))
                continue
            return None, e.code
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, OSError,
                ValueError):
            time.sleep(min(300, 10 * 2 ** attempt))
    return None, -1


OUT = Path("artifacts/research_runs/fresh_source_v1/kaggle")
GROUPS = ("cc", "odb", "other")          # the Kaggle licence groups that can hold allow-listed licences
TOP = 10 ** 13                           # above any dataset size
SORT = "published"                       # newest first: entries published during the pass show up twice, not lost


def _page(group: str, page: int, lo: int | None = None, hi: int | None = None) -> list[dict]:
    q = {"filetype": "csv", "license": group, "sortBy": SORT, "page": page}
    if hi is not None:          # lo None: no minimum (the API then also lists entries of unknown size)
        q["maxSize"] = hi
    if lo is not None:
        q["minSize"] = lo
    for _ in range(3):
        data, code = get("/datasets/list", q)
        if code == 200 and isinstance(data, list):
            return data
        time.sleep(30)
    raise RuntimeError(f"listing failed: group={group} page={page} range={lo}-{hi} status={code}")


def _slim(x: dict) -> dict:
    return {k: x.get(k) for k in ("ref", "title", "subtitle", "licenseName", "totalBytes", "lastUpdated",
                                  "currentVersionNumber", "ownerRef", "isPrivate")} | {
        "tags": [t.get("name") or t.get("nameNullable") for t in x.get("tags") or []]}


def enumerate_all() -> None:
    """Amendment K1: control query first, then contiguous size ranges bisected only while page 500 is non-empty."""
    OUT.mkdir(parents=True, exist_ok=True)
    pages = (OUT / "pages.jsonl").open("a")
    log = {"started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "sort": SORT, "groups": {}}
    for g in GROUPS:
        control = []
        for p in range(1, 501):
            d = _page(g, p)
            control += [x["ref"] for x in d]
            pages.write(json.dumps({"group": g, "kind": "control", "page": p, "rows": [_slim(x) for x in d]}) + "\n")
            if not d:
                break
        # (None, 1): the explicit zero/unknown-size range (no minimum, maximum 1); then [1, TOP] bisected.
        ranges, stack, seen, listed = [], [(None, 1), (1, TOP)], {}, 0
        while stack:
            lo, hi = stack.pop(0)
            if lo is not None and hi > lo and _page(g, 500, lo, hi):
                mid = int((lo * hi) ** 0.5) if hi > 4 * lo else (lo + hi) // 2
                mid = min(max(mid, lo), hi - 1)
                stack[:0] = [(lo, mid), (mid + 1, hi)]
                continue
            n, full = 0, False
            for p in range(1, 501):
                d = _page(g, p, lo, hi)
                if not d:
                    break
                n += len(d)
                pages.write(json.dumps({"group": g, "kind": "range", "range": [lo, hi], "page": p,
                                        "rows": [_slim(x) for x in d]}) + "\n")
                for x in d:
                    seen[x["ref"]] = seen.get(x["ref"], 0) + 1
            else:
                full = True
            ranges.append({"range": [lo, hi], "listed": n, "overfull": full})
            listed += n
            pages.flush()
            print(f"{g} [{lo},{hi}] {n}{' OVERFULL' if full else ''} | union {len(seen)}", flush=True)
        missing = sorted(set(control) - set(seen))
        log["groups"][g] = {"ranges": ranges, "listed": listed, "unique": len(seen), "duplicates": listed - len(seen),
                            "control": len(control), "control_missing": missing,
                            "overfull_ranges": sum(r["overfull"] for r in ranges)}
        (OUT / "enumeration_log.json").write_text(json.dumps(log, indent=1))
    log["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    log["void"] = any(v["control_missing"] or v["overfull_ranges"] for v in log["groups"].values())
    (OUT / "enumeration_log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps({g: {k: v for k, v in x.items() if k not in ("ranges", "control_missing")} | {
        "control_missing": len(x["control_missing"])} for g, x in log["groups"].items()}, indent=1), "void", log["void"])


if __name__ == "__main__" and sys.argv[1:] == ["enumerate"]:
    enumerate_all()

if __name__ == "__main__" and sys.argv[1:] == ["probe"]:
    data, code = get("/datasets/list", {"page": 1, "filetype": "csv", "license": "cc", "sortBy": "published"})
    print("status", code, "type", type(data).__name__, "n", len(data) if isinstance(data, list) else None)
    if isinstance(data, list) and data:
        print("keys", sorted(data[0].keys()))
        print("sample", {k: data[0].get(k) for k in ("ref", "licenseName", "totalBytes", "lastUpdated", "currentVersionNumber", "isPrivate")})
