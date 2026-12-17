"""Vixana Data Center tools for agents (the ``studio`` context): buckets, search, one object's profile and versions,
saving rows into a bucket, tagging. They see only what the chat's agent may read (``ToolContext.agent``): a bucket
can be limited to some agents (Data › Data Center › bucket settings, ``backend/library/datacenter.py``).

An agent cannot delete, move, share, mark "keep forever" or change a bucket's access: those stay with the person.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .tools import EDIT, READ, RUN, S, Tool, ToolContext, ToolError, obj

SHOWN = ("id", "name", "path", "bucket", "folder", "format", "rows", "size", "tags", "note", "version", "source")


def _center(ctx: ToolContext) -> Any:
    if ctx.library is None:
        raise ToolError("The Data Center is unavailable here")
    return ctx.library.center


def _agent(ctx: ToolContext) -> str | None:
    return ctx.agent or None


def _row(o: dict[str, Any]) -> dict[str, Any]:
    out = {k: o.get(k) for k in SHOWN}
    if o.get("matches"):
        out["matches"] = o["matches"]
    if o.get("quality"):
        out["warnings"] = o["quality"].get("warnings")
    return out


def _readable_bucket(ctx: ToolContext, bucket: str) -> None:
    """Raise unless the agent may read (and so write) this bucket."""
    c = _center(ctx)
    for b in c.state(ctx.user)["buckets"]:
        if b["id"] == bucket or b["name"].lower() == bucket.lower():
            if not c._agent_ok(b, ctx.agent or "") and ctx.agent:  # noqa: SLF001
                raise ToolError(f"{ctx.agent} may not use the bucket {b['name']!r}")
            return
    raise ToolError(f"no bucket {bucket!r}; see data_center_buckets")


def _bucket_id(ctx: ToolContext, bucket: str) -> str:
    for b in _center(ctx).state(ctx.user)["buckets"]:
        if b["id"] == bucket or b["name"].lower() == bucket.lower():
            return b["id"]
    raise ToolError(f"no bucket {bucket!r}; see data_center_buckets")


async def _buckets(ctx: ToolContext, a: dict) -> Any:
    c = _center(ctx)
    agent = ctx.agent
    return [{"id": b["id"], "name": b["name"], "description": b.get("description", ""), "objects": b["objects"],
             "size": b["size"], "folders": b.get("folders", []), "read_only": b["virtual"]}
            for b in await asyncio.to_thread(c.buckets, ctx.user) if b["virtual"] or not agent or c._agent_ok(b, agent)]  # noqa: SLF001


async def _search(ctx: ToolContext, a: dict) -> Any:
    c = _center(ctx)
    query = str(a.get("query") or "").strip()
    bucket = _bucket_id(ctx, str(a["bucket"])) if a.get("bucket") else None
    if bucket:
        _readable_bucket(ctx, bucket)
    if query:
        found = await asyncio.to_thread(c.search, ctx.user, query, _agent(ctx), 50)
        found = [o for o in found if not bucket or o["bucket"] == bucket]
    else:
        found = await asyncio.to_thread(c.objects, ctx.user, bucket=bucket, folder=a.get("folder") or None,
                                        type=str(a.get("type") or ""), tag=str(a.get("tag") or ""), agent=_agent(ctx))
    return [_row(o) for o in found[:50]]


async def _details(ctx: ToolContext, a: dict) -> Any:
    c = _center(ctx)
    try:
        did = ctx.library.find_dataset(ctx.user, str(a["object"]).strip(), agent=_agent(ctx))
        d = await asyncio.to_thread(c.detail, ctx.user, did)
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc
    prof = d.get("profile") or {}
    return {**_row(d), "profile": {k: prof.get(k) for k in ("rows", "columns_count", "complete_pct", "duplicates",
                                                             "warnings")},
            "columns": [{k: c_.get(k) for k in ("name", "kind", "missing_pct", "unique", "constant")}
                        for c_ in prof.get("columns", [])[:80]],
            "versions": d.get("version_list", [])}


async def _save(ctx: ToolContext, a: dict) -> Any:
    rows = a.get("rows")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ToolError("rows must be a non-empty list of objects")
    mode = str(a.get("mode") or "new")
    if mode not in ("new", "replace", "append"):
        raise ToolError("mode must be new, replace or append")
    c = _center(ctx)
    name = str(a["name"]).strip()
    bucket = _bucket_id(ctx, str(a["bucket"])) if a.get("bucket") else "main"
    _readable_bucket(ctx, bucket)
    if mode != "new":  # replacing or appending changes an object that may sit in another bucket
        existing = next((m for m in ctx.library.datasets(ctx.user) if m.get("kept") and m["name"] == name), None)
        if existing and ctx.agent and not c.agent_can_read(ctx.user, ctx.agent, existing["id"]):
            raise ToolError(f"{ctx.agent} may not change {name!r}")
    try:
        meta = await asyncio.to_thread(ctx.library.save_rows, ctx.user, name, rows[:100_000], mode, "csv", bucket,
                                       str(a.get("folder") or ""))
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc
    return {"saved": meta["name"], "id": meta["id"], "rows": meta.get("rows"), "version": meta.get("version", 1),
            "bucket": meta.get("bucket", bucket)}


async def _tag(ctx: ToolContext, a: dict) -> Any:
    c = _center(ctx)
    try:
        did = ctx.library.find_dataset(ctx.user, str(a["object"]).strip(), agent=_agent(ctx))
        meta = c._meta(ctx.user, did)  # noqa: SLF001
        tags = [*meta.get("tags", []), *[str(t) for t in a.get("add_tags") or []]] if a.get("add_tags") else None
        if a.get("remove_tags"):
            drop = {str(t).strip().lower() for t in a["remove_tags"]}
            tags = [t for t in (tags if tags is not None else meta.get("tags", [])) if t not in drop]
        note = str(a["note"]) if a.get("note") is not None else None
        out = await asyncio.to_thread(c.update, ctx.user, did, tags=tags, note=note)
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc
    return _row(out)


def _resolve(ctx: ToolContext, ref: str) -> str:
    try:
        return ctx.library.find_dataset(ctx.user, ref.strip(), agent=_agent(ctx))
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc


async def _read_sheet(ctx: ToolContext, a: dict) -> Any:
    c = _center(ctx)
    did = _resolve(ctx, str(a["object"]))
    try:
        book = await asyncio.to_thread(c.open_sheet, ctx.user, did)
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc
    sheet = next((s for s in book["sheets"] if s["name"] == a.get("sheet")), book["sheets"][0]) if a.get("sheet") \
        else book["sheets"][0]
    first = max(1, int(a.get("first_row") or 1))
    count = max(1, min(int(a.get("rows") or 40), 200))
    rows = [r[:40] for r in sheet["rows"][first - 1:first - 1 + count]]
    return {"object": book["path"], "sheet": sheet["name"], "sheets": [s["name"] for s in book["sheets"]],
            "first_row": first, "rows": rows, "total_rows": len(sheet["rows"]), "formulas": {
                k: f for k, f in sheet["formulas"].items() if first - 1 <= int(k.split(",")[0]) < first - 1 + count},
            "note": "rows are lists of cell values, row 1 first; formula cells are keyed 'row,col' (0-based) in formulas"}


async def _edit_sheet(ctx: ToolContext, a: dict) -> Any:
    from backend.library import sheets as sh

    c = _center(ctx)
    did = _resolve(ctx, str(a["object"]))
    edits = a.get("edits")
    if not isinstance(edits, list) or not edits or not all(isinstance(e, dict) for e in edits):
        raise ToolError("edits must be a non-empty list of {cell, value} or {cell, formula}")

    def work() -> Any:
        book = c.open_sheet(ctx.user, did)
        if not book["editable"]:
            raise ToolError("that file was written by Vixana; keep it in a bucket first")
        if book["truncated"]:
            raise ToolError("the file is too large to edit completely")
        done = sh.apply_edits(book["sheets"], a.get("sheet"), edits)
        for s in book["sheets"]:
            s["source"] = s["name"]
        out = c.save_sheet(ctx.user, did, book["sheets"], mode="version")
        return {"edited": done, "object": out["path"], "version": out["version"]}

    try:
        return await asyncio.to_thread(work)
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError(str(exc)) from exc


STRS = {"type": "array", "items": {"type": "string"}}
DATA_TOOLS = [
    Tool("data_center_buckets", "The Data Center's buckets you may read: name, description, folders, object count, size.",
         obj({}), "studio", READ, _buckets, lambda a: "Listed buckets"),
    Tool("search_data_center", "Find objects in the Data Center. With a query, searches names, tags, notes and column "
         "names (every word must match). Without one, lists a bucket or folder. Optional filters: bucket, folder, tag, type.",
         obj({"query": S, "bucket": S, "folder": S, "tag": S, "type": S}), "studio", READ, _search,
         lambda a: f"Searched the Data Center: {a.get('query') or a.get('bucket') or 'all'}"),
    Tool("data_object_details", "One object's quality profile (types, missing values, duplicates, warnings), tags, "
         "note and versions. Give its id, its name, or bucket/folder/name.",
         obj({"object": S}, ["object"]), "studio", READ, _details, lambda a: f"Read {a.get('object')}"),
    Tool("save_to_data_center", "Save rows as a table in a bucket (CSV). mode new makes an object; replace or append "
         "changes the object with that name and keeps its earlier content as a version. Up to 100000 rows.",
         obj({"name": S, "rows": {"type": "array", "items": {"type": "object"}}, "bucket": S, "folder": S,
              "mode": {"type": "string", "enum": ["new", "replace", "append"]}}, ["name", "rows"]),
         "studio", RUN, _save, lambda a: f"Save {a.get('name')} to the Data Center"),
    Tool("read_data_sheet", "Read cells of a table in the Data Center as a spreadsheet: up to 200 rows from first_row, "
         "40 columns, for the sheet named (default the first; .xlsx can have several).",
         obj({"object": S, "sheet": S, "first_row": {"type": "number"}, "rows": {"type": "number"}}, ["object"]),
         "studio", READ, _read_sheet, lambda a: f"Read cells of {a.get('object')}"),
    Tool("edit_data_sheet", "Change cells of a table in the Data Center: edits [{cell: 'B2', value: 5}] or "
         "[{cell: 'C2', formula: '=A2+B2'}] (formulas only in .xlsx). The earlier content is kept as a version the user can "
         "restore. Read the sheet first.", obj({"object": S, "sheet": S, "edits": {"type": "array", "items": {"type": "object"}}},
                                              ["object", "edits"]), "studio", RUN, _edit_sheet,
         lambda a: f"Edit {len(a.get('edits') or [])} cells of {a.get('object')}"),
    Tool("tag_data_object", "Add or remove tags and set the note of an object. It cannot delete, move, share or "
         "protect it.", obj({"object": S, "add_tags": STRS, "remove_tags": STRS, "note": S}, ["object"]), "studio", EDIT,
         _tag, lambda a: f"Tagged {a.get('object')}"),
]
