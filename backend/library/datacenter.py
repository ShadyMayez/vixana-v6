"""The Vixana Data Center: what sits on top of the dataset library (``store.py``).

Everything here is kept as small JSON files next to the datasets, so a notebook kernel (which opens the library in
its own process) sees the same buckets, versions and rules as the app:

- **Buckets** (named collections) and **folders** (prefixes) for the objects in the library. A dataset the library had
  before buckets existed lives in the bucket ``main``. Files Vixana made elsewhere (experiment data, predictions) are
  listed in a read-only bucket ``found``; keeping one copies it into a bucket.
- **Metadata**: tags, a note, "keep forever", and a **quality profile** computed when a table is stored.
- **Versions**: saving over an object keeps the earlier file; two versions can be compared and one restored.
- **Search** across names, tags, notes and column names, and a **usage** summary.
- **Share links** that open only on this computer, **lifecycle rules**, **events** and **agent access**.

State per user: ``<library>/<user>/center.json`` (buckets, rules) and ``activity.jsonl`` (what happened).
Shares are in ``<library>/shares.json`` (a share link carries no session, so it is looked up by its token's hash).
"""

from __future__ import annotations

import fnmatch
import hashlib
import ipaddress
import json
import re
import secrets
import shutil
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import pandas as pd

if TYPE_CHECKING:  # pragma: no cover
    from .store import Library

MAIN_BUCKET = "main"
FOUND_BUCKET = "found"
# The ids a chat uses (backend/assistant/providers.py): ``claude-code``, ``codex``, ``antigravity``, ``opencode``,
# ``acp:<name>`` for a custom agent program, and ``api:<provider>`` for Vixana's own loop on a provider's API or a
# local Ollama. ``api`` in a bucket's list stands for every ``api:<provider>``.
KNOWN_AGENTS = ("claude-code", "codex", "antigravity", "opencode", "api")
LIFECYCLE_SOURCES = {"experiment": "Copies of experiment data", "prediction": "Copies of prediction files",
                     "prepared": "Prepared tables", "saved": "Tables saved by notebooks and automations"}
EVENT_KINDS = ("created", "version")
SHARE_HOURS = (1, 24, 24 * 7, 24 * 30, 0)  # 0 = until revoked
MAX_DEPTH = 8
MAX_PROFILE_ROWS = 1_000_000
SWEEP_EVERY = 6 * 3600
FOLDER_PART = re.compile(r"^[^\\/\x00-\x1f]{1,60}$")


def _error(message: str) -> Exception:
    from .store import LibraryError

    return LibraryError(message)


# ------------------------------------------------------------------------------------------------ small helpers
def norm_agent(agent: str) -> str:
    """One spelling of an agent id: lower case, ``claude`` is ``claude-code``, ``api:x`` is matched as ``api``."""
    a = str(agent or "").strip().lower()
    return "claude-code" if a == "claude" else a


def folder_path(path: str | None) -> str:
    """A folder prefix as ``a/b`` (no leading or trailing slash, no ``..``)."""
    parts = [p.strip() for p in str(path or "").replace("\\", "/").split("/") if p.strip()]
    if len(parts) > MAX_DEPTH:
        raise _error(f"folders go at most {MAX_DEPTH} levels deep")
    for p in parts:
        if p in (".", "..") or not FOLDER_PART.match(p):
            raise _error(f"{p!r} is not a folder name")
    return "/".join(parts)


def _within(folder: str, prefix: str) -> bool:
    return not prefix or folder == prefix or folder.startswith(prefix + "/")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


def _kind(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date"
    n = int(s.notna().sum())
    if n and s.nunique(dropna=True) <= max(20, int(n * 0.05)):
        return "category"
    return "text"


def profile_table(df: pd.DataFrame) -> dict[str, Any]:
    """Row count, column types, missing values and duplicates of a table, with plain-language warnings."""
    rows, cols = int(df.shape[0]), int(df.shape[1])
    columns: list[dict[str, Any]] = []
    warnings: list[str] = []
    missing_cells = 0
    for name in df.columns:
        s = df[name]
        missing = int(s.isna().sum())
        missing_cells += missing
        try:
            unique: int | None = int(s.nunique(dropna=True))
        except TypeError:  # unhashable cells (lists)
            unique = None
        info: dict[str, Any] = {"name": str(name), "type": str(s.dtype), "kind": _kind(s), "missing": missing,
                                "missing_pct": round(100 * missing / rows, 2) if rows else 0.0, "unique": unique,
                                "constant": bool(rows > 1 and unique is not None and unique <= 1)}
        if info["kind"] == "number" and rows > missing:
            num = pd.to_numeric(s, errors="coerce")
            info.update(min=float(num.min()), max=float(num.max()), mean=round(float(num.mean()), 6))
        columns.append(info)
    duplicates: int | None = None
    if 0 < rows <= MAX_PROFILE_ROWS:
        try:
            duplicates = int(df.duplicated().sum())
        except TypeError:
            duplicates = None
    cells = rows * cols
    if not rows:
        warnings.append("The table has no rows.")
    gappy = [c["name"] for c in columns if c["missing_pct"] > 20]
    if gappy:
        warnings.append(f"{len(gappy)} column{'s' if len(gappy) > 1 else ''} miss more than 20% of values: "
                        + ", ".join(gappy[:5]) + (" …" if len(gappy) > 5 else ""))
    if duplicates:
        warnings.append(f"{duplicates:,} duplicate row{'s' if duplicates > 1 else ''}.")
    constant = [c["name"] for c in columns if c["constant"]]
    if constant:
        warnings.append("Constant column" + ("s: " if len(constant) > 1 else ": ") + ", ".join(constant[:5]) + ".")
    return {"rows": rows, "columns_count": cols, "columns": columns[:300], "missing_cells": missing_cells,
            "complete_pct": round(100 * (1 - missing_cells / cells), 2) if cells else 100.0, "duplicates": duplicates,
            "warnings": warnings}


def schema_of(df: pd.DataFrame) -> dict[str, str]:
    return {str(c): str(df[c].dtype) for c in df.columns[:500]}


def table_diff(old: pd.DataFrame, new: pd.DataFrame) -> dict[str, Any]:
    """Columns added, removed and retyped, row counts, and rows only in one of the two (by value, on shared columns)."""
    a, b = schema_of(old), schema_of(new)
    out: dict[str, Any] = {
        "rows": {"old": int(len(old)), "new": int(len(new)), "change": int(len(new) - len(old))},
        "columns": {"added": [c for c in b if c not in a], "removed": [c for c in a if c not in b],
                    "retyped": [{"name": c, "old": a[c], "new": b[c]} for c in a if c in b and a[c] != b[c]],
                    "old": len(a), "new": len(b)}}
    shared = [c for c in old.columns if c in new.columns]
    if shared and max(len(old), len(new)) <= 500_000:
        try:
            ha = pd.util.hash_pandas_object(old[shared].astype(str), index=False)
            hb = pd.util.hash_pandas_object(new[shared].astype(str), index=False)
            ca, cb = ha.value_counts(), hb.value_counts()
            only_old = int((ca.sub(cb, fill_value=0).clip(lower=0)).sum())
            only_new = int((cb.sub(ca, fill_value=0).clip(lower=0)).sum())
            out["values"] = {"on_columns": len(shared), "rows_only_in_old": only_old, "rows_only_in_new": only_new,
                             "identical": only_old == 0 and only_new == 0}
        except (TypeError, ValueError):
            pass
    return out


def lifecycle_class(meta: dict[str, Any]) -> str:
    """What kind of object this is for a lifecycle rule: experiment, prediction, prepared, saved, or uploaded."""
    source, origin = meta.get("source"), str(meta.get("origin") or "")
    if source == "kept":
        return "prediction" if origin.startswith("scoring/") else "experiment" if origin.startswith("run_") else "kept"
    return str(source or "uploaded")


class DataCenter:
    def __init__(self, library: "Library") -> None:
        self.lib = library
        self.threaded = True  # event deliveries run in the background; tests turn this off
        self.sender: Callable[[str, dict[str, Any]], tuple[bool, str]] = send_webhook
        self._lock = threading.RLock()

    # ------------------------------------------------------------------------------------------ state
    def _dir(self, user: str) -> Path:
        from .store import _slug

        path = self.lib.root / _slug(user)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def state(self, user: str) -> dict[str, Any]:
        from .store import _read_json

        st = _read_json(self._dir(user) / "center.json")
        st.setdefault("buckets", [])
        st.setdefault("lifecycle", [])
        st.setdefault("events", [])
        if not any(b["id"] == MAIN_BUCKET for b in st["buckets"]):
            st["buckets"].insert(0, {"id": MAIN_BUCKET, "name": "Library", "description": "Everything Vixana kept "
                                     "before buckets, and what you add without choosing a bucket.", "created": 0,
                                     "folders": [], "agents": None})
        return st

    def save_state(self, user: str, st: dict[str, Any]) -> None:
        from .store import _write_json

        with self._lock:
            _write_json(self._dir(user) / "center.json", st)

    def log(self, user: str, kind: str, **fields: Any) -> dict[str, Any]:
        from .store import _now

        entry = {"t": _now(), "kind": kind, **fields}
        path = self._dir(user) / "activity.jsonl"
        with self._lock, path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
        return entry

    def activity(self, user: str, limit: int = 100, kind: str | None = None) -> list[dict[str, Any]]:
        path = self._dir(user) / "activity.jsonl"
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines()[-2000:]:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not kind or entry.get("kind") == kind or str(entry.get("kind", "")).startswith(kind + "."):
                out.append(entry)
        return out[-limit:][::-1]

    # ------------------------------------------------------------------------------------------ buckets
    def _bucket(self, st: dict[str, Any], bucket_id: str) -> dict[str, Any]:
        for b in st["buckets"]:
            if b["id"] == bucket_id:
                return b
        raise _error(f"no bucket {bucket_id!r}")

    def buckets(self, user: str) -> list[dict[str, Any]]:
        st = self.state(user)
        objects = self.objects(user)
        out = []
        for b in st["buckets"]:
            mine = [o for o in objects if o["bucket"] == b["id"]]
            out.append({**b, "objects": len(mine), "size": sum(int(o.get("size") or 0) for o in mine),
                        "virtual": False})
        found = [o for o in objects if o["bucket"] == FOUND_BUCKET]
        if found:
            out.append({"id": FOUND_BUCKET, "name": "Made by Vixana", "description": "Experiment data and predictions "
                        "Vixana wrote. Read only; keep one to copy it into a bucket.", "created": 0, "folders": [],
                        "agents": None, "objects": len(found), "size": sum(int(o.get("size") or 0) for o in found),
                        "virtual": True})
        return out

    def create_bucket(self, user: str, name: str, description: str = "") -> dict[str, Any]:
        from .store import _now, _slug

        name = name.strip()[:60]
        if not name:
            raise _error("a bucket needs a name")
        st = self.state(user)
        if any(b["name"].lower() == name.lower() for b in st["buckets"]):
            raise _error(f"there is already a bucket called {name!r}")
        bucket_id = _slug(name)
        while bucket_id in (FOUND_BUCKET, "") or any(b["id"] == bucket_id for b in st["buckets"]):
            bucket_id = f"{_slug(name)}-{secrets.token_hex(2)}"
        bucket = {"id": bucket_id, "name": name, "description": description.strip()[:300], "created": _now(),
                  "folders": [], "agents": None}
        st["buckets"].append(bucket)
        self.save_state(user, st)
        self.log(user, "bucket.created", bucket=bucket_id, name=name)
        return bucket

    def update_bucket(self, user: str, bucket_id: str, *, name: str | None = None, description: str | None = None,
                      agents: list[str] | None | bool = False) -> dict[str, Any]:
        """``agents``: ``False`` leaves it; ``None`` lets every agent read; a list lets only those read."""
        st = self.state(user)
        bucket = self._bucket(st, bucket_id)
        if name is not None:
            name = name.strip()[:60]
            if not name:
                raise _error("a bucket needs a name")
            if any(b["id"] != bucket_id and b["name"].lower() == name.lower() for b in st["buckets"]):
                raise _error(f"there is already a bucket called {name!r}")
            bucket["name"] = name
        if description is not None:
            bucket["description"] = description.strip()[:300]
        if agents is not False:
            bucket["agents"] = None if agents is None else sorted({norm_agent(a) for a in agents if str(a).strip()})
            self.log(user, "bucket.access", bucket=bucket_id, agents=bucket["agents"])
        self.save_state(user, st)
        return bucket

    def delete_bucket(self, user: str, bucket_id: str, move_to: str | None = None) -> dict[str, Any]:
        if bucket_id == MAIN_BUCKET:
            raise _error("the Library bucket cannot be deleted")
        st = self.state(user)
        bucket = self._bucket(st, bucket_id)
        mine = [o for o in self.objects(user, bucket=bucket_id) if o["kept"]]
        if mine and not move_to:
            raise _error(f"the bucket still holds {len(mine)} object{'s' if len(mine) > 1 else ''}; move them first, "
                         "or choose where they go")
        if mine:
            self._bucket(st, move_to or "")
            self.move(user, [o["id"] for o in mine], move_to or MAIN_BUCKET, None)
        st = self.state(user)
        st["buckets"] = [b for b in st["buckets"] if b["id"] != bucket["id"]]
        self.save_state(user, st)
        self.log(user, "bucket.deleted", bucket=bucket_id, moved=len(mine))
        return {"deleted": True, "moved": len(mine)}

    # ------------------------------------------------------------------------------------------ folders
    def create_folder(self, user: str, bucket_id: str, path: str) -> dict[str, Any]:
        path = folder_path(path)
        if not path:
            raise _error("give the folder a name")
        st = self.state(user)
        bucket = self._bucket(st, bucket_id)
        if path not in bucket["folders"]:
            bucket["folders"].append(path)
            bucket["folders"].sort()
            self.save_state(user, st)
        return {"bucket": bucket_id, "path": path}

    def delete_folder(self, user: str, bucket_id: str, path: str) -> dict[str, Any]:
        path = folder_path(path)
        if self.objects(user, bucket=bucket_id, folder=path):
            raise _error("the folder is not empty; move or delete what is inside first")
        st = self.state(user)
        bucket = self._bucket(st, bucket_id)
        bucket["folders"] = [f for f in bucket["folders"] if not _within(f, path)]
        self.save_state(user, st)
        return {"deleted": True}

    def tree(self, user: str) -> list[dict[str, Any]]:
        """Per bucket, every folder (explicit or holding an object) with how many objects sit in it and below it."""
        st = self.state(user)
        objects = self.objects(user)
        out = []
        for b in [*st["buckets"], *([{"id": FOUND_BUCKET, "folders": []}] if any(
                o["bucket"] == FOUND_BUCKET for o in objects) else [])]:
            mine = [o for o in objects if o["bucket"] == b["id"]]
            names = set()
            for f in [*b.get("folders", []), *(o["folder"] for o in mine)]:
                parts = f.split("/") if f else []
                for i in range(1, len(parts) + 1):
                    names.add("/".join(parts[:i]))
            folders = [{"path": n, "name": n.rsplit("/", 1)[-1], "objects": sum(1 for o in mine if _within(o["folder"], n))}
                       for n in sorted(names)]
            out.append({"bucket": b["id"], "folders": folders})
        return out

    # ------------------------------------------------------------------------------------------ objects
    def _meta_view(self, meta: dict[str, Any]) -> dict[str, Any]:
        kept = bool(meta.get("kept"))
        if kept:
            bucket, folder = meta.get("bucket") or MAIN_BUCKET, folder_path(meta.get("folder"))
        else:  # found elsewhere
            bucket = FOUND_BUCKET
            origin = str(meta.get("origin") or "")
            folder = origin.rsplit("/", 1)[0] if "/" in origin else ""
        prof = meta.get("profile") or {}
        return {"id": meta["id"], "name": meta["name"], "bucket": bucket, "folder": folder,
                "path": "/".join(p for p in (bucket, folder, meta["name"]) if p), "format": meta.get("format"),
                "size": meta.get("size", 0), "rows": meta.get("rows"), "columns": meta.get("columns"),
                "created": meta.get("created"), "updated": meta.get("updated") or meta.get("created"),
                "source": meta.get("source"), "origin": meta.get("origin"), "kept": kept,
                "tags": list(meta.get("tags") or []), "note": meta.get("note") or "",
                "protected": bool(meta.get("protected")), "version": int(meta.get("version") or 1),
                "versions": len(meta.get("versions") or []) + (1 if kept else 0),
                "quality": {"complete_pct": prof.get("complete_pct"), "duplicates": prof.get("duplicates"),
                            "warnings": len(prof.get("warnings") or [])} if prof else None}

    def objects(self, user: str, *, bucket: str | None = None, folder: str | None = None, recursive: bool = True,
                q: str = "", type: str = "", tag: str = "", source: str = "", agent: str | None = None
                ) -> list[dict[str, Any]]:
        st = self.state(user)
        denied = {b["id"] for b in st["buckets"] if agent and not self._agent_ok(b, agent)}
        out = []
        for meta in self.lib.datasets(user):
            o = self._meta_view(meta)
            if o["bucket"] in denied:
                continue
            if bucket and o["bucket"] != bucket:
                continue
            if folder is not None and bucket:
                if recursive and not _within(o["folder"], folder):
                    continue
                if not recursive and o["folder"] != folder:
                    continue
            if type and (o["format"] or "").lower() != type.lower().lstrip("."):
                continue
            if tag and tag.lower() not in (t.lower() for t in o["tags"]):
                continue
            if source and o["source"] != source:
                continue
            if q and not self._match(meta, o, q):
                continue
            out.append(o)
        return out

    def path_of(self, meta: dict[str, Any]) -> str:
        return self._meta_view(meta)["path"]

    def _match(self, meta: dict[str, Any], o: dict[str, Any], q: str) -> bool:
        return bool(self._hits(meta, o, q))

    def _hits(self, meta: dict[str, Any], o: dict[str, Any], q: str) -> list[dict[str, str]]:
        terms = [t for t in q.lower().split() if t]
        if not terms:
            return []
        fields = {"name": o["path"], "tag": " ".join(o["tags"]), "note": o["note"],
                  "column": " ".join(str(c) for c in (meta.get("columns") or []))}
        hits: list[dict[str, str]] = []
        for term in terms:
            found = [(k, v) for k, v in fields.items() if term in v.lower()]
            if not found:
                return []  # every word must match somewhere
            for k, _ in found:
                if k == "column":
                    cols = [c for c in (meta.get("columns") or []) if term in str(c).lower()]
                    hits.append({"in": "column", "text": ", ".join(map(str, cols[:4]))})
                elif k == "tag":
                    hits.append({"in": "tag", "text": ", ".join(t for t in o["tags"] if term in t.lower())})
                else:
                    hits.append({"in": k, "text": o["name"] if k == "name" else o["note"][:80]})
        seen, unique = set(), []
        for h in hits:
            if (h["in"], h["text"]) not in seen:
                seen.add((h["in"], h["text"]))
                unique.append(h)
        return unique

    def search(self, user: str, q: str, agent: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Objects whose name, tags, note or column names contain every word of ``q``; best matches first."""
        st = self.state(user)
        denied = {b["id"] for b in st["buckets"] if agent and not self._agent_ok(b, agent)}
        out = []
        for meta in self.lib.datasets(user):
            o = self._meta_view(meta)
            if o["bucket"] in denied:
                continue
            hits = self._hits(meta, o, q)
            if hits:
                weight = {"name": 4, "tag": 3, "column": 2, "note": 1}
                out.append({**o, "matches": hits, "score": sum(weight.get(h["in"], 1) for h in hits)})
        out.sort(key=lambda o: (-o["score"], -float(o.get("updated") or 0)))
        return out[:limit]

    def usage(self, user: str) -> dict[str, Any]:
        """What the library holds, by file type and by bucket (versions counted in the size)."""
        objects = [o for o in self.objects(user) if o["kept"]]
        by_type: dict[str, dict[str, int]] = {}
        by_bucket: dict[str, dict[str, int]] = {}
        version_bytes = 0
        for meta in self.lib.datasets(user):
            if meta.get("kept"):
                version_bytes += sum(int(v.get("size") or 0) for v in meta.get("versions") or [])
        for o in objects:
            for key, table in ((o["format"] or "?", by_type), (o["bucket"], by_bucket)):
                row = table.setdefault(key, {"objects": 0, "size": 0, "rows": 0})
                row["objects"] += 1
                row["size"] += int(o.get("size") or 0)
                row["rows"] += int(o.get("rows") or 0)
        names = {b["id"]: b["name"] for b in self.state(user)["buckets"]}
        total = sum(o["size"] or 0 for o in objects)
        return {"objects": len(objects), "size": total + version_bytes, "current_size": total,
                "version_size": version_bytes,
                "by_type": sorted(({"type": k, **v} for k, v in by_type.items()), key=lambda r: -r["size"]),
                "by_bucket": sorted(({"bucket": k, "name": names.get(k, k), **v} for k, v in by_bucket.items()),
                                    key=lambda r: -r["size"]),
                "found": len([o for o in self.objects(user, bucket=FOUND_BUCKET)])}

    def detail(self, user: str, dataset_id: str) -> dict[str, Any]:
        """One object with its profile, versions and shares."""
        meta = self._meta(user, dataset_id, allow_found=True)
        o = self._meta_view(meta)
        if meta.get("kept"):
            versions = [{"n": v["n"], "size": v.get("size"), "rows": v.get("rows"), "created": v.get("created"),
                         "label": v.get("label", ""), "columns": len(v.get("schema") or {})}
                        for v in meta.get("versions") or []]
            current = {"n": o["version"], "size": meta.get("size"), "rows": meta.get("rows"),
                       "created": meta.get("updated") or meta.get("created"), "label": meta.get("version_label", ""),
                       "columns": len(meta.get("columns") or []), "current": True}
            o["version_list"] = sorted([*versions, current], key=lambda v: -v["n"])
            profile = meta.get("profile")
            if not profile:
                profile = profile_table(self.lib.load(user, dataset_id))
                meta["profile"] = profile
                self._write_meta(user, meta)
            o["profile"] = profile
            o["recipe"] = meta.get("recipe")
        else:
            o["profile"] = profile_table(self.lib.load(user, dataset_id))
            o["version_list"] = []
        o["shares"] = [s for s in self.shares(user) if s["id"] == dataset_id]
        return o

    def _meta(self, user: str, dataset_id: str, *, allow_found: bool = False) -> dict[str, Any]:
        from .store import ID, _read_json

        if dataset_id.startswith("found:"):
            if not allow_found:
                raise _error("keep it in a bucket first")
            for meta in self.lib.datasets(user):
                if meta["id"] == dataset_id:
                    return meta
            raise _error("that file is no longer there")
        if not ID.match(dataset_id):
            raise _error("not an object id")
        meta = _read_json(self.lib.datasets_dir(user) / f"{dataset_id}.json")
        if not meta.get("id"):
            raise _error("object not found")
        return {**meta, "kept": True}

    def _write_meta(self, user: str, meta: dict[str, Any]) -> None:
        from .store import _write_json

        meta = {k: v for k, v in meta.items() if k != "kept"}
        _write_json(self.lib.datasets_dir(user) / f"{meta['id']}.json", meta)

    def update(self, user: str, dataset_id: str, *, name: str | None = None, tags: list[str] | None = None,
               note: str | None = None, protected: bool | None = None) -> dict[str, Any]:
        meta = self._meta(user, dataset_id)
        if name is not None:
            name = name.strip()[:120]
            if not name:
                raise _error("an object needs a name")
            self._no_clash(user, meta.get("bucket") or MAIN_BUCKET, folder_path(meta.get("folder")), name, dataset_id)
            meta["name"] = name
        if tags is not None:
            clean: list[str] = []
            for t in tags:
                t = str(t).strip().lower()[:40]
                if t and t not in clean:
                    clean.append(t)
            meta["tags"] = clean[:30]
        if note is not None:
            meta["note"] = note.strip()[:2000]
        if protected is not None:
            meta["protected"] = bool(protected)
        self._write_meta(user, meta)
        return self._meta_view({**meta, "kept": True})

    def _no_clash(self, user: str, bucket: str, folder: str, name: str, ignore: str | None = None) -> None:
        for o in self.objects(user, bucket=bucket, folder=folder, recursive=False):
            if o["id"] != ignore and o["name"] == name and o["kept"]:
                raise _error(f"{bucket}/{folder + '/' if folder else ''}{name} already exists there")

    # ------------------------------------------------------------------------------------------ move, copy, delete
    def move(self, user: str, ids: list[str], bucket: str, folder: str | None) -> list[dict[str, Any]]:
        st = self.state(user)
        self._bucket(st, bucket)
        folder = folder_path(folder) if folder is not None else None
        results = []
        for dataset_id in ids:
            try:
                meta = self._meta(user, dataset_id)
                target = folder if folder is not None else folder_path(meta.get("folder"))
                self._no_clash(user, bucket, target, meta["name"], dataset_id)
                meta["bucket"], meta["folder"] = bucket, target
                self._write_meta(user, meta)
                self.log(user, "object.moved", id=dataset_id, name=meta["name"], bucket=bucket, folder=target)
                results.append({"id": dataset_id, "ok": True})
            except Exception as exc:  # noqa: BLE001 - one bad id does not stop the rest
                results.append({"id": dataset_id, "ok": False, "error": str(exc)})
        return results

    def copy(self, user: str, ids: list[str], bucket: str, folder: str | None) -> list[dict[str, Any]]:
        from .store import _now, _slug

        st = self.state(user)
        self._bucket(st, bucket)
        folder = folder_path(folder) if folder is not None else None
        results = []
        for dataset_id in ids:
            try:
                if dataset_id.startswith("found:"):  # keeping a found file is a copy into the bucket
                    meta = self.lib.keep(user, dataset_id)
                    self.move(user, [meta["id"]], bucket, folder or "")
                    results.append({"id": dataset_id, "ok": True, "new": meta["id"]})
                    continue
                meta = self._meta(user, dataset_id)
                target = folder if folder is not None else folder_path(meta.get("folder"))
                name, stem, suffix = meta["name"], Path(meta["name"]).stem, Path(meta["name"]).suffix
                n = 0
                while any(o["name"] == name and o["kept"] for o in self.objects(user, bucket=bucket, folder=target,
                                                                                 recursive=False)):
                    n += 1
                    name = f"{stem} (copy{'' if n == 1 else f' {n}'}){suffix}"
                new_id = f"{_slug(Path(name).stem)}-{secrets.token_hex(3)}"
                src = self.lib.datasets_dir(user) / meta["file"]
                new_file = f"{new_id}{src.suffix}"
                shutil.copyfile(src, self.lib.datasets_dir(user) / new_file)
                new = {k: v for k, v in meta.items() if k not in ("versions", "version_label", "kept", "updated")}
                new.update(id=new_id, name=name, file=new_file, bucket=bucket, folder=target, created=_now(),
                           version=1, protected=False, origin=dataset_id, source=meta.get("source"))
                self._write_meta(user, new)
                self.log(user, "object.copied", id=dataset_id, new=new_id, bucket=bucket, folder=target)
                self.emit(user, "created", new)
                results.append({"id": dataset_id, "ok": True, "new": new_id})
            except Exception as exc:  # noqa: BLE001
                results.append({"id": dataset_id, "ok": False, "error": str(exc)})
        return results

    def delete(self, user: str, ids: list[str], *, force: bool = False) -> list[dict[str, Any]]:
        results = []
        for dataset_id in ids:
            try:
                meta = self._meta(user, dataset_id)
                if meta.get("protected") and not force:
                    raise _error(f"{meta['name']} is marked keep forever; remove that first")
                self.lib.delete_dataset(user, dataset_id)
                self.log(user, "object.deleted", id=dataset_id, name=meta["name"])
                results.append({"id": dataset_id, "ok": True})
            except Exception as exc:  # noqa: BLE001
                results.append({"id": dataset_id, "ok": False, "error": str(exc)})
        return results

    def bulk(self, user: str, ids: list[str], action: str, *, bucket: str = "", folder: str | None = None,
             tags: list[str] | None = None) -> list[dict[str, Any]]:
        if len(ids) > 500:
            raise _error("at most 500 objects at once")
        if action == "move":
            return self.move(user, ids, bucket or MAIN_BUCKET, folder)
        if action == "copy":
            return self.copy(user, ids, bucket or MAIN_BUCKET, folder)
        if action == "delete":
            return self.delete(user, ids)
        if action == "keep":
            return self.copy(user, [i for i in ids if i.startswith("found:")], bucket or MAIN_BUCKET, folder)
        if action in ("tag", "untag", "protect", "unprotect"):
            results = []
            for dataset_id in ids:
                try:
                    meta = self._meta(user, dataset_id)
                    if action in ("tag", "untag"):
                        have = list(meta.get("tags") or [])
                        want = [str(t).strip().lower() for t in tags or [] if str(t).strip()]
                        new = [*have, *[t for t in want if t not in have]] if action == "tag" \
                            else [t for t in have if t not in want]
                        self.update(user, dataset_id, tags=new)
                    else:
                        self.update(user, dataset_id, protected=action == "protect")
                    results.append({"id": dataset_id, "ok": True})
                except Exception as exc:  # noqa: BLE001
                    results.append({"id": dataset_id, "ok": False, "error": str(exc)})
            return results
        raise _error("action must be move, copy, keep, delete, tag, untag, protect or unprotect")

    def place(self, user: str, dataset_id: str, bucket: str | None, folder: str | None) -> dict[str, Any]:
        """Put a just-made object in a bucket and folder."""
        meta = self._meta(user, dataset_id)
        st = self.state(user)
        self._bucket(st, bucket or MAIN_BUCKET)
        meta["bucket"] = bucket or MAIN_BUCKET
        meta["folder"] = folder_path(folder)
        self._write_meta(user, meta)
        return meta

    # ------------------------------------------------------------------------------------------ versions
    def _version_dir(self, user: str, dataset_id: str) -> Path:
        return self.lib.datasets_dir(user) / "_versions" / dataset_id

    def write_version(self, user: str, meta: dict[str, Any], df: pd.DataFrame | None = None, *,
                      suffix: str | None = None, label: str = "", extra: dict[str, Any] | None = None,
                      file: Path | None = None) -> dict[str, Any]:
        """Replace an object's content with ``df`` (or with the finished ``file``, which is moved in); the content it
        had stays as the previous version."""
        from vixana_cli.data import write_table

        from .store import _now

        suffix = suffix or Path(meta["file"]).suffix
        current = self.lib.datasets_dir(user) / meta["file"]
        n = int(meta.get("version") or 1)
        vdir = self._version_dir(user, meta["id"])
        vdir.mkdir(parents=True, exist_ok=True)
        kept = vdir / f"v{n}{current.suffix}"
        entry = {"n": n, "file": f"_versions/{meta['id']}/{kept.name}", "size": current.stat().st_size,
                 "rows": meta.get("rows"), "columns": meta.get("columns"), "schema": meta.get("schema") or {},
                 "created": meta.get("updated") or meta.get("created"), "label": meta.get("version_label", ""),
                 "format": meta.get("format")}
        shutil.copyfile(current, kept)
        if not entry["schema"] or entry["rows"] is None:  # an object from before versions: read what it had
            try:
                old = self.lib.load(user, meta["id"])
                entry.update(schema=schema_of(old), rows=int(len(old)), columns=[str(c) for c in old.columns][:200])
            except Exception:  # noqa: BLE001
                pass
        new_file = f"{meta['id']}{suffix}"
        if file is not None:
            from .store import read_table

            shutil.move(str(file), self.lib.datasets_dir(user) / new_file)
            df = read_table(self.lib.datasets_dir(user) / new_file)
        else:
            write_table(df, self.lib.datasets_dir(user) / new_file)
        if new_file != meta["file"]:
            current.unlink(missing_ok=True)
        meta.update(file=new_file, format=suffix.lstrip("."), rows=int(len(df)),
                    columns=[str(c) for c in df.columns][:200], schema=schema_of(df),
                    size=(self.lib.datasets_dir(user) / new_file).stat().st_size, updated=_now(), version=n + 1,
                    version_label=label, profile=profile_table(df), versions=[*(meta.get("versions") or []), entry],
                    **(extra or {}))
        self._write_meta(user, meta)
        self.log(user, "object.version", id=meta["id"], name=meta["name"], version=n + 1, rows=meta["rows"])
        self.emit(user, "version", meta)
        return meta

    def version_from_bytes(self, user: str, dataset_id: str, name: str, data: bytes) -> dict[str, Any]:
        """A file uploaded under an existing object's name: its content becomes the next version."""
        from .store import read_table

        suffix = Path(name).suffix.lower()
        tmp = self.lib.datasets_dir(user) / f"_incoming-{secrets.token_hex(3)}{suffix}"
        tmp.write_bytes(data)
        try:
            df = read_table(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        return self.write_version(user, self._meta(user, dataset_id), df, suffix=suffix or None,
                                  label="uploaded again")

    def _version_file(self, user: str, meta: dict[str, Any], n: int) -> Path:
        if n == int(meta.get("version") or 1):
            return self.lib.datasets_dir(user) / meta["file"]
        for v in meta.get("versions") or []:
            if int(v["n"]) == n:
                path = self.lib.datasets_dir(user) / v["file"]
                if path.is_file():
                    return path
        raise _error(f"version {n} is not there")

    def version_path(self, user: str, dataset_id: str, n: int) -> Path:
        return self._version_file(user, self._meta(user, dataset_id), n)

    def diff(self, user: str, dataset_id: str, a: int, b: int | None = None) -> dict[str, Any]:
        from .store import read_table

        meta = self._meta(user, dataset_id)
        b = int(b if b is not None else meta.get("version") or 1)
        out = table_diff(read_table(self._version_file(user, meta, a)), read_table(self._version_file(user, meta, b)))
        return {"id": dataset_id, "old": a, "new": b, **out}

    def restore(self, user: str, dataset_id: str, n: int) -> dict[str, Any]:
        from .store import read_table

        meta = self._meta(user, dataset_id)
        if n == int(meta.get("version") or 1):
            raise _error("that is the current version")
        path = self._version_file(user, meta, n)
        df = read_table(path)
        meta = self.write_version(user, meta, df, suffix=path.suffix, label=f"restored from version {n}")
        return self._meta_view({**meta, "kept": True})

    def delete_version(self, user: str, dataset_id: str, n: int) -> dict[str, Any]:
        meta = self._meta(user, dataset_id)
        if n == int(meta.get("version") or 1):
            raise _error("the current version cannot be deleted")
        entry = next((v for v in meta.get("versions") or [] if int(v["n"]) == n), None)
        if entry is None:
            raise _error(f"version {n} is not there")
        (self.lib.datasets_dir(user) / entry["file"]).unlink(missing_ok=True)
        meta["versions"] = [v for v in meta["versions"] if int(v["n"]) != n]
        self._write_meta(user, meta)
        return {"deleted": True}

    def drop_versions(self, user: str, dataset_id: str) -> None:
        shutil.rmtree(self._version_dir(user, dataset_id), ignore_errors=True)

    # ------------------------------------------------------------------------------------------ spreadsheet
    def open_sheet(self, user: str, dataset_id: str) -> dict[str, Any]:
        """An object (or a file Vixana wrote) as sheets of cells, for the editor."""
        from . import sheets as sh

        meta = self._meta(user, dataset_id, allow_found=True)
        out = sh.open_sheets(self.lib.dataset_path(user, dataset_id))
        if len(out["sheets"]) == 1 and out["format"] != "xlsx":  # the sheet is named after the file, not its stored name
            out["sheets"][0]["name"] = re.sub(r"[\[\]:*?/\\]", "-", Path(meta["name"]).stem)[:31] or "Sheet1"
        return {**out, **self._meta_view(meta), "version": int(meta.get("version") or 1), "editable": bool(meta.get("kept"))}

    def save_sheet(self, user: str, dataset_id: str, sheets: list[dict[str, Any]], *, mode: str = "version",
                   name: str = "", bucket: str | None = None, folder: str = "", base_version: int | None = None
                   ) -> dict[str, Any]:
        """Save edited sheets. ``version``: into the same object, the earlier file kept; ``new``: as a new object."""
        from . import sheets as sh

        meta = self._meta(user, dataset_id, allow_found=True)
        src = self.lib.dataset_path(user, dataset_id)
        info = {"format": src.suffix.lstrip("."), "multi_sheet": src.suffix.lower() in (".xlsx", ".xls")}
        if any(s.get("truncated") for s in sheets):
            raise _error("this file was too large to open completely; saving would drop rows")
        suffix = src.suffix.lower()
        if suffix == ".xls":
            suffix = ".xlsx"
            info["multi_sheet"] = True
        sheets = sh.check_payload(sheets, info)
        tmp = sh.new_file(suffix)
        try:
            sh.save_sheets(src if src.suffix.lower() == suffix else None, tmp, sheets, suffix)
            if mode == "version" and meta.get("kept") and suffix == src.suffix.lower():
                if base_version is not None and int(meta.get("version") or 1) != int(base_version):
                    raise _error("someone saved a newer version while this was open; reload, or save as a new file")
                out = self.write_version(user, meta, suffix=suffix, label="edited in the spreadsheet", file=tmp)
                return self._meta_view({**out, "kept": True})
            base = Path(name.strip() or meta["name"]).stem
            new_name = (name.strip() if Path(name.strip()).suffix.lower() == suffix else f"{base}{suffix}") if name.strip() \
                else f"{base} (edited){suffix}"
            self._no_clash(user, bucket or (meta.get("bucket") if meta.get("kept") else None) or MAIN_BUCKET,
                           folder_path(folder) if folder else folder_path(meta.get("folder")) if meta.get("kept") else "",
                           new_name)
            new = self.lib.add_file(user, new_name, tmp.read_bytes(), source="edited", origin=dataset_id,
                                    bucket=bucket or (meta.get("bucket") if meta.get("kept") else None),
                                    folder=folder or (meta.get("folder") if meta.get("kept") else "") or "")
            return self._meta_view({**new, "kept": True})
        finally:
            tmp.unlink(missing_ok=True)

    # ------------------------------------------------------------------------------------------ shares
    def _shares_path(self) -> Path:
        self.lib.root.mkdir(parents=True, exist_ok=True)
        return self.lib.root / "shares.json"

    def _load_shares(self) -> dict[str, dict[str, Any]]:
        from .store import _read_json

        return _read_json(self._shares_path())

    def create_share(self, user: str, dataset_id: str, hours: int = 24, version: int | None = None,
                     label: str = "") -> dict[str, Any]:
        from .store import _now

        meta = self._meta(user, dataset_id)
        if hours not in SHARE_HOURS:
            raise _error("a link lasts 1 hour, 1 day, 7 days, 30 days, or until you stop it")
        if version is not None:
            self._version_file(user, meta, version)
        token = secrets.token_urlsafe(24)
        entry = {"user": user, "id": dataset_id, "name": meta["name"], "version": version, "label": label[:80],
                 "created": _now(), "expires": _now() + hours * 3600 if hours else None, "uses": 0}
        with self._lock:
            shares = self._load_shares()
            shares[_hash(token)] = entry
            from .store import _write_json

            _write_json(self._shares_path(), shares)
        self.log(user, "share.created", id=dataset_id, name=meta["name"], hours=hours)
        return {"token": token, "path": f"/api/studio/library/share/{token}", "share": self._share_view(_hash(token), entry)}

    def _share_view(self, key: str, s: dict[str, Any]) -> dict[str, Any]:
        return {"key": key[:16], "id": s["id"], "name": s["name"], "version": s.get("version"), "label": s.get("label", ""),
                "created": s["created"], "expires": s.get("expires"), "uses": s.get("uses", 0)}

    def shares(self, user: str) -> list[dict[str, Any]]:
        from .store import _now

        now = _now()
        return [self._share_view(k, s) for k, s in self._load_shares().items()
                if s["user"] == user and not (s.get("expires") and s["expires"] < now)]

    def revoke_share(self, user: str, key: str) -> bool:
        from .store import _write_json

        with self._lock:
            shares = self._load_shares()
            hit = [k for k, s in shares.items() if s["user"] == user and k.startswith(key) and len(key) >= 8]
            for k in hit:
                shares.pop(k)
            _write_json(self._shares_path(), shares)
        if hit:
            self.log(user, "share.revoked", key=key[:16])
        return bool(hit)

    def resolve_share(self, token: str) -> tuple[str, dict[str, Any], Path]:
        """(user, share, file) for a link's token, or an error. Read only."""
        from .store import _now, _write_json

        key = _hash(token)
        with self._lock:
            shares = self._load_shares()
            share = shares.get(key)
            if share is None or (share.get("expires") and share["expires"] < _now()):
                raise _error("this link does not exist or has expired")
            user = share["user"]
            try:
                meta = self._meta(user, share["id"])
                path = self._version_file(user, meta, share["version"] or int(meta.get("version") or 1))
            except Exception as exc:  # noqa: BLE001
                raise _error("the shared object is no longer there") from exc
            share["uses"] = int(share.get("uses", 0)) + 1
            shares[key] = share
            _write_json(self._shares_path(), shares)
        return user, {**share, "name": meta["name"]}, path

    # ------------------------------------------------------------------------------------------ lifecycle
    def lifecycle_rules(self, user: str) -> list[dict[str, Any]]:
        return self.state(user)["lifecycle"]

    def set_lifecycle_rule(self, user: str, rule: dict[str, Any]) -> dict[str, Any]:
        source = str(rule.get("source") or "")
        if source not in LIFECYCLE_SOURCES:
            raise _error("a rule clears " + ", ".join(LIFECYCLE_SOURCES.values()).lower()
                         + ". Files you uploaded are never cleared by a rule")
        days = int(rule.get("older_than_days") or 0)
        if not 1 <= days <= 3650:
            raise _error("older than: choose between 1 and 3650 days")
        st = self.state(user)
        bucket = str(rule.get("bucket") or "")
        if bucket:
            self._bucket(st, bucket)
        clean = {"id": str(rule.get("id") or f"lc-{secrets.token_hex(3)}"), "enabled": bool(rule.get("enabled", True)),
                 "source": source, "older_than_days": days, "bucket": bucket, "folder": folder_path(rule.get("folder")),
                 "name": str(rule.get("name") or f"Clear {LIFECYCLE_SOURCES[source].lower()} after {days} days")[:120]}
        st["lifecycle"] = [r for r in st["lifecycle"] if r["id"] != clean["id"]] + [clean]
        self.save_state(user, st)
        return clean

    def delete_lifecycle_rule(self, user: str, rule_id: str) -> bool:
        st = self.state(user)
        n = len(st["lifecycle"])
        st["lifecycle"] = [r for r in st["lifecycle"] if r["id"] != rule_id]
        self.save_state(user, st)
        return len(st["lifecycle"]) < n

    def run_lifecycle(self, user: str, dry_run: bool = True, now: float | None = None) -> dict[str, Any]:
        """Objects the enabled rules would clear (``dry_run``) or clear. Objects marked keep forever, and files
        you uploaded, are never touched; neither is anything Vixana wrote outside the library."""
        from .store import _now

        now = now if now is not None else _now()
        st = self.state(user)
        due: dict[str, dict[str, Any]] = {}
        for rule in st["lifecycle"]:
            if not rule.get("enabled"):
                continue
            for o in self.objects(user, bucket=rule["bucket"] or None):
                if not o["kept"] or o["protected"] or o["id"] in due:
                    continue
                meta = self._meta(user, o["id"])
                if lifecycle_class(meta) != rule["source"] or (rule["folder"] and not _within(o["folder"], rule["folder"])):
                    continue
                age_days = (now - float(meta.get("updated") or meta.get("created") or now)) / 86400
                if age_days >= rule["older_than_days"]:
                    due[o["id"]] = {"id": o["id"], "name": o["name"], "path": o["path"], "size": o["size"],
                                    "age_days": int(age_days), "rule": rule["id"]}
        cleared: list[dict[str, Any]] = []
        if not dry_run:
            for item in due.values():
                if self.delete(user, [item["id"]])[0]["ok"]:
                    cleared.append(item)
                    self.log(user, "lifecycle.cleared", id=item["id"], name=item["name"], rule=item["rule"])
            st = self.state(user)
            st["lifecycle_last"] = now
            self.save_state(user, st)
        return {"dry_run": dry_run, "candidates": list(due.values()), "cleared": cleared}

    def sweep_if_due(self, user: str) -> None:
        from .store import _now

        st = self.state(user)
        if any(r.get("enabled") for r in st["lifecycle"]) and _now() - float(st.get("lifecycle_last") or 0) > SWEEP_EVERY:
            self.run_lifecycle(user, dry_run=False)

    # ------------------------------------------------------------------------------------------ events
    def event_rules(self, user: str) -> list[dict[str, Any]]:
        return self.state(user)["events"]

    def set_event_rule(self, user: str, rule: dict[str, Any]) -> dict[str, Any]:
        action = dict(rule.get("action") or {})
        kind = action.get("type")
        if kind == "webhook":
            self._check_webhook(str(action.get("url") or ""))
            action = {"type": "webhook", "url": str(action["url"]).strip()}
        elif kind == "experiment":
            action = {"type": "experiment", "target": str(action.get("target") or "")[:80],
                      "minutes": max(1, min(int(action.get("minutes") or 10), 600))}
        else:
            raise _error("an event starts an automation (a webhook) or an experiment")
        on = [e for e in rule.get("on") or ["created"] if e in EVENT_KINDS] or ["created"]
        st = self.state(user)
        bucket = str(rule.get("bucket") or "")
        if bucket:
            self._bucket(st, bucket)
        clean = {"id": str(rule.get("id") or f"ev-{secrets.token_hex(3)}"), "enabled": bool(rule.get("enabled", True)),
                 "name": str(rule.get("name") or "When a new object arrives")[:120], "on": on, "bucket": bucket,
                 "folder": folder_path(rule.get("folder")), "pattern": str(rule.get("pattern") or "")[:80],
                 "action": action}
        st["events"] = [r for r in st["events"] if r["id"] != clean["id"]] + [clean]
        self.save_state(user, st)
        return clean

    def delete_event_rule(self, user: str, rule_id: str) -> bool:
        st = self.state(user)
        n = len(st["events"])
        st["events"] = [r for r in st["events"] if r["id"] != rule_id]
        self.save_state(user, st)
        return len(st["events"]) < n

    @staticmethod
    def _check_webhook(url: str) -> None:
        parts = urllib.parse.urlparse(url.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise _error("the address must start with http:// and be a webhook URL")
        if not is_loopback(parts.hostname) and parts.hostname != "host.docker.internal":
            raise _error("Vixana calls webhooks on this computer only (n8n runs here); use a local address")

    def emit(self, user: str, event: str, meta: dict[str, Any]) -> None:
        """An object arrived (``created``) or got a new version (``version``): run the rules that match."""
        try:
            st = self.state(user)
            rules = [r for r in st["events"] if r.get("enabled") and event in r.get("on", [])]
            if not rules:
                return
            o = self._meta_view({**meta, "kept": True})
            for rule in rules:
                if rule["bucket"] and rule["bucket"] != o["bucket"]:
                    continue
                if rule["folder"] and not _within(o["folder"], rule["folder"]):
                    continue
                if rule["pattern"] and not fnmatch.fnmatch(o["name"].lower(), rule["pattern"].lower()):
                    continue
                self._run_event(user, rule, event, o)
        except Exception as exc:  # noqa: BLE001 - an event must never break a save
            self.log(user, "event.error", error=str(exc))

    def _run_event(self, user: str, rule: dict[str, Any], event: str, o: dict[str, Any]) -> None:
        action = rule["action"]
        if action["type"] == "experiment":
            self.log(user, "event.experiment", rule=rule["id"], rule_name=rule["name"], event=event, id=o["id"],
                     name=o["name"], status="ready", target=action.get("target", ""), minutes=action.get("minutes", 10))
            return
        payload = {"event": event, "rule": rule["id"], "object": {k: o[k] for k in (
            "id", "name", "bucket", "folder", "path", "format", "rows", "size", "tags", "version")}}

        def deliver() -> None:
            ok, detail = self.sender(action["url"], payload)
            self.log(user, "event.webhook", rule=rule["id"], rule_name=rule["name"], event=event, id=o["id"],
                     name=o["name"], status="sent" if ok else "failed", detail=detail[:200])

        if self.threaded:
            threading.Thread(target=deliver, daemon=True).start()
        else:
            deliver()

    # ------------------------------------------------------------------------------------------ agents
    @staticmethod
    def _agent_ok(bucket: dict[str, Any], agent: str) -> bool:
        allowed = bucket.get("agents")
        if allowed is None:
            return True
        a = norm_agent(agent)
        return a in allowed or (a.startswith("api:") and "api" in allowed)

    def agent_can_read(self, user: str, agent: str, dataset_id: str) -> bool:
        o = next((x for x in self.objects(user) if x["id"] == dataset_id), None)
        if o is None:
            return False
        if o["bucket"] == FOUND_BUCKET:
            return True
        return self._agent_ok(self._bucket(self.state(user), o["bucket"]), agent)

    def agent_access(self, user: str) -> dict[str, Any]:
        st = self.state(user)
        return {"agents": list(KNOWN_AGENTS),
                "buckets": [{"id": b["id"], "name": b["name"], "agents": b.get("agents")} for b in st["buckets"]]}


def send_webhook(url: str, payload: dict[str, Any]) -> tuple[bool, str]:
    req = urllib.request.Request(url, data=json.dumps(payload, default=str).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - checked to be a local address
            return 200 <= resp.status < 300, f"HTTP {resp.status}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
