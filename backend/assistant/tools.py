"""The assistant's tools, defined once and used by every agent.

The built-in loop calls them directly; Claude Code, Codex, Antigravity and other agents call them through Vixana's
MCP server (``mcp_server.py``), which forwards to ``POST /api/studio/assistant/tools/{name}``.

Each tool has a JSON schema, the context it works in (``notebook``, ``automation`` or ``code``) and a risk:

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
    automations: Any = None  # backend.automations.service.Automations (its files folder is the agent's folder)
    outputs_dir: Any = None
    n8n: Any = None  # backend.n8n.client.N8nClient: automations are n8n workflows
    library: Any = None  # backend.library.store.Library: the user's datasets and models
    workspace: Any = None  # pathlib.Path: the project folder of a ``code`` or ``studio`` chat
    notebook_files: Any = None  # backend.notebooks.NotebookFiles (for ``studio`` cross-notebook access)
    kernel_pool: Any = None  # backend.notebooks.KernelPool
    deploy: Any = None  # backend.deploy.coolify.Deploy
    automl_runs: Any = None  # dict[str, dict]: active/in-memory AutoML runs
    agent: str = ""  # the chat's agent id (claude-code, codex, api:ollama, …): Data Center bucket access is by agent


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


# ------------------------------------------------------------------------------------------------ n8n workflows
def _n8n(ctx: ToolContext) -> Any:
    from backend.n8n.client import N8nError

    if ctx.n8n is None:
        raise ToolError("automations are not available here")
    return ctx.n8n, N8nError


async def _call(ctx: ToolContext, fn: str, *args: Any, **kw: Any) -> Any:
    import asyncio

    client, err = _n8n(ctx)
    try:
        return await asyncio.to_thread(getattr(client, fn), *args, **kw)
    except err as exc:
        raise ToolError(str(exc)) from exc


async def _n8_overview(ctx: ToolContext, a: dict) -> Any:
    current = None
    if ctx.target and ctx.target != "new":
        current = await _call(ctx, "workflow", ctx.target)
    return {"open_workflow": current, "all_workflows": await _call(ctx, "workflows"),
            "note": "Automations are n8n workflows. The Vixana nodes are CUSTOM.vixanaModel (predict with a model from "
                    "list_vixana_models) and CUSTOM.vixanaData (read or save a dataset from list_vixana_datasets)."}


async def _n8_find(ctx: ToolContext, a: dict) -> Any:
    return await _call(ctx, "find_nodes", a.get("query", ""))


async def _n8_details(ctx: ToolContext, a: dict) -> Any:
    return await _call(ctx, "node_details", a["type"])


async def _n8_get(ctx: ToolContext, a: dict) -> Any:
    return await _call(ctx, "workflow", a.get("workflow_id") or ctx.target)


async def _n8_save(ctx: ToolContext, a: dict) -> Any:
    wid = a.get("workflow_id") or (ctx.target if ctx.target and ctx.target != "new" else None)
    nodes, connections = a.get("nodes"), a.get("connections")
    if not isinstance(nodes, list) or not all(isinstance(n, dict) and n.get("type") and n.get("name") for n in nodes):
        raise ToolError("nodes must be a list of n8n nodes, each with name, type, typeVersion, position and parameters")
    for i, n in enumerate(nodes):
        n.setdefault("parameters", {})
        n.setdefault("position", [i * 240, 300])
        n.setdefault("typeVersion", 1)
    saved = await _call(ctx, "save_workflow", wid, a.get("name") or "My workflow", nodes, connections or {})
    return {**saved, "next": "The user sees it after the editor reloads. Ask them to press Execute workflow, then read "
                             "last_executions."}


async def _n8_runs(ctx: ToolContext, a: dict) -> Any:
    wid = a.get("workflow_id") or ctx.target
    if not wid or wid == "new":
        raise ToolError("no workflow is open; give workflow_id")
    return await _call(ctx, "executions", wid, 5)


async def _vx_models(ctx: ToolContext, a: dict) -> Any:
    return [{k: m.get(k) for k in ("id", "name", "kind", "source", "task", "target", "metric", "score", "features",
                                   "text_column", "hf_id")} for m in ctx.library.models(ctx.user)]


async def _vx_datasets(ctx: ToolContext, a: dict) -> Any:
    return [{k: d.get(k) for k in ("id", "name", "rows", "columns", "source", "kept")}
            for d in ctx.library.readable_datasets(ctx.user, ctx.agent)]


WID = {"type": "string", "description": "n8n workflow id; empty for the open one"}
N8N_TOOLS = [
    Tool("automation_overview", "The open n8n workflow (nodes, connections) and the list of all workflows. Call first.",
         obj({}), "automation", READ, _n8_overview, lambda a: "Read the workflow"),
    Tool("find_n8n_nodes", "Search n8n's node types (all built-in, AI and Vixana nodes) by words, e.g. 'deepseek', "
         "'google sheets', 'webhook'. Returns type names, versions and the credentials each needs.",
         obj({"query": S}, ["query"]), "automation", READ, _n8_find, lambda a: f"Searched nodes: {a.get('query')}"),
    Tool("n8n_node_details", "The parameters of one n8n node type (names, types, options, when each shows). Read it "
         "before setting a node's parameters.", obj({"type": S}, ["type"]), "automation", READ, _n8_details,
         lambda a: f"Read {a.get('type')}"),
    Tool("get_workflow", "One workflow's full JSON (nodes and connections).", obj({"workflow_id": WID}), "automation",
         READ, _n8_get, lambda a: "Read the workflow"),
    Tool("save_workflow", "Create or replace a workflow in n8n's own JSON: nodes [{name, type, typeVersion, position "
         "[x, y], parameters, credentials?}] and connections {\"Node A\": {\"main\": [[{\"node\": \"Node B\", "
         "\"type\": \"main\", \"index\": 0}]]}}. AI sub-nodes connect with type ai_languageModel, ai_memory or "
         "ai_tool. Without workflow_id it replaces the open workflow, or creates one when none is open.",
         obj({"workflow_id": WID, "name": S, "nodes": {"type": "array", "items": {"type": "object"}},
              "connections": {"type": "object"}}, ["nodes", "connections"]), "automation", EDIT, _n8_save,
         lambda a: f"Saved {a.get('name') or 'the workflow'}"),
    Tool("last_executions", "The latest runs of a workflow: status, each node's items (first few) and errors.",
         obj({"workflow_id": WID}), "automation", READ, _n8_runs, lambda a: "Read the latest runs"),
    Tool("list_vixana_models", "Models in Vixana's Data section: trained here and uploaded (Hugging Face, ONNX, "
         "scikit-learn). Use their id in CUSTOM.vixanaModel's 'model' parameter.", obj({}), "automation", READ,
         _vx_models, lambda a: "Listed models"),
    Tool("list_vixana_datasets", "Datasets in Vixana's Data section, for CUSTOM.vixanaData's 'dataset' parameter.",
         obj({}), "automation", READ, _vx_datasets, lambda a: "Listed datasets"),
]

TOOLS: dict[str, Tool] = {t.name: t for t in NOTEBOOK_TOOLS + N8N_TOOLS}
# the coding agent's and unified studio tools (they use the classes above, so they are loaded after them)
from .data_ops import DATA_TOOLS  # noqa: E402
from .studio_ops import STUDIO_TOOLS  # noqa: E402
from .workspace_ops import WORKSPACE_TOOLS  # noqa: E402

TOOLS.update({t.name: t for t in WORKSPACE_TOOLS + STUDIO_TOOLS + DATA_TOOLS})


def tools_for(kind: str) -> list[Tool]:
    if kind == "studio":
        return [t for t in TOOLS.values() if t.context in ("studio", "automation", "code")]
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
    allowed = ("studio", "automation", "code") if ctx.kind == "studio" else (ctx.kind,)
    if tool is None or tool.context not in allowed:
        raise ToolError(f"no tool {name!r} here")
    args = check_input(tool, args or {})
    try:
        return result_text(await tool.run(ctx, args))
    except (NotebookOpError, ToolError) as exc:
        raise ToolError(str(exc)) from exc
    except KeyError as exc:
        raise ToolError(f"missing argument {exc}") from exc
