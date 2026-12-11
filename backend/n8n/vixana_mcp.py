"""Vixana's tools for n8n's assistant: a small MCP server over HTTP (JSON-RPC 2.0, JSON answers).

Vixana registers it with ``N8N_INSTANCE_AI_MCP_SERVERS`` when it starts n8n, at an address that holds a per-start
secret. The assistant can then look at the user's models and datasets and try a prediction while it builds a
workflow. Everything here reads; predicting writes nothing.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

PROTOCOL = "2025-06-18"


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or []}


TOOLS = [
    {"name": "vixana_models", "description": "The user's models in Vixana: trained here (tabular AutoML, never "
     "refitted) and uploaded (Hugging Face, ONNX, scikit-learn). Use an id as the Vixana Model node's 'model'.",
     "inputSchema": _schema({})},
    {"name": "vixana_datasets", "description": "The user's datasets in Vixana (CSV, Excel, Parquet, JSON). Use an id "
     "as the Vixana Data node's 'dataset'.", "inputSchema": _schema({})},
    {"name": "vixana_dataset_preview", "description": "The columns (name, type, missing) and first rows of a dataset.",
     "inputSchema": _schema({"dataset": {"type": "string"}, "rows": {"type": "integer"}}, ["dataset"])},
    {"name": "vixana_predict", "description": "Try a model on a few rows (or the first rows of a dataset) and see "
     "the fields it adds. Nothing is saved.",
     "inputSchema": _schema({"model": {"type": "string"}, "rows": {"type": "array", "items": {"type": "object"}},
                             "dataset": {"type": "string"}, "text_column": {"type": "string"}}, ["model"])},
]


async def call(library: Any, user: str, name: str, args: dict[str, Any]) -> Any:
    from backend.library.store import jsonable

    if name == "vixana_models":
        return [{k: m.get(k) for k in ("id", "name", "kind", "source", "task", "target", "metric", "score",
                                        "features", "classes", "text_column", "hf_id")} for m in library.models(user)]
    if name == "vixana_datasets":
        return [{k: d.get(k) for k in ("id", "name", "rows", "columns", "source", "kept")} for d in library.datasets(user)]
    if name == "vixana_dataset_preview":
        return await asyncio.to_thread(library.preview, user, str(args["dataset"]), min(int(args.get("rows") or 5), 20))
    if name == "vixana_predict":
        rows = args.get("rows") or []
        if args.get("dataset"):
            rows = jsonable(library.load(user, str(args["dataset"])).head(5))
        out = await asyncio.to_thread(library.predict, user, str(args["model"]), rows[:20],
                                      text_column=str(args.get("text_column") or ""))
        return out[:5]
    raise ValueError(f"unknown tool {name}")


async def handle(library: Any, user: str, message: dict[str, Any], *, tools: list[dict[str, Any]] = TOOLS,
                 run: Any = None) -> dict[str, Any] | None:
    """One JSON-RPC message -> its answer (None for a notification)."""
    method, mid = message.get("method"), message.get("id")
    if mid is None:
        return None
    try:
        if method == "initialize":
            result: Any = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "vixana", "version": "6.5"},
                           "instructions": "Vixana's models and datasets for building automations with the "
                                           "Vixana Model and Vixana Data nodes."}
        elif method == "tools/list":
            result = {"tools": tools}
        elif method == "tools/call":
            params = message.get("params") or {}
            try:
                value = await (run or call)(library, user, str(params.get("name")), params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": json.dumps(value, default=str)[:30000]}]}
            except Exception as exc:  # noqa: BLE001 - a tool error goes back to the assistant
                result = {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
    except Exception as exc:  # noqa: BLE001
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}
