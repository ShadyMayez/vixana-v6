"""fresh_source_v1 Kaggle enumeration (registration §2.1 and §3; metadata only, no table data).

The owner's API token is read from ~/.kaggle/access_token only inside `_headers()` and sent as a bearer header to
www.kaggle.com. It is never printed, logged, stored, or put in a URL; error text is redacted before it is saved.
"""
from __future__ import annotations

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


def get(path: str, params: dict | None = None, tries: int = 4):
    """GET API path; returns (json or None, http status). Never raises with the token in the message."""
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=_headers()), timeout=60) as r:
                return json.load(r), r.status
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(15 * (attempt + 1))
                continue
            return None, e.code
        except (urllib.error.URLError, TimeoutError) as e:
            time.sleep(10 * (attempt + 1))
            last = _redact(str(e))
    return None, -1


if __name__ == "__main__" and sys.argv[1:] == ["probe"]:
    data, code = get("/datasets/list", {"page": 1, "filetype": "csv", "license": "cc", "sortBy": "published"})
    print("status", code, "type", type(data).__name__, "n", len(data) if isinstance(data, list) else None)
    if isinstance(data, list) and data:
        print("keys", sorted(data[0].keys()))
        print("sample", {k: data[0].get(k) for k in ("ref", "licenseName", "totalBytes", "lastUpdated", "currentVersionNumber", "isPrivate")})
