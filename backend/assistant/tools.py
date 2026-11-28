"""The assistant's tools, defined once and used by every agent.

The built-in loop calls them directly; Claude Code, Codex, Antigravity and other agents call them through Vixana's
MCP server (``mcp_server.py``), which forwards to ``POST /api/studio/assistant/tools/{name}``.

Each tool has a JSON schema, the context it works in (``notebook`` or ``automation``) and a risk:

- ``read``  looks only;
- ``edit``  changes the notebook or the automation (shown at once in the open editor);
- ``run``   runs code or a workflow (files, URLs) or switches an automation on: in *Ask* mode it waits for the user's
            Approve in the assistant panel.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

READ, EDIT, RUN = "read", "edit", "run"
MAX_RESULT_CHARS = 24000


class ToolError(Exception):
    """A tool could not do what was asked; the message goes back to the model."""


@dataclass
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    context: str  # "notebook" | "automation"
    risk: str
    run: Callable[["ToolContext", dict[str, Any]], Awaitable[Any]]
    title: Callable[[dict[str, Any]], str] = field(default=lambda a: "")


@dataclass
class ToolContext:
    """What a tool call may touch: one notebook or one automation of one user."""

    kind: str
    user: str
    target: str  # notebook path (notebooks/… or jobs/…) or automation id
    notebook: Any = None  # NotebookWorkspace
    automations: Any = None  # backend.automations.service.Automations
    outputs_dir: Any = None


def obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


S = {"type": "string"}


# ------------------------------------------------------------------------------------------------ notebook
async def _nb_overview(ctx: ToolContext, a: dict) -> Any:
    return ctx.notebook.overview()


async def _nb_read(ctx: ToolContext, a: dict) -> Any:
    return ctx.notebook.read(a.get("cell_ids") or None)


async def _nb_edit(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.edit(a["cell_id"], a["source"])


async def _nb_insert(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.insert(a["source"], a.get("cell_type") or "code", a.get("after_cell_id"))


async def _nb_delete(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.delete(a["cell_id"])


async def _nb_move(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.move(a["cell_id"], a.get("after_cell_id"))


async def _nb_run(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.run(list(a["cell_ids"]), float(a.get("timeout_seconds") or 600))


async def _nb_inspect(ctx: ToolContext, a: dict) -> Any:
    return await ctx.notebook.inspect(a["code"], float(a.get("timeout_seconds") or 120))


NOTEBOOK_TOOLS = [
    Tool("notebook_overview",
         "List the notebook's cells (id, type, first line, whether it ran or failed), the kernel state, and, for a "
         "notebook inside an experiment's folder, what that experiment found (target, metric, out-of-fold scores, "
         "leaderboard, data files). Call this first.",
         obj({}), "notebook", READ, _nb_overview, lambda a: "Looked at the notebook"),
    Tool("read_cells",
         "Read cells' full source and their outputs as text (tables, prints, errors with tracebacks). Leave "
         "cell_ids empty to read every cell.",
         obj({"cell_ids": {"type": "array", "items": S, "description": "Cell ids; empty for all cells"}}),
         "notebook", READ, _nb_read, lambda a: f"Read {len(a.get('cell_ids') or []) or 'all'} cell(s)"),
    Tool("edit_cell", "Replace a cell's source. The user sees the change at once.",
         obj({"cell_id": S, "source": {"type": "string", "description": "The new, complete source of the cell"}},
             ["cell_id", "source"]), "notebook", EDIT, _nb_edit, lambda a: f"Edited cell {a.get('cell_id')}"),
    Tool("insert_cell", "Add a code or markdown cell after a cell (or at the end). Returns the new cell's id.",
         obj({"source": S, "cell_type": {"type": "string", "enum": ["code", "markdown"]},
              "after_cell_id": {"type": "string", "description": "Insert after this cell; omit for the end"}},
             ["source"]), "notebook", EDIT, _nb_insert, lambda a: f"Added a {a.get('cell_type') or 'code'} cell"),
    Tool("delete_cell", "Delete a cell.", obj({"cell_id": S}, ["cell_id"]), "notebook", EDIT, _nb_delete,
         lambda a: f"Deleted cell {a.get('cell_id')}"),
    Tool("move_cell", "Move a cell to just after another (or to the top when after_cell_id is omitted).",
         obj({"cell_id": S, "after_cell_id": S}, ["cell_id"]), "notebook", EDIT, _nb_move,
         lambda a: f"Moved cell {a.get('cell_id')}"),
    Tool("run_cells",
         "Run code cells in order in the notebook's Python kernel (the same one the user sees) and return their "
         "outputs. Stops at the first cell that fails. Variables persist between runs, as in Jupyter.",
         obj({"cell_ids": {"type": "array", "items": S},
              "timeout_seconds": {"type": "number", "description": "Per cell; default 600"}}, ["cell_ids"]),
         "notebook", RUN, _nb_run, lambda a: f"Ran {len(a.get('cell_ids') or [])} cell(s)"),
    Tool("inspect",
         "Run a short piece of Python in the kernel without adding a cell, to look at something (a shape, "
         "value counts, a score). Do not use it for the work itself: put that in cells the user can see.",
         obj({"code": S, "timeout_seconds": {"type": "number"}}, ["code"]), "notebook", RUN, _nb_inspect,
         lambda a: "Looked inside the kernel"),
]


# ------------------------------------------------------------------------------------------------ automation
def _wf(ctx: ToolContext) -> dict[str, Any]:
    wf = ctx.automations.store.get(ctx.user, ctx.target)
    if wf is None:
        raise ToolError("the automation no longer exists")
    return wf


def _save(ctx: ToolContext, wf: dict[str, Any]) -> dict[str, Any]:
    from backend.automations.engine import WorkflowError
    from backend.automations.service import clean_workflow

    try:
        saved = ctx.automations.store.save(ctx.user, clean_workflow(wf, wf))
    except WorkflowError as exc:
        raise ToolError(str(exc)) from exc
    return saved


def _describe(wf: dict[str, Any]) -> dict[str, Any]:
    return {"id": wf["id"], "name": wf["name"], "active": wf.get("active"),
            "nodes": [{"id": n["id"], "type": n["type"], "name": n["name"], "params": n.get("params") or {}}
                      for n in wf.get("nodes") or []],
            "connections": [{"from": e["source"], "port": e.get("port") or "main", "to": e["target"],
                             **({"to_input": e["target_port"]} if e.get("target_port") else {})}
                            for e in wf.get("edges") or []]}


def _check(wf: dict[str, Any]) -> str:
    from backend.automations.engine import WorkflowError, validate

    try:
        validate(wf)
        return "valid"
    except WorkflowError as exc:
        return f"not valid yet: {exc}"


async def _au_overview(ctx: ToolContext, a: dict) -> Any:
    wf = _wf(ctx)
    runs = ctx.automations.store.runs(ctx.user, wf["id"], limit=3)
    return {**_describe(wf), "check": _check(wf), "recent_runs": runs}


async def _au_catalog(ctx: ToolContext, a: dict) -> Any:
    """Every node type in brief; with ``types``, those types' parameters in full."""
    from backend.automations.nodes import CATALOG

    wanted = set(a.get("types") or [])
    offered = [s for s in CATALOG if not s.get("hidden") or s["type"] in wanted]
    if not wanted:
        return [{"type": s["type"], "label": s["label"], "group": s["group"], "description": s["description"],
                 "inputs": s["inputs"], "outputs": s["outputs"], **({"sub_node": s["sub"]} if s.get("sub") else {}),
                 **({"attach_below": s["ai_inputs"]} if s.get("ai_inputs") else {})} for s in offered]
    return [{"type": s["type"], "label": s["label"], "inputs": s["inputs"], "outputs": s["outputs"],
             "params": [{k: p[k] for k in ("key", "label", "kind", "default", "options", "help", "required", "show_if")
                         if k in p} for p in s["params"]]} for s in offered if s["type"] in wanted]


async def _au_models(ctx: ToolContext, a: dict) -> Any:
    from pathlib import Path

    from backend.automations.nodes import experiments

    out = []
    for e in experiments(Path(ctx.outputs_dir)):
        art = Path(ctx.outputs_dir) / e["run_id"] / "model_bundle" / "artifact.json"
        try:
            features = json.loads(art.read_text()).get("raw_feature_columns") or []
        except (OSError, ValueError):
            features = []
        out.append({**{k: e[k] for k in ("run_id", "name", "dataset", "target", "task_type", "metric", "score",
                                          "higher_is_better", "class_order")}, "feature_columns": features})
    return out


def _next_spot(wf: dict[str, Any], after: str | None) -> tuple[float, float]:
    nodes = wf.get("nodes") or []
    if not nodes:
        return 80.0, 160.0
    base = next((n for n in nodes if n["id"] == after), None) or max(nodes, key=lambda n: n.get("x", 0))
    x, y = base.get("x", 0) + 276, base.get("y", 0)
    while any(abs(n.get("x", 0) - x) < 216 and abs(n.get("y", 0) - y) < 92 for n in nodes):
        y += 104
    return x, y


async def _au_add(ctx: ToolContext, a: dict) -> Any:
    from backend.automations.nodes import SPECS

    wf = _wf(ctx)
    spec = SPECS.get(a["type"])
    if spec is None:
        raise ToolError(f"unknown node type {a['type']!r}; call list_node_types")
    if a["type"].startswith("trigger.") and any(n["type"].startswith("trigger.") for n in wf.get("nodes") or []):
        raise ToolError("the automation already has a trigger; remove it first or update it")
    base = a["type"].split(".")[-1]
    i = 1
    while any(n["id"] == f"{base}{i}" for n in wf.get("nodes") or []):
        i += 1
    x, y = _next_spot(wf, a.get("after_node_id"))
    params = {p["key"]: p["default"] for p in spec["params"] if p["default"] is not None}
    params.update(a.get("params") or {})
    node = {"id": f"{base}{i}", "type": a["type"], "name": a.get("name") or spec["label"], "x": x, "y": y,
            "params": params}
    wf.setdefault("nodes", []).append(node)
    if a.get("after_node_id"):
        wf.setdefault("edges", []).append({"id": f"e-{a['after_node_id']}-{node['id']}", "source": a["after_node_id"],
                                           "port": a.get("from_port") or "main", "target": node["id"]})
    saved = _save(ctx, wf)
    return {"added": node["id"], "check": _check(saved)}


async def _au_update(ctx: ToolContext, a: dict) -> Any:
    wf = _wf(ctx)
    node = next((n for n in wf.get("nodes") or [] if n["id"] == a["node_id"]), None)
    if node is None:
        raise ToolError(f"no node {a['node_id']!r}")
    if a.get("name"):
        node["name"] = a["name"]
    node["params"] = {**(node.get("params") or {}), **(a.get("params") or {})}
    saved = _save(ctx, wf)
    return {"updated": node["id"], "params": node["params"], "check": _check(saved)}


async def _au_remove(ctx: ToolContext, a: dict) -> Any:
    wf = _wf(ctx)
    if not any(n["id"] == a["node_id"] for n in wf.get("nodes") or []):
        raise ToolError(f"no node {a['node_id']!r}")
    wf["nodes"] = [n for n in wf["nodes"] if n["id"] != a["node_id"]]
    wf["edges"] = [e for e in wf.get("edges") or [] if a["node_id"] not in (e["source"], e["target"])]
    saved = _save(ctx, wf)
    return {"removed": a["node_id"], "check": _check(saved)}


async def _au_connect(ctx: ToolContext, a: dict) -> Any:
    from backend.automations.engine import WorkflowError, validate

    wf = _wf(ctx)
    edge = {"id": f"e-{a['from_node_id']}-{a.get('from_port') or 'main'}-{a['to_node_id']}-{a.get('to_input') or ''}",
            "source": a["from_node_id"], "port": a.get("from_port") or "main", "target": a["to_node_id"],
            "target_port": a.get("to_input") or None}
    trial = {**wf, "edges": [*(wf.get("edges") or []), edge]}
    try:
        validate(trial)
    except WorkflowError as exc:
        text = str(exc)
        if any(w in text for w in ("loop", "no output", "no input", "takes no input", "does not exist", "itself")):
            raise ToolError(text) from exc
    saved = _save(ctx, trial)
    return {"connected": f"{edge['source']}.{edge['port']} -> {edge['target']}", "check": _check(saved)}


async def _au_disconnect(ctx: ToolContext, a: dict) -> Any:
    wf = _wf(ctx)
    before = len(wf.get("edges") or [])
    wf["edges"] = [e for e in wf.get("edges") or []
                   if not (e["source"] == a["from_node_id"] and e["target"] == a["to_node_id"])]
    if len(wf["edges"]) == before:
        raise ToolError("those nodes are not connected")
    saved = _save(ctx, wf)
    return {"disconnected": f"{a['from_node_id']} -> {a['to_node_id']}", "check": _check(saved)}


async def _au_rename(ctx: ToolContext, a: dict) -> Any:
    wf = _wf(ctx)
    wf["name"] = a["name"]
    _save(ctx, wf)
    return {"name": a["name"]}


async def _au_validate(ctx: ToolContext, a: dict) -> Any:
    return {"check": _check(_wf(ctx))}


def _run_summary(record: dict[str, Any], rows: int = 5) -> dict[str, Any]:
    nodes = {}
    for nid, n in (record.get("nodes") or {}).items():
        item = {"name": n.get("name"), "status": n.get("status")}
        for k in ("rows_in", "rows_out", "seconds", "error", "note", "notes"):
            if n.get(k) is not None:
                item[k] = n[k]
        outs = n.get("outputs") or {}
        if outs:
            item["outputs"] = {port: {"columns": p["columns"], "count": p["count"], "first_rows": p["rows"][:rows]}
                               for port, p in outs.items()}
        nodes[nid] = item
    return {"run_id": record.get("id"), "status": record.get("status"), "error": record.get("error"), "nodes": nodes}


async def _au_test(ctx: ToolContext, a: dict) -> Any:
    import asyncio

    import pandas as pd

    wf = _wf(ctx)
    rows = a.get("rows")
    table = pd.json_normalize(rows) if rows else None
    try:
        record, _ = await asyncio.to_thread(ctx.automations.start_run, ctx.user, wf, trigger="manual", rows=table,
                                            wait=True)
    except RuntimeError as exc:
        raise ToolError(str(exc)) from exc
    return _run_summary(record)


async def _au_last_run(ctx: ToolContext, a: dict) -> Any:
    runs = ctx.automations.store.runs(ctx.user, ctx.target, limit=1)
    if not runs:
        return {"runs": 0}
    return _run_summary(ctx.automations.store.run(ctx.user, ctx.target, runs[0]["id"]) or {}, rows=10)


async def _au_activate(ctx: ToolContext, a: dict) -> Any:
    from backend.automations.engine import WorkflowError

    wf = _wf(ctx)
    wf["active"] = bool(a["on"])
    try:
        ctx.automations.check_active(wf)
    except WorkflowError as exc:
        raise ToolError(str(exc)) from exc
    _save(ctx, wf)
    return {"active": wf["active"]}


NODE = {"type": "string", "description": "Node id"}
AUTOMATION_TOOLS = [
    Tool("automation_overview", "The automation as it is now: nodes with parameters, connections, whether it is "
         "valid, and its recent runs. Call this first.", obj({}), "automation", READ, _au_overview,
         lambda a: "Looked at the automation"),
    Tool("list_node_types", "Every node type in brief (type, group, purpose, inputs, outputs). Give types to get "
         "those types' parameters in full (defaults, options) before you add or set them up. Any text parameter can "
         "hold {{ $json.field }} expressions, filled in per item. AI sub-nodes (chat model, memory, tools) attach "
         "below an AI node with connect(from_port='ai', to_input='model'|'memory'|'tool').",
         obj({"types": {"type": "array", "items": S}}), "automation", READ, _au_catalog,
         lambda a: "Read the node types"),
    Tool("list_models", "The trained models (finished experiments) a 'model.predict' node can use: run_id, target, "
         "task, metric and score, and the feature columns each model needs.", obj({}), "automation", READ,
         _au_models, lambda a: "Listed the trained models"),
    Tool("add_node", "Add a node. Give after_node_id to place it after that node and connect it (from its 'main' "
         "output, or from_port, e.g. 'true'/'false' of a condition). Parameters you leave out keep their defaults.",
         obj({"type": S, "name": S, "params": {"type": "object"}, "after_node_id": S, "from_port": S}, ["type"]),
         "automation", EDIT, _au_add, lambda a: f"Added {a.get('name') or a.get('type')}"),
    Tool("update_node", "Change a node's name or parameters (given parameters are merged into the current ones).",
         obj({"node_id": NODE, "name": S, "params": {"type": "object"}}, ["node_id"]), "automation", EDIT,
         _au_update, lambda a: f"Set up {a.get('node_id')}"),
    Tool("remove_node", "Remove a node and its connections.", obj({"node_id": NODE}, ["node_id"]), "automation",
         EDIT, _au_remove, lambda a: f"Removed {a.get('node_id')}"),
    Tool("connect", "Connect a node's output to another node's input (to_input is needed only for a merge: 'a' or "
         "'b'). Refused if it would make a loop.",
         obj({"from_node_id": NODE, "to_node_id": NODE, "from_port": S, "to_input": S},
             ["from_node_id", "to_node_id"]), "automation", EDIT, _au_connect,
         lambda a: f"Connected {a.get('from_node_id')} → {a.get('to_node_id')}"),
    Tool("disconnect", "Remove the connection between two nodes.",
         obj({"from_node_id": NODE, "to_node_id": NODE}, ["from_node_id", "to_node_id"]), "automation", EDIT,
         _au_disconnect, lambda a: f"Disconnected {a.get('from_node_id')} → {a.get('to_node_id')}"),
    Tool("rename_automation", "Give the automation a clear name.", obj({"name": S}, ["name"]), "automation", EDIT,
         _au_rename, lambda a: f"Renamed to {a.get('name')}"),
    Tool("validate", "Check whether the automation can run as drawn.", obj({}), "automation", READ, _au_validate,
         lambda a: "Checked the automation"),
    Tool("test_run", "Run the automation once now and return each node's status, row counts, errors and first "
         "rows. Give rows to feed the trigger (for a webhook, the JSON rows a caller would post). This really "
         "runs: files are read and written, URLs called.",
         obj({"rows": {"type": "array", "items": {"type": "object"}}}), "automation", RUN, _au_test,
         lambda a: "Test-ran the automation"),
    Tool("last_run", "The newest run's details, whoever started it.", obj({}), "automation", READ, _au_last_run,
         lambda a: "Read the last run"),
    Tool("set_active", "Switch the automation on (it then runs by itself on its trigger) or off. Switch it on "
         "only when the user asked for that.", obj({"on": {"type": "boolean"}}, ["on"]), "automation", RUN,
         _au_activate, lambda a: "Switched it on" if a.get("on") else "Switched it off"),
]

TOOLS: dict[str, Tool] = {t.name: t for t in NOTEBOOK_TOOLS + AUTOMATION_TOOLS}


def tools_for(kind: str) -> list[Tool]:
    return [t for t in TOOLS.values() if t.context == kind]


def check_input(tool: Tool, args: Any) -> dict[str, Any]:
    """Model output is untrusted: the arguments must be an object with the required keys and the right basic types."""
    if not isinstance(args, dict):
        raise ToolError("arguments must be a JSON object")
    props = tool.schema.get("properties", {})
    for key in tool.schema.get("required", []):
        if key not in args:
            raise ToolError(f"missing argument {key!r}")
    kinds = {"string": str, "array": list, "object": dict, "boolean": bool, "number": (int, float)}
    for key, value in args.items():
        if key not in props:
            raise ToolError(f"unknown argument {key!r}; allowed: {', '.join(props) or 'none'}")
        want = kinds.get(props[key].get("type", ""))
        if want and value is not None and not isinstance(value, want):
            raise ToolError(f"argument {key!r} must be a {props[key]['type']}")
        if props[key].get("enum") and value not in props[key]["enum"]:
            raise ToolError(f"argument {key!r} must be one of {props[key]['enum']}")
    return args


def result_text(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, indent=1, default=str, ensure_ascii=False)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + f"\n… [{len(text) - MAX_RESULT_CHARS:,} characters cut]"
    return text


async def call_tool(ctx: ToolContext, name: str, args: Any) -> str:
    """Run one tool (after any approval); returns its result as text, or raises ``ToolError``."""
    from .notebook_ops import NotebookOpError

    tool = TOOLS.get(name)
    if tool is None or tool.context != ctx.kind:
        raise ToolError(f"no tool {name!r} here")
    args = check_input(tool, args or {})
    try:
        return result_text(await tool.run(ctx, args))
    except (NotebookOpError, ToolError) as exc:
        raise ToolError(str(exc)) from exc
    except KeyError as exc:
        raise ToolError(f"missing argument {exc}") from exc
